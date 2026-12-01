// BUILD_PLAN §8 conformance, Pyodide side: run the demo engine inside Pyodide (offline, from
// node_modules) on the Royal Mint snapshot and compare every step with the server's answers in
// tests/conformance/expected_royal_mint.json. pytest checks the same engine under CPython.
// Usage: node scripts/conformance.mjs   (exit 1 on any mismatch)
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "pyodide";

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const [engine, snapshot, expected] = await Promise.all([
  readFile(here("../src/site/heist_engine.py"), "utf8"),
  readFile(here("../site-public/data/royal-mint.json"), "utf8"),
  readFile(here("../../tests/conformance/expected_royal_mint.json"), "utf8"),
]);

const py = await loadPyodide({ indexURL: here("../node_modules/pyodide/") });
py.FS.writeFile("/home/pyodide/heist_engine.py", engine);
py.globals.set("SNAPSHOT", snapshot);
py.globals.set("EXPECTED", expected);
const report = py.runPython(`
import json, sys
sys.path.insert(0, "/home/pyodide")
import heist_engine
expected = json.loads(EXPECTED)
cases = expected["cases"]
got = heist_engine.run_sequences(SNAPSHOT, [[s["fix"] for s in c["steps"][1:]] for c in cases])
bad = []
steps = 0
for case, have_steps in zip(cases, got, strict=True):
    if len(have_steps) != len(case["steps"]):
        bad.append(f"{case['chase']}: {len(have_steps)} steps, expected {len(case['steps'])}")
        continue
    for want, have in zip(case["steps"], have_steps, strict=True):
        steps += 1
        if have["plan"] != want["plan"] or have["events"] != want["events"]:
            bad.append(f"{case['chase']} after {want['fix']}")
json.dumps({"python": sys.version.split()[0], "cases": len(cases), "steps": steps, "mismatches": bad})
`);
const r = JSON.parse(report);
console.log(`Pyodide ${py.version} (Python ${r.python}): ${r.cases} cases, ${r.steps} steps compared`);
if (r.mismatches.length) {
  console.error("MISMATCH:\n  " + r.mismatches.join("\n  "));
  process.exit(1);
}
console.log("conformance: Pyodide engine == server on every step");
