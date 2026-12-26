// Tensile Studio extension (CP1–CP4): methods & corrections, batch recipes, comparison, cyclic tests and
// transfer to Figure Studio. All numbers come from the local engine (MECH-TENSILE-01 pinned); this module
// only collects the user's choices and displays the results. Strain inputs are typed in % and sent in mm/mm.
const E = {section: 'methods', cmp: null, cmpBody: null, cyc: null, cycBody: null, proposal: null, batch: null,
  batchIds: null, csel: null, curve: {}, ctrace: {}, sendIds: null, sendBasis: 'raw'};
const TRANSFER = 'vitrifit-figure-transfer';
let X;  // helpers from app.js: {S, api, download, guard, refresh, el, btn, field, fmt, status, openImport}

const pct = v => v == null ? '' : String(+(v * 100).toPrecision(10));
const fromPct = s => { const t = String(s).trim(); if (t === '') return null; const v = Number(t); if (!Number.isFinite(v)) throw Error(`“${s}” is not a number`); return v / 100; };
const num = s => { const t = String(s).trim(); if (t === '') return null; const v = Number(t); if (!Number.isFinite(v)) throw Error(`“${s}” is not a number`); return v; };
const UNIT = {Pa: [1e-6, 'MPa'], '1': [100, '%'], 'J/m³': [1e-6, 'MJ/m³']};
const show = (v, unit, q) => { if (v == null) return '—'; if (unit === '1' && /ratio|retention|softening|fraction/.test(q || '')) return X.fmt(v); const u = UNIT[unit]; return u ? X.fmt(v * u[0]) : X.fmt(v); };
const showUnit = (unit, q) => (unit === '1' && /ratio|retention|softening|fraction/.test(q || '')) ? '—' : (UNIT[unit]?.[1] ?? unit);
const input = (value, attrs = {}) => X.el('input', {value: value ?? '', size: 8, ...attrs});
const select = (opts, value, attrs = {}) => { const s = X.el('select', attrs); for (const [v, l] of opts) s.append(X.el('option', {value: v, text: l, selected: v === value})); return s; };
const table = (head, rows, cls = 'ext-table') => X.el('table', {class: cls}, [X.el('thead', {}, X.el('tr', {}, head.map(h => X.el('th', {text: h})))),
  X.el('tbody', {}, rows.map(r => X.el('tr', {class: r.cls || ''}, r.cells.map(c => c instanceof Node ? X.el('td', {}, c) : X.el('td', {text: c ?? ''})))))]);
const box = (title, kids, attrs = {}) => X.el('section', {class: 'ext-box', ...attrs}, [X.el('h3', {text: title}), ...kids]);
const note = (text, cls = 'ext-note') => X.el('p', {class: cls, text});
const tsamples = () => X.S.state.tensile.samples;
const csamples = () => X.S.state.tensile.cyclic.samples;

// ----------------------------------------------------------------- SVG plot
function plot({series = [], points = [], xlabel, ylabel, width = 640, height = 300}) {
  const NS = 'http://www.w3.org/2000/svg', L = 62, R = 14, T = 12, B = 40;
  const xs = series.flatMap(s => s.x).concat(points.map(p => p.x)).filter(Number.isFinite);
  const ys = series.flatMap(s => s.y).concat(points.map(p => p.y)).filter(Number.isFinite);
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`); svg.setAttribute('class', 'ext-plot'); svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `${ylabel} versus ${xlabel}`);
  if (!xs.length) return svg;
  let [x0, x1] = [Math.min(...xs), Math.max(...xs)], [y0, y1] = [Math.min(0, ...ys), Math.max(...ys)];
  if (x1 === x0) x1 = x0 + 1; if (y1 === y0) y1 = y0 + 1;
  const px = x => L + (x - x0) / (x1 - x0) * (width - L - R), py = y => height - B - (y - y0) / (y1 - y0) * (height - T - B);
  const mk = (tag, a) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(a)) n.setAttribute(k, v); svg.append(n); return n; };
  const ticks = (a, b) => { const step = 10 ** Math.floor(Math.log10((b - a) / 5)); const m = [1, 2, 5, 10].find(f => (b - a) / (f * step) <= 6) * step; const out = []; for (let v = Math.ceil(a / m) * m; v <= b + 1e-9 * m; v += m) out.push(+v.toPrecision(12)); return out; };
  mk('rect', {x: L, y: T, width: width - L - R, height: height - T - B, fill: 'white', stroke: '#dce4df'});
  for (const t of ticks(x0, x1)) { mk('line', {x1: px(t), x2: px(t), y1: height - B, y2: height - B + 4, stroke: '#62746f'}); mk('text', {x: px(t), y: height - B + 16, 'text-anchor': 'middle', 'font-size': 10}).textContent = X.fmt(t); }
  for (const t of ticks(y0, y1)) { mk('line', {x1: L - 4, x2: L, y1: py(t), y2: py(t), stroke: '#62746f'}); mk('text', {x: L - 6, y: py(t) + 3, 'text-anchor': 'end', 'font-size': 10}).textContent = X.fmt(t); }
  mk('text', {x: (L + width - R) / 2, y: height - 6, 'text-anchor': 'middle', 'font-size': 11}).textContent = xlabel;
  const yl = mk('text', {x: 14, y: (T + height - B) / 2, 'text-anchor': 'middle', 'font-size': 11, transform: `rotate(-90 14 ${(T + height - B) / 2})`}); yl.textContent = ylabel;
  for (const s of series) {
    const d = s.x.map((x, i) => (i ? 'L' : 'M') + px(x).toFixed(1) + ' ' + py(s.y[i]).toFixed(1)).join(' ');
    const p = mk('path', {d, fill: 'none', stroke: s.color, 'stroke-width': s.width || 1.4, 'stroke-dasharray': s.dash || ''});
    p.append(Object.assign(document.createElementNS(NS, 'title'), {textContent: s.label}));
  }
  for (const p of points) {
    const c = mk('circle', {cx: px(p.x), cy: py(p.y), r: 4, fill: p.color || '#c2571a', stroke: 'white'});
    c.append(Object.assign(document.createElementNS(NS, 'title'), {textContent: p.label}));
    if (p.text) mk('text', {x: px(p.x) + 6, y: py(p.y) - 6, 'font-size': 10, fill: p.color || '#c2571a'}).textContent = p.text;
  }
  const leg = series.filter(s => s.label && !s.nolegend);
  leg.forEach((s, i) => { mk('line', {x1: L + 10, x2: L + 28, y1: T + 12 + i * 14, y2: T + 12 + i * 14, stroke: s.color, 'stroke-width': 2, 'stroke-dasharray': s.dash || ''}); mk('text', {x: L + 32, y: T + 15 + i * 14, 'font-size': 10}).textContent = s.label; });
  return svg;
}

// ----------------------------------------------------------------- shell
export function renderTensileExt(main, helpers) {
  X = helpers;
  const root = X.el('div', {class: 'ext-page', id: 'tensileExt'});
  const tabs = X.el('div', {class: 'ext-tabs', role: 'tablist'}, [['methods', 'Methods & corrections'], ['batch', 'Batch recipe'], ['compare', 'Compare'], ['cyclic', 'Cyclic']]
    .map(([k, l]) => X.btn(l, () => { E.section = k; X.render(); }, E.section === k ? 'active' : '', {role: 'tab', 'aria-selected': String(E.section === k), 'data-ext': k})));
  root.append(tabs);
  if (X.S.extSection) { E.section = X.S.extSection; X.S.extSection = null; }
  const body = {methods: methodsView, batch: batchView, compare: compareView, cyclic: cyclicView}[E.section]();
  root.append(body);
  main.append(root);
}

function noMonotonic() {
  return X.el('div', {class: 'ext-empty'}, [note('No monotonic tensile specimens yet. Import them in the Tensile tab, or load the synthetic demo.'),
    X.btn('Open Tensile tab', () => { X.S.tab = 'tensile'; X.render(); }, 'outline')]);
}

// ----------------------------------------------------------------- methods & corrections
export const mustChooseAgain = res => [res.raw, res.corrected].some(b => b?.methods.some(i => i.choose_again));

function methodsView() {
  if (!tsamples().length) return noMonotonic();
  const sid = X.S.tsel || tsamples()[0].sample_id, s = tsamples().find(x => x.sample_id === sid);
  const m = JSON.parse(JSON.stringify(s.mechanics)), c = m.corrections, res = s.mechanics_result;
  const pick = select(tsamples().map(x => [x.sample_id, x.label]), sid, {id: 'extSpecimen', onchange: () => { X.S.tsel = pick.value; X.render(); }});
  // A crossing number goes back with the record it was chosen from, unless the user types another one.
  const kept = m.offset_yield?.choose, again = mustChooseAgain(res);
  const crossing = () => { const t = f.offC.value.trim(), same = kept != null && (again ? !t : Number(t) === kept + 1); return same ? {choose: kept, selection: m.offset_yield.selection} : t ? {choose: Number(t) - 1} : {}; };
  const comp = c.compliance || {value: '', unit: 'mm/N', signal: 'crosshead', already_applied: false};
  const f = {
    compOn: X.el('input', {type: 'checkbox', checked: !!c.compliance, id: 'corrCompliance'}), compV: input(comp.value, {id: 'corrComplianceValue'}),
    compU: select([['mm/N', 'mm/N'], ['µm/N', 'µm/N'], ['mm/kN', 'mm/kN']], comp.unit), compS: select([['crosshead', 'crosshead displacement'], ['extensometer', 'extensometer']], comp.signal, {id: 'corrSignal'}),
    compA: X.el('input', {type: 'checkbox', checked: !!comp.already_applied}),
    ezOn: X.el('input', {type: 'checkbox', checked: !!c.strain_zero}), ezV: input(c.strain_zero ? c.strain_zero.value : '', {id: 'corrStrainZero'}), ezU: select([['%', '%'], ['mm/mm', 'mm/mm']], c.strain_zero?.unit || '%'),
    szOn: X.el('input', {type: 'checkbox', checked: !!c.stress_zero}), szV: input(c.stress_zero ? c.stress_zero.value : '', {id: 'corrStressZero'}), szU: select([['MPa', 'MPa'], ['kPa', 'kPa'], ['Pa', 'Pa']], c.stress_zero?.unit || 'MPa'),
    toe: X.el('input', {type: 'checkbox', checked: !!c.toe, id: 'corrToe'}),
    secOn: X.el('input', {type: 'checkbox', checked: !!m.secant, id: 'mSecant'}), secA: input(pct(m.secant?.strain_a ?? 0), {id: 'mSecantA'}), secB: input(pct(m.secant?.strain_b), {id: 'mSecantB'}),
    secR: select([['origin', 'from the origin (0, 0)'], ['curve', 'between two curve points']], m.secant?.reference || 'origin'),
    tanOn: X.el('input', {type: 'checkbox', checked: !!m.tangent, id: 'mTangent'}), tanC: input(pct(m.tangent?.strain_center), {id: 'mTangentC'}), tanH: input(pct(m.tangent?.half_width), {id: 'mTangentH'}),
    offOn: X.el('input', {type: 'checkbox', checked: !!m.offset_yield, id: 'mOffset'}), off: input(pct(m.offset_yield?.offset ?? 0.002), {id: 'mOffsetValue'}),
    offC: input(kept == null || again ? '' : kept + 1, {size: 3, id: 'mOffsetChoice', placeholder: again ? 'again' : ''}),
    obsOn: X.el('input', {type: 'checkbox', checked: !!m.observed_yield, id: 'mObserved'}), obs: input(m.observed_yield?.min_drop, {id: 'mObservedDrop'}), obsU: select([['MPa', 'MPa'], ['kPa', 'kPa'], ['Pa', 'Pa']], m.observed_yield?.unit || 'MPa')};
  const collect = () => ({corrections: {
      compliance: f.compOn.checked ? {value: num(f.compV.value), unit: f.compU.value, signal: f.compS.value, already_applied: f.compA.checked} : null,
      strain_zero: f.ezOn.checked ? {value: num(f.ezV.value), unit: f.ezU.value} : null,
      stress_zero: f.szOn.checked ? {value: num(f.szV.value), unit: f.szU.value} : null, toe: f.toe.checked},
    secant: f.secOn.checked ? {strain_a: fromPct(f.secA.value), strain_b: fromPct(f.secB.value), reference: f.secR.value} : null,
    tangent: f.tanOn.checked ? {strain_center: fromPct(f.tanC.value), half_width: fromPct(f.tanH.value)} : null,
    offset_yield: f.offOn.checked ? {offset: fromPct(f.off.value), ...crossing()} : null,
    observed_yield: f.obsOn.checked ? {min_drop: num(f.obs.value), unit: f.obsU.value} : null});
  const apply = () => X.guard(async () => { const r = await X.api(`tensile/sample/${encodeURIComponent(sid)}/mechanics`, {mechanics: collect()}); delete E.curve[sid]; await X.refresh(r.state); },
    'Methods and corrections saved · raw rows unchanged; results recomputed.');
  const row = (on, label, ...kids) => X.el('div', {class: 'ext-row'}, [X.el('label', {class: 'ext-check'}, [on, X.el('span', {text: label})]), ...kids]);
  const form = box('Corrections (optional, explicit, applied in this order)', [
    row(f.compOn, 'Machine compliance C', f.compV, f.compU, X.el('span', {text: 'signal'}), f.compS, X.el('label', {class: 'ext-check'}, [f.compA, X.el('span', {text: 'data already compliance-corrected'})])),
    note('δ_specimen = δ − C·F, crosshead displacement only; an extensometer signal is refused. Enter a calibrated C; nothing is estimated.'),
    row(f.ezOn, 'Zero strain ε0', f.ezV, f.ezU), row(f.szOn, 'Zero stress σ0', f.szV, f.szU),
    row(f.toe, 'Toe compensation (uses the E window of the Tensile tab)'),
    note(X.S.state.tensile.mechanics_definitions.tensile_corrections_order_v1)]);
  const meth = box('Additional methods (each needs your parameters)', [
    row(f.secOn, 'Secant modulus from ε a (%)', f.secA, X.el('span', {text: 'to ε b (%)'}), f.secB, f.secR),
    row(f.tanOn, 'Tangent modulus (OLS) at ε (%)', f.tanC, X.el('span', {text: '± (%)'}), f.tanH),
    row(f.offOn, 'Offset yield, offset (%)', f.off, X.el('span', {text: 'crossing no. (if several)'}), f.offC),
    ...(again ? [note(`Crossing ${kept + 1} was chosen for an earlier curve or window. The offset yield is withheld until you enter a crossing number again.`, 'ext-error choose-again')] : []),
    ...(m.offset_yield?.selection?.earlier?.length ? [note('Earlier choices: ' + m.offset_yield.selection.earlier.map(x => `crossing ${x.choose + 1}${x.made_for.raw?.strain == null ? '' : ` at ε = ${X.fmt(x.made_for.raw.strain * 100)} %`}`).join(', ') + '.')] : []),
    row(f.obsOn, 'Observed yield: first maximum followed by a drop of at least', f.obs, f.obsU),
    note('Offset yield uses E and the intercept of your E window. Unavailable (with the reason) when the curve does not cross, crosses ambiguously, or the elastic assumption fails.'),
    X.el('div', {class: 'ext-actions'}, [X.btn('Apply to this specimen', apply, 'primary', {id: 'mApply'})])]);
  const out = X.el('div', {class: 'ext-grid'}, [X.el('div', {}, [X.el('div', {class: 'ext-row'}, [X.field('Specimen', pick)]), form, meth]), X.el('div', {}, [methodsPlot(s), methodsResults(s, res)])]);
  return out;
}

function methodsPlot(s) {
  const wrap = X.el('div', {class: 'ext-box', id: 'mPlot'}, [X.el('h3', {text: 'Curve, fits and selected points'})]);
  const tr = X.S.ttraces[s.sample_id];
  // Only the plot is redrawn when its data arrive, so values being typed in the forms are kept.
  const load = async () => {
    const r = await X.api('tensile/mechanics/' + encodeURIComponent(s.sample_id));
    E.curve[s.sample_id] = r; if (wrap.isConnected) wrap.replaceWith(methodsPlot(s));
  };
  if (!E.curve[s.sample_id] || E.curve[s.sample_id].inputs_sha256 !== s.mechanics_result.inputs_sha256) { load().catch(e => X.status(e.message, true)); return wrap; }
  const cur = E.curve[s.sample_id];
  const end = s.recipe.break_row_id ? tr.row_ids.indexOf(s.recipe.break_row_id) : tr.row_ids.length - 1;
  const series = [{x: tr.strain.slice(0, end + 1).map(v => v * 100), y: tr.stress_pa.slice(0, end + 1).map(v => v / 1e6), color: '#8a9a95', label: 'raw'}];
  if (cur.corrected_curve) series.push({x: cur.corrected_curve.strain.slice(0, end + 1).map(v => v * 100), y: cur.corrected_curve.stress_pa.slice(0, end + 1).map(v => v / 1e6), color: '#176b73', label: 'corrected'});
  const basis = cur.corrected ? cur.corrected : cur.raw, items = cur.corrected ? cur.corrected.analysis.items : s.items;
  const E0 = items.find(i => i.quantity === 'young_modulus' && i.valid);
  const points = [];
  const xmax = Math.max(...series[0].x);
  for (const it of basis.methods) {
    if (!it.valid) continue;
    if (it.quantity === 'offset_yield_stress' && E0) {
      const off = it.offset, x2 = Math.min(it.strain_at_yield * 1.3, xmax / 100);
      series.push({x: [off * 100, x2 * 100], y: [E0.intercept_pa / 1e6, (E0.value * (x2 - off) + E0.intercept_pa) / 1e6], color: '#c2571a', dash: '5 3', label: `offset line (${X.fmt(off * 100)} %)`});
      points.push({x: it.strain_at_yield * 100, y: it.value / 1e6, label: `σy offset ${X.fmt(it.value / 1e6)} MPa`, text: 'σy', color: '#c2571a'});
    }
    if (it.quantity === 'observed_yield_stress') points.push({x: it.strain_at_yield * 100, y: it.value / 1e6, label: `σy observed ${X.fmt(it.value / 1e6)} MPa`, text: 'σy obs', color: '#8a3b7a'});
    if (it.quantity === 'secant_modulus') series.push({x: [it.strain_a * 100, it.strain_b * 100], y: [it.stress_a / 1e6, it.stress_b / 1e6], color: '#4b5fa8', dash: '2 2', label: `secant ${X.fmt(it.value / 1e6)} MPa`});
    if (it.quantity === 'tangent_modulus') { const h = it.half_width, c0 = it.strain_center; series.push({x: [(c0 - h) * 100, (c0 + h) * 100], y: [(it.intercept + it.value * (c0 - h)) / 1e6, (it.intercept + it.value * (c0 + h)) / 1e6], color: '#5c7f2a', width: 2.4, label: `tangent ${X.fmt(it.value / 1e6)} MPa`}); }
  }
  if (E0) series.push({x: [E0.window.strain_low * 100, E0.window.strain_high * 100], y: [(E0.intercept_pa + E0.value * E0.window.strain_low) / 1e6, (E0.intercept_pa + E0.value * E0.window.strain_high) / 1e6], color: '#20594d', width: 3, label: 'E window fit'});
  const zoom = X.el('label', {class: 'ext-check'}, [X.el('input', {type: 'checkbox', checked: !!E.zoomElastic, onchange: e => { E.zoomElastic = e.target.checked; wrap.replaceWith(methodsPlot(s)); }}), X.el('span', {text: 'zoom to the initial region'})]);
  let ser = series, pts = points;
  if (E.zoomElastic) { const lim = Math.max(...points.map(p => p.x), E0 ? E0.window.strain_high * 300 : 5, 1); ser = series.map(q => { const k = q.x.map((x, i) => x <= lim ? i : -1).filter(i => i >= 0); return {...q, x: k.map(i => q.x[i]), y: k.map(i => q.y[i])}; }); pts = points.filter(p => p.x <= lim); }
  wrap.append(zoom, plot({series: ser, points: pts, xlabel: 'Strain (%)', ylabel: 'Stress (MPa)'}));
  return wrap;
}

// Reason, position and warnings of one value. With corrections every basis has its own.
function itemNotes(i) {
  if (!i) return '';
  const times = i.candidates?.length > 1, n = times ? `${i.valid ? `crossing ${i.chosen + 1} of ${i.candidates.length}, ` : ''}candidates at ε = ${i.candidates.map(c => X.fmt(c.strain * 100)).join(', ')} %` : '';
  const at = i.valid && i.quantity.includes('yield') ? `at ε = ${X.fmt(i.strain_at_yield * 100)} % (rows ${i.row_before_id || i.row_id || ''}${i.row_after_id && i.row_after_id !== i.row_before_id ? '–' + i.row_after_id : ''})` : '';
  return [i.valid ? '' : i.reason, at, ...(i.warnings || []), n, i.valid ? i.rows_note : ''].filter(Boolean).join(' · ');
}
function basisNotes(raw, corrected, both) {
  const a = itemNotes(raw), b = itemNotes(corrected);
  if (!both) return a;
  if (a === b) return a;
  return X.el('div', {}, [a ? X.el('div', {text: 'Raw: ' + a}) : null, b ? X.el('div', {text: 'Corrected: ' + b}) : null].filter(Boolean));
}

function methodsResults(s, res) {
  const kids = [];
  const corrItems = res.corrected ? Object.fromEntries(res.corrected.analysis.items.map(i => [i.quantity, i])) : {};
  const rows = s.items.map(i => ({cells: [i.label, show(i.valid ? i.value : null, i.unit), res.corrected ? show(corrItems[i.quantity]?.valid ? corrItems[i.quantity].value : null, i.unit) : '', showUnit(i.unit), basisNotes(i, corrItems[i.quantity], res.corrected), i.definition_id]}));
  const corrM = res.corrected ? Object.fromEntries(res.corrected.methods.map(i => [i.quantity, i])) : {};
  for (const i of res.raw.methods) {
    const cm = corrM[i.quantity];
    rows.push({cls: i.valid || cm?.valid ? '' : 'invalid', cells: [i.label, show(i.valid ? i.value : null, i.unit), res.corrected ? show(cm?.valid ? cm.value : null, i.unit) : '', showUnit(i.unit),
      basisNotes(i, cm, res.corrected), i.definition_id]});
  }
  kids.push(table(['Quantity', 'Raw', res.corrected ? 'Corrected' : '', 'Unit', 'Notes', 'Definition'], rows));
  if (res.corrected) kids.push(X.el('h4', {text: 'Correction history (raw rows unchanged)'}), table(['Step', 'Correction', 'Formula', 'Parameters', 'Before → after (last row)', 'Warnings'],
    res.corrected.history.map(h => ({cells: [String(h.step), h.kind, h.formula, JSON.stringify(h.parameters), `${X.fmt(h.before.last)} → ${X.fmt(h.after.last)}`, h.warnings.join('; ')]}))),
    note(`Raw data ${res.corrected.raw_data_sha256.slice(0, 12)}… · corrected ${res.corrected.data_sha256.slice(0, 12)}… · the accepted results in the Tensile tab stay on the raw basis.`));
  for (const e of res.errors) kids.push(note(e, 'ext-error'));
  for (const n of res.notes) kids.push(note(n));
  if (res.outdated?.length) kids.unshift(note(`Outdated setting: ${res.outdated.join(', ')} recalculated with a corrected rule. The notes say what changed. Check the values, then press Apply to this specimen.`, 'ext-error outdated-note'));
  kids.push(sendBox('monotonic'));
  return box('Results', kids, {id: 'mResults'});
}

// ----------------------------------------------------------------- send to Figure Studio
function sendBox(kind) {
  const list = kind === 'monotonic' ? tsamples().filter(s => s.included) : csamples().filter(s => s.included);
  const ids = (E.sendIds && E.sendIds[kind]) || list.map(s => s.sample_id);
  const checks = list.map(s => X.el('label', {class: 'ext-check'}, [X.el('input', {type: 'checkbox', checked: ids.includes(s.sample_id), value: s.sample_id, class: 'send-' + kind}), X.el('span', {text: s.label})]));
  const basis = select([['raw', 'raw basis'], ['corrected', 'corrected basis']], E.sendBasis, {onchange: e => { E.sendBasis = e.target.value; }});
  const go = () => X.guard(async () => {
    const chosen = [...document.querySelectorAll('.send-' + kind)].filter(x => x.checked).map(x => x.value);
    E.sendIds = {...(E.sendIds || {}), [kind]: chosen};
    const expected = Object.fromEntries(chosen.map(id => [id, kind === 'monotonic' ? tsamples().find(s => s.sample_id === id).mechanics_result.inputs_sha256 : csamples().find(s => s.sample_id === id).analysis.inputs_sha256]));
    const transfer = await X.api('tensile/figure-transfer', {kind, sample_ids: chosen, basis: kind === 'monotonic' ? basis.value : 'raw', expected});
    if (window.parent === window) throw Error('Open this studio from VitriFit Studio (DMA & Tensile) to send curves to Figure Studio');
    window.parent.postMessage({type: TRANSFER, transfer}, window.location.origin);
    return transfer;
  }, t => `${t.plot.traces.length} curve(s) sent to Figure Studio as frozen coordinates (source hashes in each curve's pin).`);
  return X.el('div', {class: 'ext-send'}, [X.el('h4', {text: 'Send to Figure Studio'}), X.el('div', {class: 'ext-row wrap'}, checks),
    X.el('div', {class: 'ext-row'}, [kind === 'monotonic' ? basis : null, X.btn('Send to Figure Studio', go, 'outline', {id: 'send-' + kind})]),
    note('Curves are sent up to the selected break, without refitting. A changed result is refused until the view is refreshed.')]);
}

// ----------------------------------------------------------------- batch
function batchView() {
  if (!tsamples().length) return noMonotonic();
  const src = X.S.tsel || tsamples()[0].sample_id, s = tsamples().find(x => x.sample_id === src);
  const ids = E.batchIds || tsamples().map(x => x.sample_id);
  const checks = tsamples().map(x => X.el('label', {class: 'ext-check'}, [X.el('input', {type: 'checkbox', checked: ids.includes(x.sample_id), class: 'batch-id', value: x.sample_id}), X.el('span', {text: x.label})]));
  const useE = X.el('input', {type: 'checkbox', checked: true, id: 'batchE'}), useM = X.el('input', {type: 'checkbox', checked: true, id: 'batchM'});
  const recipe = () => ({...(useE.checked ? {modulus: s.recipe.modulus} : {}), ...(useM.checked ? {mechanics: s.mechanics} : {})});
  const preview = () => X.guard(async () => { E.batchIds = [...document.querySelectorAll('.batch-id')].filter(c => c.checked).map(c => c.value); E.batch = await X.api('tensile/batch/preview', {sample_ids: E.batchIds, recipe: recipe()}); X.render(); }, 'Preview ready · nothing has been changed yet.');
  const kids = [box('Recipe', [note(`Source: the E window and methods/corrections of ${s.label} (select another specimen in the explorer to change). Break points and chosen yield crossings stay per specimen.`),
    X.el('div', {class: 'ext-row'}, [X.el('label', {class: 'ext-check'}, [useE, X.el('span', {text: `E window ${s.recipe.modulus ? X.fmt(s.recipe.modulus.strain_low * 100) + '–' + X.fmt(s.recipe.modulus.strain_high * 100) + ' %' : '(none)'}`})]),
      X.el('label', {class: 'ext-check'}, [useM, X.el('span', {text: 'methods and corrections'})])]),
    X.el('h4', {text: 'Apply to'}), X.el('div', {class: 'ext-row wrap'}, checks), X.el('div', {class: 'ext-actions'}, [X.btn('Preview', preview, 'primary', {id: 'batchPreview'})])])];
  if (E.batch) {
    const b = E.batch;
    kids.push(box('Preview (not applied)', [table(['Specimen', 'E before (MPa)', 'E after (MPa)', 'Methods', 'Problems'], b.specimens.map(p => {
      const before = p.before?.find(i => i.quantity === 'young_modulus'), after = p.items?.find(i => i.quantity === 'young_modulus');
      return {cls: p.ok ? '' : 'invalid', cells: [p.label, before?.valid ? X.fmt(before.value / 1e6) : '—', after?.valid ? X.fmt(after.value / 1e6) : (after?.reason || '—'),
        (p.methods || []).map(i => `${i.label}: ${i.valid ? show(i.value, i.unit) + ' ' + showUnit(i.unit) : 'unavailable'}`).join(' · '), (p.errors || []).join('; ')]};
    })), note(b.note), X.el('div', {class: 'ext-actions'}, [X.btn('Apply to these specimens', () => X.guard(async () => {
      const r = await X.api('tensile/batch/apply', {sample_ids: b.specimens.map(p => p.specimen_id), recipe: b.recipe, token: b.token}); E.batch = null; E.curve = {}; await X.refresh(r.state); },
      'Recipe applied · adjust any specimen individually afterwards.'), 'primary', {id: 'batchApply'}), X.btn('Discard preview', () => { E.batch = null; X.render(); }, 'outline')])]));
  }
  return X.el('div', {}, kids);
}

// ----------------------------------------------------------------- compare
// Data, settings, membership and inclusion of all specimens (also those left out), and the groups when they are averaged.
function stale(result, kind) {
  const now = X.S.state.tensile.comparison_inputs[kind];
  return !!result && (result.inputs.specimens !== now.specimens || (result.averaging || kind === 'cyclic') && result.inputs.groups !== now.groups);
}
const STALE = 'Out of date: specimens, included marks, groups or settings changed after this comparison. Compare again; the CSV of the old result is not written.';
// Says so when the fields above no longer describe the table below them.
function watchFields(kids, shown, read) {
  const n = note('These settings are not compared yet. The table and the CSV still use the previous ones.', 'ext-error settings-note'); n.hidden = true;
  const check = () => { let v; try { v = JSON.stringify(read()); } catch { v = null; } n.hidden = v === JSON.stringify(shown); };
  for (const k of kids) { k.addEventListener('input', check); k.addEventListener('change', check); }
  return n;
}
const strainNote = x => Object.entries(x.strains || {}).map(([k, v]) => `${k}: ${X.fmt(v * 100)} %`);
const paramNote = x => [...Object.entries(x.parameters || {}).map(([k, v]) => `${k}: ${v}`), ...strainNote(x)].join('; ');

function resultTables(r) {
  const kids = [];
  if (r.groups.length) kids.push(X.el('h4', {text: 'Group mean ± SD (opt-in; n = valid values used)'}), note('Only values with the same basis and method parameters are averaged. Others get their own line.'), table(['Group', 'Quantity', 'Mean', 'SD', 'n', 'Unit', 'Method parameters', 'Not used', 'Warnings'],
    r.groups.map(g => ({cls: g.valid ? '' : 'invalid', cells: [g.group, g.symbol, show(g.mean, g.unit, g.quantity), show(g.sd, g.unit, g.quantity), String(g.n), showUnit(g.unit, g.quantity), g.parameters,
      [...g.skipped_invalid.map(x => x + ' (no valid value)'), ...g.not_compared.map(x => x + ' (not compared)'), ...g.not_pooled.map(x => `${x.specimen_id} (other method parameters: ${x.reason})`)].join(', ') + (g.reason ? ' · ' + g.reason : ''), g.warnings.join('; ')]}))));
  kids.push(X.el('h4', {text: 'Individual values'}), table(['Specimen', 'Quantity', 'Value', 'Unit', 'Rows', 'Method parameters', 'Status'], r.rows.map(x => ({cls: x.valid ? '' : 'invalid',
    cells: [x.label, x.symbol, show(x.valid ? x.value : null, x.unit, x.quantity), showUnit(x.unit, x.quantity), x.rows_used, paramNote(x), x.valid ? (x.warnings.join('; ') || 'ok') : x.reason]}))));
  if (r.excluded.length) kids.push(X.el('h4', {text: 'Excluded'}), table(['Specimen', 'Reason'], r.excluded.map(x => ({cells: [x.label, x.reason]}))));
  return kids;
}

function compareView() {
  const kids = [];
  if (tsamples().length) {
    const b = E.cmpBody || {window: null, basis: 'raw', averaging: false};
    const lo = input(pct(b.window?.strain_low), {id: 'cmpLow'}), hi = input(pct(b.window?.strain_high), {id: 'cmpHigh'});
    const basis = select([['raw', 'raw'], ['corrected', 'corrected (specimens without corrections are excluded)']], b.basis, {id: 'cmpBasis'});
    const avg = X.el('input', {type: 'checkbox', checked: b.averaging, id: 'cmpAvg'});
    const body = () => { const l = fromPct(lo.value), h = fromPct(hi.value); return {window: l == null && h == null ? null : {strain_low: l, strain_high: h}, basis: basis.value, averaging: avg.checked}; };
    const run = () => X.guard(async () => { const b = body(), r = await X.api('tensile/compare', b); E.cmpBody = b; E.cmp = r; X.render(); }, 'Comparison computed.');
    const head = [X.el('div', {class: 'ext-row'}, [X.field('Common strain window from (%)', lo), X.field('to (%)', hi), X.field('Basis', basis), X.el('label', {class: 'ext-check'}, [avg, X.el('span', {text: 'mean ± SD per material'})]),
      X.btn('Compare', run, 'primary', {id: 'cmpRun'}), E.cmp ? X.btn('Export CSV', () => X.guard(() => X.download('tensile/compare.csv', {...E.cmpBody, displayed_sha256: E.cmp.result_sha256}), n => 'Saved ' + n), 'outline', {id: 'cmpCsv', disabled: stale(E.cmp, 'monotonic')}) : null]),
      note('Specimens whose curve does not cover the whole window up to their break are excluded with the reason; nothing is extrapolated. Materials come from the Tensile tab.')];
    if (E.cmp && stale(E.cmp, 'monotonic')) head.push(note(STALE, 'ext-error stale-note'));
    if (E.cmp) head.push(watchFields([lo, hi, basis, avg], E.cmpBody, body));
    kids.push(box('Monotonic specimens', [...head, ...(E.cmp ? resultTables(E.cmp) : [])], {id: 'cmpMono'}));
  }
  if (csamples().length) {
    const b = E.cycBody || {cycle: 1, target_peak_strain: null, peak_tolerance: 0.001, averaging: false};
    const cyc = input(b.cycle, {size: 3, id: 'ccCycle'}), tgt = input(pct(b.target_peak_strain), {id: 'ccTarget'}), tol = input(pct(b.peak_tolerance), {id: 'ccTol'});
    const avg = X.el('input', {type: 'checkbox', checked: b.averaging, id: 'ccAvg'});
    const body = () => ({cycle: Number(cyc.value), target_peak_strain: fromPct(tgt.value), peak_tolerance: fromPct(tol.value) ?? 0, averaging: avg.checked});
    const run = () => X.guard(async () => { const b = body(), r = await X.api('tensile/compare-cyclic', b); E.cycBody = b; E.cyc = r; X.render(); }, 'Cyclic comparison computed.');
    const head = [X.el('div', {class: 'ext-row'}, [X.field('Cycle no.', cyc), X.field('Peak strain (%)', tgt), X.field('± (%)', tol), X.el('label', {class: 'ext-check'}, [avg, X.el('span', {text: 'mean ± SD per material'})]),
      X.btn('Compare cycles', run, 'primary', {id: 'ccRun'}), E.cyc ? X.btn('Export CSV', () => X.guard(() => X.download('tensile/compare-cyclic.csv', {...E.cycBody, displayed_sha256: E.cyc.result_sha256}), n => 'Saved ' + n), 'outline', {id: 'ccCsv', disabled: stale(E.cyc, 'cyclic')}) : null]),
      note('Cycles with the same number are compared. With a peak strain, cycles outside its tolerance are listed as unmatched. Without one, every cycle is listed, and a mean is only given when all peak strains agree within the tolerance.')];
    if (E.cyc && stale(E.cyc, 'cyclic')) head.push(note(STALE, 'ext-error stale-note'));
    if (E.cyc) head.push(watchFields([cyc, tgt, tol, avg], E.cycBody, body));
    kids.push(box('Cyclic specimens', [...head, ...(E.cyc ? resultTables(E.cyc) : [])], {id: 'cmpCyc'}));
  }
  if (!kids.length) return noMonotonic();
  return X.el('div', {}, kids);
}

// ----------------------------------------------------------------- cyclic
function cyclicView() {
  const list = csamples();
  const head = box('Cyclic tensile tests', [note('Loading–unloading cycles from ordered rows (time optional). The work basis is the engineering curve. Cycles are only those you confirm.'),
    X.el('div', {class: 'ext-actions'}, [X.btn('Import cyclic files…', () => { X.S.cyclicImport = true; X.S.kind = 'tensile'; X.openImport(); }, 'primary', {id: 'cycImport'}),
      list.length ? null : X.btn('Load synthetic cyclic demo', () => X.guard(async () => X.refresh(await X.api('tensile/cyclic/demo', {})), 'Synthetic cyclic demo loaded · generated, not measured.'), 'outline', {id: 'cycDemo'})])]);
  if (!list.length) return X.el('div', {}, [head]);
  if (!list.some(s => s.sample_id === E.csel)) E.csel = list[0].sample_id;
  const s = list.find(x => x.sample_id === E.csel), sid = s.sample_id;
  const pick = select(list.map(x => [x.sample_id, x.label]), sid, {id: 'cycSpecimen', onchange: () => { E.csel = pick.value; E.proposal = null; X.render(); }});
  const mat = input(s.material || '', {size: 14, id: 'cycMaterial'});
  const inc = X.el('input', {type: 'checkbox', checked: s.included});
  const meta = X.el('div', {class: 'ext-row'}, [X.field('Specimen', pick), X.field('Material', mat), X.el('label', {class: 'ext-check'}, [inc, X.el('span', {text: 'included'})]),
    X.btn('Save', () => X.guard(async () => X.refresh(await X.api(`tensile/cyclic/sample/${encodeURIComponent(sid)}/meta`, {material: mat.value, included: inc.checked})), 'Saved.'), 'outline'),
    X.btn('Remove', () => X.guard(async () => X.refresh(await X.api(`tensile/cyclic/sample/${encodeURIComponent(sid)}`, undefined, 'DELETE')), 'Cyclic specimen removed.'), 'outline'),
    X.el('span', {class: 'ext-note', text: `${s.n_rows} rows · ${s.has_time ? 'time column' : 'no time column'} · stress from ${s.stress_origin}; strain from ${s.strain_origin}${s.synthetic ? ' · synthetic' : ''}`})]);
  const r = s.recipe;
  // cycle editor
  const cycles = JSON.parse(JSON.stringify(E.proposal?.cycles?.map(c => ({start_row: c.start_row, peak_row: c.peak_row, end_row: c.end_row})) || r.cycles || []));
  const amp = input(pct(E.proposal?.min_amplitude ?? 0.01), {id: 'cycAmp'});
  const propose = () => X.guard(async () => { E.proposal = await X.api(`tensile/cyclic/sample/${encodeURIComponent(sid)}/propose`, {min_amplitude: fromPct(amp.value) ?? 0}); X.render(); }, p => `Proposed ${p.cycles.length} cycle(s) · check and confirm them.`);
  const ed = X.el('tbody');
  const drawEd = () => { ed.replaceChildren(...cycles.map((c, k) => X.el('tr', {}, [X.el('td', {text: String(k + 1)}),
    ...['start_row', 'peak_row', 'end_row'].map(key => X.el('td', {}, input(c[key] ?? '', {size: 7, class: 'cyc-' + key, oninput: e => { c[key] = e.target.value.trim() || null; }}))),
    X.el('td', {}, X.btn('×', () => { cycles.splice(k, 1); drawEd(); }, 'outline', {'aria-label': `Remove cycle ${k + 1}`}))]))); };
  drawEd();
  const set = {ref: input(r.reference_stress?.value ?? '', {id: 'cycRef'}), refU: select([['MPa', 'MPa'], ['kPa', 'kPa'], ['Pa', 'Pa']], r.reference_stress?.unit || 'MPa'),
    ctE: input(pct(r.closure_strain_tolerance)), ctS: input(r.closure_stress_tolerance?.value ?? ''), matched: input(pct(r.matched_strain), {id: 'cycMatched'}), ptol: input(pct(r.peak_strain_tolerance), {id: 'cycPeakTol'}),
    comp: input(r.corrections?.compliance?.value ?? '', {id: 'cycCompliance'}), compS: select([['crosshead', 'crosshead'], ['extensometer', 'extensometer']], r.corrections?.compliance?.signal || 'crosshead'),
    ez: input(r.corrections?.strain_zero?.value ?? ''), sz: input(r.corrections?.stress_zero?.value ?? '')};
  const save = () => X.guard(async () => {
    const corr = {compliance: set.comp.value.trim() ? {value: num(set.comp.value), unit: 'mm/N', signal: set.compS.value, already_applied: false} : null,
      strain_zero: set.ez.value.trim() ? {value: num(set.ez.value), unit: '%'} : null, stress_zero: set.sz.value.trim() ? {value: num(set.sz.value), unit: 'MPa'} : null, toe: false};
    const recipe = {cycles: cycles.length ? cycles.map(c => ({start_row: c.start_row, peak_row: c.peak_row, end_row: c.end_row || null})) : null,
      reference_stress: set.ref.value.trim() ? {value: num(set.ref.value), unit: set.refU.value} : null, closure_strain_tolerance: fromPct(set.ctE.value) ?? 0,
      closure_stress_tolerance: set.ctS.value.trim() ? {value: num(set.ctS.value), unit: 'MPa'} : null, matched_strain: fromPct(set.matched.value), peak_strain_tolerance: fromPct(set.ptol.value) ?? 0,
      corrections: (corr.compliance || corr.strain_zero || corr.stress_zero) ? corr : null};
    const res = await X.api(`tensile/cyclic/sample/${encodeURIComponent(sid)}/recipe`, {recipe}); E.proposal = null; E.ctrace[sid] = res.trace; await X.refresh(res.state);
  }, 'Cycles and settings confirmed · metrics recomputed.');
  const editor = box('Cycles (rows) and settings', [X.el('div', {class: 'ext-row'}, [X.field('Propose reversals, minimum excursion (%)', amp), X.btn('Propose', propose, 'outline', {id: 'cycPropose'}),
      X.btn('+ Add cycle', () => { cycles.push({start_row: null, peak_row: null, end_row: null}); drawEd(); }, 'outline')]),
    E.proposal ? note(`Proposal only (not applied): ${E.proposal.cycles.length} cycle(s), ${E.proposal.holds.length} hold(s). ${E.proposal.notes.join(' ')}`, 'ext-note proposal-note') : null,
    X.el('table', {class: 'ext-table'}, [X.el('thead', {}, X.el('tr', {}, ['#', 'Start row', 'Peak row', 'End row (empty: incomplete)', ''].map(h => X.el('th', {text: h})))), ed]),
    X.el('div', {class: 'ext-row wrap'}, [X.field('Residual strain at stress', set.ref), set.refU, X.field('Closure tolerance ε (%)', set.ctE), X.field('σ (MPa)', set.ctS),
      X.field('Matched strain (%)', set.matched), X.field('Same-range tolerance (%)', set.ptol)]),
    X.el('div', {class: 'ext-row wrap'}, [X.field('Compliance C (mm/N)', set.comp), set.compS, X.field('Zero strain (%)', set.ez), X.field('Zero stress (MPa)', set.sz)]),
    note('No smoothing, closure or extrapolation. Open loops are reported with Δε and Δσ; net cycle work equals the loop area only when the closing chord does no work.'),
    X.el('div', {class: 'ext-actions'}, [X.btn('Confirm cycles and settings', save, 'primary', {id: 'cycConfirm'})])]);
  return X.el('div', {}, [head, box('Specimen', [meta]), X.el('div', {class: 'ext-grid'}, [editor, cyclicPlot(s)]), cyclicResults(s)]);
}

function cyclicPlot(s) {
  const wrap = box('Stress–strain cycles', [], {id: 'cycPlot'});
  const tr = E.ctrace[s.sample_id];
  if (!tr || tr.data_sha256 !== s.data_sha256) {
    X.api('tensile/cyclic/trace/' + encodeURIComponent(s.sample_id)).then(t => { E.ctrace[s.sample_id] = {...t, data_sha256: s.data_sha256}; if (wrap.isConnected) wrap.replaceWith(cyclicPlot(s)); }).catch(e => X.status(e.message, true));
    return wrap;
  }
  const an = s.analysis, colors = ['#176b73', '#c2571a', '#4b5fa8', '#8a3b7a', '#5c7f2a', '#a33b3b'];
  const series = [{x: tr.strain.map(v => v * 100), y: tr.stress_pa.map(v => v / 1e6), color: '#c9d3cf', label: 'all rows', width: 1}];
  const points = [];
  for (const c of an.cycles || []) {
    const end = c.end_row ?? c.peak_row, col = colors[(c.cycle - 1) % colors.length];
    series.push({x: tr.strain.slice(c.start_row, end + 1).map(v => v * 100), y: tr.stress_pa.slice(c.start_row, end + 1).map(v => v / 1e6), color: col, label: `cycle ${c.cycle} (${c.status})`, width: 1.8});
    points.push({x: c.peak_strain * 100, y: c.peak_stress / 1e6, color: col, label: `cycle ${c.cycle} peak`});
    if (c.residual_strain.valid ?? c.residual_strain.available) points.push({x: c.residual_strain.value * 100, y: c.residual_strain.reference_stress / 1e6, color: col, text: 'ε res', label: `cycle ${c.cycle} residual strain ${X.fmt(c.residual_strain.value * 100)} %`});
  }
  for (const p of E.proposal?.reversals || []) { const i = tr.row_ids.indexOf(p.row_id); points.push({x: tr.strain[i] * 100, y: tr.stress_pa[i] / 1e6, color: '#20302d', label: `proposed ${p.kind} at ${p.row_id}`}); }
  wrap.append(plot({series, points, xlabel: 'Engineering strain (%)', ylabel: 'Engineering stress (MPa)'}));
  return wrap;
}

function cyclicResults(s) {
  const an = s.analysis, kids = [];
  for (const e of an.errors) kids.push(note(e, 'ext-error'));
  if (an.basis === 'corrected') kids.push(note(`Corrected basis: ${an.history.map(h => `${h.kind} (${h.formula})`).join('; ')} · raw rows unchanged.`));
  if (an.cycles) {
    const ser = Object.fromEntries((an.series?.cycles || []).map(c => [c.cycle, c]));
    kids.push(table(['Cycle', 'Status', 'Rows', 'ε peak (%)', 'σ peak (MPa)', 'W load (kJ/m³)', 'W recovered (kJ/m³)', 'W net (kJ/m³)', 'Loss ratio', 'ε res (%)', 'Recoverable', 'σ peak ret.', 'Softening', 'σ(ε m) (MPa)', 'Notes'],
      an.cycles.map(c => { const sr = ser[c.cycle] || {}, rs = c.residual_strain; return {cls: c.status === 'incomplete' ? 'invalid' : '', cells: [String(c.cycle), c.status, `${c.start_row_id}–${c.peak_row_id}–${c.end_row_id ?? '…'}`,
        X.fmt(c.peak_strain * 100), X.fmt(c.peak_stress / 1e6), X.fmt(c.loading_work / 1e3), c.recovered_energy == null ? '—' : X.fmt(c.recovered_energy / 1e3), c.net_work == null ? '—' : X.fmt(c.net_work / 1e3),
        X.fmt(c.loss_ratio), rs.available ? X.fmt(rs.value * 100) : '—', rs.available ? X.fmt(rs.recoverable_fraction) : '—', X.fmt(sr.peak_stress_retention), X.fmt(sr.softening),
        sr.matched_stress == null ? '—' : X.fmt(sr.matched_stress / 1e6), [c.reason, rs.available ? null : rs.reason, ...c.warnings, sr.matched_reason].filter(Boolean).join(' · ')]}; }), 'ext-table cycles-table'));
    if (an.rests?.length) kids.push(X.el('h4', {text: 'Rows between cycles (rest / drift)'}), table(['After cycle', 'Rows', 'Δε (%)', 'Δσ (MPa)', 'Duration (s)'], an.rests.map(g => ({cells: [String(g.after_cycle), `${g.first_row_id}–${g.last_row_id}`, X.fmt(g.strain_change * 100), X.fmt(g.stress_change / 1e6), X.fmt(g.duration_s)]}))));
    kids.push(note(`Drift of cycle start strain vs cycle 1: ${an.drift.map(d => `${d.cycle}: ${X.fmt(d.start_strain_change * 100)} %`).join(', ')}`));
    for (const w of an.warnings) kids.push(note(w, 'ext-warn'));
  }
  kids.push(note(X.S.state.tensile.cyclic.definitions.mech_cycle_v1));
  kids.push(X.el('div', {class: 'ext-actions'}, [X.btn('Curve CSV', () => X.guard(() => X.download(`tensile/cyclic/curve/${encodeURIComponent(s.sample_id)}.csv`), n => 'Saved ' + n), 'outline', {id: 'cycCurveCsv'}),
    X.btn('Per-cycle CSV (all specimens)', () => X.guard(() => X.download('tensile/cyclic/cycles.csv'), n => 'Saved ' + n), 'outline', {id: 'cycCsv'})]));
  kids.push(sendBox('cyclic'));
  return box('Per-cycle results', kids, {id: 'cycResults'});
}
