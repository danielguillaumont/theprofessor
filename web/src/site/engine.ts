// Main-thread client for the Pyodide engine worker.
import type { EventOut, PlanOut } from "../api";

export interface Step {
  plan: PlanOut;
  events: EventOut[];
}

export class Engine {
  private worker = new Worker(new URL("./engine.worker.ts", import.meta.url), { type: "module" });
  private next = 1;
  private pending = new Map<number, { resolve: (v: Step) => void; reject: (e: Error) => void }>();
  version = "";

  constructor() {
    this.worker.onmessage = (ev: MessageEvent<{ id: number; ok: boolean; result?: Step; error?: string; version?: string }>) => {
      const p = this.pending.get(ev.data.id);
      if (!p) return;
      this.pending.delete(ev.data.id);
      if (ev.data.version) this.version = ev.data.version;
      if (ev.data.ok && ev.data.result) p.resolve(ev.data.result);
      else p.reject(new Error(ev.data.error ?? "engine error"));
    };
  }

  private send(msg: Record<string, unknown>): Promise<Step> {
    const id = this.next++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ id, ...msg });
    });
  }

  init = () => this.send({ op: "init" });
  fix = (edge: string) => this.send({ op: "fix", edge });
  undo = () => this.send({ op: "undo" });
}
