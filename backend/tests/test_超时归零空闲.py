# -*- coding: utf-8 -*-
"""08 占位超时作废 · 归零空闲线测试（文件一）。

主线：钉带短超时窗的占位 → 倒计时归零 → 扫描器原子作废（作废证 + 超时专行流水）
→ 忙灯只跟作废行灭、口态按剩余钉重算 → 核证全过。整题只走「专行跟灯」一条线，
到期戳本身不变空闲；续期与超时同窗由 续期超时互斥 仲裁，只许一种终态。

本文件可单独运行：
    python -m pytest tests/test_超时归零空闲.py -q
其中 test_续期超时互斥 可单独绿：
    python -m pytest tests/test_超时归零空闲.py::test_续期超时互斥 -q
"""
import json
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from app.modules import 插脊枚举 as 底座
from app.modules import 占位超时作废 as 超时

夹具目录 = Path(__file__).resolve().parents[2] / "fixtures"


def 读料(名: str) -> dict:
    p = 夹具目录 / 名
    if not p.exists():  # 兜底：预置目录环境变量
        from app.db import 预置目录

        p = Path(预置目录) / 名
    return json.loads(p.read_text(encoding="utf-8"))


料 = 读料("超时归零空闲料.json")
T0 = 料["场景"]["对照时刻"]


def 开库(tmp_path: Path, 名: str = "t.db"):
    db = tmp_path / 名
    c = sqlite3.connect(db, timeout=5.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=5000")
    超时.初始化(c)
    底座.演示清台(c)  # 建口甲/口乙/口丙
    return c, db


def 插钉(c, 口号: str = "口甲", 超时秒: int = 1, 钉时: str | None = None, 产品: str = "归零样棒"):
    底座.插(c, 口号, 厂商=料["场景"]["厂商"], 产品=产品, 类码=料["场景"]["类码"], 配置=料["场景"]["配置"])
    node = c.execute(
        "SELECT 结点号 FROM 枚举树 WHERE 口号=? ORDER BY 入树时 DESC LIMIT 1", (口号,)
    ).fetchone()["结点号"]
    pin = 超时.钉超时占位(c, node, 接口序=0, 超时秒=超时秒, 钉时=钉时)
    return pin, node


def 全部列名(c) -> list[str]:
    名 = []
    for t in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        for col in c.execute(f'PRAGMA table_info("{t["name"]}")').fetchall():
            名.append(f'{t["name"]}.{col["name"]}')
    return 名


# ---------------------------------------------------------------------------
# 夹具与固定文案
# ---------------------------------------------------------------------------
def test_夹具料齐备且固定文案同票():
    assert 料["料名"] == "超时归零空闲"
    for k in ("固定文案", "固定错码", "场景", "期望", "用例清单"):
        assert k in 料, f"夹具缺 {k}"
    assert 料["固定文案"] == 超时.超时文案
    assert 料["固定错码"] == 超时.超时错码
    assert "test_续期超时互斥" in 料["用例清单"]


# ---------------------------------------------------------------------------
# 帧号禁入库
# ---------------------------------------------------------------------------
def test_帧号禁入库断言(tmp_path):
    c, _ = 开库(tmp_path)
    列 = 全部列名(c)
    assert not any("帧" in x or "frame" in x.lower() for x in 列), 列
    pin, _ = 插钉(c, 超时秒=10, 钉时=T0)
    超时.扫描到期(c, 时刻="2026-01-01T00:00:10Z")
    # 落库后的所有行也不得出现帧号键
    for t in ("接口占位", "超时作废证", "插拔流水", "宿主口册"):
        for r in c.execute(f"SELECT * FROM {t}").fetchall():
            for k in r.keys():
                assert "帧" not in k and "frame" not in k.lower(), (t, k)
    au = 超时.核证超时(c, 占位号=pin["占位号"], 时刻="2026-01-01T00:00:10Z")
    帧点 = [k for k in au["核对点"] if k["核对点"] == "帧号不落库"][0]
    assert 帧点["过"] is True
    c.close()


# ---------------------------------------------------------------------------
# 单线纪律：到期戳到点但扫描未跑，行不变空闲、灯不假灭（也不被戳单独翻态）
# ---------------------------------------------------------------------------
def test_归零前戳到点也不自行变空闲(tmp_path):
    c, _ = 开库(tmp_path)
    pin, _ = 插钉(c, 超时秒=10, 钉时=T0)
    pid = pin["占位号"]
    到点 = "2026-01-01T00:01:40Z"  # T0 + 100s? 不，窗口10s → 用 T0+10
    到点 = "2026-01-01T00:00:10Z"
    灯 = 超时.忙灯读数(c, 占位号=pid, 时刻=到点)["灯行"][0]
    assert 灯["剩余秒"] == 0
    assert 灯["忙灯"] == "亮"  # 灯只跟行态；行仍钉
    row = c.execute("SELECT 态 FROM 接口占位 WHERE 占位号=?", (pid,)).fetchone()
    assert row["态"] == "钉"
    assert c.execute("SELECT COUNT(*) FROM 超时作废证").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM 插拔流水 WHERE 向='超时'").fetchone()[0] == 0
    # 只读核证不会副作用翻态
    超时.核证超时(c, 占位号=pid, 时刻=到点)
    assert c.execute("SELECT 态 FROM 接口占位 WHERE 占位号=?", (pid,)).fetchone()["态"] == "钉"
    c.close()


# ---------------------------------------------------------------------------
# 主线：真实短超时 → 等归零 → 扫描 → 专行跟灯 → 核证全过
# ---------------------------------------------------------------------------
def test_超时归零扫描专行跟灯(tmp_path):
    c, _ = 开库(tmp_path)
    秒 = int(料["场景"]["超时秒"])
    等 = float(料["场景"]["等待秒"])
    pin, node = 插钉(c, 口号=料["场景"]["口"], 超时秒=秒)
    pid = pin["占位号"]
    assert 超时.忙灯读数(c, 占位号=pid)["灯行"][0]["忙灯"] == "亮"

    time.sleep(等)  # seed/夹具短窗：可等归零
    r = 超时.扫描到期(c)
    assert r["到期数"] == 料["期望"]["扫描结果_到期数"]
    assert r["作废数"] == 1
    rec = r["作废"][0]
    assert rec["占位号"] == pid
    assert rec["态"] == "超时作废"
    assert rec["口态"] == 料["期望"]["口态_作废后_有树"]
    assert rec["错码"] == 料["期望"]["证_错码"]

    row = c.execute("SELECT * FROM 接口占位 WHERE 占位号=?", (pid,)).fetchone()
    assert row["态"] == 料["期望"]["占位态_作废后"]
    assert row["释时"] != ""

    cert = c.execute("SELECT * FROM 超时作废证 WHERE 占位号=?", (pid,)).fetchone()
    assert cert is not None and cert["证号"] == rec["证号"]
    assert cert["流水号"] == rec["流水号"]
    assert cert["错码"] == 料["固定错码"]

    flow = c.execute("SELECT * FROM 插拔流水 WHERE 流水号=?", (rec["流水号"],)).fetchone()
    assert flow["向"] == 料["期望"]["流水_向"]
    assert flow["结果"] == 料["期望"]["流水_结果"]
    assert flow["关联号"] == pid  # 专行与票互链

    port = c.execute("SELECT 态 FROM 宿主口册 WHERE 口号=?", (料["场景"]["口"],)).fetchone()
    assert port["态"] == "有树"  # 树还在（设备仍枚举），忙灯跟作废行灭
    灯 = 超时.忙灯读数(c, 占位号=pid)["灯行"][0]
    assert 灯["忙灯"] == 料["期望"]["忙灯_作废后"]

    # 核证：四条线 + 核对点全过
    au = 超时.核证超时(c, 口号=料["场景"]["口"])
    assert au["全过"] is True, [k for k in au["核对点"] if not k["过"]]
    点名 = {k["核对点"]: k["过"] for k in au["核对点"]}
    for 必过 in 料["期望"]["核证_必过点"]:
        assert 点名.get(必过) is True, 必过
    assert len(au["作废行"]) == 料["期望"]["作废证数"]
    assert au["超时水位"]["作废证数"] == 1

    # 不撕行：枚举树/描述符保留，热拔账零增（超时线不串热拔清场）
    assert c.execute("SELECT COUNT(*) FROM 枚举树 WHERE 口号=?", (料["场景"]["口"],)).fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM 描述符本").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM 热拔账").fetchone()[0] == 0

    # 样张可回翻：三张表都能按号读回本轮样张
    assert c.execute("SELECT 1 FROM 接口占位 WHERE 占位号=?", (pid,)).fetchone()
    assert c.execute("SELECT 1 FROM 插拔流水 WHERE 流水号=?", (rec["流水号"],)).fetchone()
    assert c.execute("SELECT 1 FROM 超时作废证 WHERE 证号=?", (rec["证号"],)).fetchone()
    c.close()


# ---------------------------------------------------------------------------
# 续期 / 超时互斥（ mandated 函数名，须能单独绿）
# ---------------------------------------------------------------------------
def test_续期超时互斥(tmp_path):
    # 阶段 A：窗内续期赢 —— 旧到期点扫描不到，新到期点才作废，全程一张证
    cA, _ = 开库(tmp_path, "a.db")
    pA, _ = 插钉(cA, 口号="口甲", 超时秒=60, 钉时=T0)
    idA = pA["占位号"]
    ren = 超时.续期超时互斥(cA, idA, 延秒=30, 时刻="2026-01-01T00:00:10Z")
    assert ren["终态"] == "续期"
    assert ren["到期时"] == "2026-01-01T00:01:30Z"  # 旧到期 T0+60 再延 30
    assert cA.execute("SELECT 态 FROM 接口占位 WHERE 占位号=?", (idA,)).fetchone()["态"] == "钉"
    assert cA.execute(
        "SELECT COUNT(*) FROM 插拔流水 WHERE 关联号=? AND 向='续期' AND 结果='成'", (idA,)
    ).fetchone()[0] == 1
    assert 超时.扫描到期(cA, 时刻="2026-01-01T00:01:00Z")["作废数"] == 0  # 旧点已被续期推走
    sA = 超时.扫描到期(cA, 时刻="2026-01-01T00:01:31Z")
    assert sA["作废数"] == 1
    assert cA.execute("SELECT COUNT(*) FROM 超时作废证 WHERE 占位号=?", (idA,)).fetchone()[0] == 1
    cA.close()

    # 阶段 B：归零扫描先赢 —— 续期只许固定超时文案，不产生续期行/第二终态
    cB, _ = 开库(tmp_path, "b.db")
    pB, _ = 插钉(cB, 口号="口乙", 超时秒=10, 钉时=T0)
    idB = pB["占位号"]
    assert 超时.扫描到期(cB, 时刻="2026-01-01T00:00:10Z")["作废数"] == 1
    with pytest.raises(超时.超时异常) as ei:
        超时.续期超时互斥(cB, idB, 延秒=30, 时刻="2026-01-01T00:00:10Z")
    assert str(ei.value) == 料["固定文案"]
    assert ei.value.错码 == 料["固定错码"]
    assert cB.execute("SELECT COUNT(*) FROM 超时作废证 WHERE 占位号=?", (idB,)).fetchone()[0] == 1
    assert cB.execute(
        "SELECT COUNT(*) FROM 插拔流水 WHERE 关联号=? AND 向='续期'", (idB,)
    ).fetchone()[0] == 0
    cB.close()

    # 阶段 C：边界前续期把截止戳后移，同窗不可能双绿
    cC, _ = 开库(tmp_path, "c.db")
    pC, _ = 插钉(cC, 口号="口丙", 超时秒=10, 钉时=T0)
    idC = pC["占位号"]
    超时.续期超时互斥(cC, idC, 延秒=30, 时刻="2026-01-01T00:00:09Z")
    assert 超时.扫描到期(cC, 时刻="2026-01-01T00:00:10Z")["作废数"] == 0
    assert cC.execute("SELECT COUNT(*) FROM 超时作废证").fetchone()[0] == 0
    assert 超时.扫描到期(cC, 时刻="2026-01-01T00:00:40Z")["作废数"] == 1
    cC.close()


def test_续期与扫描并发只许一种终态(tmp_path):
    c, db = 开库(tmp_path, "race.db")
    pin, _ = 插钉(c, 口号="口甲", 超时秒=1)
    pid = pin["占位号"]
    c.commit()
    c.close()

    结果 = {}
    锁 = threading.Lock()

    def 跑扫描():
        cc = sqlite3.connect(db, timeout=5.0)
        cc.row_factory = sqlite3.Row
        cc.execute("PRAGMA busy_timeout=5000")
        try:
            r = 超时.扫描到期(cc)
            with 锁:
                结果["扫描"] = r["作废数"]
        except Exception as e:  # noqa: BLE001
            with 锁:
                结果["扫描异常"] = repr(e)
        finally:
            cc.close()

    def 跑续期():
        cr = sqlite3.connect(db, timeout=5.0)
        cr.row_factory = sqlite3.Row
        cr.execute("PRAGMA busy_timeout=5000")
        try:
            r = 超时.续期超时互斥(cr, pid, 延秒=60)
            with 锁:
                结果["续期"] = r["终态"]
        except 超时.超时异常 as e:
            with 锁:
                结果["续期异常"] = str(e)
        except Exception as e:  # noqa: BLE001
            with 锁:
                结果["续期其他异常"] = repr(e)
        finally:
            cr.close()

    t1 = threading.Thread(target=跑扫描)
    t2 = threading.Thread(target=跑续期)
    t1.start(); t2.start()
    t1.join(10); t2.join(10)
    assert not t1.is_alive() and not t2.is_alive()

    cc = sqlite3.connect(db)
    cc.row_factory = sqlite3.Row
    state = cc.execute("SELECT 态,到期时 FROM 接口占位 WHERE 占位号=?", (pid,)).fetchone()
    nc = cc.execute("SELECT COUNT(*) FROM 超时作废证 WHERE 占位号=?", (pid,)).fetchone()[0]
    cc.close()

    作废赢 = state["态"] == "超时作废" and nc == 1 and 结果.get("扫描") == 1
    续期赢 = state["态"] == "钉" and nc == 0 and 结果.get("续期") == "续期"
    assert 作废赢 or 续期赢, f"出现第三种/双终态: state={dict(state)} 证={nc} 结果={结果}"
    assert not (state["态"] == "超时作废" and 结果.get("续期") == "续期")  # 禁双绿


# ---------------------------------------------------------------------------
# 邻口隔离
# ---------------------------------------------------------------------------
def test_邻口超时票废不了本口(tmp_path):
    c, _ = 开库(tmp_path)
    p甲, _ = 插钉(c, 口号="口甲", 超时秒=料["场景"]["邻口长窗秒"], 钉时=T0, 产品="甲长窗")
    p乙, _ = 插钉(c, 口号=料["场景"]["邻口"], 超时秒=10, 钉时=T0, 产品="乙短窗")
    id甲, id乙 = p甲["占位号"], p乙["占位号"]

    r = 超时.扫描到期(c, 时刻="2026-01-01T00:00:10Z")
    assert r["作废数"] == 1
    assert r["作废"][0]["占位号"] == id乙

    # 本口（甲）依旧钉中、灯亮、无证
    assert c.execute("SELECT 态 FROM 接口占位 WHERE 占位号=?", (id甲,)).fetchone()["态"] == "钉"
    assert 超时.忙灯读数(c, 占位号=id甲, 时刻="2026-01-01T00:00:10Z")["灯行"][0]["忙灯"] == "亮"
    assert c.execute("SELECT COUNT(*) FROM 超时作废证 WHERE 占位号=?", (id甲,)).fetchone()[0] == 0

    au甲 = 超时.核证超时(c, 口号="口甲", 时刻="2026-01-01T00:00:10Z")
    assert au甲["全过"] is True
    assert au甲["作废行"] == []
    au乙 = 超时.核证超时(c, 口号="口乙", 时刻="2026-01-01T00:00:10Z")
    assert au乙["全过"] is True
    assert [x["占位号"] for x in au乙["作废行"]] == [id乙]

    # 拿乙口的票号去请求作废甲口 → 失败闭
    with pytest.raises(超时.超时异常, match="邻口"):
        超时.作废占位(c, id甲, 触发时="2026-01-01T00:00:10Z", 口号="口乙")
    assert c.execute("SELECT 态 FROM 接口占位 WHERE 占位号=?", (id甲,)).fetchone()["态"] == "钉"
    c.close()


# ---------------------------------------------------------------------------
# 过期票再钉：固定超时文案 + 错码
# ---------------------------------------------------------------------------
def test_过期票再钉固定超时文案(tmp_path):
    c, _ = 开库(tmp_path)
    pin, node = 插钉(c, 超时秒=10, 钉时=T0)
    pid = pin["占位号"]
    超时.扫描到期(c, 时刻="2026-01-01T00:00:10Z")

    with pytest.raises(超时.超时异常) as ei:
        超时.钉前闸(c, node, 0)  # 路由 /api/钉占位 在底座钉前先过此闸
    assert ei.value.args[0] == 料["固定文案"]
    assert ei.value.错码 == 料["固定错码"]

    with pytest.raises(超时.超时异常) as ei2:
        超时.凭票再钉(c, pid)
    assert ei2.value.args[0] == 料["固定文案"]

    # 与路由同构：闸不过则底座钉不会发生
    with pytest.raises(底座.脊异常):
        超时.钉前闸(c, node, 0)
        底座.钉占位(c, node, 0)
    # 不同接口序不受旧票牵连
    assert 超时.钉前闸(c, node, 1) is None
    c.close()


def test_错码占位超时(tmp_path):
    c, _ = 开库(tmp_path)
    pin, _ = 插钉(c, 超时秒=10, 钉时=T0)
    r = 超时.扫描到期(c, 时刻="2026-01-01T00:00:10Z")
    assert r["作废"][0]["错码"] == 料["固定错码"]
    cert = c.execute(
        "SELECT 错码 FROM 超时作废证 WHERE 占位号=?", (pin["占位号"],)
    ).fetchone()
    assert cert["错码"] == 料["固定错码"]
    c.close()


# ---------------------------------------------------------------------------
# HTTP 挂点：触发超时 与 GET 核证超时 分路径，枚口核带超时字段，再钉回包固定文案
# ---------------------------------------------------------------------------
def test_触发核证HTTP分路径与过期再钉回包(tmp_path, monkeypatch):
    import app.db as dbmod
    from fastapi.testclient import TestClient
    from app.main import app

    db = tmp_path / "http.db"
    monkeypatch.setattr(dbmod, "数据目录", tmp_path)
    monkeypatch.setattr(dbmod, "库路径", db)
    monkeypatch.setenv("种子短超时秒", "0")

    c = sqlite3.connect(db, timeout=5.0)
    c.row_factory = sqlite3.Row
    超时.初始化(c)
    底座.演示清台(c)
    pin, node = 插钉(c, 口号="口甲", 超时秒=1)
    pid = pin["占位号"]
    c.commit()
    c.close()

    time.sleep(1.8)
    with TestClient(app) as client:
        r = client.post("/api/触发超时", json={})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["作废数"] == 1
        assert body["作废"][0]["占位号"] == pid

        r = client.get("/api/核证超时", params={"口号": "口甲"})
        assert r.status_code == 200, r.text
        au = r.json()
        assert au["全过"] is True
        assert {k["核对点"] for k in au["核对点"]} >= set(料["期望"]["核证_必过点"])
        assert au["超时水位"]["当前时"]

        r = client.get("/api/接口占位")
        assert r.status_code == 200
        rows = {x["占位号"]: x for x in r.json()}
        assert rows[pid]["态"] == "超时作废"
        assert "到期时" in rows[pid] and "倒计时" not in rows[pid]  # 帧号/帧计数绝不落库

        r = client.get("/api/插拔流水")
        flows = r.json()
        vf = [f for f in flows if f.get("关联号") == pid and f["向"] == "超时" and f["结果"] == "作废"]
        assert len(vf) == 1

        r = client.get("/api/枚口核", params={"口号": "口甲"})
        assert r.status_code == 200
        口行 = [x for x in r.json()["行"] if x["口号"] == "口甲"][0]
        assert 口行["超时态"] == "已作废"
        assert 口行["超时作废数"] == 1
        assert 口行["超时证号"]
        assert "倒计时秒" in 口行

        # 过期票再钉 → 400 固定超时文案
        r = client.post("/api/钉占位", json={"结点号": node, "接口序": 0})
        assert r.status_code == 400
        assert r.json()["detail"] == 料["固定文案"]

        r = client.post(f"/api/超时再钉/{pid}")
        assert r.status_code == 400
        assert r.json()["detail"] == 料["固定文案"]

        # 忙灯独立通道
        r = client.get("/api/忙灯", params={"占位号": pid})
        assert r.status_code == 200
        assert r.json()["灯行"][0]["忙灯"] == "灭"
