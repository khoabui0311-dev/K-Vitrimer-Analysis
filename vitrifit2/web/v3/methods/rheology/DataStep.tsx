import {useState} from "react";
import {temperaturesInName} from "../../../src/importProposals.ts";
import {ColumnPick, RowsPick} from "../../columns.tsx";
import {Chip, NumberInput, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {KINDS, UNITS, missing, ordered, tidy, type Analysis, type Conditions, type FigureSettings, type Kind, type Pick, type Sweep} from "./model.ts";
import {intervals} from "../../intervals.ts";
import {columnsAt, readTable} from "./propose.ts";

import "./rheology.css";

type Step = Frame<Analysis, FigureSettings>;
const X_NAME = {frequency: "Frequency", strain: "Strain", stress: "Stress"};

/** Readings of a temperature in the file name that the name itself leaves open, such as "-120C": minus 120, or 120 after a dash. */
function offers(doc: Step["doc"], s: Sweep) {
  const found = s.conditions.temperature === null ? temperaturesInName(doc.sources[s.pick.source]?.name.replace(/\.[^.]+$/, "") ?? "") : [];
  return found.length === 1 ? found[0].readings.map(r => ({value: Number(r.value), unit: r.unit as "°C", text: found[0].text})) : [];
}
/** First data row of the table. Sweeps below each other share the column names above it. */
const tops = new WeakMap<string[][], number>();
function top(cells: string[][], first: number) {
  let at = tops.get(cells);
  if (at === undefined) tops.set(cells, at = intervals(cells).length ? Infinity : readTable(cells).layout.dataRow + 1);
  return Math.min(at, first);
}
const noTemperatureDoubt = (s: Sweep) => s.doubts.filter(d => !/temperature/i.test(d));

export default function DataStep({doc, setAnalysis, grids, add, paste, go, notes}: Step) {
  const a = doc.analysis, [open, setOpen] = useState(""), [filled, setFilled] = useState("");
  const cellsOf = (s: Sweep) => grids[s.pick.source]?.find(g => g.sheet === s.pick.sheet)?.cells ?? [];
  const header = (s: Sweep, i: number) => (cellsOf(s)[top(cellsOf(s), s.pick.first_row) - 2]?.[i] ?? "").trim();
  const change = (f: (s: Sweep) => Sweep) => setAnalysis(x => tidy({...x, sweeps: x.sweeps.map(f)}));
  const edit = (id: string, patch: Partial<Sweep>) => change(s => s.id === id ? {...s, ...patch} : s);
  /** Other columns, units or rows are other data, so the sweep has to be confirmed again. */
  const pick = (s: Sweep, patch: Partial<Pick>) => {
    const rows = Object.keys(patch).some(k => /row$|column$/.test(k)), unit = rows ? undefined : (["x_unit", "modulus_unit", "loss_unit"] as const).find(k => k in patch), at = unit === "x_unit" ? "x_column" : unit === "loss_unit" ? "loss_column" : "storage_column";
    const other = unit === "modulus_unit" ? "loss_unit" : unit === "loss_unit" ? "modulus_unit" : null;
    // The two moduli mostly share a unit, so the one that has none gets the same.
    const withUnit = (p: Pick): Pick => ({...p, ...patch, ...(other && !p[other] ? {[other]: patch[unit!]} : {})});
    // A unit chosen for one sweep is offered to the others that state none. They stay unconfirmed, so it can still be corrected.
    const others = unit && !s.pick[unit] ? a.sweeps.filter(o => o.id !== s.id && !o.pick[unit] && !o.confirmed && o.kind === s.kind && header(o, o.pick[at]) === header(s, s.pick[at])).map(o => o.id) : [];
    setFilled(others.length ? `${patch[unit!]} was also set for ${others.length} other sweep${others.length > 1 ? "s" : ""} whose file states no unit. Check them in the list.` : "");
    change(o => o.id === s.id ? {...o, confirmed: false, pick: withUnit(o.pick), ...(rows ? {excluded_rows: [], reference: null} : {})}
      : others.includes(o.id) ? {...o, pick: withUnit(o.pick)} : o);
  };
  const kind = (s: Sweep, k: Kind) => {
    const columns = columnsAt(cellsOf(s), s.pick.first_row), at = columns.findIndex(c => c.role === k);
    edit(s.id, {kind: k, confirmed: false, reference: null, excluded_rows: [], pick: {...s.pick, ...(at >= 0 ? {x_column: at} : {}), x_unit: at >= 0 && UNITS[k].includes(columns[at].unit) ? columns[at].unit : ""}});
  };
  const condition = (s: Sweep, patch: Partial<Conditions>, more: Partial<Sweep> = {}) => edit(s.id, {conditions: {...s.conditions, ...patch}, ...more});
  const sweeps = ordered(a), incomplete = sweeps.filter(s => missing(s).length), waiting = sweeps.filter(s => !s.confirmed), files = Object.keys(doc.sources).length;
  // One answer for all files that are named the same way. "separator" is the last reading, "minus" the first.
  const dashed = sweeps.filter(s => offers(doc, s).length === 2), sample = dashed.length ? offers(doc, dashed[0]) : [];
  const read = (ids: string[], which: number) => change(s => {
    const o = ids.includes(s.id) ? offers(doc, s) : [], r = o[Math.min(which, o.length - 1)];
    return r ? {...s, conditions: {...s.conditions, temperature: r.value, temperature_unit: r.unit}, evidence: [s.evidence, `“${r.text}” in the file name, read as ${r.value} ${r.unit}`].filter(Boolean).join(", "), doubts: noTemperatureDoubt(s)} : s;
  });
  const confirm = () => { change(s => ({...s, confirmed: true, doubts: []})); go("Sweeps"); };
  return <main>
    <header className="title"><div><h1>Check the data</h1>
      <p>{files} file{files === 1 ? "" : "s"}, {sweeps.length} sweep{sweeps.length === 1 ? "" : "s"}. Check columns and units before the analysis. The original files stay unchanged.</p></div>
      <div className="actions"><button onClick={add}>Add files</button><button onClick={paste}>Paste data</button></div></header>
    {notes.length > 0 && <ul className="notes" role="status">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
    {dashed.length > 1 && <div className="notes ask" role="status"><span>{dashed.length} file names write the temperature after a dash, such as “{sample[1].text}”. What does the dash mean?</span>
      <button onClick={() => read(dashed.map(s => s.id), 1)}>A separator: {sample[1].value} {sample[1].unit}</button><button onClick={() => read(dashed.map(s => s.id), 0)}>A minus sign: {sample[0].value} {sample[0].unit}</button></div>}
    {filled && <p className="notes" role="status">{filled}</p>}
    <div className="scroll"><table className="data rheo-data"><thead><tr><th>Name</th><th>Sweep</th><th>G′</th><th>G″</th><th>Temperature</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{sweeps.map(s => {
        const p = s.pick, c = s.conditions, need = missing(s), cells = cellsOf(s), shared = {of: s.name, cells, firstRow: top(cells, p.first_row)};
        return [<tr key={s.id}><td><TextInput aria-label={`Name of ${s.name}`} value={s.name} onChange={v => v.trim() && edit(s.id, {name: v.trim().slice(0, 200)})}/>
            <small>{doc.sources[p.source]?.name}{p.sheet ? `, sheet ${p.sheet}` : ""}, rows {p.first_row} to {p.last_row}</small></td>
          <td><select aria-label={`Type of ${s.name}`} value={s.kind} onChange={e => kind(s, e.target.value as Kind)}>{KINDS.map(([k, text]) => <option key={k} value={k}>{text}</option>)}</select>
            <ColumnPick {...shared} what={X_NAME[s.kind]} column={p.x_column} unit={p.x_unit} units={UNITS[s.kind]} onColumn={(v, u) => pick(s, {x_column: v, x_unit: u})} onUnit={v => pick(s, {x_unit: v})}/></td>
          <td><ColumnPick {...shared} what="G′" column={p.storage_column} unit={p.modulus_unit} units={UNITS.stress} onColumn={(v, u) => pick(s, {storage_column: v, modulus_unit: u})} onUnit={v => pick(s, {modulus_unit: v})}/></td>
          <td><ColumnPick {...shared} what="G″" column={p.loss_column} unit={p.loss_unit} units={UNITS.stress} onColumn={(v, u) => pick(s, {loss_column: v, loss_unit: u})} onUnit={v => pick(s, {loss_unit: v})}/>
            {p.modulus_unit && p.loss_unit && p.modulus_unit !== p.loss_unit && <small>G′ is in {p.modulus_unit} and G″ in {p.loss_unit}. Both are converted to Pa.</small>}</td>
          <td><div className="pair"><NumberInput aria-label={`Temperature of ${s.name}`} className="number" placeholder="unknown" value={c.temperature} onChange={v => condition(s, {temperature: v}, {doubts: noTemperatureDoubt(s)})}/>
            <select aria-label={`Temperature unit of ${s.name}`} className="unit" value={c.temperature_unit} onChange={e => condition(s, {temperature_unit: e.target.value as "°C"})}><option>°C</option><option>K</option></select></div>
            {offers(doc, s).map((r, i) => <button key={r.value} className="link" onClick={() => read([s.id], i)}>Use {r.value} {r.unit}</button>)}
            {s.evidence && <small>Read: {s.evidence}</small>}</td>
          <td>{need.length ? <Chip kind="warn">Enter {need[0]}</Chip> : s.confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={s.doubts.length ? "warn" : "plain"}>{s.doubts.length ? "Please check" : "Read from file"}</Chip>}
            {(dashed.length > 1 && dashed.includes(s) ? noTemperatureDoubt(s) : s.doubts).map(d => <small key={d} className="doubt">{d}</small>)}</td>
          <td className="actions"><button className="link" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? "" : s.id)}>Rows</button>
            <button className="link" aria-label={`Remove ${s.name}`} onClick={() => setAnalysis(x => tidy({...x, sweeps: x.sweeps.filter(o => o.id !== s.id)}))}>Remove</button></td></tr>,
          open === s.id && <tr key={s.id + "-rows"}><td colSpan={7}><RowsPick pick={p} cells={cells} used={[p.x_column, p.storage_column, p.loss_column]} change={v => pick(s, v)}/></td></tr>];
      })}</tbody></table></div>
    <div className="next">{waiting.length ? <button className="primary" disabled={incomplete.length > 0} onClick={confirm}>Confirm {waiting.length === 1 ? "this sweep" : `${waiting.length} sweeps`} and continue</button>
      : <button className="primary" onClick={() => go("Sweeps")}>Continue to the sweeps</button>}
      <p>{incomplete.length ? `${incomplete.length} sweep${incomplete.length > 1 ? "s need" : " needs"} a value the file does not state.` : "The temperature may stay empty. It is needed for the check of the linear range."}</p></div>
  </main>;
}
