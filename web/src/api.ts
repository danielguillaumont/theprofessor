// Typed client for The Professor's local API. Same-origin only; no third-party calls.

export interface Persona {
  key: string;
  name: string;
  summary: string;
  prior: number;
  weights: Record<string, number>;
  rationale: Record<string, string>;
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
