// VitriFit DMA — browser UI. All numbers come from the local Python engine; the browser only
// displays them and sends confirmed recipes. Temperature display unit changes display only.
import {dataToImagePoint, imagePointToData, dragExceeded} from './vendor/kpa_plot_geometry.mjs';

const $ = s => document.querySelector(s);
const K0 = 273.15;
const METHODS = {
  talpha: 'Tα (tan δ peak)', loss: 'E″ peak', onset: 'E′ onset (tangents)',
  glassy: 'E′ glassy (window)', rubbery: 'E′ rubbery & ν (window)'};
const TEMP_QUANTITIES = new Set(['tan_delta_peak_temperature', 'loss_modulus_peak_temperature', 'storage_modulus_onset']);
const S = {state: null, tab: 'dma', sel: null, traces: {}, method: 'talpha', pending: null, onsetGlassy: null,
  zoom: null, mode: 'inspect', tempUnit: '°C', logE: true, showLoss: false, showCandidates: true,
  drawer: false, resultTab: 'parameters', results: 'open', explorer: true, page: 0, hover: null,
  fig: {preview: null, checks: [], busy: false, timer: null, error: null, zoom: 1.5, font: null}};

// ------------------------------------------------------------------ helpers
function el(tag, attrs = {}, kids = []) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'text') n.textContent = v; else if (k === 'class') n.className = v;
    else if (k.startsWith('on')) n[k] = v; else if (k === 'checked' || k === 'value' || k === 'disabled' || k === 'selected') n[k] = v;
    else n.setAttribute(k, v === true ? '' : v);
  }
  for (const c of [].concat(kids)) if (c != null) n.append(c);
  return n;
}
const btn = (text, onclick, cls = '', attrs = {}) => el('button', {text, onclick, class: cls, ...attrs});
const field = (label, input) => el('label', {class: 'field'}, [el('span', {text: label}), input]);
function fmt(v, sig = 4) {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  if (v === 0) return '0';
  const a = Math.abs(v);
  if (a >= 1e5 || a < 1e-3) return v.toExponential(sig - 1).replace(/\.?0+e/, 'e');
  return String(Number(v.toPrecision(sig)));
}
const tDisp = c => S.tempUnit === 'K' ? c + K0 : c;          // °C -> display
const tFromDisp = d => S.tempUnit === 'K' ? d - K0 : d;      // display -> °C
const tText = (c, sig = 4) => fmt(tDisp(c), sig);
function status(msg, error = false) { const s = $('#status'); s.textContent = msg; s.classList.toggle('error', error); }
async function api(path, body, method) {
  const opts = body === undefined ? {method: method || 'GET'} : {method: method || 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
  const r = await fetch('/api/' + path, opts);
  const ct = r.headers.get('Content-Type') || '';
  if (!ct.includes('application/json') || r.headers.get('Content-Disposition')) {
    if (!r.ok) throw Error('Request failed');
    return r;
  }
  const j = await r.json();
  if (!r.ok) throw Error(j.error || 'Request failed');
  return j;
}
async function download(path, body) {
  const r = await api(path, body);
  const blob = await r.blob();
  const cd = r.headers.get('Content-Disposition') || '';
  const name = (cd.match(/filename="([^"]+)"/) || [])[1] || 'download';
  const a = el('a', {href: URL.createObjectURL(blob), download: name});
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  return name;
}
const toB64 = buf => { let s = ''; const b = new Uint8Array(buf); for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode(...b.subarray(i, i + 0x8000)); return btoa(s); };
async function guard(fn, okMsg) {
  try { const r = await fn(); if (okMsg) status(typeof okMsg === 'function' ? okMsg(r) : okMsg); return r; }
  catch (e) { status(e.message, true); return null; }
}
const sample = id => S.state?.samples.find(s => s.sample_id === id);
const color = id => { const i = S.state.samples.findIndex(s => s.sample_id === id); return S.state.figure_format.colors?.[id] || S.state.palette[i % S.state.palette.length]; };

// ------------------------------------------------------------------ data flow
async function refresh(state) {
  S.state = state || await api('state');
  const ids = S.state.samples.map(s => s.sample_id);
  if (!ids.includes(S.sel)) { S.sel = ids[0] || null; S.pending = null; S.onsetGlassy = null; S.zoom = null; }
  for (const k of Object.keys(S.traces)) if (!ids.includes(k)) delete S.traces[k];
  await ensureTraces();
  render();
}
async function ensureTraces() {
  const need = S.state.samples.filter(s => (s.sample_id === S.sel || s.visible) && !S.traces[s.sample_id]);
  for (const s of need) S.traces[s.sample_id] = await api('trace/' + encodeURIComponent(s.sample_id));
}
async function setRecipe(sid, recipe, msg) {
  const r = await guard(() => api(`sample/${encodeURIComponent(sid)}/recipe`, {recipe}));
  if (!r) return false;
  S.traces[sid] = r.trace;
  await refresh(r.state);
  const s = sample(sid);
  status(s.errors.length ? 'Recipe saved · ' + s.errors.join(' · ') : (msg || 'Analysis recomputed from the confirmed windows.'), s.errors.length > 0);
  return true;
}
const recipeOf = sid => JSON.parse(JSON.stringify(sample(sid).recipe));

// ------------------------------------------------------------------ render root
function render() {
  const st = S.state;
  $('#breadcrumb').textContent = 'Local workspace / ' + st.name;
  $('#topTag').hidden = !st.synthetic;
  $('#statusRight').textContent = `Engine ${st.engine_version} · local only`;
  $('#body').classList.toggle('no-explorer', !S.explorer);
  for (const b of document.querySelectorAll('#tabs [role=tab]')) b.setAttribute('aria-selected', String(b.dataset.tab === S.tab));
  $('#settingsBtn').hidden = S.tab === 'figure';
  $('#settingsBtn').classList.toggle('active', S.drawer);
  $('#settingsBtn').setAttribute('aria-expanded', String(S.drawer));
  renderExplorer();
  const main = $('#main'); main.replaceChildren();
  const showDrawer = S.drawer && S.tab !== 'figure' && S.sel;
  $('#content').classList.toggle('with-drawer', !!showDrawer);
  if (!st.samples.length) { main.append(emptyView()); renderDrawer(false); return; }
  if (S.tab === 'data') renderData(main); else if (S.tab === 'figure') renderFigure(main); else renderDMA(main);
  renderDrawer(showDrawer);
}
function emptyView() {
  return el('div', {class: 'empty'}, [el('div', {}, [el('h2', {text: 'No DMA data yet'}),
    el('p', {text: 'Import CSV, TXT or XLSX exports of temperature ramps (E′, E″ and/or tan δ versus temperature).'}),
    el('div', {class: 'row'}, [btn('Import files…', openImport, 'primary'), btn('Load synthetic demo', loadDemo, 'outline')])])]);
}
async function loadDemo() { const st = await guard(() => api('demo', {}), 'Synthetic demo loaded · generated curves, not measurements.'); if (st) { S.traces = {}; S.sel = null; S.tab = 'dma'; await refresh(st); } }

// ------------------------------------------------------------------ explorer
function renderExplorer() {
  const ex = $('#explorer'); ex.replaceChildren();
  ex.append(el('div', {class: 'side-title'}, [el('span', {text: 'Samples'}), btn('‹', () => { S.explorer = false; render(); }, '', {'aria-label': 'Hide sample explorer'})]));
  ex.append(el('div', {class: 'side-actions'}, [btn('+ Import', openImport, 'outline'), S.state.samples.length ? null : btn('Demo', loadDemo, 'outline')]));
  ex.append(el('div', {class: 'section-label', text: 'SELECT · PLOT'}));
  const list = el('div', {class: 'series-list'});
  for (const s of S.state.samples) {
    const vis = el('input', {type: 'checkbox', checked: s.visible, title: 'Show on graph', 'aria-label': 'Show ' + s.label + ' on graph'});
    vis.onchange = () => guard(async () => { await refresh(await api(`sample/${encodeURIComponent(s.sample_id)}/meta`, {visible: vis.checked})); });
    list.append(el('div', {class: 'sample-row'}, [
      el('button', {class: 'dataset' + (s.sample_id === S.sel ? ' selected' : ''), onclick: () => select(s.sample_id), title: s.filename},
        [el('span', {class: 'swatch', style: `background:${color(s.sample_id)}`}), el('span', {class: 'ds-name', text: s.label})]), vis]));
  }
  ex.append(list);
  if (S.sel) { const s = sample(S.sel); ex.append(el('div', {class: 'side-meta', text: `${s.n_rows} rows · ${s.segments.length} segment(s) · ${s.filename}`})); }
  ex.append(el('div', {class: 'section-label', text: 'REPLICATES'}));
  const avg = el('input', {type: 'checkbox', checked: S.state.averaging});
  avg.onchange = () => guard(async () => refresh(await api('groups', {enabled: avg.checked, groups: S.state.groups})), avg.checked ? 'Mean ± SD shown for the groups you defined.' : 'Averaging off · individual samples only.');
  ex.append(el('label', {class: 'visibility'}, [el('span', {text: 'Calculate mean ± SD'}), avg]));
  ex.append(el('div', {class: 'side-meta', text: S.state.groups.length ? S.state.groups.map(g => `${g.name} (n=${g.members.length})`).join(' · ') : 'No groups defined.'}));
  ex.append(el('div', {class: 'side-actions'}, [btn('Groups…', openGroups, 'outline', {disabled: !S.state.samples.length})]));
  ex.append(el('div', {class: 'side-footer'}, [el('div', {class: 'section-label', text: 'RESULTS'}),
    el('div', {class: 'side-actions'}, [btn('CSV', () => guard(() => download('results.csv'), n => 'Saved ' + n), 'outline', {disabled: !S.state.samples.length}),
      btn('JSON', () => guard(() => download('results.json'), n => 'Saved ' + n), 'outline', {disabled: !S.state.samples.length})])]));
}
async function select(id) {
  S.sel = id; S.pending = null; S.onsetGlassy = null; S.zoom = null; S.page = 0;
  await ensureTraces(); render();
}

// ------------------------------------------------------------------ DMA tab
function currentSegment() { return sample(S.sel).segment; }
function renderDMA(main) {
  const s = sample(S.sel);
  const segSel = el('select', {'aria-label': 'Segment'});
  s.segments.forEach(g => segSel.append(el('option', {value: g.segment_index, selected: g.segment_index === s.recipe.segment,
    text: `${g.segment_index + 1} · ${g.direction} ${tText(g.temperature_start_c)}→${tText(g.temperature_end_c)}`})));
  segSel.onchange = () => { const r = recipeOf(S.sel); r.segment = Number(segSel.value); S.pending = null; S.zoom = null; setRecipe(S.sel, r, 'Segment changed · analysis recomputed on the new segment.'); };
  const sampleSel = el('select', {'aria-label': 'Sample'});
  S.state.samples.forEach(x => sampleSel.append(el('option', {value: x.sample_id, text: x.label, selected: x.sample_id === S.sel})));
  sampleSel.onchange = () => select(sampleSel.value);
  const methodSel = el('select', {'aria-label': 'Method', id: 'methodSelect'});
  Object.entries(METHODS).forEach(([k, v]) => methodSel.append(el('option', {value: k, text: v, selected: k === S.method})));
  methodSel.onchange = () => { S.method = methodSel.value; S.pending = null; S.onsetGlassy = null; S.mode = 'select'; render(); status(methodHint()); };
  const winText = S.pending ? `${tText(S.pending[0])} – ${tText(S.pending[1])} ${S.tempUnit}` : 'Drag on graph';
  main.append(el('div', {class: 'analysis-toolbar'}, [el('span', {class: 'action-label', text: 'ANALYSIS'}),
    el('div', {class: 'field-inline'}, [el('label', {text: 'Sample'}), sampleSel]),
    el('div', {class: 'field-inline'}, [el('label', {text: 'Segment'}), segSel]),
    el('div', {class: 'field-inline'}, [el('label', {text: 'Method'}), methodSel]),
    btn('', numericWindow, 'outline toolbar-btn', {id: 'windowBtn'}),
    el('div', {class: 'spacer'}),
    btn(S.method === 'onset' && !S.onsetGlassy ? 'Confirm glassy window' : 'Confirm window', confirmPending, 'primary', {id: 'confirmBtn', disabled: !S.pending})]));
  $('#windowBtn').append(el('span', {class: 'inline-label', text: 'Window'}), el('strong', {text: winText}));
  // graph toolbar
  const unit = el('select', {'aria-label': 'Temperature display unit', id: 'tempUnit', title: 'Display only · analysis uses °C internally'});
  ['°C', 'K'].forEach(u => unit.append(el('option', {value: u, text: u, selected: u === S.tempUnit})));
  unit.onchange = () => { S.tempUnit = unit.value; render(); status('Temperature display: ' + S.tempUnit + ' · stored values and analysis unchanged.'); };
  const group = el('div', {class: 'group'});
  for (const [m, label] of [['inspect', 'Inspect'], ['zoom', 'Zoom'], ['select', 'Select interval']])
    group.append(btn(label, () => { S.mode = m; render(); status(m === 'select' ? methodHint() : m === 'zoom' ? 'Drag horizontally to zoom the temperature axis.' : 'Hover to read values; click a ▲ candidate to propose its window.'); }, m === S.mode ? 'active' : '', {'aria-pressed': String(m === S.mode)}));
  main.append(el('div', {class: 'display-toolbar'}, [el('span', {class: 'action-label', text: 'GRAPH'}),
    el('div', {class: 'time-unit'}, [el('label', {class: 'inline-label', for: 'tempUnit', text: 'Temp'}), unit]), group,
    btn('Reset view', () => { S.zoom = null; render(); }, ''), el('div', {class: 'hline'}),
    btn('Log E′', () => { S.logE = !S.logE; render(); }, S.logE ? 'active' : '', {'aria-pressed': String(S.logE)}),
    btn('E″', () => { S.showLoss = !S.showLoss; render(); }, S.showLoss ? 'active' : '', {'aria-pressed': String(S.showLoss)}),
    btn('Peak candidates', () => { S.showCandidates = !S.showCandidates; render(); }, S.showCandidates ? 'active' : '', {'aria-pressed': String(S.showCandidates)})]));
  if (S.pending || S.onsetGlassy) {
    const bar = el('div', {class: 'range-pending'});
    if (S.onsetGlassy) bar.append(el('span', {text: `Glassy tangent window ${tText(S.onsetGlassy[0])}–${tText(S.onsetGlassy[1])} ${S.tempUnit} kept · now select the transition window.`}));
    if (S.pending) bar.append(el('span', {text: `Proposed ${pendingName()} window ${tText(S.pending[0])} – ${tText(S.pending[1])} ${S.tempUnit} · not yet analysed.`}),
      btn('Confirm', confirmPending, 'primary'), btn('Edit…', numericWindow, 'outline'));
    bar.append(btn('Discard', () => { S.pending = null; S.onsetGlassy = null; render(); status('Proposed window discarded.'); }, 'outline'));
    main.append(bar);
  }
  const canvas = el('canvas', {id: 'chart', role: 'img', 'aria-label': `E′ and tan δ versus temperature for ${s.label}`});
  const caption = el('p', {class: 'chart-caption', id: 'caption', text: 'Hover the graph to read measured rows.'});
  const sheet = el('div', {class: 'canvas-sheet'}, [
    el('div', {class: 'chart-title'}, [el('div', {}, [el('h2', {text: s.label}), el('p', {text: `${s.segment.direction} segment ${s.segment.segment_index + 1} · ${s.filename}` + (s.heating_rate ? ` · ${fmt(s.heating_rate.value, 3)} °C/min` : '')})]),
      el('span', {class: 'subtle', text: `E′ (MPa) left · tan δ right`})]),
    el('div', {class: 'chart-frame'}, [canvas]), caption]);
  main.append(el('div', {class: 'canvas-wrap'}, [sheet]));
  main.append(renderResults());
  setupChart(canvas);
}
function methodHint() {
  return {talpha: 'Drag across one tan δ peak (or click a ▲ candidate). Each confirmed window gives one Tα.',
    loss: 'Drag across the E″ peak.', onset: S.onsetGlassy ? 'Drag the steep transition region of log E′.' : 'First drag a glassy region of log E′ (before the drop).',
    glassy: 'Drag a glassy-plateau window; E′ mean ± SD is reported.', rubbery: 'Drag a rubbery-plateau window; E′ and ν = E′/3RT are reported.'}[S.method];
}
function pendingName() { return S.method === 'onset' ? (S.onsetGlassy ? 'transition tangent' : 'glassy tangent') : METHODS[S.method]; }
function numericWindow() {
  const seg = currentSegment();
  const init = S.pending || [seg.temperature_min_c, seg.temperature_max_c];
  const lo = el('input', {type: 'number', step: 'any', value: fmt(tDisp(init[0]), 6), 'aria-label': 'Lower temperature'});
  const hi = el('input', {type: 'number', step: 'any', value: fmt(tDisp(init[1]), 6), 'aria-label': 'Upper temperature'});
  modal('Window for ' + pendingName(), [el('div', {class: 'fields2'}, [field(`From (${S.tempUnit})`, lo), field(`To (${S.tempUnit})`, hi)]),
    el('p', {class: 'subtle', text: 'Only measured rows of the selected segment inside the window are used.'})],
  [btn('Cancel', closeModal, 'outline'), btn('Propose', () => {
    const a = tFromDisp(Number(lo.value)), b = tFromDisp(Number(hi.value));
    if (!(Number.isFinite(a) && Number.isFinite(b)) || a === b) { status('Enter two different finite temperatures.', true); return; }
    S.pending = [Math.min(a, b), Math.max(a, b)]; closeModal(); render(); status('Window proposed · confirm to analyse.');
  }, 'primary')]);
}
async function confirmPending() {
  if (!S.pending) return;
  const r = recipeOf(S.sel), [lo, hi] = S.pending.map(v => Number(v.toFixed(6)));
  if (S.method === 'talpha' || S.method === 'loss') {
    const key = S.method === 'talpha' ? 'peaks' : 'loss_peaks', base = S.method === 'talpha' ? 'Tα' : 'E″ peak';
    if (r[key].length === 1 && r[key][0].label === base) r[key][0].label = base + '1';
    r[key].push({label: r[key].length ? base + (r[key].length + 1) : base, t_low: lo, t_high: hi});
  } else if (S.method === 'onset') {
    if (!S.onsetGlassy) { S.onsetGlassy = [lo, hi]; S.pending = null; render(); status('Glassy window kept · now drag the transition window.'); return; }
    r.onset = {glassy: S.onsetGlassy, transition: [lo, hi]}; S.onsetGlassy = null;
  } else {
    r[S.method === 'glassy' ? 'glassy_modulus' : 'rubbery_modulus'] = {mode: 'window', t_low: lo, t_high: hi};
  }
  S.pending = null;
  await setRecipe(S.sel, r, `${METHODS[S.method]} analysed on the confirmed window.`);
}

// ------------------------------------------------------------------ chart
const PAD = {l: 64, r: 58, t: 14, b: 40};
function niceTicks(lo, hi, n) {
  const span = hi - lo; if (!(span > 0)) return [lo];
  const step0 = span / n, mag = 10 ** Math.floor(Math.log10(step0)), r = step0 / mag;
  const step = (r < 1.5 ? 1 : r < 3 ? 2 : r < 7 ? 5 : 10) * mag;
  const out = []; for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(Number(v.toPrecision(12)));
  return out;
}
function chartModel(w, h) {
  const s = sample(S.sel), tr = S.traces[S.sel], seg = s.segment;
  const idx = []; for (let i = seg.row_start; i <= seg.row_end; i++) idx.push(i);
  const xs = idx.map(i => tr.temperature_c[i]);
  const xmin = S.zoom ? S.zoom[0] : Math.min(...xs), xmax = S.zoom ? S.zoom[1] : Math.max(...xs);
  const inView = i => tr.temperature_c[i] >= xmin && tr.temperature_c[i] <= xmax;
  const others = S.state.samples.filter(o => o.sample_id !== S.sel && o.visible && S.traces[o.sample_id]);
  let ev = [], tv = [];
  const collect = (t, ids) => { for (const i of ids) if (t.temperature_c[i] >= xmin && t.temperature_c[i] <= xmax) { ev.push(t.storage_pa[i] / 1e6); if (S.showLoss) ev.push(t.loss_pa[i] / 1e6); tv.push(t.tan_delta[i]); } };
  collect(tr, idx);
  for (const o of others) { const g = o.segment, t = S.traces[o.sample_id], ids = []; for (let i = g.row_start; i <= g.row_end; i++) ids.push(i); collect(t, ids); }
  ev = ev.filter(v => v > 0 || !S.logE);
  let ymin = Math.min(...ev), ymax = Math.max(...ev);
  if (S.logE) { ymin /= 1.5; ymax *= 1.5; } else { const p = (ymax - ymin) * 0.06 || 1; ymin -= p; ymax += p; }
  const tmax = Math.max(...tv) * 1.12 || 1;
  const box = [PAD.l, PAD.t, w - PAD.r, h - PAD.b];
  return {s, tr, seg, idx, others, box, X: {min: xmin, max: xmax, scale: 'linear'}, Y: {min: ymin, max: ymax, scale: S.logE ? 'log' : 'linear'},
    Y2: {min: 0, max: tmax, scale: 'linear'}, inView};
}
function setupChart(canvas) {
  const frame = canvas.parentElement;
  const draw = () => drawChart(canvas);
  new ResizeObserver(draw).observe(frame);
  let drag = null;
  const pos = e => { const r = canvas.getBoundingClientRect(); return {x: e.clientX - r.left, y: e.clientY - r.top}; };
  canvas.onpointerdown = e => {
    const p = pos(e), m = canvas._model; if (!m) return;
    const d = imagePointToData(p, m.box, m.X, m.Y);
    if (S.mode === 'inspect') { const c = hitCandidate(p, m); if (c) { S.method = 'talpha'; S.pending = c.suggested_window_c.slice(); render(); status(`Candidate at ${tText(c.temperature_c)} ${S.tempUnit} · suggested window proposed; adjust or confirm.`); } return; }
    if (!d.inside) return;
    drag = {start: p, x0: d.x}; canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = e => {
    const p = pos(e), m = canvas._model; if (!m) return;
    if (drag) { drag.now = p; drawChart(canvas, drag); return; }
    hover(p, m);
  };
  canvas.onpointerup = e => {
    const m = canvas._model; if (!drag || !m) { drag = null; return; }
    const p = pos(e), d = drag; drag = null;
    if (!dragExceeded(d.start, p)) { drawChart(canvas); return; }
    const x1 = Math.max(m.X.min, Math.min(m.X.max, imagePointToData({x: p.x, y: d.start.y}, m.box, m.X, m.Y).x));
    const lo = Math.min(d.x0, x1), hi = Math.max(d.x0, x1);
    if (S.mode === 'zoom') { S.zoom = [lo, hi]; render(); status(`Zoom ${tText(lo)}–${tText(hi)} ${S.tempUnit} · Reset view to restore.`); }
    else { S.pending = [lo, hi]; render(); status(`Proposed ${pendingName()} window · confirm to analyse or Discard.`); }
  };
  canvas.onpointerleave = () => { if (!drag) $('#caption').textContent = 'Hover the graph to read measured rows.'; };
}
function hitCandidate(p, m) {
  if (!S.showCandidates) return null;
  for (const c of m.tr.candidates) {
    const q = dataToImagePoint({x: c.temperature_c, y: Math.max(c.tan_delta, 1e-12)}, m.box, m.X, m.Y2);
    if (Math.hypot(q.x - p.x, q.y - 9 - p.y) < 11) return c;
  }
  return null;
}
function hover(p, m) {
  const d = imagePointToData(p, m.box, m.X, m.Y);
  if (!d.inside) return;
  let best = null, bd = Infinity;
  for (const i of m.idx) { const dd = Math.abs(m.tr.temperature_c[i] - d.x); if (dd < bd) { bd = dd; best = i; } }
  if (best == null) return;
  const t = m.tr;
  $('#caption').textContent = `${t.row_ids[best]} · T ${tText(t.temperature_c[best])} ${S.tempUnit} · E′ ${fmt(t.storage_pa[best] / 1e6)} MPa · E″ ${fmt(t.loss_pa[best] / 1e6)} MPa · tan δ ${fmt(t.tan_delta[best])}`;
  canvas_cursor(m, best);
}
function canvas_cursor(m, i) {
  const c = $('#chart'); if (!c) return; drawChart(c);
  const ctx = c.getContext('2d'), x = dataToImagePoint({x: m.tr.temperature_c[i], y: m.Y.min}, m.box, m.X, m.Y).x;
  ctx.save(); ctx.strokeStyle = '#2b9379'; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(x, m.box[1]); ctx.lineTo(x, m.box[3]); ctx.stroke(); ctx.restore();
}
function drawChart(canvas, drag) {
  const frame = canvas.parentElement, dpr = window.devicePixelRatio || 1;
  const w = Math.max(frame.clientWidth - 18, 120), h = Math.max(frame.clientHeight, 110);
  canvas.width = w * dpr; canvas.height = h * dpr; canvas.style.height = h + 'px';
  const ctx = canvas.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
  if (!S.sel || !S.traces[S.sel] || w < PAD.l + PAD.r + 40 || h < PAD.t + PAD.b + 30) { canvas._model = null; return; }
  const m = chartModel(w, h); canvas._model = m;
  const [L, T, R, B] = m.box, small = w < 480;
  const P = (x, y, ax = m.Y) => dataToImagePoint({x, y}, m.box, m.X, ax);
  ctx.font = `${small ? 10 : 11}px Inter, Segoe UI, Arial, sans-serif`;
  // windows of confirmed items
  const band = (lo, hi, fill, label) => { const a = Math.max(L, P(lo, m.Y.max).x), b = Math.min(R, P(hi, m.Y.max).x); if (b <= a) return; ctx.fillStyle = fill; ctx.fillRect(a, T, b - a, B - T); if (label) { ctx.fillStyle = '#4e625c'; ctx.textAlign = 'left'; ctx.fillText(label, a + 3, T + 12); } };
  for (const it of m.s.items) {
    const ws = it.window ? [it.window] : [it.glassy?.window, it.transition?.window].filter(Boolean);
    for (const wnd of ws) band(wnd.t_low_c, wnd.t_high_c, it.valid ? '#20594d0d' : '#8d601c14', null);
  }
  if (S.onsetGlassy) band(S.onsetGlassy[0], S.onsetGlassy[1], '#5276ac22', 'glassy');
  if (S.pending) band(S.pending[0], S.pending[1], '#2b937933', 'proposed');
  if (drag?.now) { const a = Math.min(drag.start.x, drag.now.x), b = Math.max(drag.start.x, drag.now.x); ctx.fillStyle = S.mode === 'zoom' ? '#5276ac22' : '#2b937933'; ctx.fillRect(Math.max(a, L), T, Math.min(b, R) - Math.max(a, L), B - T); }
  // axes and grid
  ctx.strokeStyle = '#344a43'; ctx.lineWidth = 1; ctx.strokeRect(L, T, R - L, B - T);
  ctx.fillStyle = '#344a43'; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
  for (const c of niceTicks(tDisp(m.X.min), tDisp(m.X.max), small ? 4 : 7).map(tFromDisp)) { const x = P(c, m.Y.min).x; ctx.beginPath(); ctx.moveTo(x, B); ctx.lineTo(x, B - 5); ctx.stroke(); ctx.fillText(fmt(tDisp(c), 5), x, B + 5); }
  ctx.fillText(`Temperature (${S.tempUnit})`, (L + R) / 2, B + 22);
  ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
  const yt = S.logE ? (() => { const out = []; for (let k = Math.ceil(Math.log10(m.Y.min)); k <= Math.floor(Math.log10(m.Y.max)); k++) out.push(10 ** k); return out; })() : niceTicks(m.Y.min, m.Y.max, small ? 4 : 6);
  for (const v of yt) { const y = P(m.X.min, v).y; ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(L + 5, y); ctx.stroke(); ctx.fillText(fmt(v, 3), L - 5, y); }
  ctx.textAlign = 'left';
  for (const v of niceTicks(0, m.Y2.max, small ? 3 : 5)) { const y = P(m.X.min, v, m.Y2).y; ctx.beginPath(); ctx.moveTo(R, y); ctx.lineTo(R - 5, y); ctx.stroke(); ctx.fillStyle = '#ad6040'; ctx.fillText(fmt(v, 3), R + 5, y); }
  ctx.save(); ctx.fillStyle = '#344a43'; ctx.translate(13, (T + B) / 2); ctx.rotate(-Math.PI / 2); ctx.textAlign = 'center'; ctx.fillText(S.showLoss ? 'E′, E″ (MPa)' : 'E′ (MPa)', 0, 0); ctx.restore();
  ctx.save(); ctx.fillStyle = '#ad6040'; ctx.translate(w - 10, (T + B) / 2); ctx.rotate(Math.PI / 2); ctx.textAlign = 'center'; ctx.fillText('tan δ', 0, 0); ctx.restore();
  // curves
  ctx.save(); ctx.beginPath(); ctx.rect(L, T, R - L, B - T); ctx.clip();
  const line = (t, ids, key, ax, scale, style, width, dash) => { ctx.strokeStyle = style; ctx.lineWidth = width; ctx.setLineDash(dash || []); ctx.beginPath(); let first = true;
    for (const i of ids) { const v = t[key][i] / scale; if (S.logE && ax === m.Y && !(v > 0)) { first = true; continue; } const q = P(t.temperature_c[i], v, ax); if (first) { ctx.moveTo(q.x, q.y); first = false; } else ctx.lineTo(q.x, q.y); } ctx.stroke(); };
  for (const o of m.others) { const g = o.segment, t = S.traces[o.sample_id], ids = []; for (let i = g.row_start; i <= g.row_end; i++) ids.push(i);
    const c = color(o.sample_id) + '66'; line(t, ids, 'storage_pa', m.Y, 1e6, c, 1.2); line(t, ids, 'tan_delta', m.Y2, 1, c, 1.2, [4, 3]); }
  const c0 = color(S.sel);
  line(m.tr, m.idx, 'storage_pa', m.Y, 1e6, c0, 2);
  if (S.showLoss) line(m.tr, m.idx, 'loss_pa', m.Y, 1e6, c0, 1.6, [6, 3]);
  line(m.tr, m.idx, 'tan_delta', m.Y2, 1, '#be704b', 2);
  // results: Tα / onset markers
  ctx.setLineDash([2, 3]); ctx.lineWidth = 1;
  let lab = 0;
  for (const it of m.s.items.filter(i => i.valid && TEMP_QUANTITIES.has(i.quantity)).sort((a, b) => a.value - b.value)) {
    const x = P(it.value, m.Y.min).x; lab++; ctx.strokeStyle = it.quantity === 'storage_modulus_onset' ? '#5276ac' : '#20302d';
    ctx.beginPath(); ctx.moveTo(x, T); ctx.lineTo(x, B); ctx.stroke();
    ctx.fillStyle = '#20302d'; ctx.textAlign = 'left'; ctx.fillText(`${it.label} ${tText(it.value)}`, x + 3, T + 12 + 13 * ((lab - 1) % 3));
  }
  ctx.setLineDash([]);
  if (S.showCandidates) for (const cd of m.tr.candidates) {
    const q = P(cd.temperature_c, cd.tan_delta, m.Y2); ctx.fillStyle = '#be704b';
    ctx.beginPath(); ctx.moveTo(q.x, q.y - 4); ctx.lineTo(q.x - 5, q.y - 13); ctx.lineTo(q.x + 5, q.y - 13); ctx.closePath(); ctx.fill();
  }
  ctx.restore();
  // legend
  ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; let lx = L + 10, ly = B - 14;
  for (const [lab, col, dash] of [['E′', c0], ...(S.showLoss ? [['E″', c0, [6, 3]]] : []), ['tan δ', '#be704b']]) {
    ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.setLineDash(dash || []); ctx.beginPath(); ctx.moveTo(lx, ly); ctx.lineTo(lx + 18, ly); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = '#344a43'; ctx.fillText(lab, lx + 22, ly); lx += 30 + ctx.measureText(lab).width; }
}

// ------------------------------------------------------------------ results panel
function displayValue(r) {
  if (r.value === null || r.value === undefined) return '—';
  if (r.unit === 'Pa') return fmt(r.value / 1e6);
  if (TEMP_QUANTITIES.has(r.quantity)) return tText(r.value);
  return fmt(r.value);
}
function displayUnit(r) {
  if (r.unit === 'Pa') return 'MPa';
  if (TEMP_QUANTITIES.has(r.quantity)) return S.tempUnit;
  if (r.quantity === 'tan_delta_fwhm') return S.tempUnit === 'K' ? 'K' : '°C';
  return r.unit;
}
function renderResults() {
  const root = el('section', {class: 'results', 'aria-label': 'Analysis results'});
  const head = el('div', {class: 'results-head'}, [el('h3', {text: 'Results'}), el('span', {class: 'subtle', text: 'computed from confirmed windows'}), el('div', {class: 'spacer'})]);
  if (S.results === 'open') for (const [k, l] of [['parameters', 'Parameters'], ['diagnostics', 'Diagnostics']]) head.append(btn(l, () => { S.resultTab = k; render(); }, S.resultTab === k ? 'active' : ''));
  head.append(btn(S.results === 'open' ? 'Hide' : 'Show results', () => { S.results = S.results === 'open' ? 'closed' : 'open'; render(); }, 'outline'));
  root.append(head);
  if (S.results !== 'open') return root;
  if (S.resultTab === 'diagnostics') { root.append(diagnostics()); return root; }
  const samples = S.state.samples.filter(s => s.included);
  const labels = []; const unitOf = {};
  for (const s of samples) for (const r of s.rows) if (!labels.includes(r.label)) { labels.push(r.label); unitOf[r.label] = r; }
  if (!labels.length) { root.append(el('div', {class: 'result-tip', text: 'No confirmed windows yet. Choose a Method, drag a window on the graph and Confirm.'})); return root; }
  const groups = S.state.averaging ? S.state.groups : [];
  const table = el('table', {class: 'ref-table'});
  const hr = el('tr', {}, [el('th', {text: 'Parameter'})]);
  samples.forEach(s => hr.append(el('th', {text: s.label, title: s.filename})));
  groups.forEach(g => hr.append(el('th', {class: 'group', text: `${g.name} mean ± SD`})));
  table.append(el('thead', {}, [hr]));
  const body = el('tbody');
  for (const lab of labels) {
    const tr = el('tr', {}, [el('td', {text: `${lab} (${displayUnit(unitOf[lab])})`})]);
    for (const s of samples) {
      const r = s.rows.find(x => x.label === lab);
      tr.append(r ? el('td', {class: r.valid ? '' : 'invalid', text: r.valid ? displayValue(r) : '—', title: r.reason || r.definition_id}) : el('td', {text: ''}));
    }
    for (const g of groups) {
      const gs = S.state.group_summaries.find(x => x.group === g.name && x.label === lab);
      const r = unitOf[lab];
      const conv = v => v == null ? null : (r.unit === 'Pa' ? v / 1e6 : TEMP_QUANTITIES.has(r.quantity) ? tDisp(v) : v);
      tr.append(el('td', {title: gs ? `n = ${gs.n}${gs.skipped?.length ? ' · skipped ' + gs.skipped.join(', ') : ''}` : ''},
        gs && gs.valid ? [el('span', {text: fmt(conv(gs.mean), 4)}), el('span', {class: 'sd', text: gs.sd == null ? ' (n=1)' : ` ± ${fmt(r.unit === 'Pa' ? gs.sd / 1e6 : gs.sd, 2)} (n=${gs.n})`})] : '—'));
    }
    body.append(tr);
  }
  table.append(body); root.append(table);
  return root;
}
function diagnostics() {
  const s = sample(S.sel), box = el('div', {class: 'diag'});
  box.append(el('p', {text: `${s.label}: segment ${s.segment.segment_index + 1} (${s.segment.direction}), rows ${s.segment.row_start}–${s.segment.row_end}; tan δ ${s.tan_delta_source === 'computed' ? '= E″/E′' : 'from the measured column'}; E″ ${s.loss_origin}.`}));
  for (const w of [...s.warnings, ...s.errors]) box.append(el('p', {class: 'warn', text: '⚠ ' + w}));
  const t = el('table'), hr = el('tr', {}, ['Result', 'Value', 'Window / source rows', 'Status', 'Definition'].map(x => el('th', {text: x})));
  t.append(hr);
  for (const it of s.items) {
    const wnd = it.window ? `${tText(it.window.t_low_c)}–${tText(it.window.t_high_c)} ${S.tempUnit} (${it.window.row_id_start} → ${it.window.row_id_end})` :
      it.glassy ? `glassy ${tText(it.glassy.window.t_low_c)}–${tText(it.glassy.window.t_high_c)}, R² ${fmt(it.glassy.r_squared, 4)}; transition ${tText(it.transition.window.t_low_c)}–${tText(it.transition.window.t_high_c)}, R² ${fmt(it.transition.r_squared, 4)}` :
      it.quantity === 'crosslink_density' ? `E′ ${fmt(it.modulus_pa / 1e6)} MPa at ${fmt(it.temperature_k, 5)} K` : '';
    const notes = [it.reason, ...(it.warnings || []), it.row_id ? 'peak row ' + it.row_id : null, it.sd != null ? `SD ${fmt(it.sd / 1e6)} MPa, n ${it.n}` : null, it.caveat].filter(Boolean).join(' · ');
    t.append(el('tr', {}, [el('td', {text: it.label}), el('td', {text: `${displayValue(it)} ${displayUnit(it)}`}), el('td', {text: wnd}),
      el('td', {class: it.valid ? '' : 'warn', text: (it.valid ? 'valid' : 'not reported') + (notes ? ' · ' + notes : '')}), el('td', {}, [el('code', {text: it.definition_id})])]));
  }
  box.append(t);
  return box;
}

// ------------------------------------------------------------------ drawer (recipe editor)
function renderDrawer(show) {
  const d = $('#drawer'); d.hidden = !show; d.replaceChildren(); if (!show) return;
  const s = sample(S.sel), r = recipeOf(S.sel);
  d.append(el('div', {class: 'drawer-head'}, [el('span', {text: 'Analysis settings'}), btn('×', () => { S.drawer = false; render(); }, '', {'aria-label': 'Close settings'})]));
  const body = el('div', {class: 'drawer-body'}); d.append(body);
  const apply = msg => setRecipe(S.sel, r, msg);
  const num = (v, on, attrs = {}) => { const i = el('input', {type: 'number', step: 'any', value: v ?? '', ...attrs}); i.onchange = () => on(i.value === '' ? null : Number(i.value)); return i; };
  const thr = num(r.reversal_threshold_c, v => { if (!(v > 0)) { status('Threshold must be positive.', true); return; } r.reversal_threshold_c = v; apply('Segments re-proposed with the new threshold.'); }, {min: 0.01});
  const base = el('select'); [['zero', 'Zero baseline'], ['linear', 'Linear (window ends)']].forEach(([k, l]) => base.append(el('option', {value: k, text: l, selected: r.peak_shape_baseline === k})));
  base.onchange = () => { r.peak_shape_baseline = base.value; apply('FWHM recomputed.'); };
  const rho = num(r.density_g_cm3, v => { if (v !== null && !(v > 0)) { status('Density must be positive.', true); return; } r.density_g_cm3 = v; apply(v ? 'Mc computed from ν and ρ.' : 'Density cleared · Mc not reported.'); }, {min: 0, placeholder: 'optional'});
  body.append(el('div', {class: 'drawer-section'}, [el('h3', {text: s.label}),
    field('Segment reversal threshold (°C)', thr), field('tan δ FWHM baseline', base), field('Density ρ (g/cm³) for Mc', rho),
    el('p', {class: 'drawer-note', text: 'ν = E′/(3RT) for tensile E′ (affine, incompressible network at equilibrium). An estimate.'})]));
  // confirmed items
  const items = el('div', {class: 'item-list'});
  const winFields = (obj, keyLo, keyHi, onDone) => el('div', {class: 'fields2'}, [
    field(`From (${S.tempUnit})`, num(fmt(tDisp(obj[keyLo]), 6), v => { obj[keyLo] = tFromDisp(v); onDone(); })),
    field(`To (${S.tempUnit})`, num(fmt(tDisp(obj[keyHi]), 6), v => { obj[keyHi] = tFromDisp(v); onDone(); }))]);
  const findItem = (q, label) => s.items.find(i => i.quantity === q && (label === undefined || i.label === label));
  for (const [key, q] of [['peaks', 'tan_delta_peak_temperature'], ['loss_peaks', 'loss_modulus_peak_temperature']]) r[key].forEach((p, k) => {
    const name = el('input', {value: p.label, 'aria-label': 'Result label'}); name.onchange = () => { p.label = name.value.trim() || p.label; apply('Label changed.'); };
    const res = findItem(q, p.label);
    items.append(el('div', {class: 'item'}, [el('div', {class: 'item-head'}, [name, btn('✕', () => { r[key].splice(k, 1); apply('Window removed.'); }, '', {'aria-label': 'Remove ' + p.label})]),
      winFields(p, 't_low', 't_high', () => apply('Window edited.')), res && !res.valid ? el('div', {class: 'reason', text: res.reason}) : null]));
  });
  if (r.onset) {
    const res = findItem('storage_modulus_onset');
    items.append(el('div', {class: 'item'}, [el('div', {class: 'item-head'}, [el('span', {text: 'E′ onset'}), el('div', {class: 'spacer'}), btn('✕', () => { r.onset = null; apply('Onset removed.'); }, '', {'aria-label': 'Remove onset'})]),
      el('span', {class: 'subtle', text: 'Glassy tangent'}), winFields(r.onset.glassy, 0, 1, () => apply('Onset windows edited.')),
      el('span', {class: 'subtle', text: 'Transition tangent'}), winFields(r.onset.transition, 0, 1, () => apply('Onset windows edited.')),
      res && !res.valid ? el('div', {class: 'reason', text: res.reason}) : null]));
  }
  for (const [key, name] of [['glassy_modulus', 'E′ glassy'], ['rubbery_modulus', 'E′ rubbery (ν)']]) {
    const m = r[key];
    const mode = el('select', {'aria-label': name + ' mode'}); [['', 'Not used'], ['window', 'Window mean'], ['point', 'At one temperature']].forEach(([k, l]) => mode.append(el('option', {value: k, text: l, selected: (m?.mode || '') === k})));
    const seg = currentSegment();
    mode.onchange = () => { r[key] = mode.value === '' ? null : mode.value === 'window' ? {mode: 'window', t_low: m?.t_low ?? seg.temperature_min_c, t_high: m?.t_high ?? seg.temperature_max_c} : {mode: 'point', temperature_c: m?.temperature_c ?? (m ? (m.t_low + m.t_high) / 2 : seg.temperature_max_c)}; apply(name + ' mode changed.'); };
    const kids = [el('div', {class: 'item-head'}, [el('span', {text: name}), el('div', {class: 'spacer'}), mode])];
    if (m?.mode === 'window') kids.push(winFields(m, 't_low', 't_high', () => apply(name + ' window edited.')));
    if (m?.mode === 'point') kids.push(field(`Temperature (${S.tempUnit})`, num(fmt(tDisp(m.temperature_c), 6), v => { m.temperature_c = tFromDisp(v); apply(name + ' temperature edited.'); })));
    const res = findItem(key === 'glassy_modulus' ? 'glassy_modulus' : 'rubbery_modulus');
    if (res && !res.valid) kids.push(el('div', {class: 'reason', text: res.reason}));
    for (const w of res?.warnings || []) kids.push(el('div', {class: 'reason', text: w}));
    items.append(el('div', {class: 'item'}, kids));
  }
  body.append(el('div', {class: 'drawer-section'}, [el('h3', {text: 'Confirmed windows'}), items]));
  const others = S.state.samples.filter(x => x.sample_id !== S.sel);
  body.append(el('div', {class: 'drawer-section'}, [el('h3', {text: 'Replicates'}),
    el('p', {class: 'drawer-note', text: 'Copy these windows to the other samples. Each sample is still analysed on its own rows; check every result.'}),
    btn('Apply windows to all samples', async () => {
      for (const o of others) { const rr = {...JSON.parse(JSON.stringify(r)), segment: Math.min(r.segment, o.segments.length - 1)}; const ok = await guard(() => api(`sample/${encodeURIComponent(o.sample_id)}/recipe`, {recipe: rr})); if (!ok) return; }
      S.traces = {}; await refresh(); status(`Windows applied to ${others.length} other sample(s) · review each result.`);
    }, 'outline', {disabled: !others.length})]));
}

// ------------------------------------------------------------------ workbook tab
function renderData(main) {
  const s = sample(S.sel), t = S.traces[S.sel];
  main.append(el('div', {class: 'data-head'}, [el('div', {}, [el('h2', {text: s.label}), el('p', {text: `${s.filename} · ${s.n_rows} rows · stored in °C and Pa (declared: ${s.declared_units.temperature}, ${s.declared_units.modulus}${s.declared_units.time ? ', ' + s.declared_units.time : ''})`})]),
    el('div', {class: 'spacer'}), btn('Rename…', () => renameSample(s), 'outline'), btn('Source details', () => sourceDetails(s), 'outline'), btn('Remove sample', () => removeSample(s), 'outline')]));
  const per = 50, start = S.page * per, end = Math.min(start + per, s.n_rows);
  const table = el('table', {class: 'data-table'});
  table.append(el('thead', {}, [el('tr', {}, ['Source row', `T (${S.tempUnit})`, 'E′ (MPa)', 'E″ (MPa)', 'tan δ', ...(t.time_s ? ['Time (min)'] : []), 'Segment'].map(x => el('th', {text: x})))]));
  const body = el('tbody');
  for (let i = start; i < end; i++) {
    const seg = s.segments.find(g => i >= g.row_start && i <= g.row_end);
    body.append(el('tr', {class: i >= s.segment.row_start && i <= s.segment.row_end ? '' : 'muted'}, [el('td', {text: t.row_ids[i]}), el('td', {text: tText(t.temperature_c[i])}),
      el('td', {text: fmt(t.storage_pa[i] / 1e6, 6)}), el('td', {text: fmt(t.loss_pa[i] / 1e6, 6)}), el('td', {text: fmt(t.tan_delta[i], 6)}),
      ...(t.time_s ? [el('td', {text: fmt(t.time_s[i] / 60, 6)})] : []), el('td', {text: seg ? `${seg.segment_index + 1} ${seg.direction}` : ''})]));
  }
  table.append(body);
  main.append(el('div', {class: 'data-table-wrap'}, [table]));
  main.append(el('div', {class: 'data-footer'}, [el('span', {class: 'mono muted', text: `Rows ${start + 1}–${end} / ${s.n_rows}`}), el('div', {class: 'spacer'}),
    btn('Previous', () => { S.page--; render(); }, 'outline', {disabled: S.page === 0}), btn('Next', () => { S.page++; render(); }, 'outline', {disabled: end >= s.n_rows})]));
}
function sourceDetails(s) {
  const src = s.source;
  modal('Source details', [el('p', {text: `File: ${src.filename}`}), el('p', {class: 'mono', text: `Original SHA-256: ${src.original_sha256}`}),
    el('p', {class: 'mono', text: `Data SHA-256 (normalised): ${s.data_sha256}`}),
    el('p', {text: 'Import options: ' + JSON.stringify(src.options)}), el('p', {text: 'Column mapping: ' + JSON.stringify(src.mapping) + ' · units ' + JSON.stringify(src.units)}),
    el('p', {text: `tan δ: ${s.tan_delta_source === 'computed' ? 'E″/E′ (computed)' : 'measured column'} · E″: ${s.loss_origin}`}),
    s.synthetic ? el('p', {class: 'warn', text: 'Synthetic: generated curve, not a laboratory measurement.'}) : null,
    el('p', {class: 'subtle', text: `Imported with Library tool ${src.library_tool}.`})], [btn('Close', closeModal, 'primary')]);
}
function renameSample(s) {
  const i = el('input', {value: s.label});
  modal('Rename sample', [field('Label', i)], [btn('Cancel', closeModal, 'outline'), btn('Rename', async () => { closeModal(); await guard(async () => refresh(await api(`sample/${encodeURIComponent(s.sample_id)}/meta`, {label: i.value})), 'Sample renamed.'); }, 'primary')]);
}
function removeSample(s) {
  modal('Remove sample?', [el('p', {text: `Remove ${s.label} and its analysis from this project? The original file on disk is not touched.`})],
    [btn('Cancel', closeModal, 'outline'), btn('Remove', async () => { closeModal(); await guard(async () => refresh(await api('sample/' + encodeURIComponent(s.sample_id), undefined, 'DELETE')), 'Sample removed.'); }, 'primary')]);
}

// ------------------------------------------------------------------ figure tab
function figFormat() { return JSON.parse(JSON.stringify(S.state.figure_format)); }
function figSamples() { return S.state.figure_samples || S.state.samples.filter(s => s.included).map(s => s.sample_id); }
function renderFigure(main) {
  const f = figFormat(), chosen = figSamples();
  const layout = el('div', {class: 'figure-layout'}); main.append(layout);
  const stage = el('div', {class: 'figure-stage'});
  layout.append(stage);
  const paper = el('div', {class: 'figure-paper'});
  const zoom = el('select', {'aria-label': 'Preview zoom'}); [[1, '100 %'], [1.5, '150 %'], [2, '200 %']].forEach(([v, l]) => zoom.append(el('option', {value: v, text: l, selected: S.fig.zoom === v})));
  zoom.onchange = () => { S.fig.zoom = Number(zoom.value); render(); };
  stage.append(el('div', {class: 'display-toolbar', style: 'border:1px solid var(--line);border-radius:8px'}, [el('span', {class: 'action-label', text: 'PREVIEW'}), el('span', {class: 'inline-label', text: 'Zoom (100 % ≈ physical size)'}), zoom, el('div', {class: 'spacer'}), el('span', {class: 'subtle', text: S.fig.font ? 'Font used: ' + S.fig.font : ''})]));
  if (S.fig.preview) paper.append(el('img', {id: 'figPreview', src: 'data:image/png;base64,' + S.fig.preview, alt: 'Figure preview', style: `width:${f.width_mm * 3.78 * S.fig.zoom}px;max-width:none`}));
  else paper.append(el('p', {class: 'subtle', text: S.fig.error || 'Rendering preview…'}));
  paper.append(el('p', {class: 'subtle', text: `${S.state.templates[f.template]} · ${fmt(f.width_mm, 5)} × ${fmt(f.height_mm, 4)} mm · ${S.fig.font || f.font_family} ${f.font_pt} pt · preview at screen resolution; exports are rendered by the same engine at ${f.dpi} dpi.`}));
  stage.append(paper);
  const panel = el('aside', {class: 'figure-panel', 'aria-label': 'Figure settings'});
  layout.append(panel);
  const body = el('div', {class: 'drawer-body'}); panel.append(el('div', {class: 'drawer-head'}, [el('span', {text: 'Figure'})]), body);
  const set = (k, v) => { f[k] = v; updateFigure(f, chosen); };
  const sel = (k, opts) => { const s = el('select'); opts.forEach(([v, l]) => s.append(el('option', {value: v, text: l, selected: String(f[k]) === String(v)}))); s.onchange = () => set(k, s.value); return s; };
  const num = (k, attrs = {}) => { const i = el('input', {type: 'number', step: 'any', value: f[k], ...attrs}); i.onchange = () => { const v = Number(i.value); if (Number.isFinite(v)) set(k, v); }; return i; };
  const txt = k => { const i = el('input', {value: f[k]}); i.onchange = () => set(k, i.value); return i; };
  const chk = (k, label) => { const i = el('input', {type: 'checkbox', checked: !!f[k]}); i.onchange = () => set(k, i.checked); return el('label', {}, [i, label]); };
  const lim = k => { const v = f[k] || [null, null]; const a = el('input', {type: 'number', step: 'any', value: v[0] ?? '', placeholder: 'auto'}), b = el('input', {type: 'number', step: 'any', value: v[1] ?? '', placeholder: 'auto'});
    const on = () => set(k, a.value === '' || b.value === '' ? null : [Number(a.value), Number(b.value)]); a.onchange = on; b.onchange = on; return el('div', {class: 'fields2'}, [a, b]); };
  const preset = Object.entries(S.state.width_presets).find(([, w]) => Math.abs(w - f.width_mm) < 1e-6)?.[0] || 'custom';
  const width = el('select', {'aria-label': 'Width preset'}); [['single', 'ACS single column (82.55 mm)'], ['double', 'ACS double column (177.8 mm)'], ['custom', 'Custom width']].forEach(([v, l]) => width.append(el('option', {value: v, text: l, selected: v === preset})));
  width.onchange = () => { if (width.value !== 'custom') set('width_mm', S.state.width_presets[width.value]); else render(); };
  const samplesBox = el('div', {class: 'checklist'});
  for (const s of S.state.samples) { const i = el('input', {type: 'checkbox', checked: chosen.includes(s.sample_id)}); i.onchange = () => { const ids = S.state.samples.map(x => x.sample_id).filter(id => id === s.sample_id ? i.checked : chosen.includes(id)); updateFigure(f, ids); }; samplesBox.append(el('label', {}, [i, s.label])); }
  body.append(el('div', {class: 'drawer-section'}, [field('Template', sel('template', Object.entries(S.state.templates))),
    el('span', {class: 'subtle', text: f.template === 'F1' || f.template === 'F3' ? 'Uses the first ticked sample.' : f.template === 'F4' ? (S.state.averaging && f.summary_show_groups ? 'Each group: individual points and mean ± SD; ungrouped samples shown alone.' : 'One point per sample (turn on mean ± SD in the explorer to show groups).') : 'All ticked samples, shared temperature axis.'}),
    el('h3', {text: 'Samples'}), samplesBox,
    field('Width', width), el('div', {class: 'fields2'}, [field('Width (mm)', num('width_mm', {min: 10, max: 250})), field('Height (mm)', num('height_mm', {min: 10, max: 300}))]),
    el('div', {class: 'fields2'}, [field('Font', sel('font_family', [['Arial', 'Arial'], ['Helvetica', 'Helvetica'], ['Liberation Sans', 'Liberation Sans'], ['DejaVu Sans', 'DejaVu Sans']])), field('Font size (pt)', num('font_pt', {min: 4, max: 14}))])]));
  const checks = el('div', {class: 'checks'});
  for (const c of S.fig.checks) checks.append(el('div', {}, [el('span', {class: 'chip ' + c.status, text: c.status}), el('span', {text: `${c.rule.replaceAll('_', ' ')} · ${c.detail}`})]));
  body.append(el('div', {class: 'drawer-section'}, [el('h3', {text: 'ACS preflight (warnings only)'}), field('Journal profile', sel('journal', [['macromolecules', 'Macromolecules'], ['acs-ami', 'ACS Appl. Mater. Interfaces'], ['acs-macro-letters', 'ACS Macro Letters']])), checks]));
  const exportBtn = (k, l) => btn(l, () => guard(() => download('figure/export', {format: f, samples: chosen, kind: k}), n => `Exported ${n} · ${S.fig.checks.filter(c => c.status === 'FAIL').length} preflight warning(s).`), 'outline');
  body.append(el('div', {class: 'drawer-section'}, [el('h3', {text: 'Export'}), el('div', {class: 'export-row'}, [exportBtn('svg', 'SVG'), exportBtn('pdf', 'PDF'), exportBtn('tiff', 'TIFF'), exportBtn('png', 'PNG'), exportBtn('csv', 'Data CSV')]),
    el('p', {class: 'drawer-note', text: 'SVG keeps editable text; PDF embeds TrueType fonts; TIFF/PNG are RGB at the chosen dpi. Data CSV holds the exact plotted numbers.'})]));
  const colors = el('div', {class: 'fields2'});
  S.state.samples.filter(s => chosen.includes(s.sample_id)).forEach(s => { const i = el('input', {type: 'color', value: color(s.sample_id)}); i.onchange = () => { f.colors = {...f.colors, [s.sample_id]: i.value}; updateFigure(f, chosen); }; colors.append(field(s.label, i)); });
  const adv = el('details', {id: 'advanced', open: S.fig.advancedOpen}, [el('summary', {text: 'Advanced settings'})]);
  adv.ontoggle = () => { S.fig.advancedOpen = adv.open; };
  const advBody = el('div', {class: 'drawer-body', style: 'padding:10px 0 0'});
  advBody.append(
    el('div', {class: 'fields2'}, [field('Line width (pt)', num('line_width_pt', {min: 0.1})), field('Axis width (pt)', num('axis_line_width_pt', {min: 0.1}))]),
    el('div', {class: 'fields2'}, [field('Marker size (pt)', num('marker_size_pt', {min: 0})), field('Tick length (pt)', num('tick_length_pt', {min: 0}))]),
    el('div', {class: 'fields2'}, [field('Tick direction', sel('tick_direction', [['in', 'In'], ['out', 'Out'], ['inout', 'Both']])), field('Modulus unit', sel('modulus_unit', [['Pa', 'Pa'], ['kPa', 'kPa'], ['MPa', 'MPa'], ['GPa', 'GPa']]))]),
    el('div', {class: 'fields2'}, [field('E′ axis', sel('y_scale', [['log', 'Log'], ['linear', 'Linear']])), field('DPI (raster)', num('dpi', {min: 72, max: 2400}))]),
    field('Temperature limits (°C)', lim('x_limits')), field('E′ limits (display unit)', lim('y_limits')), field('tan δ limits', lim('y2_limits')),
    field('X label', txt('x_label')), field('E′ label ({unit} = modulus unit)', txt('y_label')), field('E′/E″ label (F3)', txt('y_loss_label')), field('tan δ label', txt('y2_label')),
    el('div', {class: 'checklist'}, [chk('legend_show', 'Legend'), chk('legend_frame', 'Legend frame'), chk('panel_labels', 'Panel labels'), chk('minor_ticks', 'Minor ticks'), chk('annotate_t_alpha', 'Mark Tα'), chk('annotate_onset', 'Mark onset')]),
    el('div', {class: 'fields2'}, [field('Legend position', sel('legend_loc', ['best', 'upper right', 'upper left', 'lower left', 'lower right', 'center right', 'center left'].map(x => [x, x]))), field('Legend columns', num('legend_ncol', {min: 1, max: 6}))]),
    el('div', {class: 'fields2'}, [field('Panel label format', txt('panel_label_format')), field('Caption lines (depth check)', num('caption_lines', {min: 0, max: 40}))]),
    field('F4: Tα peak label (empty = highest tan δ peak)', txt('summary_peak_label')), el('div', {class: 'checklist'}, [chk('summary_show_groups', 'F4: show groups')]),
    el('h3', {text: 'Colours'}), colors,
    el('div', {class: 'side-actions'}, [btn('Save format…', () => guard(() => download('format'), n => 'Format saved as ' + n), 'outline'),
      btn('Load format…', loadFormat, 'outline'), btn('Reset to defaults', () => updateFigure({template: f.template}, chosen), 'outline')]));
  adv.append(advBody);
  body.append(el('div', {class: 'drawer-section'}, [adv]));
  if (!S.fig.preview && !S.fig.busy && !S.fig.error) updateFigure(f, chosen, 0);
}
function updateFigure(f, samples, delay = 250) {
  clearTimeout(S.fig.timer);
  S.fig.timer = setTimeout(async () => {
    S.fig.busy = true;
    try {
      const r = await api('figure/preview', {format: f, samples, dpi: 150});
      S.fig.preview = r.png_base64; S.fig.checks = r.checks; S.fig.error = null; S.fig.font = r.font_used;
      S.state.figure_format = r.format; S.state.figure_samples = samples;
      const fails = r.checks.filter(c => c.status === 'FAIL').length;
      status(fails ? `Preview updated · ${fails} ACS preflight warning(s); export is still allowed.` : 'Preview updated · ACS checks passed (manual review still needed).');
    } catch (e) { S.fig.error = e.message; status(e.message, true); }
    S.fig.busy = false;
    if (S.tab === 'figure') render();
  }, delay);
}
function loadFormat() {
  const inp = el('input', {type: 'file', accept: '.vdmafmt,application/json'});
  inp.onchange = async () => { const f = inp.files[0]; if (!f) return; await guard(async () => { const st = await api('format', JSON.parse(await f.text())); await refresh(st); updateFigure(figFormat(), figSamples(), 0); }, 'Figure format applied (colours are kept per project).'); };
  inp.click();
}

// ------------------------------------------------------------------ dialogs: import, groups
function modal(title, body, foot, wide = false) {
  const d = $('#dialog'); d.classList.toggle('wide', wide);
  $('#modalHeading').textContent = title; $('#modalBody').replaceChildren(...body.filter(Boolean)); $('#modalFoot').replaceChildren(...foot);
  if (!d.open) d.showModal();
}
function closeModal() { $('#dialog').close(); }
function openImport() {
  const file = el('input', {type: 'file', multiple: true, accept: '.csv,.txt,.tsv,.dat,.xlsx', id: 'importFile'});
  modal('Import DMA temperature ramps', [el('p', {text: 'Choose one or more exports with the same layout (replicates). Suggested settings are guesses: check them before importing.'}), file], [btn('Cancel', closeModal, 'outline')], true);
  file.onchange = async () => {
    const files = [...file.files]; if (!files.length) return;
    const bufs = await Promise.all(files.map(f => f.arrayBuffer()));
    const p = await guard(() => api('preview', {filename: files[0].name, data_base64: toB64(bufs[0])}));
    if (p) importForm(files, bufs, p);
  };
}
function splitLine(line, d) { const out = []; let cur = '', q = false; for (const ch of line) { if (ch === '"') q = !q; else if (ch === d && !q) { out.push(cur); cur = ''; } else cur += ch; } out.push(cur); return out; }
function importForm(files, bufs, p) {
  const isX = p.kind === 'xlsx', o = {...p.suggested, encoding: p.encoding, sheet: p.sheet};
  const map = {}; for (const [k, v] of Object.entries(p.suggested_mapping)) map[k] = v;
  const units = {temperature: map.temperature?.unit || '°C', modulus: map.storage?.unit || map.loss?.unit || 'MPa', time: map.time?.unit || 's'};
  const labelIn = el('input', {value: files.length === 1 ? files[0].name.replace(/\.[^.]+$/, '') : '(file names)', disabled: files.length > 1});
  const pre = el('pre', {class: 'import-pre'}), mapBox = el('div', {class: 'map-grid'});
  const headers = () => {
    if (isX) { const rows = p.rows.slice(o.skip_lines, o.skip_lines + o.header_rows); const n = Math.max(...p.rows.map(r => r.length)); return Array.from({length: n}, (_, i) => rows.map(r => r[i] || '').filter(Boolean).join(' ') || `Column ${i + 1}`); }
    const hl = p.lines.slice(o.skip_lines, o.skip_lines + o.header_rows).map(l => splitLine(l, o.delimiter));
    const n = Math.max(1, ...p.lines.slice(o.skip_lines + o.header_rows, o.skip_lines + o.header_rows + 5).map(l => splitLine(l, o.delimiter).length));
    return Array.from({length: n}, (_, i) => hl.map(r => (r[i] || '').trim()).filter(Boolean).join(' ') || `Column ${i + 1}`);
  };
  const drawPre = () => { pre.replaceChildren(); const lines = isX ? p.rows.map(r => r.join('\t')) : p.lines;
    lines.slice(0, 30).forEach((l, i) => pre.append(el('span', {class: i < o.skip_lines ? 'skip' : i < o.skip_lines + o.header_rows ? 'hdr' : '', text: `${String(i + 1).padStart(3)}  ${l}\n`}))); };
  const drawMap = () => {
    mapBox.replaceChildren(); const hs = headers();
    for (const [role, name] of [['temperature', 'Temperature'], ['storage', 'E′ storage'], ['loss', 'E″ loss'], ['tan_delta', 'tan δ'], ['time', 'Time']]) {
      const s = el('select', {'aria-label': name + ' column', 'data-role': role}); s.append(el('option', {value: '', text: role === 'temperature' || role === 'storage' ? '— choose —' : '— none —'}));
      hs.forEach((h, i) => s.append(el('option', {value: i, text: `${i + 1}: ${h}`, selected: map[role]?.index === i})));
      s.onchange = () => { if (s.value === '') delete map[role]; else map[role] = {...(map[role] || {}), index: Number(s.value)}; };
      let u = el('span');
      if (role === 'temperature') { u = el('select', {'aria-label': 'Temperature unit'}); ['°C', 'K'].forEach(x => u.append(el('option', {value: x, text: x, selected: units.temperature === x}))); u.onchange = () => units.temperature = u.value; }
      if (role === 'storage') { u = el('select', {'aria-label': 'Modulus unit'}); ['Pa', 'kPa', 'MPa', 'GPa'].forEach(x => u.append(el('option', {value: x, text: x, selected: units.modulus === x}))); u.onchange = () => units.modulus = u.value; }
      if (role === 'loss') u = el('span', {class: 'subtle', text: 'same as E′'});
      if (role === 'time') { u = el('select', {'aria-label': 'Time unit'}); ['s', 'min', 'h'].forEach(x => u.append(el('option', {value: x, text: x, selected: units.time === x}))); u.onchange = () => units.time = u.value; }
      mapBox.append(el('span', {text: name}), s, u);
    }
  };
  const opt = (k, input) => { input.onchange = () => { o[k] = input.type === 'number' ? Number(input.value) : input.value; drawPre(); drawMap(); }; return input; };
  const selOpt = (k, opts) => { const s = el('select'); opts.forEach(([v, l]) => s.append(el('option', {value: v, text: l, selected: o[k] === v}))); return opt(k, s); };
  const grid = el('div', {class: 'import-grid'}, isX ? [field('Sheet', selOpt('sheet', p.sheets.map(x => [x, x]))), field('Lines before header', opt('skip_lines', el('input', {type: 'number', min: 0, value: o.skip_lines}))), field('Header lines', opt('header_rows', el('input', {type: 'number', min: 0, max: 3, value: o.header_rows})))] :
    [field('Encoding', selOpt('encoding', [['utf-8', 'UTF-8'], ['utf-8-sig', 'UTF-8 BOM'], ['utf-16', 'UTF-16'], ['cp1252', 'Windows-1252']])), field('Delimiter', selOpt('delimiter', [[',', 'Comma'], [';', 'Semicolon'], ['\t', 'Tab']])),
      field('Decimal separator', selOpt('decimal', [['.', 'Point (.)'], [',', 'Comma (,)']])), field('Lines before header', opt('skip_lines', el('input', {type: 'number', min: 0, value: o.skip_lines}))), field('Header lines', opt('header_rows', el('input', {type: 'number', min: 0, max: 3, value: o.header_rows})))]);
  const tanSrc = el('select', {'aria-label': 'tan delta source'}); [['computed', 'E″/E′ (recommended, as VitriFit TH-01)'], ['measured', 'Measured tan δ column']].forEach(([v, l]) => tanSrc.append(el('option', {value: v, text: l})));
  const err = el('p', {class: 'error'});
  drawPre(); drawMap();
  modal(`Import ${files.length === 1 ? files[0].name : files.length + ' files'}`, [
    el('p', {class: 'subtle', text: `Preview of ${files[0].name}: grey = skipped, green = header. ${files.length > 1 ? 'The same settings are applied to every file.' : ''}`}), pre, grid,
    el('h3', {text: 'Columns and units', style: 'margin:4px 0 0;font-size:13px'}), mapBox,
    el('div', {class: 'fields2'}, [field('Sample label', labelIn), field('tan δ used for analysis', tanSrc)]), err],
  [btn('Cancel', closeModal, 'outline'), btn('Import', async () => {
    err.textContent = '';
    const mapping = Object.fromEntries(Object.entries(map).map(([k, v]) => [k, v.index]));
    const options = isX ? {sheet: o.sheet, skip_lines: o.skip_lines, header_rows: o.header_rows} : {encoding: o.encoding, delimiter: o.delimiter, decimal: o.decimal, skip_lines: o.skip_lines, header_rows: o.header_rows};
    let last = null;
    for (let i = 0; i < files.length; i++) {
      try { last = await api('import', {filename: files[i].name, data_base64: toB64(bufs[i]), label: files.length === 1 ? labelIn.value : files[i].name.replace(/\.[^.]+$/, ''), mapping, units, options, tan_delta_source: tanSrc.value}); }
      catch (e) { err.textContent = `${files[i].name}: ${e.message}`; if (last) await refresh(last.state); return; }
    }
    closeModal(); S.sel = last.sample_id; S.tab = 'dma'; S.mode = 'select'; await refresh(last.state);
    status(`${files.length} file(s) imported · now drag a window across the tan δ peak (or click a ▲ candidate).`);
  }, 'primary', {id: 'importConfirm'})], true);
}
function openGroups() {
  const groups = JSON.parse(JSON.stringify(S.state.groups));
  const box = el('div', {class: 'item-list'});
  const draw = () => { box.replaceChildren(); groups.forEach((g, k) => {
    const name = el('input', {value: g.name, 'aria-label': 'Group name'}); name.onchange = () => g.name = name.value;
    const mem = el('div', {class: 'members'});
    for (const s of S.state.samples) { const c = el('input', {type: 'checkbox', checked: g.members.includes(s.sample_id)}); c.onchange = () => { g.members = S.state.samples.map(x => x.sample_id).filter(id => id === s.sample_id ? c.checked : g.members.includes(id)); }; mem.append(el('label', {}, [c, ' ' + s.label])); }
    box.append(el('div', {class: 'group-edit'}, [el('div', {class: 'item-head'}, [name, btn('✕', () => { groups.splice(k, 1); draw(); }, '', {'aria-label': 'Remove group'})]), mem]));
  }); };
  draw();
  modal('Replicate groups', [el('p', {text: 'Mean ± SD (n−1) is calculated only for samples you put in a group, and only while “Calculate mean ± SD” is on. Invalid results are skipped and listed.'}), box,
    btn('+ Add group', () => { groups.push({name: 'Group ' + (groups.length + 1), members: []}); draw(); }, 'outline')],
  [btn('Cancel', closeModal, 'outline'), btn('Save groups', async () => { closeModal(); await guard(async () => refresh(await api('groups', {enabled: S.state.averaging || groups.length > 0, groups})), 'Groups saved · mean ± SD shown in Results.'); }, 'primary')]);
}

// ------------------------------------------------------------------ top-level wiring
for (const b of document.querySelectorAll('#tabs [role=tab]')) b.onclick = () => { S.tab = b.dataset.tab; if (S.tab === 'figure') { S.fig.preview = null; S.fig.error = null; } render(); };
$('#settingsBtn').onclick = () => { S.drawer = !S.drawer; render(); };
$('#explorerToggle').onclick = () => { S.explorer = !S.explorer; if (window.innerWidth <= 780) $('#body').classList.toggle('mobile-open', S.explorer); render(); };
$('#modalClose').onclick = closeModal;
$('#saveBtn').onclick = () => guard(() => download('project'), n => `Project saved as ${n} (original files, settings and windows; results are recomputed on open).`);
$('#newBtn').onclick = () => modal('Start a new project?', [el('p', {text: 'Unsaved changes in the current project will be lost.'})], [btn('Cancel', closeModal, 'outline'), btn('New project', async () => { closeModal(); S.traces = {}; await guard(async () => refresh(await api('new', {})), 'Empty project.'); }, 'primary')]);
$('#openBtn').onclick = () => $('#openFile').click();
$('#openFile').onchange = async () => {
  const f = $('#openFile').files[0]; $('#openFile').value = ''; if (!f) return;
  await guard(async () => { const r = await api('project', JSON.parse(await f.text())); S.traces = {}; S.sel = null; S.fig.preview = null; await refresh(r.state);
    const changed = r.report.filter(x => !x.data_identical); return changed.length ? `Opened · data differ for ${changed.map(x => x.sample_id).join(', ')}` : `Opened ${f.name} · all analyses recomputed from the stored files.`; }, m => m);
};
window.addEventListener('keydown', e => { if (e.key === 'Escape' && (S.pending || S.onsetGlassy) && !$('#dialog').open) { S.pending = null; S.onsetGlassy = null; render(); status('Proposed window discarded.'); } });
refresh().then(() => status(S.state.samples.length ? 'Ready.' : 'Import DMA files or load the synthetic demo to start.')).catch(e => status(e.message, true));
