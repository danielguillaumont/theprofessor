// Typed client for The Professor's local API. Same-origin only; no third-party calls.

export interface Persona {
  key: string;
  name: string;
  summary: string;
  prior: number;
  weights: Record<string, number>;
  rationale: Record<string, string>;
}
export interface ScenarioOut {
  name: string;
  title: string;
  description: string;
  seed: number;
}
export interface Session {
  id: string;
  scenario: string;
  seed: number;
  card_set: { version: string; hash: string; fallback_kinds: string[] };
  personas_version: string;
}
export interface NodeOut {
  id: string;
  name: string;
  kind: string;
  tier_zero: boolean;
  principal: boolean;
  x: number;
  y: number;
}
export interface EdgeOut {
  id: string;
  kind: string;
  src: string;
  dst: string;
  removable: boolean;
  locked: boolean;
  detectable: boolean;
  removal_cost: number;
  cost: { effort: number; noise: number; risk: number };
}
export interface GraphOut {
  nodes: NodeOut[];
  edges: EdgeOut[];
}
export interface PathOut {
  edges: string[];
  nodes: string[];
  cost: number;
}
export interface RouteOut {
  persona: string;
  codename: string;
  contained: boolean;
  path: PathOut | null;
}
export interface PlanOut {
  fixes: string[];
  routes: RouteOut[];
  containment: { feasible: boolean; edges: string[]; cost: number | null };
  exposure: number;
  exposure_before: number;
  cheapest: Record<string, number | null>;
}
export interface EventOut {
  persona: string;
  rerouted: boolean;
  previous: string;
  current: string;
}
export interface FixOut {
  events: EventOut[];
  plan: PlanOut;
}
export interface CardOut {
  edge_kind: string;
  card_version: number;
  effort: number[];
  noise: number[];
  reliability: number[];
  removal_cost: number;
  removable: boolean;
  detectable: boolean;
  rationale: string;
  sources: { title: string; url: string }[];
  is_default: boolean;
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(String(detail.detail ?? res.statusText));
  }
  return (await res.json()) as T;
}

export const api = {
  personas: () => call<Persona[]>("GET", "/api/personas"),
  scenarios: () => call<ScenarioOut[]>("GET", "/api/scenarios"),
  createSession: (scenario: string, seed?: number) =>
    call<Session>("POST", "/api/sessions", { scenario, seed: seed ?? null }),
  graph: (sid: string) => call<GraphOut>("GET", `/api/sessions/${sid}/graph`),
  plan: (sid: string) => call<PlanOut>("GET", `/api/sessions/${sid}/plan`),
  fix: (sid: string, edgeId: string) =>
    call<FixOut>("POST", `/api/sessions/${sid}/fixes`, { edge_id: edgeId }),
  undo: (sid: string) => call<PlanOut>("DELETE", `/api/sessions/${sid}/fixes/last`),
  card: (sid: string, kind: string) =>
    call<CardOut>("GET", `/api/sessions/${sid}/cards/${encodeURIComponent(kind)}`),
};

export interface VetoIn {
  edge_id: string;
  reason: string;
}
export interface TicketOut {
  key: string;
  status: "planned" | "vetoed";
  action: "remove" | "detect" | "keep";
  title: string;
  edge_id: string;
  edge_kind: string;
  src: string;
  dst: string;
  cost: number | null;
  owner: string;
  owner_label: string;
  reason: string;
  rule: string | null;
  arturo: string;
}
export interface SolveOut {
  budget: number;
  spend: number;
  solver: string;
  optimal: boolean;
  objective: number;
  fixes: PlannedFix[];
  exposure_before: number;
  exposure_after: number;
  cheapest_before: Record<string, number | null>;
  cheapest_after: Record<string, number | null>;
  tickets: TicketOut[];
  robust: RobustOut | null;
}
export interface PlannedFix {
  edge_id: string;
  action: string;
  cost: number;
}
export interface RobustOut {
  samples: number;
  seed: number;
  swapped: boolean;
  stability: Record<string, number>;
  nominal_fixes: PlannedFix[];
  nominal_stability: Record<string, number>;
  mean_value: number;
  worst_value: number;
  nominal_mean_value: number;
  nominal_worst_value: number;
}

export const ROBUST_SAMPLES = 32;

export const solve = (sid: string, budget: number, vetoes: VetoIn[], robust = false) =>
  call<SolveOut>("POST", `/api/sessions/${sid}/solve`, {
    budget,
    solver: "exact",
    vetoes,
    robust,
    samples: ROBUST_SAMPLES,
  });
