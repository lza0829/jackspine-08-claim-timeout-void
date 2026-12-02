import React, { useCallback, useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 插拔流水() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const [只看作废, set只看作废] = useState(false);
  const [key, setKey] = useState(0);

  const load = useCallback(async () => {
    setRows(await get("/api/插拔流水"));
  }, []);

  useEffect(() => {
    load().catch((e) => setErr(String(e.message || e)));
  }, [load, key]);

  const 是作废行 = (r) => r.向 === "超时" || r.结果 === "作废" || String(r.向 || "").includes("超时");
  const 显示 = 只看作废 ? rows.filter(是作废行) : rows;
  const 作废数 = rows.filter(是作废行).length;

  return (
    <section>
      <h2 className="块题">插拔流水</h2>
      <p className="说明">
        插/拔/续期/超时事件全量流水。占位倒计时归零扫描后会落「向=超时、结果=作废」专行，
        并带关联占位号；作废行与超时作废证同源。占位未释时热拔会拒并记热拔账。
      </p>
      <div className="行钮">
        <button className="次" type="button" onClick={() => load().catch((e) => setErr(String(e.message || e)))}>
          刷新
        </button>
        <button
          className={只看作废 ? "" : "次"}
          type="button"
          onClick={() => set只看作废((v) => !v)}
        >
          {只看作废 ? `显示全部（作废专行 ${作废数}）` : `只看作废专行（${作废数}）`}
        </button>
        <button
          type="button"
          onClick={async () => {
            try {
              await post("/api/拔", { 口号: "口甲" });
            } catch (_) {
              /* 忙点热拔预期失败 */
            }
            setKey((k) => k + 1);
          }}
        >
          热拔口甲
        </button>
      </div>
      {err ? <p className="提示 错">{err}</p> : null}
      <div className="表外">
        <table>
          <thead>
            <tr>
              <th>流水号</th>
              <th>口号</th>
              <th>向</th>
              <th>结果</th>
              <th>记时</th>
              <th>关联占位号</th>
            </tr>
          </thead>
          <tbody>
            {显示.length === 0 ? (
              <tr>
                <td colSpan={6}>{只看作废 ? "暂无超时作废专行（先在接口占位页等归零并扫描）" : "暂无行"}</td>
              </tr>
            ) : (
              显示.map((r) => (
                <tr key={r.流水号} className={是作废行(r) ? "作废行" : ""} data-作废行={是作废行(r) ? "是" : "否"}>
                  <td>{r.流水号}</td>
                  <td>{r.口号}</td>
                  <td>
                    <span className={是作废行(r) ? "徽破" : ""}>{r.向}</span>
                  </td>
                  <td>
                    <span className={r.结果 === "作废" ? "徽破" : r.结果 === "拒" ? "徽破" : "徽通"}>
                      {r.结果}
                    </span>
                  </td>
                  <td>{r.记时}</td>
                  <td>{r.关联号 || "—"}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
