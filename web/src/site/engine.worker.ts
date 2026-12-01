// Runs the heist engine (heist_engine.py) in Pyodide, off the main thread.
import engineSource from "./heist_engine.py?raw";

interface PyodideLike {
  FS: { writeFile(path: string, data: string): void };
  globals: { set(name: string, value: unknown): void };
  runPython(code: string): unknown;
  version: string;
}

type Request = { id: number; op: "init" } | { id: number; op: "fix"; edge: string } | { id: number; op: "undo" };

let py: PyodideLike | null = null;

async function init(): Promise<unknown> {
  const indexURL = import.meta.env.DEV
    ? new URL("/node_modules/pyodide/", self.location.origin).href
    : new URL("../pyodide/", import.meta.url).href;
  const mod = (await import(/* @vite-ignore */ `${indexURL}pyodide.mjs`)) as {
    loadPyodide(opts: { indexURL: string }): Promise<PyodideLike>;
  };
  py = await mod.loadPyodide({ indexURL });
  const dataURL = import.meta.env.DEV
    ? new URL("/data/royal-mint.json", self.location.origin)
    : new URL("../data/royal-mint.json", import.meta.url);
  const snapshot = await (await fetch(dataURL)).text();
  py.FS.writeFile("/home/pyodide/heist_engine.py", engineSource);
  py.globals.set("SNAPSHOT", snapshot);
  py.runPython(
    "import sys, json\nsys.path.insert(0, '/home/pyodide')\nimport heist_engine\nHEIST = heist_engine.load(SNAPSHOT)",
  );
  return JSON.parse(String(py.runPython("json.dumps({'plan': HEIST.plan(), 'events': []})")));
}

function call(code: string): unknown {
  if (!py) throw new Error("engine not started");
  return JSON.parse(String(py.runPython(code)));
}

self.onmessage = async (ev: MessageEvent<Request>) => {
  const req = ev.data;
  try {
    let result: unknown;
    if (req.op === "init") result = await init();
    else if (req.op === "fix") {
      py!.globals.set("EDGE", req.edge);
      result = call("json.dumps({'events': HEIST.fix(EDGE), 'plan': HEIST.plan()})");
    } else result = call("HEIST.undo()\njson.dumps({'events': [], 'plan': HEIST.plan()})");
    self.postMessage({ id: req.id, ok: true, result, version: py?.version });
  } catch (e) {
    self.postMessage({ id: req.id, ok: false, error: String(e) });
  }
};
