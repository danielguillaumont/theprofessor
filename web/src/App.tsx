import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useMemo, useState } from "react";

import {
  api,
  type CardOut,
  type EdgeOut,
  type GraphOut,
  type Persona,
  type PlanOut,
  type ScenarioOut,
  type Session,
  type SolveOut,
} from "./api";
import { Endgame } from "./Endgame";
import { GraphView, shortName } from "./GraphView";

interface Banner {
  id: number;
  text: string;
}

const fmt = (x: number | null | undefined, digits = 1): string =>
  x === null || x === undefined ? "—" : x.toFixed(digits);

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [graph, setGraph] = useState<GraphOut | null>(null);
  const [plan, setPlan] = useState<PlanOut | null>(null);
  const [active, setActive] = useState("tokyo");
  const [card, setCard] = useState<{ edge: EdgeOut; card: CardOut } | null>(null);
  const [banners, setBanners] = useState<Banner[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"heist" | "endgame">("heist");
  const [endgame, setEndgame] = useState<SolveOut | null>(null);
  const [fullCut, setFullCut] = useState(0);
  const [scenarios, setScenarios] = useState<ScenarioOut[]>([]);
  const [scenario, setScenario] = useState("royal-mint");

  useEffect(() => {
    Promise.all([api.personas(), api.scenarios()])
      .then(([ps, sc]) => {
        setPersonas(ps);
        setScenarios(sc);
      })
      .catch((e: unknown) => setError(String(e)));
  }, []);

  useEffect(() => {
    let live = true;
    (async () => {
      const s = await api.createSession(scenario);
      const [g, p] = await Promise.all([api.graph(s.id), api.plan(s.id)]);
      if (!live) return;
      setSession(s);
      setGraph(g);
      setPlan(p);
      setEndgame(null);
      setCard(null);
      setFullCut(Math.ceil(p.containment.cost ?? 0));
      setError(null);
    })().catch((e: unknown) => live && setError(String(e)));
    return () => {
      live = false;
    };
  }, [scenario]);

  const edges = useMemo(() => new Map(graph?.edges.map((e) => [e.id, e]) ?? []), [graph]);
  const names = useMemo(() => new Map(graph?.nodes.map((n) => [n.id, n.name]) ?? []), [graph]);
  const fixed = useMemo(
    () =>
      new Set(
        mode === "heist"
          ? (plan?.fixes ?? [])
          : (endgame?.fixes.filter((f) => f.action === "remove").map((f) => f.edge_id) ?? []),
      ),
    [plan, mode, endgame],
  );
  const label = useCallback(
    (id: string) => (id === "T0" ? "TIER ZERO" : shortName(names.get(id) ?? id)),
    [names],
  );
  const describe = useCallback(
    (edgeId: string) => {
      const e = edges.get(edgeId);
      return e ? `${label(e.src)} —${e.kind}→ ${label(e.dst)}` : edgeId;
    },
    [edges, label],
  );

  const announce = useCallback((text: string) => {
    const id = Date.now() + Math.random();
    setBanners((b) => [...b, { id, text }]);
    window.setTimeout(() => setBanners((b) => b.filter((x) => x.id !== id)), 2800);
  }, []);

  const cut = useCallback(
    async (edgeId: string) => {
      if (!session || busy) return;
      setBusy(true);
      setCard(null);
      try {
        const out = await api.fix(session.id, edgeId);
        setPlan(out.plan);
        for (const e of out.events.filter((x) => x.rerouted)) {
          const who = personas.find((p) => p.key === e.persona)?.name ?? e.persona;
          announce(
            e.current === "Contained"
              ? `${who.toUpperCase()} — CONTAINED`
              : `${who.toUpperCase()} — ${e.current.toUpperCase()} ACTIVATED`,
          );
        }
        setError(null);
      } catch (e) {
        setError(String(e));
      } finally {
        setBusy(false);
      }
    },
    [session, busy, personas, announce],
  );

  const undo = async () => {
    if (!session) return;
    try {
      setPlan(await api.undo(session.id));
    } catch (e) {
      setError(String(e));
    }
  };

  const openCard = useCallback(
    async (edgeId: string) => {
      const edge = edges.get(edgeId);
      if (!session || !edge || edge.kind === "TierZero") return;
      setCard({ edge, card: await api.card(session.id, edge.kind) });
    },
    [session, edges],
  );

  if (error && !graph) return <div className="loading">Could not load: {error}</div>;
  if (!session || !graph || !plan) return <div className="loading">Unrolling the blueprints…</div>;

  const route = plan.routes.find((r) => r.persona === active);
  const title = scenarios.find((s) => s.name === session.scenario)?.title ?? session.scenario;

  return (
    <div className="app">
      <header>
        <div className="brand">
          THE PROFESSOR <span>· Heist Board</span>
        </div>
        <div className="meta">
          <select
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
            data-testid="scenario"
            aria-label="Scenario"
          >
            {scenarios.map((s) => (
              <option key={s.name} value={s.name}>
                {s.title}
              </option>
            ))}
            {scenarios.length === 0 && <option value={scenario}>{title}</option>}
          </select>{" "}
          · seed {session.seed} · cards v{session.card_set.version} (
          {session.card_set.hash.slice(0, 8)}) · Plans. Never executes.
        </div>
      </header>
      <main>
        <section className="board">
          <GraphView
            data={graph}
            routes={mode === "heist" ? plan.routes : []}
            active={active}
            fixed={fixed}
            onEdgeClick={openCard}
          />
          <div className="banners">
            <AnimatePresence>
              {banners.map((b) => (
                <motion.div
                  key={b.id}
                  className="banner"
                  initial={{ opacity: 0, y: -24, scale: 0.96 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: -12 }}
                  transition={{ duration: 0.35 }}
                >
                  {b.text}
                </motion.div>
              ))}
            </AnimatePresence>
          </div>
        </section>
        <aside>
          <nav className="modes">
            <button className={mode === "heist" ? "on" : ""} onClick={() => setMode("heist")}>
              Heist
            </button>
            <button
              className={mode === "endgame" ? "on" : ""}
              onClick={() => setMode("endgame")}
              data-testid="mode-endgame"
            >
              Endgame · tickets
            </button>
          </nav>
          {mode === "endgame" ? (
            <Endgame
              key={session.id}
              sessionId={session.id}
              personas={personas}
              maxBudget={fullCut}
              describe={describe}
              onPlan={setEndgame}
            />
          ) : (
          <>
          <div className="metrics">
            <div>
              <span className="k">Exposure</span>
              <span className="v" data-testid="exposure">
                {fmt(plan.exposure_before)}% → {fmt(plan.exposure)}%
              </span>
            </div>
            <div>
              <span className="k">Fixes applied</span>
              <span className="v">{plan.fixes.length}</span>
            </div>
            <div>
              <span className="k">Full containment</span>
              <span className="v">
                {plan.containment.feasible
                  ? `${plan.containment.edges.length} more · ${fmt(plan.containment.cost)} h`
                  : "not possible"}
              </span>
            </div>
          </div>
          <nav className="personas">
            {personas.map((p) => {
              const r = plan.routes.find((x) => x.persona === p.key);
              return (
                <button
                  key={p.key}
                  className={p.key === active ? "on" : ""}
                  onClick={() => setActive(p.key)}
                  title={p.summary}
                >
                  {p.name}
                  <small>{r?.codename}</small>
                </button>
              );
            })}
          </nav>
          <AnimatePresence mode="wait">
            <motion.div
              key={`${active}-${route?.codename}`}
              className="plan-card"
              initial={{ opacity: 0, x: 16 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: -16 }}
              transition={{ duration: 0.25 }}
            >
              <div className="codename" data-testid="codename">
                {route?.codename}
              </div>
              <div className="sub">
                {personas.find((p) => p.key === active)?.summary}
              </div>
              {route?.path ? (
                <>
                  <div className="cost">route cost {fmt(route.path.cost, 2)}</div>
                  <ol className="steps">
                    {route.path.edges
                      .filter((id) => edges.get(id)?.kind !== "TierZero")
                      .map((id) => {
                        const e = edges.get(id);
                        if (!e) return null;
                        return (
                          <li key={id}>
                            <span className="who">{label(e.src)}</span>
                            <button className="kind" onClick={() => openCard(id)}>
                              {e.kind}
                            </button>
                            <span className="who">{label(e.dst)}</span>
                            <button
                              className="cut"
                              disabled={!e.removable || e.locked || busy}
                              onClick={() => cut(id)}
                              title={`Remove this edge (${e.removal_cost} admin h)`}
                            >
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
            </motion.div>
          </AnimatePresence>
          <div className="log">
            <div className="k">Fix log</div>
            {plan.fixes.length === 0 && <div className="none">No fixes yet. Cut a step.</div>}
            {plan.fixes.map((id) => {
              const e = edges.get(id);
              return (
                <div key={id} className="fix">
                  ✂ {e ? `${label(e.src)} —${e.kind}→ ${label(e.dst)}` : id}
                </div>
              );
            })}
            {plan.fixes.length > 0 && (
              <button className="undo" onClick={undo}>
                undo last
              </button>
            )}
          </div>
          </>
          )}
          {error && <div className="error">{error}</div>}
        </aside>
      </main>
      <AnimatePresence>
        {card && (
          <motion.div
            className="modal"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setCard(null)}
          >
            <div className="card" onClick={(ev) => ev.stopPropagation()}>
              <div className="codename">{card.card.edge_kind}</div>
              <div className="sub">
                {label(card.edge.src)} → {label(card.edge.dst)}
                {card.card.is_default && " · priced by the default card"}
              </div>
              <table>
                <tbody>
                  <tr><td>effort</td><td>{card.card.effort.join(" / ")}</td></tr>
                  <tr><td>noise</td><td>{card.card.noise.join(" / ")}</td></tr>
                  <tr><td>reliability</td><td>{card.card.reliability.join(" / ")}</td></tr>
                  <tr><td>removal</td><td>{card.card.removal_cost} admin h</td></tr>
                </tbody>
              </table>
              <p>{card.card.rationale}</p>
              <ul>
                {card.card.sources.map((s) => (
                  <li key={s.url}>
                    <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a>
                  </li>
                ))}
              </ul>
              <button
                className="cut big"
                disabled={!card.edge.removable || card.edge.locked || fixed.has(card.edge.id)}
                onClick={() => cut(card.edge.id)}
              >
                cut this edge
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
