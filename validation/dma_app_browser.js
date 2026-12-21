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
  const code = `import os
from vitrifit_dma import synthetic
d = synthetic.ramp(step=1.0, tm=118, er=12, peaks=((128, 0.8, 10),), base=0.02, noise=0.002, seed=9)
open(r'${path.join(OUT, 'film_X.txt')}', 'w', encoding='cp1252').write(synthetic.to_csv(d, delimiter=';', decimal=',', preamble=['Instrument;DMA (synthetic)', 'Sample;Film X', 'Mode;Tension', '']))
for i, e in enumerate((50, 48, 53), 1):
    t = synthetic.tensile(e_mpa=e, kink_strain=0.04, hardening_mpa=5, strain_break=1.5)
    open(os.path.join(r'${OUT}', f'film_X{i}_tensile.txt'), 'w', encoding='cp1252').write(synthetic.tensile_to_csv(t, columns='full', width_mm=5, thickness_mm=0.5, gauge_mm=20, delimiter=';', decimal=',', preamble=['Instrument;UTM (synthetic)', f'Specimen;Film X-{i}', '']))`;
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
    // 5b. Tensile: force/displacement file with geometry, E window, break point, figures
    await p.click('[data-tab=tensile]'); await p.waitForTimeout(400);
    check('tensile tab empty state', await p.isVisible('text=No tensile tests yet'));
    const tfiles = [1, 2, 3].map(i => path.join(OUT, `film_X${i}_tensile.txt`));
    await p.click('text=Import files…'); await p.setInputFiles('#importFile', tfiles); await p.waitForTimeout(900);
    check('tensile mapping suggested (force, length, strain)', await p.inputValue('select[data-role=force]') === '1' && await p.inputValue('select[data-role=length]') === '2' && await p.inputValue('select[data-role=strain]') === '5', await p.inputValue('select[data-role=length]'));
    await p.selectOption('#srcStress', 'force'); await p.selectOption('#srcStrain', 'length');
    for (let i = 1; i <= 3; i++) {
      await p.fill(`input[aria-label="width_mm ${i}"]`, '5'); await p.fill(`input[aria-label="thickness_mm ${i}"]`, '0.5');
      const l0 = p.locator(`input[aria-label="gauge_length_mm ${i}"]`); await l0.fill('20'); await l0.blur();
    }
    await p.fill('#importMaterial', 'Film X');
    await shot('10_tensile_import');
    await p.click('#importConfirm'); await p.waitForTimeout(1500);
    check('tensile import ok (3 specimens)', (await status()).includes('imported') && (await p.$$('#explorer .dataset')).length === 3, await status());
    check('material Film X created at import', (await p.innerText('#explorer')).includes('Film X (n=3)'), await p.innerText('#explorer'));
    await p.click('#explorer .dataset:has-text("film_X1_tensile")'); await p.waitForTimeout(500);
    await p.click('text=Initial region'); await p.waitForTimeout(300);
    const tpix = async pts => p.evaluate(async q => { const {dataToImagePoint} = await import('/vendor/kpa_plot_geometry.mjs'); const m = document.querySelector('#tchart')._model; return q.map(([x, y]) => dataToImagePoint({x, y: y ?? m.Y.min + (m.Y.max - m.Y.min) * 0.5}, m.box, m.X, m.Y)); }, pts);
    const tb = await (await p.$('#tchart')).boundingBox();
    let q = await tpix([[0.005], [0.03]]);
    await p.mouse.move(tb.x + q[0].x, tb.y + q[0].y); await p.mouse.down(); await p.mouse.move(tb.x + q[1].x, tb.y + q[1].y, {steps: 6}); await p.mouse.up(); await p.waitForTimeout(250);
    await p.click('#tConfirmBtn'); await p.waitForTimeout(700);
    const trows = () => p.$$eval('.ref-table tbody tr', r => r.map(x => x.innerText.replace(/\s+/g, ' ').trim()));
    check('E = 50 MPa from the dragged window', (await trows()).some(x => x.startsWith('E (MPa) 50 ') || x === 'E (MPa) 50'), JSON.stringify(await trows()));
    await p.click('button:has-text("Reset view")'); await p.selectOption('#tMethodSelect', 'break'); await p.waitForTimeout(200);
    q = await tpix([[1.5, 9.3]]);
    await p.mouse.click(tb.x + q[0].x, tb.y + q[0].y); await p.waitForTimeout(300);
    await shot('11_tensile_break_proposed');
    await p.click('#tConfirmBtn'); await p.waitForTimeout(700);
    const tr2 = await trows();
    check('break at εb = 150 %, σmax 9.3 MPa, toughness 8.289 MJ/m³', ['εb (%) 150 ', 'σmax (MPa) 9.3 ', 'Toughness (MJ/m³) 8.289 '].every(k => tr2.some(x => x.startsWith(k))), JSON.stringify(tr2));
    await shot('12_tensile_results');
    await p.click('[data-tab=figure]'); await p.waitForTimeout(2500); await shot('13_tensile_figure_T1');
    for (const k of ['SVG', 'PNG']) {
      const [d] = await Promise.all([p.waitForEvent('download'), p.click(`.export-row button:has-text("${k}")`)]);
      const f = path.join(OUT, d.suggestedFilename()); await d.saveAs(f);
      check('tensile export ' + k, d.suggestedFilename().startsWith('tensile_T1') && fs.statSync(f).size > 500, d.suggestedFilename());
    }
    const tensileRows = tr2;
    const [d2] = await Promise.all([p.waitForEvent('download'), p.click('#saveBtn')]);
    await d2.saveAs(proj);
    // 6. New project, reopen saved project -> identical results
    await p.click('#newBtn'); await p.click('#modalFoot button:has-text("New project")'); await p.waitForTimeout(500);
    await p.setInputFiles('#openFile', proj); await p.waitForTimeout(1500);
    await p.click('[data-tab=dma]'); await p.waitForTimeout(500);
    check('reopened project recomputes the same results', JSON.stringify(await rows()) === JSON.stringify(r), JSON.stringify(await rows()));
    await p.click('[data-tab=tensile]'); await p.waitForTimeout(500);
    check('reopened project keeps tensile results', JSON.stringify(await trows()) === JSON.stringify(tensileRows), JSON.stringify(await trows()));
    await p.click('[data-tab=dma]'); await p.waitForTimeout(300);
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
    await p.click('[data-tab=tensile]'); await p.waitForTimeout(500);
    await p.click('label.visibility:has-text("Calculate mean") input'); await p.waitForTimeout(600);
    check('tensile Film A mean ± SD', (await trows())[0].includes('(n=3)'), (await trows())[0]);
    check('representatives proposed', (await p.innerText('#explorer')).includes('Film A (n=3) · ★ Film A-1 (proposed)'), await p.innerText('#explorer'));
    await shot('14_tensile_demo_groups');
    await p.click('button:has-text("Materials…")'); await p.waitForTimeout(400);
    check('Materials dialog ranks specimens', (await p.$$('.score-table')).length === 2 && (await p.$$('option:has-text("Proposed: Film A-1")')).length === 1);
    await shot('16_tensile_materials');
    await p.selectOption('select[aria-label="Representative of Film A"]', 'Film A-2');
    await p.click('button:has-text("Save materials")'); await p.waitForTimeout(800);
    check('user overrides the representative', (await p.innerText('#explorer')).includes('★ Film A-2') && !(await p.innerText('#explorer')).includes('Film A-2 (proposed)'), await p.innerText('#explorer'));
    await p.click('[data-tab=figure]'); await p.waitForTimeout(800);
    await p.selectOption('.figure-panel select >> nth=0', 'T2'); await p.waitForTimeout(2500); await shot('15_tensile_figure_T2');
    for (const t of ['T3', 'T4']) {
      await p.selectOption('.figure-panel select >> nth=0', t); await p.waitForTimeout(2500); await shot('17_tensile_figure_' + t);
      check(`${t} preview without preflight FAIL`, (await p.$$eval('.checks .chip.FAIL', x => x.length)) === 0 && (await status()).includes('Preview updated'), await status());
      const [d] = await Promise.all([p.waitForEvent('download'), p.click('.export-row button:has-text("PNG")')]);
      const f = path.join(OUT, d.suggestedFilename()); await d.saveAs(f);
      check(`tensile export ${t}`, d.suggestedFilename().startsWith('tensile_' + t) && fs.statSync(f).size > 500, d.suggestedFilename());
    }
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
