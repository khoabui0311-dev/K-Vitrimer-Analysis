import {useState} from "react";
import {columnLetter} from "../src/workbookModel.ts";
import {temperaturesInName} from "../src/importProposals.ts";
import {MODULUS_UNITS, TIME_UNITS, missing, ordered, type Curve, type Pick, type Sheet} from "./model.ts";
import {Chip, Field, NumberInput, TextInput} from "./ui.tsx";
import type {Step} from "./App.tsx";

/** Header texts above the first data row, so a column can be recognised in the list. */
const columnName = (cells: string[][], i: number, first: number) => columnLetter(i) + (cells.slice(Math.max(0, first - 3), first - 1).map(r => r[i]?.trim()).filter(Boolean).map(t => " · " + t).join("")).slice(0, 40);

function Column({curve, cells, change, part}: {curve: Curve; cells: string[][]; change: (p: Partial<Pick>) => void; part: "time" | "modulus"}) {
  const p = curve.pick, column = `${part}_column` as const, unit = `${part}_unit` as const, what = part === "time" ? "Time" : "Modulus";
  return <div className="pair">
    <select aria-label={`${what} column of ${curve.name}`} value={p[column]} onChange={e => change({[column]: Number(e.target.value)})}>
      {Array.from({length: Math.max(cells[0]?.length ?? 0, p[column] + 1)}, (_, i) => <option key={i} value={i}>{columnName(cells, i, p.first_row)}</option>)}</select>
    <select aria-label={`${what} unit of ${curve.name}`} className={p[unit] ? "unit" : "unit empty"} value={p[unit]} onChange={e => change({[unit]: e.target.value})}>
      <option value="" disabled>Unit?</option>{(part === "time" ? TIME_UNITS : MODULUS_UNITS).map(u => <option key={u}>{u}</option>)}</select></div>;
}

function Rows({curve, cells, change}: {curve: Curve; cells: string[][]; change: (p: Partial<Pick>) => void}) {
  const p = curve.pick, from = Math.max(1, p.first_row - 3), show = cells.slice(from - 1, p.first_row + 5);
  return <div className="rows">
    <Field label="First data row">{id => <NumberInput id={id} value={p.first_row} min={1} max={p.last_row} onChange={v => v && change({first_row: Math.round(v)})}/>}</Field>
    <Field label="Last data row">{id => <NumberInput id={id} value={p.last_row} min={p.first_row} max={cells.length} onChange={v => v && change({last_row: Math.round(v)})}/>}</Field>
    <label className="check"><input type="checkbox" checked={p.decimal_comma} onChange={e => change({decimal_comma: e.target.checked})}/>The file writes decimals with a comma</label>
    <div className="scroll"><table className="preview"><tbody>{show.map((r, i) => <tr key={i} className={from + i < p.first_row ? "head" : ""}><th scope="row">{from + i}</th>
      {r.slice(0, 40).map((c, j) => <td key={j} className={j === p.time_column || j === p.modulus_column ? "used" : ""}>{c}</td>)}</tr>)}</tbody></table></div>
  </div>;
}

/** Readings of a temperature in the file name that the name itself leaves open, such as "-120C": minus 120, or 120 after a dash. */
function offers(doc: Step["doc"], c: Curve) {
  const found = c.temperature === null ? temperaturesInName(doc.sources[c.pick.source]?.name.replace(/\.[^.]+$/, "") ?? "") : [];
  return found.length === 1 ? found[0].readings.map(r => ({value: Number(r.value), unit: r.unit as "°C", text: found[0].text})) : [];
}
const noTemperatureDoubt = (c: Curve) => c.doubts.filter(d => !/temperature/i.test(d));

export default function DataStep({doc, setAnalysis, grids, add, paste, go, notes}: Step & {grids: Record<string, Sheet[]>; add: () => void; paste: () => void; notes: string[]}) {
  const a = doc.analysis, [open, setOpen] = useState(""), [filled, setFilled] = useState("");
  const cellsOf = (c: Curve) => grids[c.pick.source]?.find(s => s.sheet === c.pick.sheet)?.cells ?? [];
  const header = (c: Curve, i: number) => (cellsOf(c)[c.pick.first_row - 2]?.[i] ?? "").replace(/\d+/g, "#").trim();
  const edit = (id: string, patch: Partial<Curve>) => setAnalysis(x => ({...x, curves: x.curves.map(c => c.id === id ? {...c, ...patch} : c)}));
  const pick = (c: Curve, patch: Partial<Pick>) => {
    setFilled("");
    const rows = "first_row" in patch || "last_row" in patch || "time_column" in patch || "modulus_column" in patch;
    // A unit chosen for one curve is offered to the other curves that state none. They stay unconfirmed, so it can still be corrected.
    const unit = (["time_unit", "modulus_unit"] as const).find(k => k in patch), column = unit === "time_unit" ? "time_column" : "modulus_column";
    const others = unit && !c.pick[unit] ? a.curves.filter(o => o.id !== c.id && !o.pick[unit] && !o.confirmed && header(o, o.pick[column]) === header(c, c.pick[column])) : [];
    if (unit && others.length) setFilled(`${patch[unit]} was also set for ${others.length} other curve${others.length > 1 ? "s" : ""} whose file states no unit. Check them in the list.`);
    setAnalysis(x => ({...x, curves: x.curves.map(o => o.id === c.id ? {...o, pick: {...o.pick, ...patch}, ...(rows ? {excluded_rows: [], start_s: null, end_s: null} : {})}
      : unit && others.some(q => q.id === o.id) ? {...o, pick: {...o.pick, [unit]: patch[unit]}} : o)}));
  };
  const remove = (c: Curve) => setAnalysis(x => {
    const {[c.id]: _, ...fits} = x.fits;
    return {...x, fits, curves: x.curves.filter(o => o.id !== c.id)};
  });
  const curves = ordered(a), incomplete = curves.filter(c => missing(c).length), waiting = curves.filter(c => !c.confirmed), files = Object.keys(doc.sources).length;
  // One answer for all files that are named the same way. "separator" is the last reading, "minus" the first.
  const dashed = curves.filter(c => offers(doc, c).length === 2);
  const read = (ids: string[], which: number) => setAnalysis(x => ({...x, curves: x.curves.map(c => {
    const o = ids.includes(c.id) ? offers(doc, c) : [], r = o[Math.min(which, o.length - 1)];
    return r ? {...c, temperature: r.value, temperature_unit: r.unit, evidence: `“${r.text}” in the file name, read as ${r.value} ${r.unit}`, doubts: noTemperatureDoubt(c)} : c;
  })}));
  const sample = dashed.length ? offers(doc, dashed[0]) : [];
  const confirm = () => { setAnalysis(x => ({...x, curves: x.curves.map(c => ({...c, confirmed: true, doubts: []}))})); go("Fit"); };
  return <main>
    <header className="title"><div><h1>Check the data</h1>
      <p>{files} file{files === 1 ? "" : "s"}, {curves.length} curve{curves.length === 1 ? "" : "s"}. Check columns, units and temperatures before fitting. The original files stay unchanged.</p></div>
      <div className="actions"><button onClick={add}>Add files</button><button onClick={paste}>Paste data</button></div></header>
    {notes.length > 0 && <ul className="notes" role="status">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
    {dashed.length > 1 && <div className="notes ask" role="status"><span>{dashed.length} file names write the temperature after a dash, such as “{sample[1].text}”. What does the dash mean?</span>
      <button onClick={() => read(dashed.map(c => c.id), 1)}>A separator: {sample[1].value} {sample[1].unit}</button><button onClick={() => read(dashed.map(c => c.id), 0)}>A minus sign: {sample[0].value} {sample[0].unit}</button></div>}
    {filled && <p className="notes" role="status">{filled}</p>}
    <div className="scroll"><table className="data"><thead><tr><th>Data</th><th>Series</th><th>Time</th><th>Relaxation modulus</th><th>Temperature</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{curves.map(c => {
        const need = missing(c), cells = cellsOf(c);
        return [<tr key={c.id}><td><b>{c.name}</b><small>{doc.sources[c.pick.source]?.name}{c.pick.sheet ? `, sheet ${c.pick.sheet}` : ""}, rows {c.pick.first_row} to {c.pick.last_row}</small></td>
          <td><TextInput aria-label={`Series of ${c.name}`} className="series" value={c.series} onChange={v => edit(c.id, {series: v.slice(0, 80)})}/></td>
          {(["time", "modulus"] as const).map(k => <td key={k}><Column part={k} curve={c} cells={cells} change={p => pick(c, p)}/></td>)}
          <td><div className="pair"><NumberInput aria-label={`Temperature of ${c.name}`} className={c.temperature === null ? "number empty" : "number"} value={c.temperature}
            onChange={v => edit(c.id, {temperature: v, evidence: v === null ? "" : "your entry", doubts: v === null ? c.doubts : noTemperatureDoubt(c)})}/>
            <select aria-label={`Temperature unit of ${c.name}`} className="unit" value={c.temperature_unit} onChange={e => edit(c.id, {temperature_unit: e.target.value as "°C"})}><option>°C</option><option>K</option></select></div>
            {offers(doc, c).map((r, i) => <button key={r.value} className="link" onClick={() => read([c.id], i)}>Use {r.value} {r.unit}</button>)}
            {c.evidence && <small>From {c.evidence}</small>}</td>
          <td>{need.length ? <Chip kind="warn">Enter {need[0]}</Chip> : c.confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={c.doubts.length ? "warn" : "plain"}>{c.doubts.length ? "Please check" : "Read from file"}</Chip>}
            {(dashed.length > 1 && dashed.includes(c) ? noTemperatureDoubt(c) : c.doubts).map(d => <small key={d} className="doubt">{d}</small>)}</td>
          <td className="actions"><button className="link" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? "" : c.id)}>Rows</button>
            <button className="link" aria-label={`Remove ${c.name}`} onClick={() => remove(c)}>Remove</button></td></tr>,
          open === c.id && <tr key={c.id + "-rows"}><td colSpan={7}><Rows curve={c} cells={cells} change={p => pick(c, p)}/></td></tr>];
      })}</tbody></table></div>
    <div className="next">{waiting.length ? <button className="primary" disabled={incomplete.length > 0} onClick={confirm}>Confirm {waiting.length === 1 ? "this curve" : `${waiting.length} curves`} and continue</button>
      : <button className="primary" onClick={() => go("Fit")}>Continue to fit</button>}
      <p>{incomplete.length ? `${incomplete.length} curve${incomplete.length > 1 ? "s need" : " needs"} a value the file does not state.` : "A series is one material measured at several temperatures."}</p></div>
  </main>;
}
