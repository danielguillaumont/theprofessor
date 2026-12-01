// Developer helper: open the Heist Board headless and save a screenshot.
// Usage: node scripts/snapshot.mjs <url> <out.png>
import { chromium } from "playwright";

const [url = "http://127.0.0.1:8000/", out = "snapshot.png"] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 860 } });
const logs = [];
page.on("console", (m) => logs.push(`${m.type()}: ${m.text()}`));
page.on("pageerror", (e) => logs.push(`pageerror: ${e.message}`));
await page.goto(url);
await page.waitForSelector("[data-testid=codename]", { timeout: 30000 });
await page.waitForTimeout(2500);
await page.screenshot({ path: out });
console.log(logs.join("\n"));
await browser.close();
