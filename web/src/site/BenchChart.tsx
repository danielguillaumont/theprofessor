import { useState } from "react";

import type { BenchData, BenchRow } from "./data";

// Two series, validated with the dataviz validator against the site surface #0f1d38
// (dark mode, adjacent CVD ΔE 27.5, all checks pass).
const SERIES = [
  { key: "exact", label: "Exact MIP", color: "#338ced" },
  { key: "double-oracle", label: "Double oracle", color: "#e76624" },
] as const;
const CASES = ["royal-mint", "bank-of-spain", "scaled-1000", "scaled-10000", "scaled-100000"];
const W = 640;
const ROW = 44;
const LEFT = 150;
const RIGHT = 24;
const TOP = 28;
const TICKS = [0.01, 0.1, 1, 10, 100];
const MIN = Math.log10(0.005);
const MAX = Math.log10(150);

const x = (s: number) => LEFT + ((Math.log10(Math.max(s, 0.005)) - MIN) / (MAX - MIN)) * (W - LEFT - RIGHT);
const caseLabel = (c: string, rows: BenchRow[]) => {
  const r = rows.find((x) => x.case === c);
  const n = r ? `${r.nodes.toLocaleString("en-US")} nodes` : "";
  return { name: c.replace("scaled-", "scaled "), n };
};

/** Solve time at half the min-cut budget, both solvers, log scale. Recorded in bench/. */
export function BenchChart({ data }: { data: BenchData }) {
  const [hover, setHover] = useState<BenchRow | null>(null);
  const [table, setTable] = useState(false);
  const rows = data.rows.filter((r) => r.budget_fraction === 0.5 && CASES.includes(r.case));
  const H = TOP + CASES.length * ROW + 30;

  return (
    <figure className="bench">
      <figcaption>
        <strong>Solve time at half the min-cut budget</strong> (seconds, log scale). Hollow marks hit the
        60 s limit without proving optimality.
      </figcaption>
      <div className="legend">
        {SERIES.map((s) => (
          <span key={s.key}>
            <i style={{ background: s.color }} /> {s.label}
          </span>
        ))}
        <button className="ghost" onClick={() => setTable((t) => !t)}>
          {table ? "show chart" : "show table"}
        </button>
      </div>
      {table ? (
        <table className="bench-table">
          <thead>
            <tr>
              <th>case</th>
              <th>solver</th>
              <th>time (s)</th>
              <th>optimal</th>
              <th>objective</th>
            </tr>
          </thead>
          <tbody>
            {CASES.flatMap((c) =>
              SERIES.map((s) => {
                const r = rows.find((x) => x.case === c && x.solver === s.key);
                return r ? (
                  <tr key={c + s.key}>
                    <td>{c}</td>
                    <td>{s.label}</td>
                    <td>{r.runtime_s}</td>
                    <td>{r.optimal ? "yes" : "no"}</td>
                    <td>{r.objective.toLocaleString("en-US", { maximumFractionDigits: 3 })}</td>
                  </tr>
                ) : null;
              }),
            )}
          </tbody>
        </table>
      ) : (
        <div className="chart-wrap">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Solver runtimes by case">
            {TICKS.map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={TOP - 8} y2={H - 26} className="grid" />
                <text x={x(t)} y={H - 10} className="tick" textAnchor="middle">
                  {t >= 1 ? t : t.toString()}
                </text>
              </g>
            ))}
            {CASES.map((c, i) => {
              const y = TOP + i * ROW + ROW / 2;
              const { name, n } = caseLabel(c, rows);
              return (
                <g key={c}>
                  <text x={LEFT - 12} y={y - 3} className="case" textAnchor="end">
                    {name}
                  </text>
                  <text x={LEFT - 12} y={y + 11} className="tick" textAnchor="end">
                    {n}
                  </text>
                  {SERIES.map((s, j) => {
                    const r = rows.find((x) => x.case === c && x.solver === s.key);
                    if (!r) return null;
                    const cy = y + (j === 0 ? -6 : 6);
                    return (
                      <g key={s.key} onMouseEnter={() => setHover(r)} onMouseLeave={() => setHover(null)}>
                        <line x1={LEFT} x2={x(r.runtime_s)} y1={cy} y2={cy} stroke={s.color} strokeWidth={2} opacity={0.35} />
                        <circle cx={x(r.runtime_s)} cy={cy} r={12} fill="transparent" />
                        <circle
                          cx={x(r.runtime_s)}
                          cy={cy}
                          r={5}
                          fill={r.optimal ? s.color : "#0f1d38"}
                          stroke={s.color}
                          strokeWidth={2}
                        />
                      </g>
                    );
                  })}
                </g>
              );
            })}
          </svg>
          <div className="tooltip" aria-live="polite">
            {hover
              ? `${hover.case} · ${hover.solver}: ${hover.runtime_s} s, ${hover.optimal ? "proven optimal" : "not proven optimal (time limit)"}`
              : "Hover a mark for its run."}
          </div>
        </div>
      )}
      <p className="source">
        From <code>bench/results/solvers.json</code> ({String(data.environment.platform)},{" "}
        {String(data.environment.cpus)} CPUs, OR-Tools {String(data.environment.ortools)}, 60 s limit).
        Full tables, the IJCAI 2024 comparison and memory figures are in <code>bench/RESULTS.md</code>.
      </p>
    </figure>
  );
}
