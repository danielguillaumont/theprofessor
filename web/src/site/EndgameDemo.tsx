import { useMemo, useState } from "react";

import type { SolveOut } from "../api";
import { shortName } from "../GraphView";
import type { EndgameData } from "./data";

const UNSTABLE = 0.5;
const pct = (x: number) => `${Math.round(x * 100)}%`;
const cost = (x: number | null | undefined) => (x === null || x === undefined ? "contained" : x.toFixed(2));
const nearest = (options: number[], runs: EndgameData["runs"], budget: number) =>
  options.reduce((best, i) => (Math.abs(runs[i].budget - budget) < Math.abs(runs[best].budget - budget) ? i : best));

/** "The Endgame": recorded Bank of Spain solves. Budget, robust toggle, veto at the demo budget. */
export function EndgameDemo({ data }: { data: EndgameData }) {
  const demoIndex = Math.max(0, data.runs.findIndex((r) => r.budget === data.demo_budget));
  const fullIndex = data.runs.length - 1;
  const [index, setIndex] = useState(demoIndex);
  const [robust, setRobust] = useState(false);
  const [veto, setVeto] = useState<string | null>(null);
  const all = useMemo(() => data.runs.map((_, i) => i), [data]);
  const withRobust = useMemo(() => all.filter((i) => data.runs[i].robust !== null), [all, data]);
  // While Robust mode is on, the slider only stops at budgets with a recorded robust solve.
  const stops = robust ? withRobust : all;
  const run = data.runs[index];
  const atDemo = run.budget === data.demo_budget;
  const atFull = index === fullIndex;
  const vetoed = veto && atDemo && !robust ? data.vetoes.find((v) => v.edge_id === veto) : undefined;
  const plan: SolveOut = vetoed ? vetoed.plan : robust && run.robust ? run.robust : run.nominal;
  const r = robust && run.robust ? run.robust.robust : null;
  const kept = useMemo(() => new Set(plan.fixes.map((f) => f.edge_id)), [plan]);
  const swappedOut = r ? r.nominal_fixes.filter((f) => !kept.has(f.edge_id)) : [];
  const nominal = new Set(run.nominal.fixes.map((f) => f.edge_id));
  const label = (edgeId: string) => {
    const t = run.nominal.tickets.find((x) => x.edge_id === edgeId);
    return t ? `${shortName(t.src)} —${t.edge_kind}→ ${shortName(t.dst)}` : edgeId.split(":")[0];
  };

  return (
    <div className="endgame-demo">
      <div className="controls">
        <label className="budget">
          <span className="k">Budget</span>
          <input
            type="range"
            min={0}
            max={stops.length - 1}
            value={Math.max(0, stops.indexOf(index))}
            onChange={(e) => {
              setIndex(stops[Number(e.target.value)]);
              setVeto(null);
            }}
            aria-label="Budget in admin-hours"
          />
          <span className="v">{run.budget} admin h</span>
        </label>
        <label className="toggle">
          <input
            type="checkbox"
            checked={robust}
            onChange={(e) => {
              setRobust(e.target.checked);
              if (e.target.checked) setIndex(nearest(withRobust, data.runs, run.budget));
              setVeto(null);
            }}
          />
          Robust mode <small>({data.robust_samples} cost samples)</small>
        </label>
        {!atDemo && (
          <button className="ghost" onClick={() => (setIndex(demoIndex), setVeto(null))}>
            {data.demo_budget} h: half the full cut
          </button>
        )}
        {!atFull && (
          <button className="ghost" onClick={() => (setIndex(fullIndex), setVeto(null))}>
            {data.full_containment_cost} h: full containment
          </button>
        )}
      </div>
      <div className="eg-grid">
        <div>
          {plan.exposure_after === 0 ? (
            <>
              <div className="k">Principals with a path to Tier Zero</div>
              <div className="big" data-testid="eg-headline">
                {plan.exposure_before.toFixed(1)}% → 0%
              </div>
              <div className="muted">Every attacker is cut off from Tier Zero.</div>
            </>
          ) : (
            <>
              <div className="k">Attacker's cheapest route to Tier Zero (higher is safer)</div>
              <ul className="headline-routes" data-testid="eg-headline">
                {data.personas.map((p) => (
                  <li key={p.key}>
                    <span className="who">{p.name}</span>
                    <span className="big">
                      {cost(plan.cheapest_before[p.key])} → {cost(plan.cheapest_after[p.key])}
                    </span>
                  </li>
                ))}
              </ul>
              <div className="muted">
                Principals with a path to Tier Zero: {plan.exposure_before.toFixed(1)}% →{" "}
                {plan.exposure_after.toFixed(1)}%. Below full containment the plan makes routes costlier
                more than it cuts principals off.
              </div>
            </>
          )}
          <div className="muted">
            spend {plan.spend} of {plan.budget} h ·{" "}
            {r ? `robust pick over ${r.samples} cost samples` : plan.optimal ? "proven optimal" : "not proven optimal"}
          </div>
          {r && (
            <p className={`robust-note ${r.swapped ? "swapped" : ""}`}>
              {r.swapped
                ? `Robust plan differs. Attacker objective over ${r.samples} samples: mean ${r.nominal_mean_value.toFixed(3)} → ${r.mean_value.toFixed(3)}, worst ${r.nominal_worst_value.toFixed(3)} → ${r.worst_value.toFixed(3)}.`
                : `The nominal plan is already the robust choice over ${r.samples} samples.`}
            </p>
          )}
          {vetoed && <p className="robust-note">Vetoed {label(vetoed.edge_id)}. Re-solved with it locked.</p>}
        </div>
        <ul className="fixes">
          {swappedOut.map((f) => (
            <li key={f.edge_id} className="fix swapped-out">
              <span className="tag">swapped out · stable in {pct(r!.nominal_stability[f.edge_id] ?? 0)}</span>
              <span className="what">{label(f.edge_id)}</span>
            </li>
          ))}
          {plan.tickets.map((t) => {
            const stab = r?.stability[t.edge_id];
            const amber = stab !== undefined && stab < UNSTABLE;
            return (
              <li key={`${t.key}-${t.edge_id}`} className={`fix ${t.status} ${t.action} ${amber ? "unstable" : ""}`}>
                <span className="tag">
                  {t.key} · {t.action}
                  {t.cost !== null && ` · ${t.cost} h`}
                  {r && !nominal.has(t.edge_id) && t.status === "planned" && " · robust pick"}
                  {stab !== undefined && ` · stable in ${pct(stab)}`}
                </span>
                <span className="what">
                  {shortName(t.src)} —{t.edge_kind}→ {shortName(t.dst)}
                </span>
                {t.rule && <span className="owner">Sigma rule: {t.rule}</span>}
                <span className="owner">owner: {t.owner} ({t.owner_label})</span>
                {atDemo && !robust && t.status === "planned" && t.action === "remove" && !veto && (
                  <button className="veto" onClick={() => setVeto(t.edge_id)}>
                    veto
                  </button>
                )}
              </li>
            );
          })}
          {plan.tickets.length === 0 && <li className="muted">No change fits this budget.</li>}
          {veto && atDemo && !robust && (
            <li>
              <button className="ghost" onClick={() => setVeto(null)}>
                lift veto
              </button>
            </li>
          )}
        </ul>
      </div>
      <p className="source">
        Recorded runs of the exact MIP and robust mode on {data.title} (seed {data.seed}, cards v
        {data.card_set.version}), written by <code>scripts/site_data.py</code> to{" "}
        <code>data/endgame.json</code>. Vetoes are recorded at {data.demo_budget} h.
      </p>
      <p className="source small" data-testid="robust-steps">
        Robust mode is shown at {withRobust.map((i) => data.runs[i].budget).join(", ")} admin h (every{" "}
        {data.robust_step} h, the {data.demo_budget} h demo budget and full containment). While it is on,
        the slider snaps to those budgets.
      </p>
    </div>
  );
}
