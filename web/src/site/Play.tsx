import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useMemo, useState } from "react";

import type { GraphOut, PlanOut } from "../api";
import { GraphView, shortName } from "../GraphView";
import type { Engine } from "./engine";
import type { SnapshotPersona } from "./data";

interface Props {
  engine: Engine;
  graph: GraphOut;
  personas: SnapshotPersona[];
  plan: PlanOut;
  onPlan: (p: PlanOut) => void;
}

const fmt = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? "—" : x.toFixed(d));

/** "Play it": Royal Mint, cut edges, watch every persona re-plan. Runs in Pyodide. */
export function Play({ engine, graph, personas, plan, onPlan }: Props) {
  const [active, setActive] = useState(personas[0]?.key ?? "tokyo");
  const [banners, setBanners] = useState<{ id: number; text: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const edges = useMemo(() => new Map(graph.edges.map((e) => [e.id, e])), [graph]);
  const names = useMemo(() => new Map(graph.nodes.map((n) => [n.id, n.name])), [graph]);
  const fixed = useMemo(() => new Set(plan.fixes), [plan]);
  const label = (id: string) => (id === "T0" ? "TIER ZERO" : shortName(names.get(id) ?? id));
  const route = plan.routes.find((r) => r.persona === active);

  const cut = useCallback(
    async (edgeId: string) => {
      const e = edges.get(edgeId);
      if (busy || !e || !e.removable || fixed.has(edgeId)) return;
      setBusy(true);
      try {
        const out = await engine.fix(edgeId);
        onPlan(out.plan);
        for (const ev of out.events.filter((x) => x.rerouted)) {
          const who = personas.find((p) => p.key === ev.persona)?.name ?? ev.persona;
          const id = Date.now() + Math.random();
          const text = ev.current === "Contained" ? `${who} — contained` : `${who} — ${ev.current} activated`;
          setBanners((b) => [...b, { id, text: text.toUpperCase() }]);
          window.setTimeout(() => setBanners((b) => b.filter((x) => x.id !== id)), 2600);
        }
        setError(null);
      } catch (err) {
        setError(String(err));
      } finally {
        setBusy(false);
      }
    },
    [busy, edges, engine, fixed, onPlan, personas],
  );

  const undo = async () => {
    try {
      onPlan((await engine.undo()).plan);
    } catch (err) {
      setError(String(err));
    }
  };

  return (
    <div className="play">
      <div className="play-board">
        <GraphView data={graph} routes={plan.routes} active={active} fixed={fixed} onEdgeClick={cut} />
        <div className="banners">
          <AnimatePresence>
            {banners.map((b) => (
              <motion.div
                key={b.id}
                className="banner"
                initial={{ opacity: 0, y: -20 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
              >
                {b.text}
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      </div>
      <div className="play-side">
        <div className="metrics">
          <div>
            <span className="k">Exposure</span>
            <span className="v" data-testid="site-exposure">
              {fmt(plan.exposure_before)}% → {fmt(plan.exposure)}%
            </span>
          </div>
          <div>
            <span className="k">Full containment</span>
            <span className="v">
              {plan.containment.feasible
                ? `${plan.containment.edges.length} more cuts · ${fmt(plan.containment.cost)} admin h`
                : "not possible"}
            </span>
          </div>
        </div>
        <nav className="personas">
          {personas.map((p) => (
            <button key={p.key} className={p.key === active ? "on" : ""} onClick={() => setActive(p.key)}>
              {p.name}
              <small>{plan.routes.find((r) => r.persona === p.key)?.codename}</small>
            </button>
          ))}
        </nav>
        <div className="plan-card">
          <div className="codename" data-testid="site-codename">
            {route?.codename}
          </div>
          {route?.path ? (
            <>
              <div className="cost">route cost {fmt(route.path.cost, 2)}</div>
              <ol className="steps">
                {route.path.edges
                  .filter((id) => edges.get(id)?.kind !== "TierZero")
                  .map((id) => {
                    const e = edges.get(id)!;
                    return (
                      <li key={id}>
                        <span className="who">{label(e.src)}</span>
                        <span className="kind">{e.kind}</span>
                        <span className="who">{label(e.dst)}</span>
                        <button className="cut" disabled={!e.removable || busy} onClick={() => cut(id)}>
                          cut
                        </button>
                      </li>
                    );
                  })}
              </ol>
            </>
          ) : (
            <div className="contained">No route to Tier Zero.</div>
          )}
        </div>
        <div className="row">
          <button className="ghost" disabled={plan.fixes.length === 0 || busy} onClick={undo}>
            undo last cut
          </button>
          <span className="muted">{plan.fixes.length} cut{plan.fixes.length === 1 ? "" : "s"}</span>
        </div>
        {error && <div className="error">{error}</div>}
      </div>
    </div>
  );
}
