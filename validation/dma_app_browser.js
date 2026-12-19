// End-to-end browser check of the VitriFit DMA app (synthetic data only).
// Usage (repository root):  node validation/dma_app_browser.js [output_dir]
// Needs Node with the `playwright` package and a Chromium it can launch.
const {spawn} = require('child_process');
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const {chromium} = require('playwright');

const ROOT = path.resolve(__dirname, '..');
const OUT = path.resolve(process.argv[2] || path.join(ROOT, 'validation', 'dma_browser_output'));
const PORT = 8791;
const PY = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');

function makeInput() {
  const code = `from vitrifit_dma import synthetic
d = synthetic.ramp(step=1.0, tm=118, er=12, peaks=((128, 0.8, 10),), base=0.02, noise=0.002, seed=9)
open(r'${path.join(OUT, 'film_X.txt')}', 'w', encoding='cp1252').write(synthetic.to_csv(d, delimiter=';', decimal=',', preamble=['Instrument;DMA (synthetic)', 'Sample;Film X', 'Mode;Tension', '']))`;
  require('child_process').execFileSync(PY, ['-c', code], {cwd: ROOT});
}

(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  makeInput();
  const srv = spawn(PY, ['-m', 'vitrifit_dma', '--no-browser', '--port', String(PORT)], {cwd: ROOT, stdio: 'ignore'});
  await new Promise(r => setTimeout(r, 1500));
  const browser = await chromium.launch();
  const results = [];
  const check = (name, ok, detail = '') => { results.push({name, ok: !!ok, detail}); if (!ok) console.error('FAIL', name, detail); };
  try {
    const ctx = await browser.newContext({viewport: {width: 1366, height: 768}, acceptDownloads: true});
    const p = await ctx.newPage();
    const errors = [];
    p.on('pageerror', e => errors.push(e.message));
    p.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
    const status = () => p.textContent('#status');
    const rows = () => p.$$eval('.ref-table tbody tr', r => r.map(x => x.innerText.replace(/\s+/g, ' ').trim()));
    const shot = name => p.screenshot({path: path.join(OUT, name + '.png')});
    const dragT = async (t1, t2) => {
      const q = await p.evaluate(async ([a, b]) => { const {dataToImagePoint} = await import('/vendor/kpa_plot_geometry.mjs'); const m = document.querySelector('#chart')._model; return [a, b].map(t => dataToImagePoint({x: t, y: m.Y.min * 2}, m.box, m.X, m.Y)); }, [t1, t2]);
      const bb = await (await p.$('#chart')).boundingBox();
      await p.mouse.move(bb.x + q[0].x, bb.y + q[0].y - 30); await p.mouse.down();
      await p.mouse.move(bb.x + q[1].x, bb.y + q[1].y - 30, {steps: 6}); await p.mouse.up(); await p.waitForTimeout(250);
    };

    await p.goto(`http://127.0.0.1:${PORT}/`); await p.waitForTimeout(500);
    check('empty state offers import and demo', await p.isVisible('text=Import files…') && await p.isVisible('text=Load synthetic demo'));
    // 1. Import an instrument-style export (preamble, semicolon, decimal comma, cp1252)
    await p.click('text=Import files…'); await p.setInputFiles('#importFile', path.join(OUT, 'film_X.txt')); await p.waitForTimeout(800);
    check('import suggestions', await p.inputValue('.import-grid select >> nth=1') === ';' && await p.inputValue('.import-grid select >> nth=2') === ',');
    await shot('01_import_dialog');
    await p.click('#importConfirm'); await p.waitForTimeout(900);
    check('import ok', (await status()).includes('imported'), await status());
    // 2. Click the tan δ candidate, confirm -> Tα
    await p.click('button:has-text("Inspect")');
    const pt = await p.evaluate(async () => { const {dataToImagePoint} = await import('/vendor/kpa_plot_geometry.mjs'); const m = document.querySelector('#chart')._model; const c = m.tr.candidates[0]; const q = dataToImagePoint({x: c.temperature_c, y: c.tan_delta}, m.box, m.X, m.Y2); return {x: q.x, y: q.y - 9}; });
    const box = await (await p.$('#chart')).boundingBox();
    await p.mouse.click(box.x + pt.x, box.y + pt.y); await p.waitForTimeout(300);
    await shot('02_candidate_proposed');
    await p.click('#confirmBtn'); await p.waitForTimeout(700);
    check('Tα from candidate = 128 °C', (await rows()).includes('Tα (°C) 128'), JSON.stringify(await rows()));
    // 3. Onset in two steps, rubbery plateau, density
    await p.selectOption('#methodSelect', 'onset');
    await dragT(40, 90); await p.click('#confirmBtn'); await p.waitForTimeout(300);
    await dragT(112, 122); await p.click('#confirmBtn'); await p.waitForTimeout(700);
    await p.selectOption('#methodSelect', 'rubbery'); await dragT(165, 195); await p.click('#confirmBtn'); await p.waitForTimeout(700);
    await p.click('#settingsBtn'); await p.waitForTimeout(300);
    const rho = p.locator('label:has-text("Density") input'); await rho.fill('1.15'); await rho.blur(); await p.waitForTimeout(700);
    await shot('03_dma_settings');
    await p.click('#settingsBtn');
    const r = await rows();
    check('onset, rubbery E′, ν and Mc reported', ['E′ onset', 'E′ rubbery', 'ν', 'Mc'].every(k => r.some(x => x.startsWith(k))), JSON.stringify(r));
    // 4. Kelvin display changes display only
    await p.selectOption('#tempUnit', 'K'); await p.waitForTimeout(300);
    check('Tα shown as 401.1 K', (await rows()).includes('Tα (K) 401.1'));
    check('FWHM is a difference (unchanged in K)', (await rows()).some(x => x.startsWith('FWHM Tα (K) 16.99')));
    await shot('04_kelvin');
    await p.selectOption('#tempUnit', '°C');
    // 5. Save project, figure exports
    const [d1] = await Promise.all([p.waitForEvent('download'), p.click('#saveBtn')]);
    const proj = path.join(OUT, d1.suggestedFilename()); await d1.saveAs(proj);
    await p.click('[data-tab=figure]'); await p.waitForTimeout(2500);
    await shot('05_figure');
    for (const k of ['SVG', 'PDF', 'TIFF', 'PNG', 'Data CSV']) {
      const [d] = await Promise.all([p.waitForEvent('download'), p.click(`.export-row button:has-text("${k}")`)]);
      const f = path.join(OUT, d.suggestedFilename()); await d.saveAs(f);
      check('export ' + k, fs.statSync(f).size > 500, d.suggestedFilename());
    }
    await p.click('summary:has-text("Advanced settings")');
    const fsz = p.locator('label:has-text("Font size") input'); await fsz.fill('4'); await fsz.blur(); await p.waitForTimeout(2500);
    check('4 pt text fails preflight (warning only)', await p.$$eval('.checks .chip.FAIL', x => x.length) >= 1);
    await fsz.fill('8'); await fsz.blur(); await p.waitForTimeout(1500);
    // 6. New project, reopen saved project -> identical results
    await p.click('#newBtn'); await p.click('#modalFoot button:has-text("New project")'); await p.waitForTimeout(500);
    await p.setInputFiles('#openFile', proj); await p.waitForTimeout(1500);
    await p.click('[data-tab=dma]'); await p.waitForTimeout(500);
    check('reopened project recomputes the same results', JSON.stringify(await rows()) === JSON.stringify(r), JSON.stringify(await rows()));
    // 7. Demo: replicate averaging is opt-in
    await p.click('#newBtn'); await p.click('#modalFoot button:has-text("New project")'); await p.waitForTimeout(400);
    await p.click('text=Load synthetic demo'); await p.waitForTimeout(800);
    check('no group column before opt-in', (await p.$$('.ref-table th.group')).length === 0);
    await p.click('label.visibility:has-text("Calculate mean") input'); await p.waitForTimeout(600);
    check('Film A mean ± SD', (await rows())[0].includes('105.3 ± 1.5 (n=3)'), (await rows())[0]);
    check('Blend B has two Tα', (await rows()).some(x => x.startsWith('Tα1')) && (await rows()).some(x => x.startsWith('Tα2')));
    await shot('06_demo_groups');
    await p.click('[data-tab=figure]'); await p.waitForTimeout(800);
    await p.selectOption('.figure-panel select >> nth=0', 'F4'); await p.waitForTimeout(2500); await shot('07_figure_F4');
    await p.click('[data-tab=data]'); await p.waitForTimeout(300); await shot('08_workbook');
    await p.click('[data-tab=dma]');
    for (const [w, h] of [[1920, 1080], [685, 499]]) {
      await p.setViewportSize({width: w, height: h}); await p.waitForTimeout(600); await shot(`09_dma_${w}x${h}`);
      const cb = await (await p.$('#chart')).boundingBox();
      check(`graph visible at ${w}×${h}`, cb && cb.height >= 90 && cb.width >= 300, JSON.stringify(cb));
    }
    check('no browser errors', errors.length === 0, errors.join(' | '));
  } finally {
    await browser.close();
    srv.kill();
  }
  const failed = results.filter(r => !r.ok);
  fs.writeFileSync(path.join(OUT, 'results.json'), JSON.stringify({results, failed: failed.length}, null, 1));
  console.log(`${results.length - failed.length}/${results.length} checks passed · screenshots in ${OUT}`);
  assert.strictEqual(failed.length, 0);
})().catch(e => { console.error(e); process.exit(1); });
