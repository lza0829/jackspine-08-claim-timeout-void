"""空桩 08：占位超时作废（扫描 / 作废证 / 核证）。

本题只走**一条空闲线**：倒计时归零 → 扫描器原子认领到期占位 → 写「超时作废证」
与「超时/作废」流水专行 → 占位行置「超时作废」→ 宿主口忙灯按剩余钉中重算跟行。
到期时（到期戳）只用于倒计时水位与扫描判定，**绝不**由时间戳自行把行变空闲，
也不写任何倒计时帧号。抽掉作废证后，忙灯读数（只看占位行）与核证（只看作废证
链）是两条可切开的读取通道。

互斥：续期与超时扫描对同一占位用条件更新争抢终态（续期要求 ``态='钉' AND 到期时>时刻``，
作废认领要求 ``态='钉' AND 到期时<=时刻``），SQLite 写事务串行化，至多一种终态落地。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.modules import 插脊枚举 as 底座

# ---- 固定文案 / 错码（过期票再钉只许这一句） ---------------------------------
超时错码 = "占位超时作废"
超时文案 = (
    "占位倒计时归零，超时作废：该占位票已失效，须重新插棒后再钉"
)
默认超时秒 = 30
流水向 = "超时"
流水结果 = "作废"


class 超时异常(底座.脊异常):
    """超时链路上的失败闭异常，携带固定错码。"""

    def __init__(self, 消息: str = 超时文案, 错码: str = 超时错码):
        super().__init__(消息)
        self.错码 = 错码


# ---- 时间工具（秒精度 UTC，与底座 现在() 同格式，字符串可字典序比较） ----------
def 现在() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _解析(时刻) -> datetime:
    if 时刻 is None:
        return datetime.now(timezone.utc).replace(microsecond=0)
    if isinstance(时刻, datetime):
        dt = 时刻
    else:
        s = str(时刻).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0)


def _格式(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _加秒(时刻, 秒: int) -> str:
    return _格式(_解析(时刻) + timedelta(seconds=int(秒)))


def 剩余秒(到期时: str, 时刻=None) -> int | None:
    """到期时相对时刻的剩余整秒（下限 0）；无到期时返回 None。"""
    if not 到期时:
        return None
    return max(0, int((_解析(到期时) - _解析(时刻)).total_seconds()))


# ---- 建表 / 扩列 -------------------------------------------------------------
def 初始化(c) -> None:
    """底座表 + 超时扩列 + 作废证表。幂等。"""
    底座.初始化(c)
    占位列 = {r[1] for r in c.execute("PRAGMA table_info(接口占位)").fetchall()}
    if "超时秒" not in 占位列:
        c.execute("ALTER TABLE 接口占位 ADD COLUMN 超时秒 INTEGER NOT NULL DEFAULT 0")
    if "到期时" not in 占位列:
        c.execute("ALTER TABLE 接口占位 ADD COLUMN 到期时 TEXT NOT NULL DEFAULT ''")
    if "续期时" not in 占位列:
        c.execute("ALTER TABLE 接口占位 ADD COLUMN 续期时 TEXT NOT NULL DEFAULT ''")
    流水列 = {r[1] for r in c.execute("PRAGMA table_info(插拔流水)").fetchall()}
    if "关联号" not in 流水列:
        c.execute("ALTER TABLE 插拔流水 ADD COLUMN 关联号 TEXT NOT NULL DEFAULT ''")
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 超时作废证 (
  证号 TEXT PRIMARY KEY,
  占位号 TEXT NOT NULL UNIQUE,
  口号 TEXT NOT NULL,
  结点号 TEXT NOT NULL,
  接口序 INTEGER NOT NULL,
  钉时 TEXT NOT NULL,
  到期时 TEXT NOT NULL DEFAULT '',
  超时秒 INTEGER NOT NULL DEFAULT 0,
  触发时 TEXT NOT NULL,
  流水号 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL DEFAULT '占位超时作废',
  原因 TEXT NOT NULL DEFAULT '倒计时归零',
  批次 TEXT NOT NULL DEFAULT ''
);
"""
    )
    c.commit()


def 清台(c) -> dict:
    """只清超时作废证（演示清台配套）；不碰接口占位/流水/树，更不是热拔清场。"""
    初始化(c)
    n = c.execute("SELECT COUNT(*) FROM 超时作废证").fetchone()[0]
    c.execute("DELETE FROM 超时作废证")
    c.commit()
    return {"清证数": n}


# ---- 带超时窗的钉占位（seed / 测试 / API 复用） -----------------------------
def 钉超时占位(
    c,
    结点号: str,
    接口序: int = 0,
    超时秒: int = 默认超时秒,
    幂等键: str = "",
    钉时: str | None = None,
) -> dict:
    """钉一个带倒计时窗的占位；到期时 = 钉时 + 超时秒。"""
    初始化(c)
    node = c.execute("SELECT * FROM 枚举树 WHERE 结点号=?", (结点号,)).fetchone()
    if not node:
        raise 底座.脊异常("结点不存在")
    port = 底座._口(c, node["口号"])
    if port["冻结"] == "是":
        raise 底座.脊异常("宿主口已冻结")
    if 幂等键:
        old = c.execute(
            "SELECT * FROM 接口占位 WHERE 幂等键=? AND 态='钉'", (幂等键,)
        ).fetchone()
        if old:
            return dict(old)
    clash = c.execute(
        "SELECT * FROM 接口占位 WHERE 结点号=? AND 接口序=? AND 态='钉'",
        (结点号, 接口序),
    ).fetchone()
    if clash:
        raise 底座.脊异常("接口序已钉")
    ts = 钉时 or 现在()
    窗 = int(超时秒 or 0)
    到期 = _加秒(ts, 窗) if 窗 > 0 else ""
    占位号 = 底座.新号("占")
    c.execute(
        """
        INSERT INTO 接口占位
          (占位号,结点号,口号,接口序,态,幂等键,钉时,释时,超时秒,到期时,续期时)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """,
        (占位号, 结点号, node["口号"], 接口序, "钉", 幂等键 or "", ts, "", 窗, 到期, ""),
    )
    c.execute(
        "UPDATE 宿主口册 SET 态=?, 更新时=? WHERE 口号=?",
        ("忙", ts, node["口号"]),
    )
    c.commit()
    return {
        "占位号": 占位号,
        "结点号": 结点号,
        "口号": node["口号"],
        "接口序": 接口序,
        "态": "钉",
        "超时秒": 窗,
        "钉时": ts,
        "到期时": 到期,
        "倒计时秒": 剩余秒(到期, ts),
    }


def 播种短超时(c, 口号: str = "口甲", 超时秒: int = 3) -> dict:
    """seed 用：插一根样棒并钉一行短超时占位，启动后等归零即可扫描。"""
    初始化(c)
    port = c.execute("SELECT * FROM 宿主口册 WHERE 口号=?", (口号,)).fetchone()
    if not port:
        raise 底座.脊异常("宿主口不存在")
    node = c.execute(
        "SELECT 结点号 FROM 枚举树 WHERE 口号=? AND 父结点='' ORDER BY 入树时 DESC LIMIT 1",
        (口号,),
    ).fetchone()
    if not node:
        底座.插(c, 口号, 厂商="SeedVid", 产品="短超时样棒", 类码="08", 配置="cfg1")
        node = c.execute(
            "SELECT 结点号 FROM 枚举树 WHERE 口号=? AND 父结点='' ORDER BY 入树时 DESC LIMIT 1",
            (口号,),
        ).fetchone()
    现存 = c.execute(
        "SELECT * FROM 接口占位 WHERE 口号=? AND 态='钉' ORDER BY 钉时 DESC LIMIT 1",
        (口号,),
    ).fetchone()
    if 现存:
        return dict(现存)
    return 钉超时占位(
        c, node["结点号"], 接口序=0, 超时秒=超时秒, 幂等键=f"seed-短超时-{口号}"
    )


# ---- 过期票再钉闸（固定超时文案，失败闭） ------------------------------------
def 钉前闸(c, 结点号: str, 接口序: int) -> None:
    """既有 /api/钉占位 入口的超时闸：同一结点同一接口已有超时作废票，只许超时文案。"""
    初始化(c)
    废行 = c.execute(
        "SELECT 占位号 FROM 接口占位 WHERE 结点号=? AND 接口序=? AND 态='超时作废' "
        "ORDER BY 钉时 DESC LIMIT 1",
        (结点号, 接口序),
    ).fetchone()
    证行 = c.execute(
        "SELECT 证号 FROM 超时作废证 WHERE 结点号=? AND 接口序=? LIMIT 1",
        (结点号, 接口序),
    ).fetchone()
    if 废行 or 证行:
        raise 超时异常(超时文案)


def 凭票再钉(c, 占位号: str) -> dict:
    """凭旧占位票再钉：过期/已作废票一律固定超时文案拒绝；窗内有效票回读。"""
    初始化(c)
    row = c.execute("SELECT * FROM 接口占位 WHERE 占位号=?", (占位号,)).fetchone()
    if not row:
        raise 底座.脊异常("占位票不存在")
    证 = c.execute(
        "SELECT 证号 FROM 超时作废证 WHERE 占位号=?", (占位号,)
    ).fetchone()
    已过期 = bool(row["到期时"] and row["到期时"] <= 现在())
    if row["态"] == "超时作废" or 证 or (row["态"] == "钉" and 已过期):
        raise 超时异常(超时文案)
    return {"占位号": 占位号, "态": row["态"], "可再钉": False, "说明": "窗内有效票请走释钉或续期"}


# ---- 作废（扫描器的单行原子动作） ---------------------------------------------
def 作废占位(
    c,
    占位号: str,
    触发时: str | None = None,
    批次: str = "",
    口号: str | None = None,
) -> dict:
    """把一行到期钉中占位原子作废：认领翻态 + 作废证 + 流水专行 + 忙灯跟行。

    任一步失败整体不提交；条件认领保证与续期/重复扫描互斥。
    """
    初始化(c)
    row = c.execute("SELECT * FROM 接口占位 WHERE 占位号=?", (占位号,)).fetchone()
    if not row:
        raise 底座.脊异常("占位不存在")
    if 口号 is not None and 口号 != row["口号"]:
        # 邻口超时票废不了本口：票属口号与请求口号不一致，直接失败闭。
        raise 超时异常(
            f"邻口超时票不能作废本口占位：票属 {row['口号']}，请求口 {口号}",
            错码="邻口串票",
        )
    if row["态"] == "超时作废":
        旧证 = c.execute(
            "SELECT * FROM 超时作废证 WHERE 占位号=?", (占位号,)
        ).fetchone()
        if 旧证:
            return _证转(dict(旧证))
        raise 超时异常(超时文案)
    if row["态"] != "钉":
        raise 底座.脊异常(f"占位态为 {row['态']}，不可超时作废")

    触发 = 触发时 or 现在()
    # 条件认领：必须仍是钉中且到期戳已到水位；与续期的条件更新互斥。
    if row["到期时"]:
        认领 = c.execute(
            "UPDATE 接口占位 SET 态='超时作废', 释时=? "
            "WHERE 占位号=? AND 态='钉' AND 到期时<=?",
            (触发, 占位号, 触发),
        ).rowcount
    else:
        认领 = c.execute(
            "UPDATE 接口占位 SET 态='超时作废', 释时=? "
            "WHERE 占位号=? AND 态='钉'",
            (触发, 占位号),
        ).rowcount
    if 认领 != 1:
        c.rollback()
        raise 超时异常(超时文案)

    证号 = 底座.新号("超时证")
    流水号 = 底座.新号("流水")
    c.execute(
        "INSERT INTO 插拔流水(流水号,口号,向,结果,记时,关联号) VALUES(?,?,?,?,?,?)",
        (流水号, row["口号"], 流水向, 流水结果, 触发, 占位号),
    )
    c.execute(
        """
        INSERT INTO 超时作废证
          (证号,占位号,口号,结点号,接口序,钉时,到期时,超时秒,触发时,流水号,错码,原因,批次)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            证号, 占位号, row["口号"], row["结点号"], row["接口序"],
            row["钉时"], row["到期时"], row["超时秒"] or 0, 触发, 流水号,
            超时错码, "倒计时归零", 批次 or "",
        ),
    )
    口态 = _重算口灯(c, row["口号"], 触发)
    c.commit()
    return {
        "证号": 证号,
        "占位号": 占位号,
        "流水号": 流水号,
        "口号": row["口号"],
        "结点号": row["结点号"],
        "接口序": row["接口序"],
        "态": "超时作废",
        "口态": 口态,
        "触发时": 触发,
        "到期时": row["到期时"],
        "错码": 超时错码,
    }


def _重算口灯(c, 口号: str, ts: str) -> str:
    """忙灯跟行：按该口剩余钉中占位重算宿主口态（与底座释占位同规则）。"""
    left = c.execute(
        "SELECT COUNT(*) FROM 接口占位 WHERE 口号=? AND 态='钉'", (口号,)
    ).fetchone()[0]
    树数 = c.execute(
        "SELECT COUNT(*) FROM 枚举树 WHERE 口号=?", (口号,)
    ).fetchone()[0]
    新态 = "忙" if left > 0 else ("有树" if 树数 > 0 else "空")
    c.execute(
        "UPDATE 宿主口册 SET 态=?, 更新时=? WHERE 口号=?", (新态, ts, 口号)
    )
    return 新态


def _口态(c, 口号: str) -> str:
    r = c.execute("SELECT 态 FROM 宿主口册 WHERE 口号=?", (口号,)).fetchone()
    return r["态"] if r else ""


def _证转(d: dict) -> dict:
    return {
        "证号": d["证号"],
        "占位号": d["占位号"],
        "口号": d["口号"],
        "态": "超时作废",
        "触发时": d["触发时"],
        "流水号": d["流水号"],
        "错码": d["错码"],
    }


# ---- 扫描（触发超时主入口；与 GET 核证分路径） -------------------------------
def 扫描到期(
    c,
    时刻: str | None = None,
    口号: str | None = None,
    占位号: str | None = None,
    批次: str | None = None,
) -> dict:
    """扫描所有倒计时归零的钉中占位并逐个作废。返回扫描水位与作废清单。"""
    初始化(c)
    now_s = _格式(_解析(时刻))
    批 = 批次 or 底座.新号("批次")
    sql = (
        "SELECT * FROM 接口占位 WHERE 态='钉' AND 到期时!='' AND 到期时<=?"
    )
    args: list = [now_s]
    if 口号:
        sql += " AND 口号=?"
        args.append(口号)
    if 占位号:
        sql += " AND 占位号=?"
        args.append(占位号)
    sql += " ORDER BY 到期时, 占位号"
    due = c.execute(sql, args).fetchall()
    作废清单 = []
    跳过 = []
    for row in due:
        try:
            rec = 作废占位(c, row["占位号"], 触发时=now_s, 批次=批)
            作废清单.append(rec)
        except 超时异常 as e:
            # 条件认领失败：已被续期或并发扫描抢走终态，记录但不双写。
            跳过.append({"占位号": row["占位号"], "原因": str(e), "错码": getattr(e, "错码", "")})
    return {
        "扫描时": now_s,
        "批次": 批,
        "水位": now_s,
        "到期数": len(due),
        "作废数": len(作废清单),
        "跳过数": len(跳过),
        "作废": 作废清单,
        "跳过": 跳过,
    }


# 对外别名：路由 /api/触发超时 挂这个名字
触发超时 = 扫描到期
扫描 = 扫描到期
作废 = 作废占位


# ---- 续期 / 互斥 -------------------------------------------------------------
def 续期超时互斥(
    c,
    占位号: str,
    延秒: int = 默认超时秒,
    时刻: str | None = None,
) -> dict:
    """续期与超时同窗的唯一终态仲裁。

    窗内（``时刻 < 到期时``）续期条件更新成功 → 续期终态，截止戳后移；
    归零后或已作废 → 固定超时文案失败闭。条件 UPDATE 与扫描认领互斥，
    调用方无论先到还是并发，都不可能得到「既续期绿又超时作废」的双终态。
    """
    初始化(c)
    try:
        延 = int(延秒)
    except (TypeError, ValueError):
        raise 底座.脊异常("续期秒数须为正整数")
    if 延 <= 0:
        raise 底座.脊异常("续期秒数须为正整数")
    row = c.execute("SELECT * FROM 接口占位 WHERE 占位号=?", (占位号,)).fetchone()
    if not row:
        raise 底座.脊异常("占位不存在")
    now_s = _格式(_解析(时刻))
    if row["态"] == "超时作废":
        raise 超时异常(超时文案)
    if row["态"] != "钉":
        raise 底座.脊异常(f"占位态为 {row['态']}，不可续期")
    if not row["到期时"]:
        raise 底座.脊异常("该占位无超时窗，无需续期")
    if row["到期时"] <= now_s:
        # 归零水位已到：超时终态归扫描器，续期不得抢窗。
        raise 超时异常(超时文案)
    新到期 = _加秒(row["到期时"], 延)
    rc = c.execute(
        "UPDATE 接口占位 SET 到期时=?, 续期时=? "
        "WHERE 占位号=? AND 态='钉' AND 到期时>?",
        (新到期, now_s, 占位号, now_s),
    ).rowcount
    if rc != 1:
        c.rollback()
        raise 超时异常(超时文案)
    流水号 = 底座.新号("流水")
    c.execute(
        "INSERT INTO 插拔流水(流水号,口号,向,结果,记时,关联号) VALUES(?,?,?,?,?,?)",
        (流水号, row["口号"], "续期", "成", now_s, 占位号),
    )
    c.commit()
    return {
        "占位号": 占位号,
        "口号": row["口号"],
        "态": "钉",
        "终态": "续期",
        "钉时": row["钉时"],
        "原到期时": row["到期时"],
        "到期时": 新到期,
        "续期时": now_s,
        "延秒": 延,
        "流水号": 流水号,
    }


def 续期占位(c, 占位号: str, 延秒: int = 默认超时秒, 时刻: str | None = None) -> dict:
    """续期入口（语义同 续期超时互斥，保留业务命名）。"""
    return 续期超时互斥(c, 占位号, 延秒=延秒, 时刻=时刻)


# ---- 忙灯读数（只看行，不看作废证；抽证后切开用） -----------------------------
def 忙灯读数(c, 口号: str | None = None, 占位号: str | None = None, 时刻: str | None = None) -> dict:
    """独立的忙灯读取通道：灯只跟 ``接口占位.态`` / 宿主口册态，绝不查超时作废证。"""
    初始化(c)
    now_s = _格式(_解析(时刻))
    sql = "SELECT * FROM 接口占位 WHERE 1=1"
    args: list = []
    if 占位号:
        sql += " AND 占位号=?"
        args.append(占位号)
    if 口号:
        sql += " AND 口号=?"
        args.append(口号)
    sql += " ORDER BY 钉时"
    灯行 = []
    for r in c.execute(sql, args).fetchall():
        亮 = r["态"] == "钉"
        灯行.append(
            {
                "占位号": r["占位号"],
                "口号": r["口号"],
                "占位态": r["态"],
                "忙灯": "亮" if 亮 else "灭",
                "灯据": "接口占位.态",
                "到期时": r["到期时"],
                "剩余秒": 剩余秒(r["到期时"], now_s) if r["到期时"] else None,
            }
        )
    口sql = "SELECT * FROM 宿主口册 WHERE 1=1"
    口args: list = []
    if 口号:
        口sql += " AND 口号=?"
        口args.append(口号)
    口行 = [dict(r) for r in c.execute(口sql + " ORDER BY 口号", 口args).fetchall()]
    return {"读取时": now_s, "灯行": 灯行, "口册": 口行}


# ---- 核证（GET 路径：水位 / 占位有无 / 作废行 / 核对点） ----------------------
def 核证超时(
    c,
    口号: str | None = None,
    占位号: str | None = None,
    时刻: str | None = None,
) -> dict:
    """核证超时链：四条只读核对线 + 结构化核对点，全过才是 True。"""
    初始化(c)
    now_dt = _解析(时刻)
    now_s = _格式(now_dt)

    psql = "SELECT * FROM 接口占位 WHERE 1=1"
    pargs: list = []
    if 占位号:
        psql += " AND 占位号=?"
        pargs.append(占位号)
    if 口号:
        psql += " AND 口号=?"
        pargs.append(口号)
    psql += " ORDER BY 钉时"
    占位行 = [dict(r) for r in c.execute(psql, pargs).fetchall()]
    占位by号 = {r["占位号"]: r for r in 占位行}

    csql = "SELECT * FROM 超时作废证 WHERE 1=1"
    cargs: list = []
    if 占位号:
        csql += " AND 占位号=?"
        cargs.append(占位号)
    if 口号:
        csql += " AND 口号=?"
        cargs.append(口号)
    csql += " ORDER BY 触发时"
    证行 = [dict(r) for r in c.execute(csql, cargs).fetchall()]

    # 水位
    窗明细 = []
    到点钉 = 0
    窗内钉 = 0
    for p in 占位行:
        if p["态"] == "钉" and p["到期时"]:
            rem = 剩余秒(p["到期时"], now_s)
            窗明细.append(
                {
                    "占位号": p["占位号"],
                    "口号": p["口号"],
                    "超时秒": p["超时秒"],
                    "钉时": p["钉时"],
                    "到期时": p["到期时"],
                    "剩余秒": rem,
                }
            )
            if (rem or 0) <= 0:
                到点钉 += 1
            else:
                窗内钉 += 1
    水位 = {
        "当前时": now_s,
        "默认超时秒": 默认超时秒,
        "到点钉数": 到点钉,
        "窗内钉数": 窗内钉,
        "作废证数": len(证行),
        "窗明细": 窗明细,
    }

    # 作废行附带流水同源信息
    for cert in 证行:
        f = c.execute(
            "SELECT * FROM 插拔流水 WHERE 流水号=?", (cert["流水号"],)
        ).fetchone() if cert["流水号"] else None
        cert["流水存在"] = bool(f)
        cert["流水向"] = f["向"] if f else ""
        cert["流水结果"] = f["结果"] if f else ""
        cert["流水关联号"] = f["关联号"] if f else ""
        cert["占位行在"] = cert["占位号"] in 占位by号 or bool(
            c.execute("SELECT 1 FROM 接口占位 WHERE 占位号=?", (cert["占位号"],)).fetchone()
        )

    核对点 = []

    def 点(名: str, 过: bool, 实际, 期望: str = "") -> None:
        核对点.append({"核对点": 名, "过": bool(过), "期望": 期望, "实际": 实际})

    # 0) 帧号禁入库：全库列名不得出现帧/frame
    帧列 = []
    for t in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        tname = t["name"]
        for col in c.execute(f'PRAGMA table_info("{tname}")').fetchall():
            cn = col["name"]
            if "帧" in cn or "frame" in cn.lower():
                帧列.append(f"{tname}.{cn}")
    点("帧号不落库", not 帧列, 帧列 or "无帧号列", "倒计时帧号禁止落库")

    # 1) 占位有无 / 口册在册
    if 占位号:
        点("占位在册", 占位号 in 占位by号, f"占位号={占位号}", "占位行存在")
    if 口号:
        p = c.execute("SELECT * FROM 宿主口册 WHERE 口号=?", (口号,)).fetchone()
        点("口册在册", p is not None, 口号, "宿主口册存在")

    # 2) 作废证齐全：每个超时作废态占位恰好有一张证
    缺证 = []
    for p in 占位行:
        if p["态"] == "超时作废" and not any(x["占位号"] == p["占位号"] for x in 证行):
            缺证.append(p["占位号"])
    点("作废证齐全", not 缺证, 缺证 or f"{len(证行)} 张证对应齐备", "每个超时作废行一张作废证")

    # 3) 证流水同源：证 → 超时/作废专行 → 关联号/口号一致
    异源 = []
    for cert in 证行:
        f = c.execute("SELECT * FROM 插拔流水 WHERE 流水号=?", (cert["流水号"],)).fetchone() if cert["流水号"] else None
        if (
            not f
            or f["向"] != 流水向
            or f["结果"] != 流水结果
            or f["关联号"] != cert["占位号"]
            or f["口号"] != cert["口号"]
        ):
            异源.append(cert["证号"])
    点("证流水同源", not 异源, 异源 or "证与超时作废专行同源同票", "证号挂流水号且关联占位号/口号一致")

    # 4) 专行跟灯：作废行所在口的口态必须是按剩余钉重算的结果
    跟灯破 = []
    for p in 占位行:
        if p["态"] != "超时作废":
            continue
        port = c.execute("SELECT * FROM 宿主口册 WHERE 口号=?", (p["口号"],)).fetchone()
        left = c.execute(
            "SELECT COUNT(*) FROM 接口占位 WHERE 口号=? AND 态='钉'", (p["口号"],)
        ).fetchone()[0]
        树数 = c.execute(
            "SELECT COUNT(*) FROM 枚举树 WHERE 口号=?", (p["口号"],)
        ).fetchone()[0]
        期望口态 = "忙" if left > 0 else ("有树" if 树数 > 0 else "空")
        if not port or port["态"] != 期望口态:
            跟灯破.append(
                {"口号": p["口号"], "口态": port["态"] if port else None, "期望": 期望口态}
            )
    点("专行跟灯", not 跟灯破, 跟灯破 or "忙灯跟作废行重算", "口态=剩余钉/树推导态")

    # 5) 邻口不串票：证口号必须等于占位行口号
    串票 = []
    for cert in 证行:
        p = c.execute("SELECT 口号 FROM 接口占位 WHERE 占位号=?", (cert["占位号"],)).fetchone()
        if not p or p["口号"] != cert["口号"]:
            串票.append(cert["证号"])
    点("邻口不串票", not 串票, 串票 or "无跨口超时票", "证口号=占位口号")

    # 6) 忙灯无悬空：口态忙但没有钉中占位 → 超时后仍忙且无证/无钉即错
    悬空忙 = []
    pq = "SELECT * FROM 宿主口册 WHERE 态='忙'"
    pa: list = []
    if 口号:
        pq += " AND 口号=?"
        pa.append(口号)
    for port in c.execute(pq, pa).fetchall():
        n = c.execute(
            "SELECT COUNT(*) FROM 接口占位 WHERE 口号=? AND 态='钉'", (port["口号"],)
        ).fetchone()[0]
        if n == 0:
            悬空忙.append(port["口号"])
    点("忙灯无悬空", not 悬空忙, 悬空忙 or "忙口均有钉中占位", "忙态必有钉中行")

    全过 = all(k["过"] for k in 核对点)
    灯 = 忙灯读数(c, 口号=口号, 占位号=占位号, 时刻=now_s)
    return {
        "全过": 全过,
        "范围": {"口号": 口号 or "", "占位号": 占位号 or ""},
        "超时水位": 水位,
        "占位有无": 占位行,
        "作废行": 证行,
        "忙灯": 灯["灯行"],
        "核对点": 核对点,
    }


核证 = 核证超时


# ---- 给底座 /api/枚口核 的行补超时字段（枚口核超时字段） --------------------
def 枚口核超时字段(c, 审计: dict, 时刻: str | None = None) -> dict:
    """把超时水位/倒计时/作废证号并进底座枚口核的每一口行。"""
    初始化(c)
    now_s = _格式(_解析(时刻))
    for r in 审计.get("行", []):
        口号 = r["口号"]
        pins = c.execute(
            "SELECT * FROM 接口占位 WHERE 口号=?", (口号,)
        ).fetchall()
        钉数 = sum(1 for p in pins if p["态"] == "钉")
        废数 = sum(1 for p in pins if p["态"] == "超时作废")
        到点 = 0
        最到期 = ""
        最小剩余 = None
        for p in pins:
            if p["态"] == "钉" and p["到期时"]:
                rem = 剩余秒(p["到期时"], now_s) or 0
                if rem <= 0:
                    到点 += 1
                if not 最到期 or p["到期时"] < 最到期:
                    最到期 = p["到期时"]
                最小剩余 = rem if 最小剩余 is None else min(最小剩余, rem)
        证号s = [
            x["证号"]
            for x in c.execute(
                "SELECT 证号 FROM 超时作废证 WHERE 口号=? ORDER BY 触发时", (口号,)
            ).fetchall()
        ]
        if 到点 > 0:
            超时态 = "归零待扫"
        elif 废数 > 0 and 钉数 > 0:
            超时态 = "作废后仍有钉"
        elif 废数 > 0:
            超时态 = "已作废"
        elif 钉数 > 0:
            超时态 = "在窗"
        else:
            超时态 = "无超时"
        r["超时钉数"] = 钉数
        r["到点待扫"] = 到点
        r["超时作废数"] = 废数
        r["最早到期时"] = 最到期
        r["倒计时秒"] = 最小剩余 if 最小剩余 is not None else ""
        r["超时态"] = 超时态
        r["超时证号"] = ",".join(证号s)
    return 审计
