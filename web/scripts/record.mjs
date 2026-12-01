// Records a real Heist Board run on Royal Mint as an animated GIF (Phase 2 gate evidence).
// It drives the UI exactly as a user would: cut the first step of Tokyo's route, then keep
// cutting the active persona's first removable step until every persona is contained.
// Usage: node scripts/record.mjs <url> <out.gif> <log.json>
import { writeFileSync } from "node:fs";

import gifenc from "gifenc";
import { chromium } from "playwright";
import { PNG } from "pngjs";

const { GIFEncoder, quantize, applyPalette } = gifenc;
const [url = "http://127.0.0.1:8000/", out = "heist.gif", logPath = "heist-run.json"] =
  process.argv.slice(2);
const W = 1280;
const H = 720;
const FRAME_MS = 140;
const SCALE = 0.75; // 1280x720 -> 960x540 keeps the README GIF small

const shrink = (png) => {
  const w = Math.round(png.width * SCALE);
  const h = Math.round(png.height * SCALE);
  const outPx = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const sx = Math.min(png.width - 1, Math.floor(x / SCALE));
      const sy = Math.min(png.height - 1, Math.floor(y / SCALE));
      const si = (sy * png.width + sx) * 4;
      const di = (y * w + x) * 4;
      for (let c = 0; c < 4; c++) outPx[di + c] = png.data[si + c];
    }
  }
  return { data: outPx, width: w, height: h };
};

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: W, height: H } });
const initialPlan = page.waitForResponse(
  (r) => r.url().endsWith("/plan") && r.request().method() === "GET",
);
await page.goto(url);
const initial = await (await initialPlan).json();
await page.waitForSelector("[data-testid=codename]", { timeout: 30000 });
await page.waitForTimeout(2600);

const gif = GIFEncoder();
const grab = async (n) => {
  for (let i = 0; i < n; i++) {
    const png = shrink(PNG.sync.read(await page.screenshot()));
    const rgba = png.data;
    const palette = quantize(rgba, 64);
    gif.writeFrame(applyPalette(rgba, palette), png.width, png.height, {
      palette,
      delay: FRAME_MS,
    });
  }
};

const server = await (await page.request.get(url.replace(/\/$/, "") + "/api/health")).json();
const log = {
  url,
  server,
  initial: {
    exposure: initial.exposure,
    routes: initial.routes.map((r) => ({ persona: r.persona, codename: r.codename, cost: r.path?.cost })),
    containment: initial.containment,
  },
  steps: [],
};
await grab(8);
for (let step = 0; step < 12; step++) {
  const codename = await page.textContent("[data-testid=codename]");
  if (codename?.trim() === "Contained") {
    const tabs = page.locator(".personas button:not(.on)");
    let moved = false;
    for (let i = 0; i < (await tabs.count()); i++) {
      const sub = await tabs.nth(i).locator("small").textContent();
      if (sub?.trim() !== "Contained") {
        await tabs.nth(i).click();
        moved = true;
        break;
      }
    }
    if (!moved) break;
    await grab(6);
    continue;
  }
  const btn = page.locator(".steps li button.cut:not([disabled])").first();
  const row = await btn.locator("xpath=..").innerText();
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/fixes") && r.request().method() === "POST"),
    btn.click(),
  ]);
  const fix = await response.json();
  if (step === 0 && process.env.MIDFRAME) {
    await page.waitForTimeout(500);
    await page.screenshot({ path: process.env.MIDFRAME });
  }
  await grab(11);
  log.steps.push({
    cut: row.replace(/\s+/g, " ").replace(/ cut$/, ""),
    edge_id: fix.plan.fixes.at(-1),
    events: fix.events,
    exposure: fix.plan.exposure,
    exposure_before: fix.plan.exposure_before,
    cheapest: fix.plan.cheapest,
    containment: fix.plan.containment,
    shown: {
      exposure: await page.textContent("[data-testid=exposure]"),
      codename: await page.textContent("[data-testid=codename]"),
    },
  });
}
await grab(10);
gif.finish();
writeFileSync(out, gif.bytes());
writeFileSync(logPath, JSON.stringify(log, null, 2));
console.log(JSON.stringify(log, null, 2));
await browser.close();
