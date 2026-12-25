import {useState} from "react";
import {ColumnPick, RowsPick} from "../../columns.tsx";
import {Chip, Select, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {MODULI, TEMPERATURE, TIMES, missing, noRecipe, type Analysis, type FigureSettings, type Pick, type Sample} from "./model.ts";
import {OptionalColumn} from "./studio.tsx";

export default function DataStep({doc, setAnalysis, grids, add, paste, go, notes}: Frame<Analysis, FigureSettings>) {
  const {samples} = doc.analysis, [open, setOpen] = useState("");
  const cellsOf = (s: Sample) => grids[s.pick.source]?.find(g => g.sheet === s.pick.sheet)?.cells ?? [];
  const edit = (id: string, patch: Partial<Sample>) => setAnalysis(a => ({...a, samples: a.samples.map(s => s.id === id ? {...s, ...patch} : s)}));
  // Another column or range is other data, so what was measured on the old data does not stay.
  const pick = (s: Sample, patch: Partial<Pick>) => edit(s.id, {pick: {...s.pick, ...patch}, ...("first_row" in patch || "last_row" in patch ? {excluded_rows: []} : {}),
    ...("temperature_column" in patch || "storage_column" in patch ? {excluded_rows: [], recipe: noRecipe()} : {})});
  const remove = (s: Sample) => setAnalysis(a => { const {[s.id]: _, ...results} = a.results; return {...a, results, samples: a.samples.filter(o => o.id !== s.id)}; });
  const incomplete = samples.filter(s => missing(s).length), waiting = samples.filter(s => !s.confirmed), files = Object.keys(doc.sources).length;
  const confirm = () => { setAnalysis(a => ({...a, samples: a.samples.map(s => ({...s, confirmed: true, doubts: []}))})); go("Analyse"); };
  return <main>
    <header className="title"><div><h1>Check the data</h1><p>{files} file{files === 1 ? "" : "s"}, {samples.length} sample{samples.length === 1 ? "" : "s"}. Check columns and units before the analysis. The original files stay unchanged.</p></div>
      <div className="actions"><button onClick={add}>Add files</button><button onClick={paste}>Paste data</button></div></header>
    {notes.length > 0 && <ul className="notes" role="status">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
    <div className="scroll"><table className="data"><thead><tr><th>Sample</th><th>Material</th><th>Temperature</th><th>E′</th><th>E″</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{samples.map(s => {
        const p = s.pick, cells = cellsOf(s), need = missing(s), common = {cells, firstRow: p.first_row, of: s.name};
        return [<tr key={s.id}><td><TextInput aria-label={`Name of ${s.name}`} value={s.name} onChange={v => v.trim() && edit(s.id, {name: v.slice(0, 200)})}/><small>{doc.sources[p.source]?.name}{p.sheet ? `, sheet ${p.sheet}` : ""}, rows {p.first_row} to {p.last_row}</small></td>
          <td><TextInput aria-label={`Material of ${s.name}`} className="series" value={s.material} onChange={v => edit(s.id, {material: v.slice(0, 80)})}/></td>
          <td><ColumnPick {...common} what="Temperature" column={p.temperature_column} unit={p.temperature_unit} units={TEMPERATURE} onColumn={v => pick(s, {temperature_column: v})} onUnit={v => pick(s, {temperature_unit: v})}/></td>
          <td><ColumnPick {...common} what="E′" column={p.storage_column} unit={p.storage_unit} units={MODULI} onColumn={v => pick(s, {storage_column: v})} onUnit={v => pick(s, {storage_unit: v})}/></td>
          <td><OptionalColumn {...common} what="E″" none="No E″ column" column={p.loss_column} unit={p.loss_unit} units={MODULI} onChange={(loss_column, loss_unit) => {
            edit(s.id, {pick: {...p, loss_column, loss_unit}, ...(loss_column === null ? {tan_source: "measured"} : p.tan_column === null ? {tan_source: "computed"} : {})}); }}/></td>
          <td>{need.length ? <Chip kind="warn">Enter {need[0]}</Chip> : s.confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={s.doubts.length ? "warn" : "plain"}>{s.doubts.length ? "Please check" : "Read from file"}</Chip>}
            {s.doubts.map(d => <small key={d} className="doubt">{d}</small>)}</td>
          <td className="actions"><button className="link" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? "" : s.id)}>More</button><button className="link" aria-label={`Remove ${s.name}`} onClick={() => remove(s)}>Remove</button></td></tr>,
        open === s.id && <tr key={s.id + "-more"}><td colSpan={7}><div className="dma-more"><div className="field"><label>tan δ column</label><OptionalColumn {...common} what="tan δ" none="No tan δ column" column={p.tan_column} unit="" units={[]}
            onChange={tan_column => edit(s.id, {pick: {...p, tan_column}, ...(tan_column === null ? {tan_source: "computed"} : p.loss_column === null ? {tan_source: "measured"} : {})})}/></div>
          <Select label="tan δ to analyse" value={s.tan_source} disabled={p.loss_column === null || p.tan_column === null} options={[["computed", "Calculated, E″ / E′"], ["measured", "The column of the file"]]} onChange={v => edit(s.id, {tan_source: v as "computed"})}/>
          <div className="field"><label>Time column, for the heating rate</label><OptionalColumn {...common} what="Time" none="No time column" column={p.time_column} unit={p.time_unit} units={TIMES} onChange={(time_column, time_unit) => pick(s, {time_column, time_unit})}/></div></div>
          <RowsPick pick={p} cells={cells} used={[p.temperature_column, p.storage_column, p.loss_column, p.tan_column, p.time_column].filter((c): c is number => c !== null)} change={v => pick(s, v)}/></td></tr>];
      })}</tbody></table></div>
    <div className="next">{waiting.length ? <button className="primary" disabled={incomplete.length > 0} onClick={confirm}>Confirm {samples.length === 1 ? "this sample" : `${waiting.length} samples`} and continue</button>
      : <button className="primary" onClick={() => go("Analyse")}>Continue to analysis</button>}
      <p>{incomplete.length ? `${incomplete.length} sample${incomplete.length > 1 ? "s need" : " needs"} a value the file does not state.` : "Samples with the same material name are averaged together, if you ask for means."}</p></div>
  </main>;
}
