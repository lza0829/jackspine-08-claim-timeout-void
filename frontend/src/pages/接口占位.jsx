import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { get, post } from "../api.js";

function 解析时刻(s) {
  if (!s) return NaN;
  return Date.parse(String(s).replace(" ", "T"));
}

function 倒计时文本(行, 剩余) {
  if (行.态 === "超时作废") return "已作废";
  if (行.态 === "释") return "已释";
  if (行.态 !== "钉") return String(行.态 || "—");
  if (剩余 === null || 剩余 === undefined) return "—";
  if (剩余 <= 0) return "已归零";
  const m = Math.floor(剩余 / 60);
  const s = 剩余 % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export default function 接口占位() {
  const [rows, setRows] = useState([]);
  const [audit, setAudit] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [tick, setTick] = useState(() => Date.now());
  const 时钟偏移 = useRef(0);
  const 自动已扫 = useRef(new Set());
  const 扫描中 = useRef(false);

  const load = useCallback(async () => {
    const [rs, au] = await Promise.all([
      get("/api/接口占位"),
      get("/api/核证超时").catch(() => null),
    ]);
    setRows(rs);
    if (au) {
      setAudit(au);
      const srv = 解析时刻(au.超时水位?.当前时);
      if (!Number.isNaN(srv)) 时钟偏移.current = srv - Date.now();
    }
  }, []);

  useEffect(() => {
    load().catch((e) => setErr(String(e.message || e)));
  }, [load]);

  // 每秒心跳：只驱动倒计时显示，绝不写库（帧号不落库）
  useEffect(() => {
    const t = setInterval(() => setTick(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const 剩余 = useCallback(
    (r) => {
      if (r.态 !== "钉" || !r.到期时) return null;
      const dl = 解析时刻(r.到期时);
      if (Number.isNaN(dl)) return null;
      const now = tick + 时钟偏移.current;
      return Math.max(0, Math.ceil((dl - now) / 1000));
    },
    [tick],
  );

  // 倒计时归零 → 触发真正的扫描器（不是播动画）；同一行只自动触发一次
  useEffect(() => {
    if (扫描中.current) return;
    const 归零 = rows.filter(
      (r) => r.态 === "钉" && r.到期时 && 剩余(r) === 0 && !自动已扫.current.has(r.占位号),
    );
    if (归零.length === 0) return;
    归零.forEach((r) => 自动已扫.current.add(r.占位号));
    扫描中.current = true;
    (async () => {
      try {
        const res = await post("/api/触发超时", {});
        setMsg(`倒计时归零，扫描作废 ${res.作废数} 行（批次 ${res.批次}）`);
        await load();
      } catch (e) {
        setErr(String(e.message || e));
      } finally {
        扫描中.current = false;
      }
    })();
  }, [rows, 剩余, load]);

  async function 手动扫描() {
    setErr("");
    setMsg("");
    try {
      const r = await post("/api/触发超时", {});
      setMsg(`超时扫描：到点 ${r.到期数} 行，作废 ${r.作废数} 行，跳过 ${r.跳过数 ?? 0}`);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  }

  async function 释钉(r) {
    setErr("");
    try {
      await post(`/api/释占位/${encodeURIComponent(r.占位号)}`);
      setMsg(`已释 ${r.占位号}`);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  }

  async function 续期(r) {
    setErr("");
    setMsg("");
    try {
      const out = await post(`/api/续期占位/${encodeURIComponent(r.占位号)}`, { 延秒: 30 });
      setMsg(`已续期 30 秒：${r.占位号}，新到期 ${out.到期时}`);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  }

  const 证号图 = {};
  (audit?.作废行 || []).forEach((x) => {
    证号图[x.占位号] = x.证号;
  });
  const 破点 = (audit?.核对点 || []).filter((k) => !k.过).map((k) => k.核对点);

  return (
    <section>
      <h2 className="块题">接口占位</h2>
      <p className="说明">
        钉住接口序才能用设备。倒计时与忙灯同向：窗内倒计时递减、忙灯亮；归零后由
        <b> 超时扫描 </b>原子作废（出作废证与超时专行流水），忙灯跟作废行灭。倒计时帧号不落库。
      </p>
      <div className="行钮">
        <button className="次" type="button" onClick={() => load().catch((e) => setErr(String(e.message || e)))}>
          刷新
        </button>
        <button type="button" onClick={手动扫描}>
          超时扫描（归零作废）
        </button>
        <Link className="钮链" to="/超时核">
          打开超时核证
        </Link>
        {audit ? (
          <span className={`提示 核徽 ${audit.全过 ? "徽通" : "徽破"}`}>
            超时核证：{audit.全过 ? "全过" : `破：${破点.join("、")}`}
          </span>
        ) : null}
      </div>
      {msg ? <p className="提示">{msg}</p> : null}
      {err ? <p className="提示 错">{err}</p> : null}
      <div className="表外">
        <table>
          <thead>
            <tr>
              <th>忙灯</th>
              <th>倒计时</th>
              <th>占位号</th>
              <th>口号</th>
              <th>接口序</th>
              <th>态</th>
              <th>钉时</th>
              <th>到期时</th>
              <th>超时证号</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={10}>暂无行</td>
              </tr>
            ) : (
              rows.map((r) => {
                const rem = 剩余(r);
                const 灯亮 = r.态 === "钉";
                const 文本 = 倒计时文本(r, rem);
                return (
                  <tr key={r.占位号} className={r.态 === "超时作废" ? "作废行" : ""}>
                    <td data-忙灯={灯亮 ? "亮" : "灭"}>
                      <span className={`忙灯 ${灯亮 ? "亮" : "灭"} ${r.态 === "超时作废" ? "废" : ""}`} aria-hidden="true" />
                      <span className={`灯文 ${灯亮 ? "灯亮文" : "灯灭文"}`}>
                        {灯亮 ? "忙" : r.态 === "超时作废" ? "废" : "闲"}
                      </span>
                    </td>
                    <td data-倒计时={文本} className={`倒计时 ${文本 === "已归零" ? "归零" : ""} ${r.态 === "超时作废" ? "终态" : ""}`}>
                      {文本}
                    </td>
                    <td>{r.占位号}</td>
                    <td>{r.口号}</td>
                    <td>{r.接口序}</td>
                    <td>
                      <span className={r.态 === "超时作废" ? "徽破" : r.态 === "钉" ? "灯亮文" : ""}>{r.态}</span>
                    </td>
                    <td>{r.钉时}</td>
                    <td>{r.到期时 || "—"}</td>
                    <td>{证号图[r.占位号] || "—"}</td>
                    <td>
                      {r.态 === "钉" ? (
                        <span className="行钮内">
                          <button className="次 小钮" type="button" onClick={() => 释钉(r)}>
                            释钉
                          </button>
                          {r.到期时 ? (
                            <button className="次 小钮" type="button" onClick={() => 续期(r)}>
                              续期30s
                            </button>
                          ) : null}
                        </span>
                      ) : r.态 === "超时作废" ? (
                        <span className="徽破">超时作废</span>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
