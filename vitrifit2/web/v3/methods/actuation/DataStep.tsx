import {useState} from "react";
import {FORCE_UNITS, LENGTH_UNITS, TEMPERATURE_UNITS, TIME_UNITS, missing, missingForce, readable, readableForce, type Analysis, type Blocking, type FigureSettings, type ForcePick, type Measurement, type Pick} from "./model.ts";
import {propose} from "./propose.ts";
import {ColumnPick, RowsPick} from "../../columns.tsx";
import {Chip, NumberInput, Select, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";

type Step = Frame<Analysis, FigureSettings>;
const Check = ({need, confirmed, doubts}: {need: string[]; confirmed: boolean; doubts: string[]}) => <>
  {need.length ? <Chip kind="warn">Enter {need[0]}</Chip> : confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={doubts.length ? "warn" : "plain"}>{doubts.length ? "Please check" : "Read from file"}</Chip>}
  {doubts.map(d => <small key={d} className="doubt">{d}</small>)}</>;

export default function DataStep({doc, setAnalysis, grids, add, paste, go, notes}: Step) {
  const a = doc.analysis, [open, setOpen] = useState(""), sheetsOf = (source: string) => grids[source] ?? [];
  const cellsOf = (source: string, sheet: string | null) => sheetsOf(source).find(s => s.sheet === sheet)?.cells ?? [];
  const edit = (id: string, patch: Partial<Measurement>) => setAnalysis(x => ({...x, measurements: x.measurements.map(m => m.id === id ? {...m, ...patch} : m)}));
  const editForce = (id: string, patch: Partial<Blocking>) => setAnalysis(x => ({...x, blocking: x.blocking.map(b => b.id === id ? {...b, ...patch} : b)}));
  // Another column is other data, so it is confirmed again.
  const other = (patch: object) => Object.keys(patch).some(k => k.endsWith("_column"));
  // Cycle ends are places in the rows, so other rows or columns make them meaningless.
  const pick = (m: Measurement, patch: Partial<Pick>) => edit(m.id, {pick: {...m.pick, ...patch},
    ...(["sheets", "time_column", "temperature_column", "length_column"].some(k => k in patch) ? {cycles: []} : {}), ...(other(patch) ? {confirmed: false} : {})});
  const pickForce = (b: Blocking, patch: Partial<ForcePick>) => editForce(b.id, {pick: {...b.pick, ...patch}, ...(other(patch) ? {confirmed: false} : {})});
  const without = <T,>(all: Record<string, T>, id: string) => Object.fromEntries(Object.entries(all).filter(([k]) => k !== id));
  const drop = (x: Analysis, id: string): Analysis => ({...x, measurements: x.measurements.filter(m => m.id !== id), blocking: x.blocking.filter(b => b.id !== id),
    results: without(x.results, id), blocking_results: without(x.blocking_results, id), stability_settings: {...x.stability_settings, entries: x.stability_settings.entries.filter(e => e.measurement !== id)}});
  const convert = (id: string, source: string, sheets: (string | null)[], as: "length" | "force") => setAnalysis(x => {
    const all = sheetsOf(source), used = all.filter(s => sheets.includes(s.sheet)), parts = as === "force" ? [...used, ...all.filter(s => !s.cells.some(r => r.length > 2) && !used.includes(s))] : used;
    const p = propose({name: doc.sources[source].name, sha256: source, sheets: parts}, as), kept = drop(x, id);
    return {...kept, measurements: [...kept.measurements, ...p.measurements], blocking: [...kept.blocking, ...p.blocking]};
  });
  /** Sheets from the first to the last chosen one, with the first data row of the run. */
  const range = (m: Measurement, from: number, to: number) => { const all = sheetsOf(m.pick.source);
    pick(m, {sheets: all.slice(from, Math.max(from, to) + 1).map(s => m.pick.sheets.find(o => o.sheet === s.sheet) ?? {sheet: s.sheet, first_row: Math.min(m.pick.sheets[0].first_row, s.cells.length || 1), last_row: s.cells.length || 1})}); };
  const incomplete = a.measurements.filter(m => missing(m).length).length + a.blocking.filter(b => missingForce(b).length).length;
  const waiting = [...a.measurements, ...a.blocking].filter(m => !m.confirmed).length, runs = a.measurements.length + a.blocking.length, files = Object.keys(doc.sources).length;
  const next = a.measurements.length ? "Cycles" : "Blocking force";
  const confirm = () => { setAnalysis(x => ({...x, measurements: x.measurements.map(m => ({...m, confirmed: true, doubts: []})), blocking: x.blocking.map(b => ({...b, confirmed: true, doubts: []}))})); go(next); };
  const actions = (id: string, name: string) => <td className="actions"><button className="link" aria-expanded={open === id} onClick={() => setOpen(open === id ? "" : id)}>Rows</button>
    <button className="link" aria-label={`Remove ${name}`} onClick={() => setAnalysis(x => drop(x, id))}>Remove</button></td>;
  return <main>
    <header className="title"><div><h1>Check the data</h1>
      <p>{files} file{files === 1 ? "" : "s"}, {runs} run{runs === 1 ? "" : "s"}. Check columns and units first. The original files stay unchanged.</p></div>
      <div className="actions"><button onClick={add}>Add files</button><button onClick={paste}>Paste data</button></div></header>
    {notes.length > 0 && <ul className="notes" role="status">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
    {a.measurements.length > 0 && <><h2>Length during heating and cooling</h2><p>The length must be the whole length of the specimen between the clamps, not a displacement that starts at zero.</p>
      <div className="scroll"><table className="data"><thead><tr><th>Run</th><th>Specimen</th><th>Time</th><th>Temperature</th><th>Length</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{a.measurements.map(m => {
        const p = m.pick, first = p.sheets[0], cells = cellsOf(p.source, first.sheet), all = sheetsOf(p.source), from = all.findIndex(s => s.sheet === first.sheet), to = from + p.sheets.length - 1;
        const column = (what: string, key: "time" | "temperature" | "length", units: string[]) => <td><ColumnPick what={what} of={m.name} cells={cells} firstRow={first.first_row} column={p[`${key}_column`]} unit={p[`${key}_unit`]} units={units}
          onColumn={(v, u) => pick(m, {[`${key}_column`]: v, [`${key}_unit`]: u})} onUnit={v => pick(m, {[`${key}_unit`]: v})}/></td>;
        return [<tr key={m.id}><td><b>{m.name}</b><small>{doc.sources[p.source]?.name}{p.sheets.length === 1 ? `, rows ${first.first_row} to ${first.last_row}` : ""}</small>{m.evidence && <small>{m.evidence}</small>}</td>
          <td><TextInput aria-label={`Specimen of ${m.name}`} className="series" value={m.specimen} onChange={v => edit(m.id, {specimen: v.slice(0, 80)})}/></td>
          {column("Time", "time", TIME_UNITS)}{column("Temperature", "temperature", TEMPERATURE_UNITS)}{column("Length", "length", LENGTH_UNITS)}
          <td><Check need={missing(m)} confirmed={m.confirmed} doubts={m.doubts}/></td>
          {actions(m.id, m.name)}</tr>,
        open === m.id && <tr key={m.id + "-rows"}><td colSpan={7}>
          {all.length > 1 && <div className="two"><Select label="First sheet" value={String(from)} options={all.map((s, i) => [String(i), s.sheet ?? ""])} onChange={v => range(m, Number(v), Math.max(to, Number(v)))}/>
            <Select label="Last sheet" value={String(to)} options={all.map((s, i): [string, string] => [String(i), s.sheet ?? ""]).slice(from)} onChange={v => range(m, from, Number(v))}/></div>}
          {p.sheets.length > 1 && <p>The rows below are those of the first sheet. The first data row is used in every sheet.</p>}
          <RowsPick pick={{...first, decimal_comma: p.decimal_comma}} cells={cells} used={[p.time_column, p.temperature_column, p.length_column]} change={c => pick(m, "decimal_comma" in c ? {decimal_comma: c.decimal_comma, sheets: [...p.sheets]}
            : {sheets: p.sheets.map((s, i) => ({...s, ...(c.first_row ? {first_row: c.first_row} : {}), ...(c.last_row && i === 0 ? {last_row: c.last_row} : {})}))})}/>
          <button className="link" onClick={() => convert(m.id, p.source, p.sheets.map(s => s.sheet), "force")}>Use this run for blocking force instead</button></td></tr>];
      })}</tbody></table></div></>}
    {a.blocking.length > 0 && <><h2>Force at a fixed length</h2><p>The first data row gives the starting force, and width × thickness the initial cross-section.</p>
      <div className="scroll"><table className="data"><thead><tr><th>Run</th><th>Specimen</th><th>Temperature</th><th>Force</th><th>Width and thickness (mm)</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{a.blocking.map(b => {
        const p = b.pick, cells = cellsOf(p.source, p.sheet);
        const column = (what: string, key: "temperature" | "force", units: string[]) => <td><ColumnPick what={what} of={b.name} cells={cells} firstRow={p.first_row} column={p[`${key}_column`]} unit={p[`${key}_unit`]} units={units}
          onColumn={(v, u) => pickForce(b, {[`${key}_column`]: v, [`${key}_unit`]: u})} onUnit={v => pickForce(b, {[`${key}_unit`]: v})}/></td>;
        const side = (what: string, key: "width_mm" | "thickness_mm") => <NumberInput aria-label={`${what} of ${b.name}`} className={b[key] === null ? "number empty" : "number"} placeholder={what} value={b[key]} min={1e-6} onChange={v => editForce(b.id, {[key]: v, evidence: "Your entry"})}/>;
        return [<tr key={b.id}><td><b>{b.name}</b><small>{doc.sources[p.source]?.name}, rows {p.first_row} to {p.last_row}</small></td>
          <td><TextInput aria-label={`Specimen of ${b.name}`} className="series" value={b.specimen} onChange={v => editForce(b.id, {specimen: v.slice(0, 80)})}/></td>
          {column("Temperature", "temperature", TEMPERATURE_UNITS)}{column("Force", "force", FORCE_UNITS)}
          <td><div className="pair">{side("Width", "width_mm")}{side("Thickness", "thickness_mm")}</div>{b.evidence && <small>{b.evidence}</small>}</td>
          <td><Check need={missingForce(b)} confirmed={b.confirmed} doubts={b.doubts}/></td>
          {actions(b.id, b.name)}</tr>,
        open === b.id && <tr key={b.id + "-rows"}><td colSpan={7}><RowsPick pick={p} cells={cells} used={[p.temperature_column, p.force_column]} change={c => pickForce(b, c)}/>
          <button className="link" onClick={() => convert(b.id, p.source, [p.sheet], "length")}>Use this run for contraction instead</button></td></tr>];
      })}</tbody></table></div></>}
    <div className="next">{waiting ? <button className="primary" disabled={incomplete > 0} onClick={confirm}>Confirm {waiting === 1 ? "this run" : `${waiting} runs`} and continue</button>
      : <button className="primary" onClick={() => go(next)}>Continue</button>}
      {waiting > 0 && <button disabled={!a.measurements.some(readable) && !a.blocking.some(readableForce)} onClick={() => go(next)}>View without confirming</button>}
      {incomplete > 0 && <p>{incomplete} run{incomplete > 1 ? "s need" : " needs"} a value the file does not state.</p>}</div>
  </main>;
}
