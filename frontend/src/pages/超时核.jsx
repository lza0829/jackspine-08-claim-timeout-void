import React, { useCallback, useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 超时核() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [口号, set口号] = useState("");
  const [占位号, set占位号] = useState("");
  const [tick, setTick] = useState(() => Date.now());

  const load = useCallback(async () => {
    const q = new URLSearchParams();
    if (口号.trim()) q.set("口号", 口号.trim());
    if (占位号.trim()) q.set("占位号", 占位号.trim());
    const qs = q.toString();
    setData(await get(`/api/核证超时${qs ? `?${qs}` : ""}`));
  }, [口号, 占位号]);

  useEffect(() => {
    load().catch((e) => setErr(String(e.message || e)));
  }, [load]);

  useEffect(() => {
    const t = setInterval(() => setTick(Date.now()), 2000);
    return () => clearInterval(t);
  }, []);

  async function 扫描() {
    setErr("");
    setMsg("");
    try {
      const body = {};
      if (口号.trim()) body.口号 = 口号.trim();
      if (占位号.trim()) body.占位号 = 占位号.trim();
      const r = await post("/api/触发超时", body);
      setMsg(`扫描完成：到点 ${r.到期数}，作废 ${r.作废数}`);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  }

  const 水位 = data?.超时水位;
  const 点 = data?.核对点 || [];
  const 证行 = data?.作废行 || [];
  const 灯行 = data?.忙灯 || [];

  return (
    <section>
      <h2 className="块题">超时核</h2>
      <p className="说明">
        GET 核证超时专径：超时水位（当前时/到点钉/窗内钉）、占位有无、作废行（证与流水同源）、
        核对点。触发扫描走 POST /api/触发超时，与核证分路径。抽掉作废证后本页必须判破，
        而忙灯通道仍按占位行读数。
      </p>
      <div className="行钮">
        <input
          className="输入"
          value={口号}
          placeholder="口号（可选，如 口甲）"
          onChange={(e) => set口号(e.target.value)}
        />
        <input
          className="输入"
          value={占位号}
          placeholder="占位号（可选）"
          onChange={(e) => set占位号(e.target.value)}
        />
        <button className="次" type="button" onClick={() => load().catch((e) => setErr(String(e.message || e)))}>
          核证刷新
        </button>
        <button type="button" onClick={扫描}>
          触发超时扫描
        </button>
      </div>
      {msg ? <p className="提示">{msg}</p> : null}
      {err ? <p className="提示 错">{err}</p> : null}
      {data ? (
        <p className="提示">
          核证结论：{" "}
          <span className={data.全过 ? "徽通" : "徽破"} data-核证全过={data.全过 ? "是" : "否"}>
            {data.全过 ? "全过" : "有破"}
          </span>
          {"　"}范围：{data.范围.口号 || "全口"} / {data.范围.占位号 || "全占位"}
        </p>
      ) : null}

      {水位 ? (
        <div className="卡格">
          <div className="卡"><b>{水位.当前时}</b><span>水位当前时</span></div>
          <div className="卡"><b>{水位.到点钉数}</b><span>到点钉（待扫）</span></div>
          <div className="卡"><b>{水位.窗内钉数}</b><span>窗内钉</span></div>
          <div className="卡"><b>{水位.作废证数}</b><span>作废证行</span></div>
          <div className="卡"><b>{水位.默认超时秒}s</b><span>默认超时窗</span></div>
        </div>
      ) : null}

      <h3 className="亚题">核对点</h3>
      <div className="表外">
        <table>
          <thead>
            <tr><th>核对点</th><th>结论</th><th>期望</th><th>实际</th></tr>
          </thead>
          <tbody>
            {点.length === 0 ? (
              <tr><td colSpan={4}>暂无核对点</td></tr>
            ) : (
              点.map((k) => (
                <tr key={k.核对点} data-核对点={k.核对点} data-过={k.过 ? "是" : "否"}>
                  <td>{k.核对点}</td>
                  <td>
                    <span className={k.过 ? "徽通" : "徽破"}>{k.过 ? "过" : "破"}</span>
                  </td>
                  <td>{k.期望}</td>
                  <td className="实格">{typeof k.实际 === "object" ? JSON.stringify(k.实际) : String(k.实际 ?? "")}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <h3 className="亚题">作废行（超时作废证）</h3>
      <div className="表外">
        <table>
          <thead>
            <tr>
              <th>证号</th><th>占位号</th><th>口号</th><th>触发时</th><th>到期时</th>
              <th>流水号</th><th>流水向/结果</th><th>错码</th>
            </tr>
          </thead>
          <tbody>
            {证行.length === 0 ? (
              <tr><td colSpan={8}>暂无作废行（归零扫描后生成；抽证后此处为空且核对点判破）</td></tr>
            ) : (
              证行.map((x) => (
                <tr key={x.证号} className="作废行">
                  <td>{x.证号}</td>
                  <td>{x.占位号}</td>
                  <td>{x.口号}</td>
                  <td>{x.触发时}</td>
                  <td>{x.到期时}</td>
                  <td>{x.流水号}</td>
                  <td>{x.流水向}/{x.流水结果}</td>
                  <td><span className="徽破">{x.错码}</span></td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <h3 className="亚题">忙灯读数（行通道，不看作废证）</h3>
      <div className="表外">
        <table>
          <thead>
            <tr><th>占位号</th><th>口号</th><th>占位态</th><th>忙灯</th><th>剩余秒</th><th>灯据</th></tr>
          </thead>
          <tbody>
            {灯行.length === 0 ? (
              <tr><td colSpan={6}>暂无占位行</td></tr>
            ) : (
              灯行.map((r) => (
                <tr key={r.占位号}>
                  <td>{r.占位号}</td>
                  <td>{r.口号}</td>
                  <td>{r.占位态}</td>
                  <td data-忙灯={r.忙灯}>
                    <span className={`忙灯 ${r.忙灯 === "亮" ? "亮" : "灭"} ${r.占位态 === "超时作废" ? "废" : ""}`} />
                    <span className={r.忙灯 === "亮" ? "灯亮文" : "灯灭文"}>{r.忙灯}</span>
                  </td>
                  <td>{r.剩余秒 ?? "—"}</td>
                  <td>{r.灯据}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      <p className="提示" aria-hidden="true">心跳 {new Date(tick).toLocaleTimeString()}</p>
    </section>
  );
}
