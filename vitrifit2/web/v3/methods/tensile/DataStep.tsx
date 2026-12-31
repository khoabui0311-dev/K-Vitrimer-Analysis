import {useState} from "react";
import {ColumnPick, RowsPick} from "../../columns.tsx";
import {Chip, NumberInput, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {OptionalColumn} from "../dma/studio.tsx";
import {STRAIN, STRESS, TIMES, asBreak, asCyclic, missing, type Analysis, type FigureSettings, type Pick, type Specimen, type StrainFrom, type StressFrom} from "./model.ts";

export default function DataStep({doc, setAnalysis, grids, add, paste, go, notes}: Frame<Analysis, FigureSettings>) {
  const a = doc.analysis, cycles = new Set(a.cyclic.map(c => c.specimen.id)), specimens = [...a.specimens, ...a.cyclic.map(c => c.specimen)], [open, setOpen] = useState(""), [filled, setFilled] = useState("");
  const cellsOf = (s: Specimen) => grids[s.pick.source]?.find(g => g.sheet === s.pick.sheet)?.cells ?? [];
  const every = (f: (s: Specimen) => Specimen) => setAnalysis(a => ({...a, specimens: a.specimens.map(f), cyclic: a.cyclic.map(c => ({...c, specimen: f(c.specimen)}))}));
  const edit = (id: string, patch: Partial<Specimen>) => every(s => s.id === id ? {...s, ...patch} : s);
  // Confirmed cycles are rows of this curve, so another curve needs them again.
  const forget = (id: string) => setAnalysis(a => ({...a, cyclic: a.cyclic.map(c => c.specimen.id === id ? {...c, recipe: {...c.recipe, cycles: null}} : c)}));
  const pick = (s: Specimen, patch: Partial<Pick>) => {
    const other = ["first_row", "last_row", "stress_column", "strain_column"].some(k => k in patch);
    edit(s.id, {pick: {...s.pick, ...patch}, ...(other ? {excluded_rows: [], break_row: null} : {}), ...(Object.keys(patch).some(k => k.endsWith("_column")) ? {confirmed: false} : {}), ...("stress_from" in patch || "strain_from" in patch ? {doubts: []} : {})});
    if (other && cycles.has(s.id)) forget(s.id);
  };
  const setTest = (s: Specimen, cyclic: boolean) => setAnalysis(a => {
    const {[s.id]: _, ...results} = a.results, {[s.id]: __, ...cyclic_results} = a.cyclic_results, own = a.cyclic.find(c => c.specimen.id === s.id);
    return {...a, results, cyclic_results, specimens: cyclic ? a.specimens.filter(o => o.id !== s.id) : own ? [...a.specimens, asBreak(own)] : a.specimens, cyclic: cyclic ? [...a.cyclic, asCyclic(s)] : a.cyclic.filter(c => c.specimen.id !== s.id)};
  });
  const remove = (s: Specimen) => setAnalysis(a => { const {[s.id]: _, ...results} = a.results, {[s.id]: __, ...cyclic_results} = a.cyclic_results; return {...a, results, cyclic_results, specimens: a.specimens.filter(o => o.id !== s.id), cyclic: a.cyclic.filter(c => c.specimen.id !== s.id)}; });
  // A size typed for one specimen is offered to no other: each specimen has its own. The unit is the same question for every file of one machine.
  const unit = (s: Specimen, key: "stress_unit" | "strain_unit", from: "stress_from" | "strain_from", value: string) => {
    const others = s.pick[key] ? [] : specimens.filter(o => o.id !== s.id && !o.confirmed && !o.pick[key] && o.pick[from] === s.pick[from]);
    setFilled(others.length ? `${value} was also set for ${others.length} other specimen${others.length > 1 ? "s" : ""} whose file states no unit. Check them in the list.` : "");
    every(o => o.id === s.id || others.some(q => q.id === o.id) ? {...o, pick: {...o.pick, [key]: value}} : o);
  };
  const incomplete = specimens.filter(s => missing(s).length), waiting = specimens.filter(s => !s.confirmed), files = Object.keys(doc.sources).length;
  const confirm = () => { every(s => ({...s, confirmed: true, doubts: []})); go("Analyse"); };
  return <main>
    <header className="title"><div><h1>Check the data</h1><p>{files} file{files === 1 ? "" : "s"}, {specimens.length} specimen{specimens.length === 1 ? "" : "s"}. Check columns, units and sizes before the analysis. The original files stay unchanged.</p></div>
      <div className="actions"><button onClick={add}>Add files</button><button onClick={paste}>Paste data</button></div></header>
    {notes.length > 0 && <ul className="notes" role="status">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
    {filled && <p className="notes" role="status">{filled}</p>}
    <div className="scroll"><table className="data"><thead><tr><th>Specimen</th><th>Material</th><th>Test</th><th>Stress from</th><th>Strain from</th><th>Size (mm)</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{specimens.map(s => {
        const p = s.pick, cells = cellsOf(s), need = missing(s), common = {cells, firstRow: p.first_row, of: s.name};
        const size = (label: string, key: "width_mm" | "thickness_mm" | "length_mm", needed: boolean) => <label className="size"><span>{label}</span><NumberInput aria-label={`${label} of ${s.name}`} className={needed && !s[key] ? "number empty" : "number"} value={s[key]} min={1e-6}
          onChange={v => edit(s.id, {[key]: v})}/></label>;
        return [<tr key={s.id}><td><TextInput aria-label={`Name of ${s.name}`} value={s.name} onChange={v => v.trim() && edit(s.id, {name: v.slice(0, 200)})}/><small>{doc.sources[p.source]?.name}{p.sheet ? `, sheet ${p.sheet}` : ""}, rows {p.first_row} to {p.last_row}</small></td>
          <td><TextInput aria-label={`Material of ${s.name}`} className="series" value={s.material} onChange={v => edit(s.id, {material: v.slice(0, 80)})}/></td>
          <td><select aria-label={`Test of ${s.name}`} value={cycles.has(s.id) ? "cyclic" : "break"} onChange={e => setTest(s, e.target.value === "cyclic")}><option value="break">To the break</option><option value="cyclic">Loading cycles</option></select></td>
          <td><select aria-label={`Stress of ${s.name} from`} value={p.stress_from} onChange={e => pick(s, {stress_from: e.target.value as StressFrom, stress_unit: ""})}>{Object.entries(STRESS).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select>
            <ColumnPick {...common} what={STRESS[p.stress_from].name} column={p.stress_column} unit={p.stress_unit} units={STRESS[p.stress_from].units} onColumn={(v, u) => pick(s, {stress_column: v, stress_unit: u})} onUnit={v => unit(s, "stress_unit", "stress_from", v)}/></td>
          <td><select aria-label={`Strain of ${s.name} from`} value={p.strain_from} onChange={e => pick(s, {strain_from: e.target.value as StrainFrom, strain_unit: ""})}>{Object.entries(STRAIN).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select>
            <ColumnPick {...common} what={STRAIN[p.strain_from].name} column={p.strain_column} unit={p.strain_unit} units={STRAIN[p.strain_from].units} onColumn={(v, u) => pick(s, {strain_column: v, strain_unit: u})} onUnit={v => unit(s, "strain_unit", "strain_from", v)}/></td>
          <td>{size("Width", "width_mm", p.stress_from === "force")}{size("Thickness", "thickness_mm", p.stress_from === "force")}{size("Length L₀", "length_mm", p.strain_from !== "strain")}</td>
          <td>{need.length ? <Chip kind="warn">Enter {need[0]}</Chip> : s.confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={s.doubts.length ? "warn" : "plain"}>{s.doubts.length ? "Please check" : "Read from file"}</Chip>}
            {s.doubts.map(d => <small key={d} className="doubt">{d}</small>)}</td>
          <td className="actions"><button className="link" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? "" : s.id)}>Rows</button><button className="link" aria-label={`Remove ${s.name}`} onClick={() => remove(s)}>Remove</button></td></tr>,
        open === s.id && <tr key={s.id + "-rows"}><td colSpan={8}>{cycles.has(s.id) && <div className="dma-more"><div className="field"><label>Time column</label><OptionalColumn {...common} what="Time" none="No time column" column={p.time_column} unit={p.time_unit} units={TIMES} onChange={(time_column, time_unit) => pick(s, {time_column, time_unit})}/></div></div>}
          <RowsPick pick={p} cells={cells} used={[p.stress_column, p.strain_column, p.time_column].filter((c): c is number => c !== null)} change={v => pick(s, v)}/></td></tr>];
      })}</tbody></table></div>
    <div className="next">{waiting.length ? <button className="primary" disabled={incomplete.length > 0} onClick={confirm}>Confirm {specimens.length === 1 ? "this specimen" : `${waiting.length} specimens`} and continue</button>
      : <button className="primary" onClick={() => go("Analyse")}>Continue to analysis</button>}
      <p>{incomplete.length ? `${incomplete.length} specimen${incomplete.length > 1 ? "s need" : " needs"} a value the file does not state.` : "Specimens with the same material name are averaged together, if you ask for means."}</p></div>
  </main>;
}
