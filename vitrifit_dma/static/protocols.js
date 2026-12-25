// VitriFit DMA — protocol workflows (isothermal hold, cycles, multifrequency, batch). All numbers come from
// the local Python engine (vitrifit_dma/protocols.py, Library DMA-PROTO-01). Every choice starts empty:
// nothing is selected, fitted or applied until the researcher chooses it. Plots are inspection views only;
// publication figures stay in the Figure tab / Figure Studio.
import {dataToImagePoint} from './vendor/kpa_plot_geometry.mjs';

const PS = {sub: 'hold', state: null, data: {}, traces: {},
  hold: {form: {}, result: null, dirty: false},
  cyc: {form: {entries: {}, refs: {}}, segments: {}, proposedThr: null, result: null, dirty: false, replace: null},
  mf: {form: {excluded: {}, points: {}, overrides: {}, studio: {}}, result: null, dirty: false},
  batch: {form: {kind: 'ramp', ids: {}, excluded: {}, overrides: {}}, result: null, dirty: false},
  saved: {open: null}};
const SUBS = [['hold', 'Isothermal hold'], ['cycles', 'Heating/cooling cycles'], ['multi', 'Multifrequency'],
  ['batch', 'Batch & replicates'], ['saved', 'Saved analyses']];
const COLORS = ['#2563eb', '#dc2626', '#059669', '#d97706', '#7c3aed', '#0891b2', '#be185d', '#4b5563'];
let C = null;   // context from app.js: helpers and the studio state

// ------------------------------------------------------------------ small helpers
const num = v => (v === '' || v === null || v === undefined) ? null : Number(v);
const list = v => String(v || '').split(/[;,\s]+/).filter(Boolean).map(Number);
const h = (tag, text, attrs = {}) => C.el(tag, {text, ...attrs});
const short = s => s ? s.slice(0, 12) : '—';
function input(obj, key, attrs = {}, onchange) {
  const i = C.el('input', {value: obj[key] ?? '', ...attrs});
  i.oninput = () => { obj[key] = i.value; if (onchange) onchange(); };
  return i;
}
function select(obj, key, options, attrs = {}, onchange) {
  const s = C.el('select', attrs);
  s.append(C.el('option', {value: '', text: '— choose —'}));
  for (const [v, l] of options) s.append(C.el('option', {value: v, text: l, selected: String(obj[key] ?? '') === String(v)}));
  s.onchange = () => { obj[key] = s.value; if (onchange) onchange(); };
  return s;
}
function tableOf(headers, rows, cls = 'data-table') {
  const t = C.el('table', {class: cls});
  t.append(C.el('thead', {}, [C.el('tr', {}, headers.map(x => C.el('th', {text: x})))]));
  const b = C.el('tbody'); rows.forEach(r => b.append(C.el('tr', {}, r.map(c => c instanceof Node ? C.el('td', {}, [c]) : C.el('td', {text: c ?? '—'}))))); t.append(b);
  return t;
}
const box = (title, kids, cls = 'proto-card') => C.el('section', {class: cls}, [h('h3', title), ...kids.filter(Boolean)]);
const notes = (items, cls = 'proto-warn') => items && items.length ? C.el('ul', {class: cls}, items.map(w => C.el('li', {text: w}))) : null;
const valid = (m, f = C.fmt) => m == null ? '—' : m.valid ? f(m.value) : `withheld: ${m.reason}`;
// The out-of-date banner is built with the result and only shown or hidden afterwards: marking a result stale
// must never rebuild the form, or the field being typed in loses focus and keeps only its first keystroke.
// A draft result remembers the source revision (protocol datasets, studio traces and recipes) it was computed from.
const setResult = (st, r, rev = r.sources_revision) => { st.result = r; st.dirty = false; st.dataChanged = false; st.rev = rev ?? null; };
const stale = (st, what) => { if (!st.result) return null;
  const why = st.dataChanged ? `The studio data or recipes changed since this ${what} was computed` : `Settings changed since this ${what} was computed`;
  const p = C.el('p', {class: 'proto-stale', role: 'alert', text: `${why}: the result below is out of date — preview again.`});
  p.hidden = !st.dirty; st.staleEl = p; return p; };
const markDirty = st => () => { if (!st.result || st.dirty) return; st.dirty = true;
  if (st.staleEl) st.staleEl.hidden = false;
  document.querySelectorAll('[data-needs-fresh]').forEach(b => { b.disabled = true; }); };
let rerender = () => {};

async function loadState() { PS.state = await C.api('protocols/state'); return PS.state; }
async function dataset(id) { if (!PS.data[id]) PS.data[id] = await C.api('protocols/dataset/' + encodeURIComponent(id)); return PS.data[id]; }
async function trace(id) { if (!PS.traces[id]) PS.traces[id] = await C.api('trace/' + encodeURIComponent(id)); return PS.traces[id]; }
function datasetOptions(filter = () => true) { return (PS.state?.datasets || []).filter(filter).map(d => [d.dataset_id, `${d.label} (${d.n_rows} rows, ${d.symbols.storage}/${d.symbols.loss})`]); }

// ------------------------------------------------------------------ inspection plot (canvas, display only)
function plot(series, {xlabel, ylabel, logY = false, points = false, line = null, w = 640, hgt = 260} = {}) {
  const cv = C.el('canvas', {width: w * 2, height: hgt * 2, class: 'proto-plot', role: 'img', 'aria-label': `${ylabel} versus ${xlabel}`});
  cv.style.width = w + 'px'; cv.style.height = hgt + 'px';
  const xs = [], ys = [];
  for (const s of series) s.x.forEach((x, i) => { const y = s.y[i]; if (x != null && y != null && Number.isFinite(x) && Number.isFinite(y) && (!logY || y > 0)) { xs.push(x); ys.push(y); } });
  const ctx = cv.getContext('2d'); ctx.scale(2, 2); ctx.font = '11px system-ui, sans-serif';
  if (!xs.length) { ctx.fillText('No measured points to show', 20, 30); return cv; }
  let [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  if (x0 === x1) { x0 -= 1; x1 += 1; }
  if (logY) { y0 /= 1.3; y1 *= 1.3; } else { const p = (y1 - y0) * 0.08 || Math.abs(y1) * 0.1 || 1; y0 -= p; y1 += p; }
  const b = [62, 10, w - 12, hgt - 34], X = {min: x0, max: x1, scale: 'linear'}, Y = {min: y0, max: y1, scale: logY ? 'log' : 'linear'};
  const P = (x, y) => dataToImagePoint({x, y}, b, X, Y);
  ctx.strokeStyle = '#9ca3af'; ctx.strokeRect(b[0], b[1], b[2] - b[0], b[3] - b[1]);
  ctx.fillStyle = '#374151';
  for (let k = 0; k <= 4; k++) { const xv = x0 + (x1 - x0) * k / 4, yv = logY ? y0 * (y1 / y0) ** (k / 4) : y0 + (y1 - y0) * k / 4;
    ctx.fillText(C.fmt(xv, 3), P(xv, y0).x - 10, b[3] + 13); ctx.fillText(C.fmt(yv, 3), 4, P(x0, yv).y + 4); }
  ctx.fillText(xlabel, (b[0] + b[2]) / 2 - 20, hgt - 4);
  ctx.save(); ctx.translate(11, (b[1] + b[3]) / 2 + 30); ctx.rotate(-Math.PI / 2); ctx.restore();
  ctx.fillText(ylabel, b[0] + 4, b[1] + 12);
  series.forEach((s, k) => {
    ctx.strokeStyle = ctx.fillStyle = s.color || COLORS[k % COLORS.length]; ctx.beginPath(); let pen = false;
    s.x.forEach((x, i) => { const y = s.y[i]; const ok = x != null && y != null && (!logY || y > 0);
      if (!ok) { pen = false; return; }     // a missing value breaks the line: no bridge across gaps
      const q = P(x, y); if (points || s.points) ctx.fillRect(q.x - 2, q.y - 2, 4, 4);
      if (!s.points) { if (pen) ctx.lineTo(q.x, q.y); else ctx.moveTo(q.x, q.y); pen = true; } });
    ctx.stroke();
    ctx.fillText(s.label, b[2] - 150, b[1] + 14 + 13 * k);
  });
  if (line) { ctx.strokeStyle = '#111827'; ctx.setLineDash([4, 3]); ctx.beginPath(); const a = P(line.x[0], line.y[0]), c = P(line.x[1], line.y[1]); ctx.moveTo(a.x, a.y); ctx.lineTo(c.x, c.y); ctx.stroke(); ctx.setLineDash([]); }
  return cv;
}

// ------------------------------------------------------------------ root
export async function renderProtocols(main, ctx) {
  C = ctx;
  rerender = () => renderProtocols(main, ctx);
  // Always reload: the DMA ramp tab (or a project change) may have edited sources since the last visit. Draft
  // inputs live in PS and are kept; results computed from older sources are marked out of date, never shown as current.
  try { await loadState(); } catch (e) { C.status(e.message, true); return; }
  if (PS.seenRev !== PS.state.sources_revision) { PS.traces = {}; PS.data = {}; PS.seenRev = PS.state.sources_revision; }   // plot caches follow the sources
  for (const st of [PS.hold, PS.cyc, PS.mf, PS.batch]) if (st.result && st.rev !== PS.state.sources_revision) { st.dirty = true; st.dataChanged = true; }
  if (PS.sub === 'saved' && PS.saved.open) { try { PS.saved.open = await C.api('protocols/analysis/' + encodeURIComponent(PS.saved.open.analysis.id)); } catch (e) { PS.saved.open = null; } }
  const head = C.el('div', {class: 'proto-head'}, [
    C.el('nav', {class: 'proto-subtabs', role: 'tablist', 'aria-label': 'Protocol workflows'}, SUBS.map(([k, l]) =>
      C.el('button', {role: 'tab', text: l, 'aria-selected': String(PS.sub === k), 'data-sub': k, onclick: () => { PS.sub = k; rerender(); }}))),
    C.el('div', {class: 'spacer'}),
    C.btn('Import protocol data…', openProtocolImport, 'outline', {id: 'protoImport'}),
    C.btn('Load protocol demo', async () => { const st = await C.guard(() => C.api('protocols/demo', {}), 'Protocol demo loaded · synthetic hold, multifrequency ramp and heat–cool–heat cycles (generated, not measured).'); if (st) { PS.state = st; PS.data = {}; PS.traces = {}; await C.refreshStudio(); } }, 'outline', {id: 'protoDemo'})]);
  const body = C.el('div', {class: 'proto-body', id: 'protoBody'});
  main.replaceChildren(C.el('div', {class: 'proto-wrap'}, [head, datasetsBox(), body]));
  const views = {hold: holdView, cycles: cyclesView, multi: multiView, batch: batchView, saved: savedView};
  try { await views[PS.sub](body); } catch (e) { body.append(h('p', e.message, {class: 'error'})); }
}

function datasetsBox() {
  const ds = PS.state?.datasets || [];
  if (!ds.length) return C.el('p', {class: 'subtle', text: 'No protocol datasets yet. Import a time-sweep or multifrequency export (missing cells are kept and reported), or load the protocol demo. Cycle comparison and ramp batches use the samples of the DMA ramp tab.'});
  return C.el('details', {class: 'proto-datasets', open: ds.length < 4}, [C.el('summary', {text: `Protocol datasets (${ds.length})`}),
    tableOf(['Dataset', 'Rows', 'Columns · declared units', 'Modulus', 'Missing cells', 'Source SHA-256', ''], ds.map(d => [
      d.label + (d.synthetic ? ' · synthetic' : ''), String(d.n_rows), d.columns.map(c => `${c} [${d.declared_units[c]}]`).join(', '),
      `${d.symbols.storage} (${d.modulus_kind})`, Object.entries(d.missing).map(([k, v]) => `${k}: ${v}`).join(', ') || 'none',
      short(d.original_sha256), C.btn('Remove', async () => { const st = await C.guard(() => C.api('protocols/dataset/' + encodeURIComponent(d.dataset_id), undefined, 'DELETE'), 'Dataset removed · analyses that used it are now stale.'); if (st) { PS.state = st; delete PS.data[d.dataset_id]; rerender(); } }, 'outline small')]))]);
}

async function saveAnalysis(kind, spec, defName, replace = null) {
  const name = prompt(replace ? `Name for ${replace.id} (replaces the saved settings)` : 'Name for this saved analysis', replace ? replace.name : defName);
  if (name === null) return null;
  const r = await C.guard(() => C.api('protocols/analysis', {kind, spec, name, ...(replace ? {analysis_id: replace.id} : {})}),
    r => replace ? `Saved ${r.analysis.id} again with its re-selected rows · export it from Saved analyses.` : `Saved ${r.analysis.id} · export it from Saved analyses.`);
  if (r) { PS.state = r.state; }
  return r;
}

// Re-select the cycles of a saved comparison whose rows were not recorded (saved before row binding). The saved
// settings are loaded; the earlier selection is only shown as text: nothing is ticked, and no rows are filled in,
// until the researcher proposes segments and ticks each cycle again. Saving replaces the same analysis ID.
async function reselectCycles(id) {
  const v = await C.guard(() => C.api('protocols/analysis/' + encodeURIComponent(id)));
  if (!v) return;
  const sp = v.analysis.spec, tr = k => (sp.transitions || []).find(t => t.kind === k);
  const ta = tr('tan_delta_peak'), el = tr('loss_peak'), on = tr('onset'), str = x => x == null ? '' : String(x);
  const st = PS.cyc;
  st.form = {entries: {}, refs: {}, threshold: str(sp.reversal_threshold_c), method: sp.method || '', max_step: str(sp.max_step_c),
    common: (sp.common_temperatures_c || []).join(', '), ta_lo: str(ta?.t_low), ta_hi: str(ta?.t_high), el_lo: str(el?.t_low), el_hi: str(el?.t_high),
    on_g: on ? on.glassy.join(', ') : '', on_t: on ? on.transition.join(', ') : ''};
  st.segments = {}; st.proposedThr = null; st.result = null; st.dirty = false; st.dataChanged = false;
  const refOf = Object.fromEntries(Object.entries(sp.references || {}).map(([d, i]) => [i, d]));
  st.replace = {id, name: v.analysis.name, previous: (sp.entries || []).map((e, i) => `${e.sample_id} segment ${e.segment_index}${e.role ? ` (${e.role})` : ''}${refOf[i] ? `, ${refOf[i]} reference` : ''}`)};
  PS.sub = 'cycles'; rerender();
}

// ------------------------------------------------------------------ import dialog (protocol columns, one unit per column)
const ROLE_NAMES = [['time', 'Elapsed time'], ['temperature', 'Temperature'], ['storage', 'Storage modulus'], ['loss', 'Loss modulus'],
  ['tan_delta', 'tan δ'], ['frequency', 'Frequency'], ['amplitude', 'Strain / amplitude']];
function openProtocolImport() {
  const file = C.el('input', {type: 'file', accept: '.csv,.txt,.tsv,.dat,.xlsx', id: 'protoFile'});
  C.modal('Import protocol data', [h('p', 'One export of an isothermal hold (time sweep) or of a multifrequency ramp. Every column is mapped and given its own unit by you; empty cells are kept as missing values.'), file], [C.btn('Cancel', C.closeModal, 'outline')], true);
  file.onchange = async () => {
    const f = file.files[0]; if (!f) return;
    const buf = await f.arrayBuffer();
    const p = await C.guard(() => C.api('preview', {filename: f.name, data_base64: C.toB64(buf)}));
    if (p) importForm(f, buf, p);
  };
}
function importForm(f, buf, p) {
  const isX = p.kind === 'xlsx', o = {...p.suggested, encoding: p.encoding, sheet: p.sheet};
  if (!isX && !o.header_rows && !o.skip_lines) o.header_rows = 1;
  const map = {}, units = {}, choices = PS.state.choices.units, meta = {label: f.name.replace(/\.[^.]+$/, ''), kind: ''};
  const headers = () => {
    if (isX) { const rows = p.rows.slice(o.skip_lines, o.skip_lines + o.header_rows); const n = Math.max(...p.rows.map(r => r.length)); return Array.from({length: n}, (_, i) => rows.map(r => r[i] || '').filter(Boolean).join(' ') || `Column ${i + 1}`); }
    const hl = p.lines.slice(o.skip_lines, o.skip_lines + o.header_rows).map(l => C.splitLine(l, o.delimiter));
    const n = Math.max(1, ...p.lines.slice(o.skip_lines + o.header_rows, o.skip_lines + o.header_rows + 5).map(l => C.splitLine(l, o.delimiter).length));
    return Array.from({length: n}, (_, i) => hl.map(r => (r[i] || '').trim()).filter(Boolean).join(' ') || `Column ${i + 1}`);
  };
  const grid = C.el('div', {class: 'map-grid'});
  const drawMap = () => {
    grid.replaceChildren(); const hs = headers();
    for (const [role, name] of ROLE_NAMES) {
      const s = C.el('select', {'aria-label': `${name} column`, 'data-role': role});
      s.append(C.el('option', {value: '', text: '— none —'}));
      hs.forEach((x, i) => s.append(C.el('option', {value: String(i), text: `${i + 1}: ${x}`, selected: map[role] === i})));
      s.onchange = () => { if (s.value === '') delete map[role]; else map[role] = Number(s.value); };
      let u = C.el('span', {class: 'subtle', text: 'dimensionless'});
      if (role !== 'tan_delta') { u = C.el('select', {'aria-label': `${name} unit`}); u.append(C.el('option', {value: '', text: '— unit —'}));
        choices[role].forEach(x => u.append(C.el('option', {value: x, text: x, selected: units[role] === x}))); u.onchange = () => { units[role] = u.value; }; }
      grid.append(h('span', name), s, u);
    }
  };
  const pre = C.el('pre', {class: 'import-pre'});
  const drawPre = () => { pre.replaceChildren(); (isX ? p.rows.map(r => r.join('\t')) : p.lines).slice(0, 20).forEach((l, i) =>
    pre.append(C.el('span', {class: i < o.skip_lines ? 'skip' : i < o.skip_lines + o.header_rows ? 'hdr' : '', text: `${String(i + 1).padStart(3)}  ${l}\n`}))); };
  const opt = (k, el) => { el.onchange = () => { o[k] = el.type === 'number' ? Number(el.value) : el.value; drawPre(); drawMap(); }; return el; };
  const selOpt = (k, opts, label) => { const s = C.el('select', {'aria-label': label}); opts.forEach(([v, l]) => s.append(C.el('option', {value: v, text: l, selected: o[k] === v}))); return opt(k, s); };
  const layout = C.el('div', {class: 'import-grid'}, isX ? [C.field('Sheet', selOpt('sheet', p.sheets.map(x => [x, x]), 'Sheet')),
      C.field('Lines before header', opt('skip_lines', C.el('input', {type: 'number', min: 0, value: o.skip_lines, 'aria-label': 'Lines before header'}))),
      C.field('Header lines', opt('header_rows', C.el('input', {type: 'number', min: 0, max: 3, value: o.header_rows, 'aria-label': 'Header lines'})))] :
    [C.field('Encoding', selOpt('encoding', [['utf-8', 'UTF-8'], ['utf-8-sig', 'UTF-8 BOM'], ['utf-16', 'UTF-16'], ['cp1252', 'Windows-1252']], 'Encoding')),
      C.field('Delimiter', selOpt('delimiter', [[',', 'Comma'], [';', 'Semicolon'], ['\t', 'Tab']], 'Delimiter')),
      C.field('Decimal separator', selOpt('decimal', [['.', 'Point (.)'], [',', 'Comma (,)']], 'Decimal separator')),
      C.field('Lines before header', opt('skip_lines', C.el('input', {type: 'number', min: 0, value: o.skip_lines, 'aria-label': 'Lines before header'}))),
      C.field('Header lines', opt('header_rows', C.el('input', {type: 'number', min: 0, max: 3, value: o.header_rows, 'aria-label': 'Header lines'})))]);
  const kind = C.el('select', {'aria-label': 'Modulus kind', id: 'protoKind'});
  [['', '— declare —'], ['tensile', 'Tensile / flexural: E′, E″'], ['shear', 'Shear: G′, G″']].forEach(([v, l]) => kind.append(C.el('option', {value: v, text: l})));
  kind.onchange = () => { meta.kind = kind.value; };
  const err = C.el('p', {class: 'error'});
  drawPre(); drawMap();
  C.modal(`Import ${f.name}`, [h('p', 'Suggested layout below (grey = skipped, green = header): check it. Columns are not guessed: map each one and declare its unit.', {class: 'subtle'}), pre, layout,
    C.el('div', {class: 'fields2'}, [C.field('Dataset label', input(meta, 'label', {'aria-label': 'Dataset label'})), C.field('Modulus measured', kind)]), grid, err],
  [C.btn('Cancel', C.closeModal, 'outline'), C.btn('Import', async () => {
    err.textContent = '';
    const options = isX ? {sheet: o.sheet, skip_lines: o.skip_lines, header_rows: o.header_rows} : {encoding: o.encoding, delimiter: o.delimiter, decimal: o.decimal, skip_lines: o.skip_lines, header_rows: o.header_rows};
    try {
      const r = await C.api('protocols/import', {filename: f.name, data_base64: C.toB64(buf), label: meta.label, mapping: map, units, options, modulus_kind: meta.kind || null});
      PS.state = r.state; C.closeModal(); C.status(`Imported ${r.dataset_id} · source SHA-256 recorded; missing cells kept as gaps.`);
      PS.sub = map.frequency !== undefined ? 'multi' : 'hold';
      rerender();
    } catch (e) { err.textContent = e.message; }
  }, 'primary', {id: 'protoImportConfirm'})], true);
}

// ------------------------------------------------------------------ CP1 isothermal hold
async function holdView(body) {
  const st = PS.hold, F = st.form;
  const ds = PS.state.datasets.filter(d => d.columns.includes('time'));
  if (!ds.length) { body.append(h('p', 'Import a dataset with an elapsed-time column to analyse a hold.', {class: 'subtle'})); return; }
  const d = ds.find(x => x.dataset_id === F.dataset_id);
  const tu = d ? d.declared_units.time : '—', dirty = markDirty(st);
  const sig = d ? ['storage', 'loss', 'tan_delta'].filter(c => d.columns.includes(c)).map(c => [c, c === 'tan_delta' ? 'tan δ' : d.symbols[c]]) : [];
  const form = C.el('div', {class: 'proto-form'}, [
    C.field('Dataset', select(F, 'dataset_id', datasetOptions(x => x.columns.includes('time')), {id: 'holdDataset'}, () => { st.result = null; rerender(); })),
    C.field('Signal', select(F, 'signal', sig, {id: 'holdSignal'}, dirty)),
    C.field(`Hold start (${tu})`, input(F, 'start', {type: 'number', id: 'holdStart'}, dirty)),
    C.field(`Duration (${tu})`, input(F, 'duration', {type: 'number', id: 'holdDuration'}, dirty)),
    C.field(`Reference time (${tu})`, input(F, 'reference_time', {type: 'number', id: 'holdRef'}, dirty)),
    C.field('Value at a time', select(F, 'method', [['exact_row', 'Measured row only'], ['linear_consecutive', 'Linear between adjacent rows']], {id: 'holdMethod'}, dirty)),
    C.field(`Largest step for interpolation (${tu})`, input(F, 'max_step', {type: 'number', id: 'holdStep'}, dirty)),
    C.field(`Evaluation times (${tu}, comma-separated)`, input(F, 'evaluation_times', {id: 'holdEval'}, dirty)),
    C.field(`Slope interval from (${tu})`, input(F, 'slope_from', {type: 'number', id: 'holdSlopeFrom'}, dirty)),
    C.field(`Slope interval to (${tu})`, input(F, 'slope_to', {type: 'number', id: 'holdSlopeTo'}, dirty)),
    C.field(`Temperature set point (${d?.declared_units.temperature || '—'}, optional)`, input(F, 'temperature_setpoint', {type: 'number', id: 'holdSet'}, dirty)),
    C.field('Drift limit (°C, optional)', input(F, 'drift_limit', {type: 'number', id: 'holdDrift'}, dirty))]);
  const spec = () => ({dataset_id: F.dataset_id, recipe: {signal: F.signal || null, start: num(F.start), duration: num(F.duration), reference_time: num(F.reference_time),
    method: F.method || null, max_step: num(F.max_step), evaluation_times: list(F.evaluation_times),
    slope_interval: F.slope_from !== undefined && F.slope_from !== '' && F.slope_to !== undefined && F.slope_to !== '' ? [num(F.slope_from), num(F.slope_to)] : null,
    temperature_setpoint: num(F.temperature_setpoint), drift_limit: num(F.drift_limit)}});
  body.append(box('Isothermal hold / time sweep', [h('p', 'Choose the hold, the reference and how a value at a chosen time is read. No value is extrapolated, no gap is bridged and no change is attributed to chemistry.', {class: 'subtle'}), form,
    C.el('div', {class: 'row'}, [C.btn('Preview', async () => { const r = await C.guard(() => C.api('protocols/hold/preview', {spec: spec()}), 'Hold metrics computed from the measured rows.'); if (r) { setResult(st, r); rerender(); } }, 'primary', {id: 'holdPreview'}),
      C.btn('Save analysis', () => saveAnalysis('hold', spec(), `Hold ${d?.label || ''}`), 'outline', {id: 'holdSave', 'data-needs-fresh': 'true', disabled: !st.result || st.dirty})])]));
  const r = st.result; if (!r) return;
  body.append(stale(st, 'hold'));
  const u = r.signal_unit === 'Pa' ? 'MPa' : '', sc = r.signal_unit === 'Pa' ? 1e-6 : 1, f = v => C.fmt(v == null ? null : v * sc);
  const evals = [...r.evaluations, r.end_of_hold], at = e => (e.source_rows || []).join(', ') + againText(e);
  body.append(box(`Result · ${r.label} · ${r.signal_symbol}`, [
    tableOf(['Quantity', 'Value', 'Rows'], [
      [`${r.signal_symbol} reference at ${C.fmt(r.reference.time_s)} s`, r.reference.valid ? `${f(r.reference.value)} ${u}` : `withheld: ${r.reference.reason}`, at(r.reference)],
      ...evals.map(e => [`${r.signal_symbol} at ${e.label}`, e.valid ? `${f(e.value)} ${u} · retention ${C.fmt(e.retention_percent)} % · Δ ${f(e.absolute_change)} ${u} (${C.fmt(100 * (e.relative_change ?? NaN))} %)` : `withheld: ${e.reason}`, at(e)]),
      ...(r.slope ? [[`Observed slope ${C.fmt(r.slope.interval_s?.[0])}–${C.fmt(r.slope.interval_s?.[1])} s${r.slope.covers_interval === false ? ` (rows cover only ${r.slope.covered_s.map(C.fmt).join('–')} s)` : ''}`, r.slope.valid ? `${f(r.slope.value)} ${u}/s ± ${f(r.slope.slope_se)} (n = ${r.slope.n}; ${C.fmt(r.slope.percent_of_reference_per_h)} % of reference per h)` : `withheld: ${r.slope.reason}`, '']] : []),
      ['Measured temperature in the hold', `${r.measured_temperature.text}${r.temperature_drift?.max_abs_deviation_c != null ? ` · max deviation from set point ${C.fmt(r.temperature_drift.max_abs_deviation_c)} °C` : ''}`, '']], 'data-table proto-results'),
    notes(r.warnings),
    h('p', `Hold ${r.hold.row_start}–${r.hold.row_end} (${r.hold.n_rows} rows) · missing: ${r.diagnostics.missing_signal_rows.length + r.diagnostics.missing_time_rows.length} · repeated times: ${r.diagnostics.repeated_times.length} · gaps over the step: ${r.diagnostics.gaps.length} · source ${short(r.original_sha256)} · data ${short(r.data_sha256)} · ${r.tool.tool_id} ${short(r.tool.commit)}`, {class: 'subtle'}),
    plot([{label: r.reference.valid ? `${r.signal_symbol}/ref (%)` : r.signal_symbol, x: r.series.map(s => s.time_s), y: r.series.map(s => r.reference.valid ? s.retention_percent : (s.value == null ? null : s.value * sc))}],
      {xlabel: 'time (s)', ylabel: r.reference.valid ? 'retention (%)' : `${r.signal_symbol} ${u}`, points: true}),
    h('p', r.limits, {class: 'proto-limits'})]));
}

// ------------------------------------------------------------------ CP2 cycles
async function cyclesView(body) {
  const st = PS.cyc, F = st.form, samples = C.state().samples, dirty = markDirty(st);
  if (!samples.length) { body.append(h('p', 'Cycles are compared on DMA ramp samples. Import a ramp with repeated heating/cooling in the DMA ramp tab, or load the protocol demo.', {class: 'subtle'})); return; }
  const form = C.el('div', {class: 'proto-form'}, [
    C.field('Reversal threshold (°C)', input(F, 'threshold', {type: 'number', id: 'cycThr'}, () => { dirty(); proposalCheck(); })),
    C.field('Common temperatures (°C, comma-separated)', input(F, 'common', {id: 'cycCommon'}, dirty)),
    C.field('Value at a temperature', select(F, 'method', [['exact_row', 'Measured row only'], ['linear_consecutive', 'Linear between adjacent rows']], {id: 'cycMethod'}, dirty)),
    C.field('Largest temperature step (°C)', input(F, 'max_step', {type: 'number', id: 'cycStep'}, dirty)),
    C.field('Tα window low (°C)', input(F, 'ta_lo', {type: 'number', id: 'cycTaLo'}, dirty)), C.field('Tα window high (°C)', input(F, 'ta_hi', {type: 'number', id: 'cycTaHi'}, dirty)),
    C.field('E″ peak window low (°C)', input(F, 'el_lo', {type: 'number'}, dirty)), C.field('E″ peak window high (°C)', input(F, 'el_hi', {type: 'number'}, dirty)),
    C.field('Onset glassy window (°C, a,b)', input(F, 'on_g', {}, dirty)), C.field('Onset transition window (°C, a,b)', input(F, 'on_t', {}, dirty))]);
  const segBox = C.el('div', {id: 'cycSegments'});
  const propose = async () => {
    if (F.threshold === undefined || F.threshold === '') { C.status('Choose the reversal threshold first', true); return; }
    st.segments = {}; st.proposedThr = num(F.threshold);
    for (const s of samples) { const r = await C.guard(() => C.api('protocols/segments', {sample_id: s.sample_id, reversal_threshold_c: st.proposedThr})); if (r) st.segments[s.sample_id] = r.segments; }
    rerender();
  };
  // A selection is keyed by sample, segment number and its proposed rows: after a new proposal only segments with
  // the same rows stay selected, so a different segment can never inherit a tick, role or reference.
  const segKey = (sid, g) => `${sid}#${g.segment_index}#${g.row_id_start}#${g.row_id_end}`;
  const current = new Map();
  for (const [sid, segs] of Object.entries(st.segments)) for (const g of segs) current.set(segKey(sid, g), {sid, g});
  const proposalStale = () => Object.keys(st.segments).length > 0 && st.proposedThr !== num(F.threshold);
  const rows = [];
  for (const [key, {sid, g}] of current) {
    const e = F.entries[key] || (F.entries[key] = {on: false, role: ''});
    const chk = C.el('input', {type: 'checkbox', checked: e.on, disabled: !g.cycle_label, 'data-undetermined': g.cycle_label ? '0' : '1', 'aria-label': `Use ${sid} ${g.cycle_label || 'segment ' + g.segment_index}`});
    chk.onchange = () => { e.on = chk.checked; dirty(); };
    const ref = C.el('input', {type: 'radio', name: `ref-${g.direction}`, checked: F.refs[g.direction] === key, disabled: !g.cycle_label, 'data-undetermined': g.cycle_label ? '0' : '1', 'aria-label': `Reference ${g.direction}: ${sid} ${g.cycle_label}`});
    ref.onchange = () => { F.refs[g.direction] = key; dirty(); };
    rows.push([chk, sid, g.cycle_label || 'undetermined', g.direction, `${g.row_id_start}–${g.row_id_end} (${g.n_points})`,
      `${C.fmt(g.temperature_start_c)} → ${C.fmt(g.temperature_end_c)} °C`, C.fmt(g.largest_step_c), input(e, 'role', {placeholder: 'e.g. before hold', 'aria-label': `Role of ${sid} ${g.cycle_label}`}, dirty), ref]);
  }
  const segAlert = C.el('p', {class: 'proto-stale', role: 'alert', id: 'cycProposalStale', text: 'The reversal threshold changed since these segments were proposed: propose segments again and re-confirm the cycles. The selection is not carried over to other rows.'});
  const segTable = rows.length ? tableOf(['Use', 'Sample', 'Cycle', 'Direction', 'Rows', 'Temperature', 'Largest step (°C)', 'Role', 'Reference (same direction)'], rows) : null;
  if (segTable) segBox.append(segAlert, segTable);
  let compareBtn = null;
  const proposalCheck = () => { const bad = proposalStale(); segAlert.hidden = !bad;
    if (segTable) { segTable.classList.toggle('proto-disabled', bad); segTable.querySelectorAll('input').forEach(i => { i.disabled = bad || (i.type !== 'text' && i.dataset.undetermined === '1'); }); }
    if (compareBtn) compareBtn.disabled = bad || !rows.length; };
  const spec = () => {
    if (proposalStale()) throw Error(`The reversal threshold is ${F.threshold} °C but the segments were proposed at ${st.proposedThr} °C: propose segments again and re-confirm the cycles`);
    const chosen = [...current].filter(([k]) => F.entries[k]?.on).map(([k, {sid, g}]) => ({key: k, sample_id: sid, segment_index: g.segment_index, row_id_start: g.row_id_start, row_id_end: g.row_id_end, role: F.entries[k].role}));
    const refs = {}; for (const [d, k] of Object.entries(F.refs)) { const i = chosen.findIndex(c => c.key === k); if (i >= 0) refs[d] = i; }
    const tr = [];
    if (F.ta_lo !== undefined && F.ta_lo !== '' && F.ta_hi !== undefined && F.ta_hi !== '') tr.push({kind: 'tan_delta_peak', label: 'Tα', t_low: num(F.ta_lo), t_high: num(F.ta_hi)});
    if (F.el_lo !== undefined && F.el_lo !== '' && F.el_hi !== undefined && F.el_hi !== '') tr.push({kind: 'loss_peak', label: 'E″ peak', t_low: num(F.el_lo), t_high: num(F.el_hi)});
    if (F.on_g && F.on_t) tr.push({kind: 'onset', label: 'E′ onset', glassy: list(F.on_g), transition: list(F.on_t)});
    return {reversal_threshold_c: st.proposedThr, entries: chosen.map(({key, ...c}) => c), references: refs,
      common_temperatures_c: list(F.common), method: F.method || null, max_step_c: num(F.max_step), transitions: tr};
  };
  if (st.replace) body.append(box(`Re-selecting the cycles of ${st.replace.id} · ${st.replace.name}`, [
    h('p', `Its rows were not recorded when it was saved, so its results are withheld. Previously selected: ${st.replace.previous.join('; ') || 'none'}. These are not ticked for you: propose segments with the saved threshold, check each segment's rows, tick the cycles and references again and compare. Save replaces ${st.replace.id} (same ID).`, {role: 'note', id: 'cycReplaceNote'}),
    C.el('div', {class: 'row'}, [C.btn('Cancel re-selection', () => { st.replace = null; rerender(); }, 'outline small', {id: 'cycReplaceCancel'})])]));
  body.append(box('Repeated heating/cooling cycles', [h('p', 'Segments are proposed by the studio rule on your threshold and labelled H1, C1, H2 … Choose the cycles, one reference per direction (heating is never compared with cooling) and the definitions; every cycle uses the same windows.', {class: 'subtle'}), form,
    C.el('div', {class: 'row'}, [C.btn('Propose segments', propose, 'outline', {id: 'cycPropose'})]), segBox,
    C.el('div', {class: 'row'}, [compareBtn = C.btn('Compare cycles', async () => { const r = await C.guard(() => C.api('protocols/cycles/preview', {spec: spec()}), 'Cycles compared on their own measured rows.'); if (r) { setResult(st, r); rerender(); } }, 'primary', {id: 'cycCompare', disabled: !rows.length}),
      C.btn(st.replace ? `Save as ${st.replace.id}` : 'Save analysis', async () => { const r = await saveAnalysis('cycles', spec(), 'Cycle comparison', st.replace); if (r && st.replace) { st.replace = null; rerender(); } }, 'outline', {id: 'cycSave', 'data-needs-fresh': 'true', disabled: !st.result || st.dirty})])]));
  proposalCheck();
  const r = st.result; if (!r) return;
  body.append(stale(st, 'comparison'));
  const names = [...new Set(r.rows.flatMap(x => Object.keys(x.metrics || {})))];
  const fmtM = (n, m) => m == null ? '—' : !m.valid ? `withheld: ${m.reason}` : (n.startsWith('storage@') || n.startsWith('loss@') ? `${C.fmt(m.value / 1e6)} MPa` : n.startsWith('tan_delta@') ? C.fmt(m.value) : `${C.fmt(m.value)} °C`) + againText(m);
  const fmtD = (n, d) => !d ? '' : !d.valid ? ' (Δ —)' : ` (Δ ${n.includes('@') && !n.startsWith('tan') ? C.fmt(d.value / 1e6) + ' MPa' : C.fmt(d.value)}${d.relative != null ? `, ${C.fmt(100 * d.relative)} %` : ''})`;
  body.append(box('Comparison', [
    tableOf(['Cycle', 'Sample', 'Rows used', 'Role', 'Direction', 'Rate (°C/min)', ...names], r.rows.map(x => x.valid ? [x.cycle_label, x.sample_id, `${x.segment.row_id_start}–${x.segment.row_id_end}`, x.role || '—', x.direction, C.fmt(x.rate?.value),
      ...names.map(n => fmtM(n, x.metrics[n]) + fmtD(n, x.differences?.[n]))] : ['—', x.sample_id, x.selected_rows ? `selected ${x.selected_rows.join('–')}` : '—', x.role || '—', '—', '—', ...names.map(() => `invalid: ${x.reason}`)]), 'data-table proto-results'),
    notes(r.warnings)]));
  const series = [];
  for (const [k, x] of r.rows.entries()) { if (!x.valid) continue; const t = await trace(x.sample_id), s = x.segment, idx = [];
    for (let i = s.row_start; i <= s.row_end; i++) idx.push(i);
    series.push({label: `${x.sample_id} ${x.cycle_label}`, color: COLORS[k % COLORS.length], x: idx.map(i => t.temperature_c[i]), y: idx.map(i => t.storage_pa[i] / 1e6)}); }
  body.append(box('Overlay of the selected cycles (E′, measured rows)', [plot(series, {xlabel: 'temperature (°C)', ylabel: 'E′ (MPa)', logY: true}), h('p', r.limits, {class: 'proto-limits'})]));
}

// ------------------------------------------------------------------ CP3 multifrequency
async function multiView(body) {
  const st = PS.mf, F = st.form, dirty = markDirty(st);
  const withF = PS.state.datasets.filter(d => d.columns.includes('frequency'));
  const studio = C.state().samples;
  const srcOpts = [...withF.map(d => [`dataset:${d.dataset_id}`, `${d.label} (frequency column)`]), ...(studio.length ? [['studio', 'DMA ramp samples with declared frequencies']] : [])];
  if (!srcOpts.length) { body.append(h('p', 'Import a ramp export with a frequency column, or import single-frequency ramps in the DMA ramp tab and declare their frequencies here.', {class: 'subtle'})); return; }
  const isStudio = F.source === 'studio', ds = !isStudio && F.source ? withF.find(d => `dataset:${d.dataset_id}` === F.source) : null;
  const keys = ds ? ds.frequency_groups.map(g => ({key: g.key, label: `${C.fmt(g.frequency)} ${g.unit}`, info: `${g.n_rows} rows, ${g.first_row}–${g.last_row}${g.interleaved ? ', interleaved' : ''}`}))
    : isStudio ? studio.map(s => ({key: s.sample_id, label: s.label, info: `${s.n_rows} rows`})) : [];
  const form = C.el('div', {class: 'proto-form'}, [
    C.field('Source', select(F, 'source', srcOpts, {id: 'mfSource'}, () => { st.result = null; rerender(); })),
    C.field('Reversal threshold (°C)', input(F, 'threshold', {type: 'number', id: 'mfThr'}, dirty)),
    C.field('Segment index (same for every frequency)', input(F, 'segment', {type: 'number', min: 0, id: 'mfSeg'}, dirty)),
    C.field('Tα window low (°C)', input(F, 'ta_lo', {type: 'number', id: 'mfTaLo'}, dirty)), C.field('Tα window high (°C)', input(F, 'ta_hi', {type: 'number', id: 'mfTaHi'}, dirty)),
    C.field('E″/G″ peak window low (°C)', input(F, 'el_lo', {type: 'number', id: 'mfElLo'}, dirty)), C.field('E″/G″ peak window high (°C)', input(F, 'el_hi', {type: 'number', id: 'mfElHi'}, dirty))]);
  const defs = () => { const d = [];
    if (F.ta_lo !== undefined && F.ta_lo !== '' && F.ta_hi !== undefined && F.ta_hi !== '') d.push({kind: 'tan_delta_peak', label: 'Tα', t_low: num(F.ta_lo), t_high: num(F.ta_hi)});
    if (F.el_lo !== undefined && F.el_lo !== '' && F.el_hi !== undefined && F.el_hi !== '') d.push({kind: 'loss_peak', label: 'loss peak', t_low: num(F.el_lo), t_high: num(F.el_hi)});
    return d; };
  const rows = keys.map(k => {
    const ex = C.el('input', {type: 'checkbox', checked: !!F.excluded[k.key], 'aria-label': `Exclude ${k.label}`}); ex.onchange = () => { F.excluded[k.key] = ex.checked; dirty(); };
    const pt = C.el('input', {type: 'checkbox', checked: !!F.points[k.key], 'aria-label': `Fit point ${k.label}`}); pt.onchange = () => { F.points[k.key] = pt.checked; dirty(); };
    const ov = F.overrides[k.key] || (F.overrides[k.key] = {});
    const cells = [k.label, k.info];
    if (isStudio) { const sd = F.studio[k.key] || (F.studio[k.key] = {f: '', unit: ''});
      cells.push(C.el('span', {}, [input(sd, 'f', {type: 'number', 'aria-label': `Frequency of ${k.label}`, style: 'width:6em'}, dirty), select(sd, 'unit', [['Hz', 'Hz'], ['rad/s', 'rad/s']], {'aria-label': `Frequency unit of ${k.label}`}, dirty)])); }
    cells.push(C.el('span', {}, [input(ov, 'lo', {type: 'number', placeholder: 'low', 'aria-label': `Tα low for ${k.label}`, style: 'width:5em'}, dirty), input(ov, 'hi', {type: 'number', placeholder: 'high', 'aria-label': `Tα high for ${k.label}`, style: 'width:5em'}, dirty)]), ex, pt);
    return cells;
  });
  const ar = F.arr || (F.arr = {});
  const spec = () => {
    const ov = {}; for (const [k, o] of Object.entries(F.overrides)) if (o.lo !== undefined && o.lo !== '' && o.hi !== undefined && o.hi !== '') ov[k] = {'Tα': {t_low: num(o.lo), t_high: num(o.hi)}};
    const s = {reversal_threshold_c: num(F.threshold), segment_index: num(F.segment), definitions: defs(), overrides: ov,
      excluded: Object.keys(F.excluded).filter(k => F.excluded[k])};
    if (isStudio) s.studio_sources = keys.map(k => ({sample_id: k.key, frequency: num(F.studio[k.key]?.f), frequency_unit: F.studio[k.key]?.unit || null})).filter(x => x.frequency !== null);
    else if (ds) s.dataset_id = ds.dataset_id;
    if (ar.model) s.arrhenius = {model: ar.model, definition: ar.definition || null, points: Object.keys(F.points).filter(k => F.points[k])};
    return s;
  };
  const arrBox = C.el('div', {class: 'proto-form'}, [C.field('Fit model (optional, never automatic)', select(ar, 'model', Object.entries(PS.state.choices.arrhenius_models).map(([k, v]) => [k, v]), {id: 'mfModel'}, dirty)),
    C.field('Temperatures from definition', select(ar, 'definition', [['Tα', 'Tα (tan δ peak window)'], ['loss peak', 'loss-modulus peak window']], {id: 'mfDef'}, dirty))]);
  body.append(box('Multifrequency DMA', [h('p', `Rows are grouped by the exact frequency value; each frequency is one ramp analysed with the studio definitions. ${ds ? `${ds.symbols.storage} is a ${ds.modulus_kind === 'shear' ? 'dynamic shear modulus (G′), not a tensile E′' : 'dynamic tensile/flexural modulus (E′), not a shear G′'}.` : isStudio ? 'DMA ramp samples are tensile/flexural E′; you declare each frequency.' : ''}`, {class: 'subtle'}), form,
    rows.length ? tableOf(['Frequency', 'Rows', ...(isStudio ? ['Declared frequency'] : []), 'Tα window for this frequency (optional)', 'Exclude', 'Arrhenius point'], rows) : null,
    h('h4', 'Arrhenius-style analysis (only on your choice of model, definition and points)'), arrBox,
    h('p', PS.state.limits.arrhenius, {class: 'proto-limits'}),
    C.el('div', {class: 'row'}, [C.btn('Compare frequencies', async () => { const r = await C.guard(() => C.api('protocols/multifrequency/preview', {spec: spec()}), 'Frequencies compared.'); if (r) { setResult(st, r); rerender(); } }, 'primary', {id: 'mfCompare', disabled: !rows.length}),
      C.btn('Save analysis', () => saveAnalysis('multifrequency', spec(), 'Multifrequency'), 'outline', {id: 'mfSave', 'data-needs-fresh': 'true', disabled: !st.result || st.dirty})])]));
  const r = st.result; if (!r) return;
  body.append(stale(st, 'comparison'));
  const labels = (r.spec.definitions || []).map(d => d.label);
  body.append(box(`Comparison · ${r.symbols.name}`, [tableOf(['Frequency', 'Amplitude', 'Direction', 'Rate (°C/min)', 'Excluded', ...labels], r.rows.map(x => [x.label,
    x.conditions.amplitude_min != null ? `${C.fmt(x.conditions.amplitude_min)}–${C.fmt(x.conditions.amplitude_max)} ${x.conditions.amplitude_unit}` : '—',
    x.direction || '—', C.fmt(x.rate?.value), x.excluded ? 'yes' : '', ...labels.map(l => x.valid ? `${valid(x.metrics[l])}${x.metrics[l]?.valid ? ' °C' : ''}` : `invalid: ${x.reason}`)]), 'data-table proto-results'), notes(r.warnings)]));
  const a = r.arrhenius;
  if (a) {
    const kids = [];
    if (!a.valid) kids.push(h('p', a.reason, {class: 'proto-deferred', role: 'status'}));
    else {
      kids.push(tableOf(['Quantity', 'Value'], [['Model', a.model_text], ['Definition', a.definition], ['Points', a.labels.join(', ')],
        ['Apparent Ea', `${C.fmt(a.ea_kj_mol)} kJ/mol ± ${C.fmt(a.ea_se_j_mol / 1000)} (SE)`], ['95 % interval (t, n−2 = ' + a.degrees_of_freedom + ')', `${C.fmt(a.ea_ci95_j_mol[0] / 1000)} – ${C.fmt(a.ea_ci95_j_mol[1] / 1000)} kJ/mol`],
        ['ln(A/Hz)', `${C.fmt(a.ln_prefactor_hz)} ± ${C.fmt(a.ln_prefactor_se)}`], ['R²', C.fmt(a.r_squared)]], 'data-table proto-results'));
      kids.push(tableOf(['Point', 'Window of this point', '1000/T (1/K)', 'ln(f/Hz)', 'Residual'], a.labels.map((l, i) => [l, choiceText(a.choices?.[i]), C.fmt(1000 * a.x_inverse_k[i]), C.fmt(a.y_ln_hz[i]), C.fmt(a.residual_ln_hz[i])])));
      const xs = a.x_inverse_k.map(v => 1000 * v), x0 = Math.min(...xs), x1 = Math.max(...xs);
      kids.push(plot([{label: 'measured points', points: true, x: xs, y: a.y_ln_hz}], {xlabel: '1000/T (1/K)', ylabel: 'ln(f/Hz)', line: {x: [x0, x1], y: [a.ln_prefactor_hz + a.slope_k * x0 / 1000, a.ln_prefactor_hz + a.slope_k * x1 / 1000]}}));
      kids.push(notes(a.warnings));
    }
    kids.push(h('p', a.limits || PS.state.limits.arrhenius, {class: 'proto-limits'}));
    body.append(box('Arrhenius-style result', kids));
  }
  if (ds) { const d = await dataset(ds.dataset_id), col = d.columns, series = [];
    ds.frequency_groups.forEach((g, k) => { const ix = col.frequency.map((v, i) => v === g.frequency ? i : -1).filter(i => i >= 0);
      series.push({label: `${C.fmt(g.frequency)} ${g.unit}`, color: COLORS[k % COLORS.length], x: ix.map(i => col.temperature[i]), y: ix.map(i => col.tan_delta ? col.tan_delta[i] : null)}); });
    if (col.tan_delta) body.append(box('Parallel ramps (measured tan δ column)', [plot(series, {xlabel: `temperature (${d.declared_units.temperature})`, ylabel: 'tan δ'}), h('p', r.limits, {class: 'proto-limits'})]));
  }
}

// ------------------------------------------------------------------ CP4 batch
async function batchView(body) {
  const st = PS.batch, F = st.form, dirty = markDirty(st);
  const studio = C.state().samples, ds = PS.state.datasets.filter(d => d.columns.includes('time'));
  const holds = PS.state.analyses.filter(a => a.kind === 'hold' && !a.stale_reason);
  const items = F.kind === 'ramp' ? studio.map(s => ({id: s.sample_id, label: s.label, info: `${s.n_rows} rows · ${s.declared_units.modulus}, ${s.declared_units.temperature}`}))
    : ds.map(d => ({id: d.dataset_id, label: d.label, info: `${d.n_rows} rows · time ${d.declared_units.time}`}));
  const kindSel = C.el('select', {id: 'batchKind', 'aria-label': 'Batch kind'});
  [['ramp', 'DMA ramp recipe'], ['hold', 'Isothermal hold settings']].forEach(([v, l]) => kindSel.append(C.el('option', {value: v, text: l, selected: F.kind === v})));
  kindSel.onchange = () => { F.kind = kindSel.value; F.ids = {}; F.excluded = {}; F.overrides = {}; F.from = ''; st.result = null; rerender(); };
  const fromOpts = F.kind === 'ramp' ? studio.map(s => [s.sample_id, `recipe confirmed on ${s.label}`]) : holds.map(a => [a.id, `settings of saved hold ${a.name}`]);
  const rows = items.map(it => {
    const use = C.el('input', {type: 'checkbox', checked: !!F.ids[it.id], 'aria-label': `Include ${it.label} in the batch`}); use.onchange = () => { F.ids[it.id] = use.checked; dirty(); };
    const ex = F.excluded[it.id] ?? null;
    const exc = C.el('input', {type: 'checkbox', checked: ex !== null, 'aria-label': `Exclude ${it.label}`}); exc.onchange = () => { if (exc.checked) F.excluded[it.id] = ''; else delete F.excluded[it.id]; dirty(); rerender(); };
    const why = ex !== null ? input(F.excluded, it.id, {placeholder: 'reason', 'aria-label': `Exclusion reason for ${it.label}`}, dirty) : '';
    const ov = F.overrides[it.id] || (F.overrides[it.id] = {});
    const adj = F.kind === 'ramp' ? input(ov, 'segment', {type: 'number', min: 0, placeholder: 'segment', 'aria-label': `Segment for ${it.label}`, style: 'width:6em'}, dirty)
      : C.el('span', {}, ['start', 'duration', 'reference_time'].map(k => input(ov, k, {type: 'number', placeholder: k.replace('_', ' '), 'aria-label': `${k} for ${it.label}`, style: 'width:6em'}, dirty)));
    return [use, it.label, it.info, adj, exc, why];
  });
  const recipe = async () => {
    if (!F.from) throw Error('Choose where the confirmed recipe comes from');
    if (F.kind === 'ramp') { const s = studio.find(x => x.sample_id === F.from); return JSON.parse(JSON.stringify(s.recipe)); }
    const v = await C.api('protocols/analysis/' + encodeURIComponent(F.from)); return v.analysis.spec.recipe;
  };
  const spec = async () => {
    const ov = {}; for (const [k, o] of Object.entries(F.overrides)) { const c = Object.fromEntries(Object.entries(o).filter(([, v]) => v !== '' && v != null).map(([kk, v]) => [kk, Number(v)])); if (Object.keys(c).length) ov[k] = c; }
    // Text that is not a finite number is sent as typed, so the server refuses it instead of reading it as "empty".
    const tolText = String(F.temp_tol ?? '').trim(), tol = tolText === '' ? null : Number.isFinite(Number(tolText)) ? Number(tolText) : tolText;
    return {kind: F.kind, sample_ids: Object.keys(F.ids).filter(k => F.ids[k]), recipe: await recipe(), expected_direction: F.kind === 'ramp' ? (F.direction || null) : undefined,
      ...(F.kind === 'hold' ? {temperature_tolerance_c: tol} : {}),
      overrides: ov, excluded: Object.fromEntries(Object.entries(F.excluded).map(([k, v]) => [k, v || 'excluded by the researcher']))};
  };
  body.append(box('Batch recipes and replicates', [h('p', 'Apply one confirmed recipe to the samples you select. The preview shows each sample’s segment, windows, units and results; adjust or exclude individual samples. Invalid samples are reported with a reason and do not block the others. Replicates: mean, sample SD (n−1), n, with every individual value.', {class: 'subtle'}),
    C.el('div', {class: 'proto-form'}, [C.field('Batch of', kindSel), C.field('Recipe from', select(F, 'from', fromOpts, {id: 'batchFrom'}, dirty)),
      F.kind === 'ramp' ? C.field('Expected segment direction', select(F, 'direction', [['heating', 'heating'], ['cooling', 'cooling']], {id: 'batchDir'}, dirty))
        : C.field('Measured-temperature tolerance (°C difference, optional)', input(F, 'temp_tol', {type: 'text', inputmode: 'decimal', id: 'batchTempTol', autocomplete: 'off'}, dirty))]),
    F.kind === 'hold' ? h('p', 'Holds are averaged only when their measured temperatures match. For each sample the mean, lowest, highest, first and last temperature on its hold rows are compared across all samples together (largest minus smallest). Leave the tolerance empty to average equal temperatures only. If your holds differ, enter the difference you can defend; it is saved and shown with the result. No value is suggested.', {class: 'subtle', id: 'batchTempHelp'}) : null,
    items.length ? tableOf(['Use', 'Sample', 'Data', F.kind === 'ramp' ? 'Segment for this sample' : 'Adjust this dataset', 'Exclude', 'Reason'], rows) : h('p', 'No compatible samples.', {class: 'subtle'}),
    C.el('div', {class: 'row'}, [C.btn('Preview batch', async () => { const r = await C.guard(async () => C.api('protocols/batch/preview', {spec: await spec()}), r => `Preview: ${r.counts.valid} valid, ${r.counts.invalid} invalid, ${r.counts.excluded} excluded · nothing applied yet.`); if (r) { setResult(st, r); st.spec = await spec(); rerender(); } }, 'primary', {id: 'batchPreview'}),
      C.btn('Apply to valid samples', async () => { const name = prompt('Name for this batch record', 'Batch'); if (name === null) return;
        const r = await C.guard(() => C.api('protocols/batch/apply', {spec: st.spec, expected_preview_sha256: st.result.preview_sha256, name}), r => `Applied to ${r.applied.length} sample(s): ${r.applied.join(', ') || 'none'} · saved as ${r.analysis_id}.`);
        if (r) { PS.state = r.state; setResult(st, r.preview, r.state.sources_revision); await C.refreshStudio(); } }, 'outline', {id: 'batchApply', 'data-needs-fresh': 'true', disabled: !st.result || st.dirty})])]));
  const r = st.result; if (!r) return;
  body.append(stale(st, 'preview'));
  const hold = r.settings.kind === 'hold';
  body.append(box('Per-sample preview', [tableOf(['Sample', 'Status', 'Segment / hold', hold ? 'Measured temperature in the hold' : 'Windows (rows)', 'Declared units', hold ? 'Reasons and warnings' : 'Reasons'], r.rows.map(x => [x.sample_id + (x.adjusted ? ' (adjusted)' : ''), x.status,
    x.segment ? `${x.segment.segment_index}: ${x.segment.direction}, ${C.fmt(x.segment.temperature_min_c)}–${C.fmt(x.segment.temperature_max_c)} °C` : x.hold ? `${x.hold.row_start}–${x.hold.row_end} (${x.hold.n_rows} rows)` : '—',
    hold ? (x.measured_temperature?.text || '—') : (x.windows || []).map(w => w.valid ? `${w.label}: ${w.row_id_start}–${w.row_id_end} (${w.n_rows})` : `${w.label}: ${w.reason}`).join('; ') || '—',
    x.declared_units ? Object.entries(x.declared_units).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(', ') : '—', [...(x.reasons || []), ...(hold ? x.warnings || [] : [])].join('; ') || '—']), 'data-table proto-results'), notes(r.warnings)]));
  body.append(box('Replicate summary', [hold ? h('p', `Measured-temperature tolerance: ${toleranceText(r)}`, {id: 'batchTolUsed'}) : null, tableOf(['Result', 'Mean', 'SD (n−1)', 'n', 'Unit', ...(hold ? ['Pooled conditions (s, °C)', 'Measured temperature check'] : []), 'Individual values', 'Not used'], r.summaries.map(s => [s.label, s.valid ? C.fmt(s.mean) : `withheld: ${s.reason}`, s.sd == null ? '—' : C.fmt(s.sd), s.n == null ? '—' : String(s.n), s.unit,
    ...(hold ? [conditionText(s.conditions), s.temperature.reason ? 'does not match — see reason' : s.temperature.text] : []),
    s.individual.map(i => `${i.sample_id}: ${i.valid ? C.fmt(i.value) : 'invalid'}`).join('; '), (s.skipped || []).join(', ') || '—']), 'data-table proto-results'),
    h('p', `Preview ${short(r.preview_sha256)} · ${r.definition}`, {class: 'proto-limits'})]));
}

// ------------------------------------------------------------------ saved analyses
const chip = s => C.el('span', {class: 'status-label ' + s, text: s});
async function savedView(body) {
  const an = PS.state.analyses;
  if (!an.length) { body.append(h('p', 'No saved protocol analyses. Preview an analysis and save it; it is stored in the .vdma project with its settings and source hashes.', {class: 'subtle'})); return; }
  body.append(box('Saved analyses', [tableOf(['ID', 'Kind', 'Name', 'Saved', 'Status', ''], an.map(a => [a.id, a.kind, a.name, a.saved_at,
    C.el('span', {}, a.stale_reason ? [chip('stale'), `: ${a.stale_reason}`] : a.withheld_reason ? [chip('withheld'), `: ${a.withheld_reason}`] : chip('current')),
    C.el('span', {class: 'row'}, [
      C.btn('Open', async () => { PS.saved.open = await C.guard(() => C.api('protocols/analysis/' + encodeURIComponent(a.id))); rerender(); }, 'outline small', {'aria-label': `Open ${a.id}`}),
      a.stale_reason || (a.withheld_reason && a.kind === 'batch') ? C.btn('Review & confirm', async () => { const r = await C.guard(() => C.api(`protocols/analysis/${encodeURIComponent(a.id)}/confirm`, {}), `${a.id} confirmed on the current data.`); if (r) { PS.state = r.state; PS.saved.open = r.view; rerender(); } }, 'outline small', {'aria-label': `Confirm ${a.id}`}) : null,
      (a.stale_reason || a.withheld_reason) && a.kind === 'cycles' ? C.btn('Re-select cycles', () => reselectCycles(a.id), 'outline small', {'aria-label': `Re-select cycles of ${a.id}`}) : null,
      C.btn('CSV', () => C.guard(() => C.download(`protocols/analysis/${encodeURIComponent(a.id)}/csv`), n => `Exported ${n}`), 'outline small', {disabled: !!(a.stale_reason || a.withheld_reason), 'aria-label': `Export ${a.id} CSV`}),
      C.btn('JSON', () => C.guard(() => C.download(`protocols/analysis/${encodeURIComponent(a.id)}/json`), n => `Exported ${n}`), 'outline small', {disabled: !!(a.stale_reason || a.withheld_reason), 'aria-label': `Export ${a.id} JSON`}),
      C.btn('Delete', async () => { const st = await C.guard(() => C.api('protocols/analysis/' + encodeURIComponent(a.id), undefined, 'DELETE'), `${a.id} deleted.`); if (st) { PS.state = st; PS.saved.open = null; rerender(); } }, 'outline small', {'aria-label': `Delete ${a.id}`})])]))]));
  const v = PS.saved.open; if (!v) return;
  const kids = [h('p', `${v.analysis.id} · ${v.analysis.kind} · settings ${JSON.stringify(v.analysis.spec)}`, {class: 'subtle'})];
  if (v.stale) kids.push(h('p', v.stale_reason, {class: 'proto-stale', role: 'alert'}));
  else if (v.error) kids.push(h('p', v.error, {class: 'error'}));
  else kids.push(notes(savedSummary(v.analysis.kind, v.result), 'proto-summary'), C.el('pre', {class: 'import-pre', text: JSON.stringify(v.result, (k, x) => (k === 'series' || k === 'definitions') ? `[${Array.isArray(x) ? x.length + ' rows' : '…'} — see CSV/JSON export]` : x, 1).slice(0, 6000)}));
  if (!v.stale && !v.error && v.analysis.kind !== 'batch') kids.splice(1, 0, sendRow(v));
  body.append(box(`Saved analysis ${v.analysis.name}`, kids));
}

// Only a saved, current analysis can be sent: the figure then names a record that holds the same settings.
function sendRow(v) {
  const {id, kind, saved_at} = v.analysis, inVitriFit = C.inVitriFit, F = PS.saved.send || (PS.saved.send = {});
  const options = kind === 'hold' ? [['value', `Measured ${v.result.signal_symbol}`], ['retention_percent', 'Retention (%)']] : [['storage', 'Storage modulus'], ['loss', 'Loss modulus'], ['tan_delta', 'tan δ']];
  if (!options.some(o => o[0] === F.quantity)) F.quantity = '';
  return C.el('div', {class: 'row'}, [C.field('Curves', select(F, 'quantity', options, {id: 'protoSendQuantity'})),
    C.btn('Send to Figure Studio', () => C.guard(async () => {
      if (!F.quantity) throw Error('Choose which curves to send');
      const transfer = await C.api(`protocols/analysis/${encodeURIComponent(id)}/figure`, {quantity: F.quantity, saved_at});
      window.parent.postMessage({type: 'vitrifit-figure-transfer', transfer}, location.origin);
      return transfer;
    }, t => `${t.plot.traces.length} curve(s) sent to Figure Studio with the settings and sources of ${id}.`), 'outline', {id: 'protoSend', disabled: !inVitriFit,
      title: inVitriFit ? 'Copies the measured values. This analysis stays as it is.' : 'Open this studio from VitriFit to send curves'})]);
}

// The curve reaches the chosen time or temperature again between other rows than the measured one that was read.
const againText = m => m?.valid && m.also_crossed?.length ? ` (also reached between ${m.also_crossed.map(p => p.join('–')).join(', ')})` : '';
const choiceText = c => c ? Object.entries(c).filter(([k]) => k !== 'definition').map(([k, v]) => `${k}: ${Array.isArray(v) ? v.map(C.fmt).join('–') : C.fmt(v)}`).join(', ') : '—';
const COND_NAMES = {start_s: 'start', end_s: 'end', reference_s: 'reference', time_s: 'at', setpoint_c: 'set point', slope_interval_s: 'slope'};
const toleranceText = r => r.settings.temperature_tolerance_c == null ? 'none entered' : `${r.settings.temperature_tolerance_c} °C (researcher’s choice)`;
function conditionText(c) {
  if (!c) return 'not pooled — see reason';
  return Object.entries(c).map(([k, v]) => `${COND_NAMES[k] || k} ${v == null ? 'none' : Array.isArray(v) ? v.map(C.fmt).join('–') + ' s' : C.fmt(v) + (k === 'setpoint_c' ? ' °C' : ' s')}`).join(', ');
}

function savedSummary(kind, r) {
  if (kind === 'hold') return [...r.warnings, ...[...r.evaluations, r.end_of_hold].map(e => `${r.signal_symbol} at ${e.label}: ${e.valid ? `retention ${C.fmt(e.retention_percent)} %` : 'withheld — ' + e.reason}`),
    `Measured temperature: ${r.measured_temperature.text}`];
  if (kind === 'cycles') return r.rows.map(x => x.valid ? `${x.sample_id} ${x.cycle_label} (${x.direction}${x.role ? ', ' + x.role : ''})` : `${x.sample_id}: ${x.reason}`);
  if (kind === 'multifrequency') return [...r.rows.map(x => `${x.label}: ${x.valid ? Object.entries(x.metrics).map(([k, m]) => `${k} ${valid(m)}`).join(', ') : x.reason}`),
    r.arrhenius ? (r.arrhenius.valid ? `Apparent Ea ${C.fmt(r.arrhenius.ea_kj_mol)} kJ/mol (95 % ${C.fmt(r.arrhenius.ea_ci95_j_mol[0] / 1000)}–${C.fmt(r.arrhenius.ea_ci95_j_mol[1] / 1000)})` : r.arrhenius.reason) : 'No Arrhenius fit requested'];
  return [`${r.counts.valid} valid, ${r.counts.invalid} invalid, ${r.counts.excluded} excluded`,
    ...(r.settings.kind === 'hold' ? [...r.rows.filter(x => x.measured_temperature).map(x => `${x.sample_id} measured temperature: ${x.measured_temperature.text}`), `Measured-temperature tolerance: ${toleranceText(r)}`] : []),
    ...r.summaries.map(x => `${x.label}: ${x.valid ? `${C.fmt(x.mean)} ± ${x.sd == null ? '—' : C.fmt(x.sd)} ${x.unit} (n = ${x.n})${x.temperature ? ` · ${x.temperature.text}` : ''}` : 'withheld — ' + x.reason}`)];
}

export function resetProtocols() { PS.state = null; PS.data = {}; PS.traces = {}; for (const k of ['hold', 'cyc', 'mf', 'batch']) { PS[k].result = null; PS[k].dirty = false; } PS.batch.form.temp_tol = ''; PS.cyc.segments = {}; PS.cyc.proposedThr = null; PS.cyc.replace = null; PS.saved.open = null; }
