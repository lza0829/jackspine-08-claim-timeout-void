# -*- coding: utf-8 -*-
"""08 占位超时作废 · 抽超时证测试（文件二）。

现场收口动作：钉 → 等到超时 → 扫描归零空闲并核绿 → **抽掉超时作废证** →
再读忙灯。忙灯走「接口占位行」通道仍灭；核证走「作废证链」通道必须判破。
两条读取通道切开验：无证不能把已作废行读成忙绿，核证也不得对缺证装绿。

本文件可单独运行：
    python -m pytest tests/test_抽超时证.py -q
"""
import json
import sqlite3
import time
from pathlib import Path

import pytest

from app.modules import 插脊枚举 as 底座
from app.modules import 占位超时作废 as 超时

夹具目录 = Path(__file__).resolve().parents[2] / "fixtures"


def 读料(名: str) -> dict:
    p = 夹具目录 / 名
    if not p.exists():
        from app.db import 预置目录

        p = Path(预置目录) / 名
    return json.loads(p.read_text(encoding="utf-8"))


料 = 读料("抽超时证料.json")


def 开库(tmp_path: Path, 名: str = "chouzheng.db"):
    db = tmp_path / 名
    c = sqlite3.connect(db, timeout=5.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=5000")
    超时.初始化(c)
    底座.演示清台(c)
    return c, db


def 插短钉(c, 秒: int | None = None, 钉时: str | None = None):
    s = int(秒 if 秒 is not None else 料["场景"]["超时秒"])
    底座.插(c, 料["场景"]["口"], 厂商=料["场景"]["厂商"], 产品=料["场景"]["产品"],
            类码=料["场景"]["类码"], 配置=料["场景"]["配置"])
    node = c.execute(
        "SELECT 结点号 FROM 枚举树 WHERE 口号=? ORDER BY 入树时 DESC LIMIT 1",
        (料["场景"]["口"],),
    ).fetchone()["结点号"]
    pin = 超时.钉超时占位(c, node, 接口序=0, 超时秒=s, 钉时=钉时)
    return pin, node


def 归零作废(c, pin):
    time.sleep(float(料["场景"]["等待秒"]))
    r = 超时.扫描到期(c)
    assert r["作废数"] == 1, r
    return r["作废"][0]


# ---------------------------------------------------------------------------
# 夹具完整
# ---------------------------------------------------------------------------
def test_抽证料夹具完整():
    assert 料["料名"] == "抽超时证"
    assert 料["固定文案"] == 超时.超时文案
    assert 料["固定错码"] == 超时.超时错码
    for k in ("场景", "抽证", "抽证后期望", "用例清单"):
        assert k in 料
    assert "DELETE FROM 超时作废证" in 料["抽证"]["动作"]
    assert "作废证齐全" in 料["抽证后期望"]["核证_破点必含"]


# ---------------------------------------------------------------------------
# 主测试：抽证后忙灯仍灭（行通道），核证判破（证通道），切开
# ---------------------------------------------------------------------------
def test_抽证后忙灯仍灭核证判破(tmp_path):
    c, _ = 开库(tmp_path)
    pin, _ = 插短钉(c)
    pid = pin["占位号"]

    rec = 归零作废(c, pin)
    流水号 = rec["流水号"]

    # 抽证前：整条链核绿，灯灭
    assert 超时.忙灯读数(c, 占位号=pid)["灯行"][0]["忙灯"] == "灭"
    au0 = 超时.核证超时(c, 占位号=pid)
    assert au0["全过"] is True, [k for k in au0["核对点"] if not k["过"]]
    assert c.execute("SELECT COUNT(*) FROM 超时作废证 WHERE 占位号=?", (pid,)).fetchone()[0] == 1

    # 保留件计数（抽证只删证，不撕行）
    树前 = c.execute("SELECT COUNT(*) FROM 枚举树").fetchone()[0]
    述前 = c.execute("SELECT COUNT(*) FROM 描述符本").fetchone()[0]
    账前 = c.execute("SELECT COUNT(*) FROM 热拔账").fetchone()[0]
    流水前 = c.execute("SELECT COUNT(*) FROM 插拔流水").fetchone()[0]

    # —— 抽掉超时证（题眼动作，SQL 模板取自夹具）——
    c.execute(料["抽证"]["动作"], (pid,))
    c.commit()
    assert c.execute("SELECT COUNT(*) FROM 超时作废证 WHERE 占位号=?", (pid,)).fetchone()[0] == 0

    # 通道一：再读忙灯 —— 只跟占位行，仍灭，绝无「无证忙绿」
    灯行 = 超时.忙灯读数(c, 占位号=pid)["灯行"][0]
    assert 灯行["忙灯"] == 料["抽证后期望"]["忙灯读数"] == "灭"
    assert 灯行["占位态"] == 料["抽证后期望"]["占位态"] == "超时作废"

    # 通道二：核证 —— 必须判破，且破在作废证齐全
    au = 超时.核证超时(c, 占位号=pid)
    assert au["全过"] is 料["抽证后期望"]["核证_全过"] is False
    破点 = [k["核对点"] for k in au["核对点"] if not k["过"]]
    for 必破 in 料["抽证后期望"]["核证_破点必含"]:
        assert 必破 in 破点, 破点
    证齐点 = [k for k in au["核对点"] if k["核对点"] == "作废证齐全"][0]
    assert pid in 证齐点["实际"]

    # 流水专行与业务行原样保留（抽证不撕行、不写假拔票词）
    f = c.execute("SELECT * FROM 插拔流水 WHERE 流水号=?", (流水号,)).fetchone()
    assert f is not None and f["向"] == "超时" and f["结果"] == "作废" and f["关联号"] == pid
    assert c.execute("SELECT COUNT(*) FROM 插拔流水").fetchone()[0] == 流水前
    assert c.execute("SELECT COUNT(*) FROM 枚举树").fetchone()[0] == 树前
    assert c.execute("SELECT COUNT(*) FROM 描述符本").fetchone()[0] == 述前
    assert c.execute("SELECT COUNT(*) FROM 热拔账").fetchone()[0] == 账前 == 0

    # 扫描器不会替缺证行假补证：已非钉态，再扫作废数为 0
    r2 = 超时.扫描到期(c)
    assert r2["作废数"] == 料["抽证后期望"]["再扫描_作废数"] == 0
    assert c.execute("SELECT COUNT(*) FROM 超时作废证 WHERE 占位号=?", (pid,)).fetchone()[0] == 0
    au2 = 超时.核证超时(c, 占位号=pid)
    assert au2["全过"] is False
    c.close()


# ---------------------------------------------------------------------------
# HTTP 分路径：抽证后 GET /api/忙灯 与 GET /api/核证超时 读数切开
# ---------------------------------------------------------------------------
def test_抽证后HTTP忙灯与核证分路径(tmp_path, monkeypatch):
    import app.db as dbmod
    from fastapi.testclient import TestClient
    from app.main import app

    db = tmp_path / "chou.http.db"
    monkeypatch.setattr(dbmod, "数据目录", tmp_path)
    monkeypatch.setattr(dbmod, "库路径", db)
    monkeypatch.setenv("种子短超时秒", "0")

    c = sqlite3.connect(db, timeout=5.0)
    c.row_factory = sqlite3.Row
    超时.初始化(c)
    底座.演示清台(c)
    pin, _ = 插短钉(c)
    pid = pin["占位号"]
    c.commit()
    rec = 归零作废(c, pin)
    # 抽证
    c.execute("DELETE FROM 超时作废证 WHERE 占位号=?", (pid,))
    c.commit()
    c.close()

    with TestClient(app) as client:
        r = client.get("/api/忙灯", params={"占位号": pid})
        assert r.status_code == 200, r.text
        assert r.json()["灯行"][0]["忙灯"] == "灭"

        r = client.get("/api/核证超时", params={"占位号": pid})
        assert r.status_code == 200, r.text
        au = r.json()
        assert au["全过"] is False
        assert "作废证齐全" in [k["核对点"] for k in au["核对点"] if not k["过"]]
        assert au["作废行"] == []

        r = client.get("/api/接口占位")
        row = [x for x in r.json() if x["占位号"] == pid][0]
        assert row["态"] == "超时作废"  # 行通道仍是作废态

        # 流水页仍能翻到作废专行
        r = client.get("/api/插拔流水")
        assert any(
            x.get("关联号") == pid and x["向"] == "超时" and x["结果"] == "作废"
            for x in r.json()
        )


# ---------------------------------------------------------------------------
# 抽证动作本身不得经过热拔清场路径：热拔账始终为空、口态不被改成忙拔
# ---------------------------------------------------------------------------
def test_抽证切开不串热拔清场(tmp_path):
    c, _ = 开库(tmp_path)
    pin, _ = 插短钉(c, 秒=10, 钉时="2026-01-01T00:00:00Z")
    pid = pin["占位号"]
    assert 超时.扫描到期(c, 时刻="2026-01-01T00:00:10Z")["作废数"] == 1
    c.execute("DELETE FROM 超时作废证 WHERE 占位号=?", (pid,))
    c.commit()
    超时.核证超时(c, 占位号=pid, 时刻="2026-01-01T00:00:10Z")
    port = c.execute("SELECT 态 FROM 宿主口册 WHERE 口号=?", (料["场景"]["口"],)).fetchone()
    assert port["态"] == "有树"  # 不是忙拔，也不是假忙
    assert c.execute("SELECT COUNT(*) FROM 热拔账").fetchone()[0] == 0
    c.close()
