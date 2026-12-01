// Types of the recorded data the site shows (written by scripts/site_data.py from real runs).
import type { GraphOut, SolveOut } from "../api";

export interface SnapshotPersona {
  key: string;
  name: string;
  summary: string;
}
export interface Snapshot {
  scenario: string;
  seed: number;
  card_set: { version: string; hash: string };
  personas: SnapshotPersona[];
  nodes: GraphOut["nodes"];
  edges: { id: string; kind: string; src: string; dst: string; interdictable: boolean; removal_cost: number }[];
}
export interface EndgameData {
  scenario: string;
  title: string;
  seed: number;
  card_set: { version: string; hash: string };
  personas: { key: string; name: string }[];
  full_containment_cost: number;
  demo_budget: number;
  robust_samples: number;
  /** Robust solves are recorded every robust_step h, at demo_budget and at full containment. */
  robust_step: number;
  runs: { budget: number; nominal: SolveOut; robust: SolveOut | null }[];
  vetoes: { edge_id: string; plan: SolveOut }[];
}
export interface BenchRow {
  case: string;
  nodes: number;
  edges: number;
  budget: number;
  budget_fraction: number;
  solver: string;
  objective: number;
  gap: number | null;
  optimal: boolean;
  runtime_s: number;
}
export interface BenchData {
  environment: Record<string, unknown>;
  rows: BenchRow[];
}

export const dataUrl = (name: string): string => `${import.meta.env.BASE_URL}data/${name}`;

export async function load<T>(name: string): Promise<T> {
  const res = await fetch(dataUrl(name));
  if (!res.ok) throw new Error(`${name}: ${res.status}`);
  return (await res.json()) as T;
}

/** The snapshot as the Heist Board's graph shape, so GraphView can draw it. */
export function toGraph(s: Snapshot): GraphOut {
  return {
    nodes: s.nodes,
    edges: s.edges.map((e) => ({
      id: e.id,
      kind: e.kind,
      src: e.src,
      dst: e.dst,
      removable: e.interdictable,
      locked: false,
      detectable: false,
      removal_cost: e.removal_cost,
      cost: { effort: 0, noise: 0, risk: 0 },
    })),
  };
}
