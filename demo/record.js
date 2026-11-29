// Records the live monitor while the agent runs, for the demo video.
// usage: node demo/record.js <outdir> <doneFile> <maxSeconds> [clickStopAtSeconds]
// Records until <doneFile> exists (the agent run finished) or maxSeconds pass.
// With clickStopAtSeconds, clicks the monitor's STOP button at that moment (kill-switch demo).
// Env: MONITOR_URL (default http://127.0.0.1:8788, add ?theme=<name> to pick a theme),
//      VIEWPORT (default 1280x720), STOP_SELECTOR (overrides the Stop button search).
const { chromium } = require('playwright');
const fs = require('fs');

// Every theme has one unmistakable Stop control; find it whatever the theme calls it.
async function findStop(page) {
  const candidates = [process.env.STOP_SELECTOR, '#stop', '[data-action="stop"]', '[data-role="stop"]',
    'button.stop', 'button:has-text("Stop")', '[role="button"]:has-text("Stop")'].filter(Boolean);
  for (const sel of candidates) {
    const loc = page.locator(sel);
    const n = await loc.count().catch(() => 0);
    for (let i = 0; i < n; i++) {
      const one = loc.nth(i);
      if (await one.isVisible().catch(() => false)) return one;
    }
  }
  return null;
}

(async () => {
  const [outdir, doneFile, maxSecs, stopAt] = process.argv.slice(2);
  const [w, h] = (process.env.VIEWPORT || '1280x720').split('x').map(Number);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    viewport: { width: w, height: h },
    recordVideo: { dir: outdir, size: { width: w, height: h } },
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  for (let i = 0; i < 120; i++) {
    try { await page.goto(process.env.MONITOR_URL || 'http://127.0.0.1:8788', { timeout: 2000 }); break; }
    catch { await page.waitForTimeout(500); }
  }
  const t0 = Date.now();
  let clicked = false;
  while ((Date.now() - t0) / 1000 < Number(maxSecs)) {
    await page.waitForTimeout(500);
    const el = (Date.now() - t0) / 1000;
    if (stopAt && !clicked && el > Number(stopAt)) {
      const stop = await findStop(page);
      if (!stop) { console.log('NO STOP BUTTON FOUND'); clicked = true; continue; }
      await stop.hover(); await page.waitForTimeout(700);
      await stop.click(); clicked = true;
      console.log('clicked STOP at', el.toFixed(1), 's');
    }
    if (fs.existsSync(doneFile)) { await page.waitForTimeout(4000); break; }
  }
  await page.screenshot({ path: `${outdir}/final.png` });
  if (errors.length) console.log('PAGE ERRORS:', errors.join(' | '));
  await ctx.close();
  await browser.close();
})();
