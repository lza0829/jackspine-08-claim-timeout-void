from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import 连接
from app.modules import 插脊枚举
from app.modules import 占位超时作废 as 超时

api = APIRouter()


class 插入(BaseModel):
    口号: str
    厂商: str = "Acme"
    产品: str = "外设"
    类码: str = "00"
    配置: str = "cfg0"
    幂等键: str = ""


class 钉入(BaseModel):
    结点号: str
    接口序: int = 0
    幂等键: str = ""
    超时秒: int = 0


class 口号入(BaseModel):
    口号: str = "口甲"


def _rows(sql: str, args=()):
    c = 连接()
    try:
        return [dict(r) for r in c.execute(sql, args).fetchall()]
    finally:
        c.close()


@api.get("/api/健康")
def 健康():
    return {"ok": True, "名": "插脊"}


@api.get("/api/总览")
def 总览():
    c = 连接()
    try:
        return 插脊枚举.总览(c)
    finally:
        c.close()


@api.post("/api/演示清台")
def 演示清台():
    c = 连接()
    try:
        out = 插脊枚举.演示清台(c)
        # 配套清掉超时作废证，保证演示重开时核证只看本轮；与热拔清场路径无关。
        超时.初始化(c)
        超时.清台(c)
        return out
    finally:
        c.close()


@api.post("/api/演示插棒")
def 演示插棒(body: 口号入 = 口号入()):
    c = 连接()
    try:
        return 插脊枚举.演示插棒(c, body.口号)
    except 插脊枚举.脊异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.get("/api/宿主口")
def 宿主口():
    return _rows("SELECT * FROM 宿主口册 ORDER BY 口号")


@api.get("/api/插拔流水")
def 插拔流水():
    return _rows("SELECT * FROM 插拔流水 ORDER BY 记时 DESC, 流水号 DESC")


@api.get("/api/枚举树")
def 枚举树():
    return _rows("SELECT * FROM 枚举树 ORDER BY 口号, 层深, 结点号")


@api.get("/api/描述符本")
def 描述符本():
    return _rows("SELECT * FROM 描述符本 ORDER BY 结点号")


@api.get("/api/接口占位")
def 接口占位():
    return _rows("SELECT * FROM 接口占位 ORDER BY 钉时 DESC")


@api.get("/api/热拔账")
def 热拔账():
    return _rows("SELECT * FROM 热拔账 ORDER BY 记时 DESC")


@api.get("/api/空桩")
def 空桩():
    return _rows("SELECT * FROM 空桩 ORDER BY 名")


@api.post("/api/插")
def 插(body: 插入):
    c = 连接()
    try:
        return 插脊枚举.插(
            c,
            body.口号,
            厂商=body.厂商,
            产品=body.产品,
            类码=body.类码,
            配置=body.配置,
            幂等键=body.幂等键,
        )
    except 插脊枚举.脊异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.post("/api/钉占位")
def 钉占位(body: 钉入):
    c = 连接()
    try:
        超时.初始化(c)
        # 过期超时票再钉：同一结点同一接口已有超时作废行/证，只回固定超时文案。
        超时.钉前闸(c, body.结点号, body.接口序)
        if body.超时秒 and body.超时秒 > 0:
            return 超时.钉超时占位(
                c,
                body.结点号,
                body.接口序,
                超时秒=body.超时秒,
                幂等键=body.幂等键,
            )
        return 插脊枚举.钉占位(c, body.结点号, body.接口序, body.幂等键)
    except 插脊枚举.脊异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.post("/api/释占位/{pid}")
def 释占位(pid: str):
    c = 连接()
    try:
        return 插脊枚举.释占位(c, pid)
    except 插脊枚举.脊异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.post("/api/拔")
def 拔(body: 口号入):
    c = 连接()
    try:
        return 插脊枚举.拔(c, body.口号)
    except 插脊枚举.脊异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.get("/api/枚口核")
def 枚口核(口号: str | None = None):
    c = 连接()
    try:
        audit = 插脊枚举.枚口核(c, 口号)
        return 超时.枚口核超时字段(c, audit)
    finally:
        c.close()
