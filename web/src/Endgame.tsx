import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";

import { solve, type Persona, type SolveOut, type VetoIn } from "./api";
import { shortName } from "./GraphView";

interface Props {
  sessionId: string;
  personas: Persona[];
  maxBudget: number;
  onPlan: (plan: SolveOut | null) => void;
}

const fmt = (x: number | null | undefined, digits = 2): string =>
  x === null || x === undefined ? "contained" : x.toFixed(digits);

/** Endgame (budget solve) and Lisbon (change tickets, veto loop) in one panel. */
export function Endgame({ sessionId, personas, maxBudget, onPlan }: Props) {
  const [budget, setBudget] = useState(Math.round(maxBudget / 2));
  const [vetoes, setVetoes] = useState<VetoIn[]>([]);
  const [plan, setPlan] = useState<SolveOut | null>(null);
  const [draft, setDraft] = useState<{ edge: string; reason: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const t = window.setTimeout(() => {
      solve(sessionId, budget, vetoes)
        .then((p) => {
          if (!live) return;
          setPlan(p);
          onPlan(p);
          setError(null);
        })
        .catch((e: unknown) => live && setError(String(e)));
    }, 150);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
  }, [sessionId, budget, vetoes, onPlan]);

  const veto = () => {
    if (!draft || !draft.reason.trim()) return;
    setVetoes((v) => [...v, { edge_id: draft.edge, reason: draft.reason.trim() }]);
    setDraft(null);
  };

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
      {plan && (
        <>
          <div className="metrics">
            <div>
              <span className="k">Exposure</span>
              <span className="v" data-testid="endgame-exposure">
                {plan.exposure_before.toFixed(1)}% → {plan.exposure_after.toFixed(1)}%
              </span>
            </div>
            <div>
              <span className="k">Spend</span>
              <span className="v">
                {plan.spend} / {plan.budget} h {plan.optimal ? "· optimal" : ""}
              </span>
            </div>
          </div>
          <table className="routes">
            <tbody>
              {personas.map((p) => (
                <tr key={p.key}>
                  <td>{p.name}</td>
                  <td>{fmt(plan.cheapest_before[p.key])}</td>
                  <td>→</td>
                  <td>{fmt(plan.cheapest_after[p.key])}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="k">Change tickets</div>
          <AnimatePresence initial={false}>
            {plan.tickets.map((t) => (
              <motion.div
                key={`${t.key}-${t.edge_id}`}
                className={`ticket ${t.status} ${t.action}`}
                layout
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                data-testid="ticket"
              >
                <div className="head">
                  <span className="key">{t.key}</span>
                  <span className="action">{t.action}</span>
                  {t.cost !== null && <span className="cost">{t.cost} h</span>}
                </div>
                <div className="title">
                  {shortName(t.src)} —{t.edge_kind}→ {shortName(t.dst)}
                </div>
                <div className="owner">
                  owner: {t.owner} <em>({t.owner_label})</em>
                </div>
                <div className="why">{t.reason}</div>
                {t.rule && <div className="rule">rule: {t.rule}</div>}
                {t.arturo && <div className="arturo">Arturo: {t.arturo}</div>}
                {t.status === "planned" && t.action === "remove" && (
                  draft?.edge === t.edge_id ? (
                    <div className="veto-form">
                      <input
                        autoFocus
                        placeholder="why can't this change be made?"
                        value={draft.reason}
                        onChange={(e) => setDraft({ edge: t.edge_id, reason: e.target.value })}
                        onKeyDown={(e) => e.key === "Enter" && veto()}
                        data-testid="veto-reason"
                      />
                      <button onClick={veto} disabled={!draft.reason.trim()}>veto</button>
                    </div>
                  ) : (
                    <button
                      className="veto"
                      onClick={() => setDraft({ edge: t.edge_id, reason: "" })}
                      data-testid="veto"
                    >
                      veto…
                    </button>
                  )
                )}
                {t.status === "vetoed" && (
                  <button
                    className="veto"
                    onClick={() => setVetoes((v) => v.filter((x) => x.edge_id !== t.edge_id))}
                  >
                    lift veto
                  </button>
                )}
              </motion.div>
            ))}
          </AnimatePresence>
          {plan.tickets.length === 0 && <div className="none">No change fits this budget.</div>}
        </>
      )}
      {error && <div className="error">{error}</div>}
    </div>
  );
}
