import { motion } from "framer-motion";
import { useEffect, useMemo, useState } from "react";

import type { PlanOut } from "../api";
import { shortName } from "../GraphView";
import { BenchChart } from "./BenchChart";
import { load, toGraph, type BenchData, type EndgameData, type Snapshot } from "./data";
import { EndgameDemo } from "./EndgameDemo";
import { Engine } from "./engine";
import { Play } from "./Play";

const REPO = "https://github.com/danielguillaumont/theprofessor";

const CREW = [
  { name: "Rio", job: "Reads BloodHound CE, SharpHound and OpenGraph exports, and prices every edge with a cost card that cites its sources.", icon: "rio" },
  { name: "Moscow", job: "Prunes to what can reach Tier Zero, folds group chains, finds the k cheapest routes and the minimum cut.", icon: "moscow" },
  { name: "The Professor", job: "Solves budgeted shortest-path interdiction exactly or by double oracle, for three attackers at once, robustly.", icon: "professor" },
  { name: "Lisbon", job: "Turns the plan into change tickets with owners and reasons, and re-plans when the change board vetoes a fix.", icon: "lisbon" },
  { name: "Denver", job: "Writes Sigma detections with log-sample tests and KQL, and exports Attack Flow, Navigator layers and reports.", icon: "denver" },
];

function Hero() {
  // Abstract loop: a route to the vault, a cut, and the re-route. Decorative only.
  const nodes = [
    [40, 120], [150, 60], [150, 180], [270, 60], [270, 180], [380, 120],
  ] as const;
  return (
    <section className="hero">
      <div className="hero-copy">
        <h1>THE PROFESSOR</h1>
        <p className="tag">Every move planned. Every counter anticipated. Never sets foot inside.</p>
        <p className="lede">
          An attack-path remediation planner for Active Directory and Entra ID. It reads your
          BloodHound export and picks the few changes that make attackers' routes to Tier Zero as
          costly as your admin-hours allow, against three kinds of attacker. With enough hours it
          cuts every one of them off.
        </p>
        <div className="cta">
          <a className="button" href="#play">Play it</a>
          <a className="ghost" href={REPO}>Source on GitHub</a>
        </div>
      </div>
      <svg className="hero-graph" viewBox="0 0 420 240" aria-hidden="true">
        <path className="e" d="M40 120 L150 60 L270 60 L380 120 M40 120 L150 180 L270 180 L380 120 M150 60 L270 180" />
        <path className="route a" d="M40 120 L150 60 L270 60 L380 120" />
        <path className="route b" d="M40 120 L150 60 L270 180 L380 120" />
        <line className="cut" x1="200" y1="45" x2="220" y2="75" />
        {nodes.map(([cx, cy], i) => (
          <circle key={i} cx={cx} cy={cy} r={i === 5 ? 11 : 6} className={i === 5 ? "vault" : "n"} />
        ))}
      </svg>
    </section>
  );
}

function Attackers({ snap, plan }: { snap: Snapshot; plan: PlanOut }) {
  const names = useMemo(() => new Map(snap.nodes.map((n) => [n.id, n.name])), [snap]);
  const kinds = useMemo(() => new Map(snap.edges.map((e) => [e.id, e])), [snap]);
  return (
    <div className="attackers">
      {snap.personas.map((p) => {
        const r = plan.routes.find((x) => x.persona === p.key);
        return (
          <article key={p.key} className="attacker">
            <h3>{p.name}</h3>
            <p className="muted">{p.summary}</p>
            {r?.path ? (
              <>
                <ol>
                  {r.path.edges
                    .filter((id) => kinds.get(id)?.kind !== "TierZero")
                    .map((id) => {
                      const e = kinds.get(id)!;
                      return (
                        <li key={id}>
                          {shortName(names.get(e.src) ?? e.src)} <em>{e.kind}</em> {shortName(names.get(e.dst) ?? e.dst)}
                        </li>
                      );
                    })}
                </ol>
                <div className="muted">route cost {r.path.cost.toFixed(2)} (this persona's weights)</div>
              </>
            ) : (
              <div className="muted">contained</div>
            )}
          </article>
        );
      })}
    </div>
  );
}

function Architecture() {
  const boxes = [
    ["Your files", "BloodHound CE,", "SharpHound, OpenGraph"],
    ["Rio", "ingest and", "cost cards"],
    ["Moscow", "prune, paths,", "min cuts"],
    ["The Professor", "exact MIP, double", "oracle, robust mode"],
    ["Lisbon · Denver", "tickets, vetoes,", "detections, exports"],
  ];
  return (
    <svg className="arch" viewBox="0 0 900 120" role="img" aria-label="Files flow through Rio, Moscow, the solver, then Lisbon and Denver">
      {boxes.map(([t, s1, s2], i) => (
        <g key={t} transform={`translate(${i * 180 + 6},14)`}>
          <rect width="160" height="84" rx="4" />
          <text x="80" y="30" textAnchor="middle" className="t">{t}</text>
          <text x="80" y="52" textAnchor="middle" className="s">{s1}</text>
          <text x="80" y="68" textAnchor="middle" className="s">{s2}</text>
          {i < boxes.length - 1 && <path d="M162 36 L176 36 M170 30 L176 36 L170 42" className="arrow" />}
        </g>
      ))}
    </svg>
  );
}

export function Site() {
  const engine = useMemo(() => new Engine(), []);
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [plan, setPlan] = useState<PlanOut | null>(null);
  const [first, setFirst] = useState<PlanOut | null>(null);
  const [endgame, setEndgame] = useState<EndgameData | null>(null);
  const [bench, setBench] = useState<BenchData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const graph = useMemo(() => (snap ? toGraph(snap) : null), [snap]);

  useEffect(() => {
    load<Snapshot>("royal-mint.json").then(setSnap).catch((e: unknown) => setError(String(e)));
    load<EndgameData>("endgame.json").then(setEndgame).catch((e: unknown) => setError(String(e)));
    load<BenchData>("bench.json").then(setBench).catch((e: unknown) => setError(String(e)));
    engine
      .init()
      .then((s) => {
        setPlan(s.plan);
        setFirst(s.plan);
      })
      .catch((e: unknown) => setError(String(e)));
  }, [engine]);

  return (
    <div className="site">
      <Hero />

      <section id="play">
        <h2>Play it</h2>
        <p className="lede">
          Royal Mint, a small synthetic domain. Click a step (or an edge) to cut it and watch every
          attacker re-plan. This runs the planner's re-planning code in your browser with Pyodide.
          Nothing leaves the page.
        </p>
        {graph && plan && snap ? (
          <Play engine={engine} graph={graph} personas={snap.personas} plan={plan} onPlan={setPlan} />
        ) : (
          <div className="loading-box">{error ?? "Starting Python in your browser…"}</div>
        )}
        {snap && (
          <p className="source">
            Royal Mint, seed {snap.seed}, cost cards v{snap.card_set.version} ({snap.card_set.hash.slice(0, 8)}).
            {engine.version && ` Pyodide ${engine.version}.`} The same engine is checked step by step against
            the server in CI.
          </p>
        )}
      </section>

      <section>
        <h2>Meet the crew</h2>
        <div className="crew">
          {CREW.map((c, i) => (
            <motion.article
              key={c.name}
              className="member"
              initial={{ y: 8 }}
              animate={{ y: 0 }}
              transition={{ delay: i * 0.06 }}
            >
              <div className={`icon ${c.icon}`} aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <h3>{c.name}</h3>
              <p>{c.job}</p>
            </motion.article>
          ))}
        </div>
      </section>

      <section>
        <h2>Three attackers</h2>
        <p className="lede">
          Same graph, three ways in. Tokyo is fast and loud, Berlin patient and quiet, Palermo happy
          with long chains. Each one weighs effort, noise and risk differently, so each has its own
          cheapest route. A plan has to hold against all three.
        </p>
        {snap && first ? <Attackers snap={snap} plan={first} /> : <div className="loading-box">Loading…</div>}
      </section>

      <section>
        <h2>The Endgame</h2>
        <p className="lede">
          Give the planner a budget in admin-hours and it picks the fixes. Today's objective,
          Harden, maximizes the attackers' cheapest route cost to Tier Zero, so at mid budgets
          routes get costlier long before principals are cut off. At full budget every principal is
          cut off. Robust mode resamples every cost card and keeps the fixes that stay good. A
          swapped fix turns amber. Veto a fix and it re-solves with that edge locked. This is the
          large hybrid scenario: an AD domain synced to Entra ID.
        </p>
        {endgame ? <EndgameDemo data={endgame} /> : <div className="loading-box">Loading…</div>}
      </section>

      <section>
        <h2>Under the hood</h2>
        <p className="lede">
          Budgeted shortest-path interdiction (Israeli &amp; Wood, 2002), in the line of the University
          of Adelaide's Active Directory hardening work (AAAI 2022 and 2023, AsiaCCS 2023, IJCAI 2024,
          2025). The math is theirs. This is a tool built on it.
        </p>
        <pre className="formula">
{`max   Σ_p π_p · min   Σ_a (c_a^p + d_a · x_a) · y_a
x∈X              y∈Y_p

X = { x ∈ {0,1}^A : Σ_a r_a x_a ≤ B,  x_a = 0 if vetoed or not removable }
d_a = removal: effectively ∞ · detection: noise uplift × persona noise weight`}
        </pre>
        <Architecture />
        {bench ? <BenchChart data={bench} /> : null}
        <p className="source ci">
          <a href={`${REPO}/actions/workflows/ci.yml`}>
            <img src={`${REPO}/actions/workflows/ci.yml/badge.svg`} alt="CI" height={20} />
          </a>{" "}
          Every push runs lint, <code>mypy --strict</code>, the test suite with the CPython
          conformance check, small-graph solver checks, and this engine under Pyodide.
        </p>
      </section>

      <section className="safety">
        <h2>Plans. Never executes.</h2>
        <p>
          The Professor reads files and writes plans. It never authenticates to, connects to, scans or
          runs anything on a directory, tenant or host. It handles no credentials and makes no network
          calls, and every plan is reproducible from its inputs and seed. Everything on this page is
          synthetic.
        </p>
        <p>
          <a href={`${REPO}/blob/main/docs/threat-model.md`}>Read the threat model</a>
        </p>
      </section>

      <footer>
        <a href={REPO}>GitHub</a>
        <span className="muted">Also by the author:</span>
        <a href="https://github.com/danielguillaumont/jackal">Jackal</a>
        <a href="https://github.com/danielguillaumont/daredevil">Daredevil</a>
        <a href="https://github.com/danielguillaumont/adjudicator">Adjudicator</a>
      </footer>
    </div>
  );
}
