// Pictures of every Village Critter (first frame, normal and shiny) as transparent PNGs, size px square.
const { chromium } = require('playwright');
const src = process.argv[2], out = process.argv[3], size = +process.argv[4];
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: size, height: size }, deviceScaleFactor: 1 });
  await page.setContent(`<html><head><style>html,body{margin:0;background:transparent}
    .cc-art svg{width:${size}px;height:${size}px;display:block} *{animation-play-state:paused !important;animation-delay:0s !important}</style></head><body><div id=h class=cc-art></div></body></html>`);
  await page.addScriptTag({ path: src });
  await page.evaluate(() => { const s = document.createElement('style'); s.textContent = window.THSV_CRITTERS.css; document.head.prepend(s); });
  const keys = await page.evaluate(() => Object.keys(window.THSV_CRITTERS.svgs));
  for (const key of keys) for (const shiny of [false, true]) {
    await page.evaluate(([k, sh]) => { const h = document.getElementById('h'); h.className = 'cc-art' + (sh ? ' shiny' : ''); h.innerHTML = window.THSV_CRITTERS.svgs[k]; }, [key, shiny]);
    await page.screenshot({ path: `${out}/${key}${shiny ? '-glimmer' : ''}.png`, omitBackground: true, clip: { x: 0, y: 0, width: size, height: size } });
  }
  await browser.close();
  console.log(keys.length);
})();
