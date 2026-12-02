import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";

import { ROBUST_SAMPLES, solve, type Persona, type SolveOut, type VetoIn } from "./api";
import { shortName } from "./GraphView";

interface Props {
  sessionId: string;
  personas: Persona[];
  maxBudget: number;
  describe: (edgeId: string) => string;
  onPlan: (plan: SolveOut | null) => void;
}

/** Fixes chosen by fewer than this share of cost samples are shown as unstable (amber). */
const UNSTABLE = 0.5;

const fmt = (x: number | null | undefined, digits = 2): string =>
  x === null || x === undefined ? "contained" : x.toFixed(digits);
const pct = (x: number): string => `${Math.round(x * 100)}%`;

/** Endgame (budget solve, robust mode) and Lisbon (change tickets, veto loop) in one panel. */
export function Endgame({ sessionId, personas, maxBudget, describe, onPlan }: Props) {
  // Half the full-containment cost on the slider's 0.5 grid: the benchmark's robust budget.
  const [budget, setBudget] = useState(Math.round(maxBudget) / 2);
  const [vetoes, setVetoes] = useState<VetoIn[]>([]);
  const [robust, setRobust] = useState(false);
  const [plan, setPlan] = useState<SolveOut | null>(null);
  const [pending, setPending] = useState(false);
  const [draft, setDraft] = useState<{ edge: string; reason: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    setPending(true);
    const t = window.setTimeout(() => {
      solve(sessionId, budget, vetoes, robust)
        .then((p) => {
          if (!live) return;
          setPlan(p);
          onPlan(p);
          setError(null);
        })
        .catch((e: unknown) => live && setError(String(e)))
        .finally(() => live && setPending(false));
    }, 150);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
  }, [sessionId, budget, vetoes, robust, onPlan]);

  const veto = () => {
    if (!draft || !draft.reason.trim()) return;
    setVetoes((v) => [...v, { edge_id: draft.edge, reason: draft.reason.trim() }]);
    setDraft(null);
  };

  const r = plan?.robust ?? null;
  const kept = new Set(plan?.fixes.map((f) => f.edge_id) ?? []);
  const swappedOut = r ? r.nominal_fixes.filter((f) => !kept.has(f.edge_id)) : [];
  const nominalIds = new Set(r?.nominal_fixes.map((f) => f.edge_id) ?? []);

  // Below full containment the plan raises route costs more than it cuts principals off, so
  // the cheapest routes lead; at full containment the exposure drop to 0% leads.
  const metrics = (p: SolveOut) => (
    <div className="metrics">
      <div>
        <span className="k">Exposure</span>
        <span className="v" data-testid="endgame-exposure">
          {p.exposure_before.toFixed(1)}% → {p.exposure_after.toFixed(1)}%
        </span>
      </div>
      <div>
        <span className="k">Spend</span>
        <span className="v">
          {p.spend} / {p.budget} h {p.optimal ? "· optimal" : ""}
        </span>
      </div>
    </div>
  );
  const routes = (p: SolveOut) => (
    <>
      <div className="k">Attacker's cheapest route to Tier Zero (higher is safer)</div>
      <table className="routes">
        <tbody>
          {personas.map((x) => (
            <tr key={x.key}>
              <td>{x.name}</td>
              <td>{fmt(p.cheapest_before[x.key])}</td>
              <td>→</td>
              <td>{fmt(p.cheapest_after[x.key])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );

  return (
    <div className="endgame" data-testid="endgame">
      <label className="budget">
        <span className="k">Budget</span>
        <input
          type="range"
          min={0}
          max={maxBudget}
          step={0.5}
          value={budget}
          onChange={(e) => setBudget(Number(e.target.value))}
          data-testid="budget"
        />
        <span className="v">{budget} admin h</span>
      </label>
      <label className="robust-toggle">
        <input
          type="checkbox"
          checked={robust}
          onChange={(e) => setRobust(e.target.checked)}
          data-testid="robust"
        />
        Robust mode <small>({ROBUST_SAMPLES} cost samples)</small>
      </label>
      {pending && (
        <div className="pending" data-testid="pending">
          {robust ? `solving ${ROBUST_SAMPLES} sampled cost tables…` : "solving…"}
        </div>
      )}
      {plan && (
        <>
          {plan.exposure_after === 0 ? (
            <>
              {metrics(plan)}
              <div className="k">Every attacker is cut off from Tier Zero.</div>
            </>
          ) : (
            <>
              {routes(plan)}
              {metrics(plan)}
            </>
          )}
          {r && (
            <div className={`robust-summary ${r.swapped ? "swapped" : ""}`} data-testid="robust-summary">
              {r.swapped
                ? `Robust plan differs from the nominal one. Attacker objective over ${r.samples} cost samples (higher is better): mean ${r.nominal_mean_value.toFixed(3)} → ${r.mean_value.toFixed(3)}, worst ${r.nominal_worst_value.toFixed(3)} → ${r.worst_value.toFixed(3)}.`
                : `Nominal plan is already the robust choice over ${r.samples} samples.`}
              <AnimatePresence initial={false}>
                {swappedOut.map((f) => (
                  <motion.div
                    key={f.edge_id}
                    className="ticket swapped-out"
                    initial={{ opacity: 0, x: -8 }}
                    animate={{ opacity: 1, x: 0 }}
                    data-testid="swapped-out"
                  >
                    <div className="head">
                      <span className="action">swapped out</span>
                      <span className="cost">stable in {pct(r.nominal_stability[f.edge_id] ?? 0)}</span>
                    </div>
                    <div className="title">{describe(f.edge_id)}</div>
                  </motion.div>
                ))}
              </AnimatePresence>
            </div>
          )}
          <div className="k">Change tickets</div>
          <AnimatePresence initial={false}>
            {plan.tickets.map((t) => {
              const stab = r?.stability[t.edge_id];
              const unstable = stab !== undefined && stab < UNSTABLE;
              const added = r !== null && t.status === "planned" && !nominalIds.has(t.edge_id);
              return (
                <motion.div
                  key={`${t.key}-${t.edge_id}`}
                  className={`ticket ${t.status} ${t.action} ${unstable ? "unstable" : ""}`}
                  layout
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0 }}
                  data-testid="ticket"
                >
                  <div className="head">
                    <span className="key">{t.key}</span>
                    <span className="action">{t.action}</span>
                    {added && <span className="added">robust pick</span>}
                    {t.cost !== null && <span className="cost">{t.cost} h</span>}
                  </div>
                  <div className="title">
                    {shortName(t.src)} —{t.edge_kind}→ {shortName(t.dst)}
                  </div>
                  {stab !== undefined && (
                    <div className="stability">stable in {pct(stab)} of cost samples</div>
                  )}
                  <div className="owner">
                    owner: {t.owner} <em>({t.owner_label})</em>
                  </div>
                  <div className="why">{t.reason}</div>
                  {t.rule && <div className="rule">rule: {t.rule}</div>}
                  {t.arturo && <div className="arturo">Arturo: {t.arturo}</div>}
                  {t.status === "planned" &&
                    t.action === "remove" &&
                    (draft?.edge === t.edge_id ? (
                      <div className="veto-form">
                        <input
                          autoFocus
                          placeholder="why can't this change be made?"
                          value={draft.reason}
                          onChange={(e) => setDraft({ edge: t.edge_id, reason: e.target.value })}
                          onKeyDown={(e) => e.key === "Enter" && veto()}
                          data-testid="veto-reason"
                        />
                        <button onClick={veto} disabled={!draft.reason.trim()}>
                          veto
                        </button>
                      </div>
                    ) : (
                      <button
                        className="veto"
                        onClick={() => setDraft({ edge: t.edge_id, reason: "" })}
                        data-testid="veto"
                      >
                        veto…
                      </button>
                    ))}
                  {t.status === "vetoed" && (
                    <button
                      className="veto"
                      onClick={() => setVetoes((v) => v.filter((x) => x.edge_id !== t.edge_id))}
                    >
                      lift veto
                    </button>
                  )}
                </motion.div>
              );
            })}
          </AnimatePresence>
          {plan.tickets.length === 0 && <div className="none">No change fits this budget.</div>}
        </>
      )}
      {error && <div className="error">{error}</div>}
    </div>
  );
}
