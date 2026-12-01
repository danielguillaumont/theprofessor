// Public site build (BUILD_PLAN §9): static, relative paths for GitHub Pages, Pyodide self-hosted
// from node_modules so the page makes no third-party requests.
import { copyFileSync, mkdirSync, renameSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

const here = fileURLToPath(new URL(".", import.meta.url));

const PYODIDE_FILES = [
  "pyodide.mjs",
  "pyodide.asm.mjs",
  "pyodide.asm.wasm",
  "python_stdlib.zip",
  "pyodide-lock.json",
];

function copyPyodide(): Plugin {
  return {
    name: "site-output",
    apply: "build",
    closeBundle() {
      const out = resolve(here, "dist-site/pyodide");
      mkdirSync(out, { recursive: true });
      for (const f of PYODIDE_FILES) {
        copyFileSync(resolve(here, "node_modules/pyodide", f), resolve(out, f));
      }
      // GitHub Pages serves index.html; the dev entry is site.html so it sits beside the board.
      renameSync(resolve(here, "dist-site/site.html"), resolve(here, "dist-site/index.html"));
    },
  };
}

export default defineConfig({
  base: "./",
  plugins: [react(), copyPyodide()],
  publicDir: "site-public",
  build: {
    outDir: "dist-site",
    emptyOutDir: true,
    rollupOptions: { input: resolve(here, "site.html") },
  },
  worker: { format: "es" },
  server: { host: "127.0.0.1", port: 5174 },
});
