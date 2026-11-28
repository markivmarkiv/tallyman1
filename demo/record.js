// Records the live monitor while the agent runs, for the demo video.
// usage: node demo/record.js <outdir> <doneFile> <maxSeconds> [clickStopAtSeconds]
// Records until <doneFile> exists (the agent run finished) or maxSeconds pass.
// With clickStopAtSeconds, clicks the monitor's STOP button at that moment (kill-switch demo).
const { chromium } = require('playwright');
const fs = require('fs');

(async () => {
  const [outdir, doneFile, maxSecs, stopAt] = process.argv.slice(2);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    recordVideo: { dir: outdir, size: { width: 1280, height: 720 } },
  });
  const page = await ctx.newPage();
  for (let i = 0; i < 120; i++) {
    try { await page.goto('' + (process.env.MONITOR_URL || 'http://127.0.0.1:8788') + '', { timeout: 2000 }); break; }
    catch { await page.waitForTimeout(500); }
  }
  const t0 = Date.now();
  let clicked = false;
  while ((Date.now() - t0) / 1000 < Number(maxSecs)) {
    await page.waitForTimeout(500);
    const el = (Date.now() - t0) / 1000;
    if (stopAt && !clicked && el > Number(stopAt)) {
      await page.hover('#stop'); await page.waitForTimeout(700);
      await page.click('#stop'); clicked = true;
      console.log('clicked STOP at', el.toFixed(1), 's');
    }
    if (fs.existsSync(doneFile)) { await page.waitForTimeout(4000); break; }
  }
  await page.screenshot({ path: `${outdir}/final.png` });
  await ctx.close();
  await browser.close();
})();
