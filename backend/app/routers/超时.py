"""08 占位超时作废的 HTTP 挂点：

- POST /api/触发超时        → 扫描/作废路径（倒计时归零扫描起笔）
- GET  /api/核证超时        → 核证路径（超时水位/占位有无/作废行/核对点）
- GET  /api/忙灯            → 忙灯独立读取通道（只跟占位行，不看作废证）
- POST /api/续期占位/{号}   → 续期与超时互斥仲裁
- POST /api/超时再钉/{号}   → 过期票再钉，固定超时文案
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import 连接
from app.modules import 占位超时作废 as 超时
from app.modules.插脊枚举 import 脊异常

api_超时 = APIRouter()


class 触发入(BaseModel):
    口号: str = ""
    占位号: str = ""
    时刻: str = ""
    批次: str = ""


class 续期入(BaseModel):
    延秒: int = 30
    时刻: str = ""


@api_超时.post("/api/触发超时")
def 触发超时(body: 触发入 = 触发入()) -> dict:
    c = 连接()
    try:
        return 超时.扫描到期(
            c,
            时刻=body.时刻 or None,
            口号=body.口号 or None,
            占位号=body.占位号 or None,
            批次=body.批次 or None,
        )
    except 脊异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api_超时.get("/api/核证超时")
def 核证超时(口号: str | None = None, 占位号: str | None = None, 时刻: str | None = None) -> dict:
    c = 连接()
    try:
        return 超时.核证超时(c, 口号=口号, 占位号=占位号, 时刻=时刻)
    finally:
        c.close()


@api_超时.get("/api/忙灯")
def 忙灯(口号: str | None = None, 占位号: str | None = None, 时刻: str | None = None) -> dict:
    c = 连接()
    try:
        return 超时.忙灯读数(c, 口号=口号, 占位号=占位号, 时刻=时刻)
    finally:
        c.close()


@api_超时.post("/api/续期占位/{pid}")
def 续期占位(pid: str, body: 续期入 = 续期入()) -> dict:
    c = 连接()
    try:
        return 超时.续期超时互斥(c, pid, 延秒=body.延秒, 时刻=body.时刻 or None)
    except 脊异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api_超时.post("/api/超时再钉/{pid}")
def 超时再钉(pid: str) -> dict:
    c = 连接()
    try:
        return 超时.凭票再钉(c, pid)
    except 脊异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()
