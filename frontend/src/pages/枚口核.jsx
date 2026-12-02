import React, { useEffect, useState } from "react";
import { get } from "../api.js";

export default function 枚口核() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");

  async function load() {
    setErr("");
    try {
      setData(await get("/api/枚口核"));
    } catch (e) {
      setErr(String(e.message || e));
    }
  }

  useEffect(() => {
    load();
  }, []);

  const rows = data?.行 || [];
  const cols = rows[0] ? Object.keys(rows[0]) : [];

  return (
    <section>
      <h2 className="块题">枚口核</h2>
      <p className="说明">
        口态须与树根、钉中占位同票。超时字段：超时钉数 / 到点待扫 / 超时作废数 / 最早到期时 /
        倒计时秒 / 超时态 / 超时证号（由占位超时作废模块核入）。
      </p>
      <div className="行钮">
        <button className="次" type="button" onClick={load}>
          刷新
        </button>
      </div>
      {err ? <p className="提示 错">{err}</p> : null}
      {data ? (
        <p className="提示">
          全过：{" "}
          <span className={data.全过 ? "徽通" : "徽破"}>{data.全过 ? "是" : "否"}</span>
        </p>
      ) : null}
      <div className="表外">
        <table>
          <thead>
            <tr>
              {cols.map((c) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {cols.map((c) => (
                  <td key={c}>
                    {c === "核对" ? (
                      <span className={r[c] === "过" ? "徽通" : "徽破"}>{r[c]}</span>
                    ) : c === "超时态" ? (
                      <span
                        className={
                          r[c] === "已作废" || r[c] === "归零待扫" ? "徽破"
                          : r[c] === "在窗" ? "灯亮文"
                          : "徽通"
                        }
                        data-超时态={r[c]}
                      >
                        {r[c] || "—"}
                      </span>
                    ) : (
                      String(r[c] ?? "")
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
