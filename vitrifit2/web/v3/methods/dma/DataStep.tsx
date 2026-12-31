import {useState} from "react";
import {ColumnPick, RowsPick} from "../../columns.tsx";
import {Chip, Field, NumberInput, Select, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {FREQUENCIES, MODULI, TEMPERATURE, TIMES, asHold, asRamp, holdMissing, missing, noHold, noRecipe, type Analysis, type FigureSettings, type Hold, type HoldPick, type Pick, type Sample} from "./model.ts";
import {OptionalColumn} from "./studio.tsx";

export default function DataStep({doc, setAnalysis, grids, add, paste, go, notes}: Frame<Analysis, FigureSettings>) {
  const {samples, holds} = doc.analysis, [open, setOpen] = useState("");
  const cellsOf = (s: {pick: {source: string; sheet: string | null}}) => grids[s.pick.source]?.find(g => g.sheet === s.pick.sheet)?.cells ?? [];
  const edit = (id: string, patch: Partial<Sample>) => setAnalysis(a => ({...a, samples: a.samples.map(s => s.id === id ? {...s, ...patch} : s)}));
  // Another column or range is other data, so what was measured on the old data does not stay.
  const other = (now: object, patch: object) => Object.entries(patch).some(([k, v]) => k.endsWith("_column") && v !== (now as Record<string, unknown>)[k]) ? {confirmed: false} : {};
  const pick = (s: Sample, patch: Partial<Pick>) => edit(s.id, {pick: {...s.pick, ...patch}, ...other(s.pick, patch), ...("first_row" in patch || "last_row" in patch ? {excluded_rows: []} : {}),
    ...("temperature_column" in patch || "storage_column" in patch || "frequency_column" in patch || "frequency" in patch && s.pick.frequency_column !== null ? {excluded_rows: [], recipe: noRecipe()} : {})});
  const remove = (s: Sample) => setAnalysis(a => { const {[s.id]: _, ...results} = a.results; return {...a, results, samples: a.samples.filter(o => o.id !== s.id)}; });
  const editHold = (id: string, patch: Partial<Hold>) => setAnalysis(a => ({...a, holds: a.holds.map(h => h.id === id ? {...h, ...patch} : h)}));
  // Another time axis is another hold, so settings in its unit do not stay.
  const pickHold = (h: Hold, patch: Partial<HoldPick>) => editHold(h.id, {pick: {...h.pick, ...patch}, ...other(h.pick, patch), ...("first_row" in patch || "last_row" in patch ? {excluded_rows: []} : {}), ...("time_column" in patch || "time_unit" in patch ? {recipe: noHold()} : {})});
  const removeHold = (h: Hold) => setAnalysis(a => { const {[h.id]: _, ...hold_results} = a.hold_results; return {...a, hold_results, holds: a.holds.filter(o => o.id !== h.id)}; });
  const toHold = (s: Sample) => setAnalysis(a => { const {[s.id]: _, ...results} = a.results; return {...a, results, samples: a.samples.filter(o => o.id !== s.id), holds: [...a.holds, asHold(s)]}; });
  const toRamp = (h: Hold) => setAnalysis(a => { const {[h.id]: _, ...hold_results} = a.hold_results; return {...a, hold_results, holds: a.holds.filter(o => o.id !== h.id), samples: [...a.samples, asRamp(h)]}; });
  const all = [...samples, ...holds], incomplete = [...samples.filter(s => missing(s).length), ...holds.filter(h => holdMissing(h).length)], waiting = all.filter(s => !s.confirmed), files = Object.keys(doc.sources).length;
  const confirm = () => { setAnalysis(a => ({...a, samples: a.samples.map(s => ({...s, confirmed: true, doubts: []})), holds: a.holds.map(h => ({...h, confirmed: true, doubts: []}))})); go("Analyse"); };
  return <main>
    <header className="title"><div><h1>Check the data</h1><p>{files} file{files === 1 ? "" : "s"}, {all.length} sample{all.length === 1 ? "" : "s"}. Check columns and units before the analysis. The original files stay unchanged.</p></div>
      <div className="actions"><button onClick={add}>Add files</button><button onClick={paste}>Paste data</button></div></header>
    {notes.length > 0 && <ul className="notes" role="status">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
    {samples.length > 0 && <>{holds.length > 0 && <h2>Temperature ramps</h2>}<div className="scroll"><table className="data"><thead><tr><th>Sample</th><th>Material</th><th>Temperature</th><th>E′</th><th>E″</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{samples.map(s => {
        const p = s.pick, cells = cellsOf(s), need = missing(s), common = {cells, firstRow: p.first_row, of: s.name};
        return [<tr key={s.id}><td><TextInput aria-label={`Name of ${s.name}`} value={s.name} onChange={v => v.trim() && edit(s.id, {name: v.slice(0, 200)})}/><small>{doc.sources[p.source]?.name}{p.sheet ? `, sheet ${p.sheet}` : ""}, rows {p.first_row} to {p.last_row}</small></td>
          <td><TextInput aria-label={`Material of ${s.name}`} className="series" value={s.material} onChange={v => edit(s.id, {material: v.slice(0, 80)})}/></td>
          <td><ColumnPick {...common} what="Temperature" column={p.temperature_column} unit={p.temperature_unit} units={TEMPERATURE} onColumn={(v, u) => pick(s, {temperature_column: v, temperature_unit: u})} onUnit={v => pick(s, {temperature_unit: v})}/></td>
          <td><ColumnPick {...common} what="E′" column={p.storage_column} unit={p.storage_unit} units={MODULI} onColumn={(v, u) => pick(s, {storage_column: v, storage_unit: u})} onUnit={v => pick(s, {storage_unit: v})}/></td>
          <td><OptionalColumn {...common} what="E″" none="No E″ column" column={p.loss_column} unit={p.loss_unit} units={MODULI} onChange={(loss_column, loss_unit) => {
            edit(s.id, {pick: {...p, loss_column, loss_unit}, ...other(p, {loss_column}), ...(loss_column === null ? {tan_source: "measured"} : p.tan_column === null ? {tan_source: "computed"} : {})}); }}/></td>
          <td>{need.length ? <Chip kind="warn">Enter {need[0]}</Chip> : s.confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={s.doubts.length ? "warn" : "plain"}>{s.doubts.length ? "Please check" : "Read from file"}</Chip>}
            {s.doubts.map(d => <small key={d} className="doubt">{d}</small>)}{p.frequency !== null && <small>{Number(p.frequency.toPrecision(6))} {p.frequency_unit}</small>}</td>
          <td className="actions"><button className="link" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? "" : s.id)}>More</button><button className="link" aria-label={`Remove ${s.name}`} onClick={() => remove(s)}>Remove</button></td></tr>,
        open === s.id && <tr key={s.id + "-more"}><td colSpan={7}><div className="dma-more"><div className="field"><label>tan δ column</label><OptionalColumn {...common} what="tan δ" none="No tan δ column" column={p.tan_column} unit="" units={[]}
            onChange={tan_column => edit(s.id, {pick: {...p, tan_column}, ...(tan_column === null ? {tan_source: "computed"} : p.loss_column === null ? {tan_source: "measured"} : {})})}/></div>
          <Select label="tan δ to analyse" value={s.tan_source} disabled={p.loss_column === null || p.tan_column === null} options={[["computed", "Calculated, E″ / E′"], ["measured", "The column of the file"]]} onChange={v => edit(s.id, {tan_source: v as "computed"})}/>
          <div className="field"><label>Time column, for the heating rate</label><OptionalColumn {...common} what="Time" none="No time column" column={p.time_column} unit={p.time_unit} units={TIMES} onChange={(time_column, time_unit) => pick(s, {time_column, time_unit})}/></div>
          <Field label="Frequency" hint="For the Arrhenius fit over several frequencies.">{id => <div className="pair"><NumberInput id={id} min={1e-9} value={p.frequency} onChange={frequency => pick(s, {frequency, ...(frequency === null ? {frequency_unit: ""} : {})})}/>
            <select aria-label={`Frequency unit of ${s.name}`} className={p.frequency !== null && !p.frequency_unit ? "unit empty" : "unit"} value={p.frequency_unit} onChange={e => pick(s, {frequency_unit: e.target.value})}><option value="">Unit?</option>{FREQUENCIES.map(u => <option key={u}>{u}</option>)}</select></div>}</Field>
          <div className="field"><label>Frequency column, when the file holds several</label><OptionalColumn {...common} what="Frequency" none="The frequency is the same in all rows" column={p.frequency_column} unit="" units={[]} onChange={frequency_column => pick(s, {frequency_column})}/></div>
          <button className="link" onClick={() => toHold(s)}>This is an isothermal hold</button></div>
          <RowsPick pick={p} cells={cells} used={[p.temperature_column, p.storage_column, p.loss_column, p.tan_column, p.time_column, p.frequency_column].filter((c): c is number => c !== null)} change={v => pick(s, v)}/></td></tr>];
      })}</tbody></table></div></>}
    {holds.length > 0 && <><h2>Isothermal holds</h2><div className="scroll"><table className="data"><thead><tr><th>Sample</th><th>Material</th><th>Time</th><th>Temperature</th><th>Storage and loss modulus</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{holds.map(h => {
        const p = h.pick, cells = cellsOf(h), need = holdMissing(h), common = {cells, firstRow: p.first_row, of: h.name};
        return [<tr key={h.id}><td><TextInput aria-label={`Name of ${h.name}`} value={h.name} onChange={v => v.trim() && editHold(h.id, {name: v.slice(0, 200)})}/><small>{doc.sources[p.source]?.name}{p.sheet ? `, sheet ${p.sheet}` : ""}, rows {p.first_row} to {p.last_row}</small></td>
          <td><TextInput aria-label={`Material of ${h.name}`} className="series" value={h.material} onChange={v => editHold(h.id, {material: v.slice(0, 80)})}/></td>
          <td><ColumnPick {...common} what="Time" column={p.time_column} unit={p.time_unit} units={TIMES} onColumn={(v, u) => pickHold(h, {time_column: v, time_unit: u})} onUnit={v => pickHold(h, {time_unit: v})}/></td>
          <td><OptionalColumn {...common} what="Temperature" none="No temperature column" column={p.temperature_column} unit={p.temperature_unit} units={TEMPERATURE} onChange={(temperature_column, temperature_unit) => pickHold(h, {temperature_column, temperature_unit})}/></td>
          <td><OptionalColumn {...common} what="Storage modulus" none="No storage modulus" column={p.storage_column} unit={p.storage_unit} units={MODULI} onChange={(storage_column, storage_unit) => pickHold(h, {storage_column, storage_unit})}/>
            <OptionalColumn {...common} what="Loss modulus" none="No loss modulus" column={p.loss_column} unit={p.loss_unit} units={MODULI} onChange={(loss_column, loss_unit) => pickHold(h, {loss_column, loss_unit})}/></td>
          <td>{need.length ? <Chip kind="warn">Enter {need[0]}</Chip> : h.confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={h.doubts.length ? "warn" : "plain"}>{h.doubts.length ? "Please check" : "Read from file"}</Chip>}
            {h.doubts.map(d => <small key={d} className="doubt">{d}</small>)}</td>
          <td className="actions"><button className="link" aria-expanded={open === h.id} onClick={() => setOpen(open === h.id ? "" : h.id)}>More</button><button className="link" aria-label={`Remove ${h.name}`} onClick={() => removeHold(h)}>Remove</button></td></tr>,
        open === h.id && <tr key={h.id + "-more"}><td colSpan={7}><div className="dma-more"><div className="field"><label>tan δ column</label><OptionalColumn {...common} what="tan δ" none="No tan δ column" column={p.tan_column} unit="" units={[]} onChange={tan_column => pickHold(h, {tan_column})}/></div>
          <Select label="Modulus" value={h.modulus_kind} options={[["tensile", "Tension or bending, E′ and E″"], ["shear", "Shear, G′ and G″"]]} onChange={v => editHold(h.id, {modulus_kind: v as "shear"})}/>
          <button className="link" onClick={() => toRamp(h)}>This is a temperature ramp</button></div>
          <RowsPick pick={p} cells={cells} used={[p.time_column, p.temperature_column, p.storage_column, p.loss_column, p.tan_column].filter((c): c is number => c !== null)} change={v => pickHold(h, v)}/></td></tr>];
      })}</tbody></table></div></>}
    <div className="next">{waiting.length ? <button className="primary" disabled={incomplete.length > 0} onClick={confirm}>Confirm {all.length === 1 ? "this sample" : `${waiting.length} samples`} and continue</button>
      : <button className="primary" onClick={() => go("Analyse")}>Continue to analysis</button>}
      <p>{incomplete.length ? `${incomplete.length} sample${incomplete.length > 1 ? "s need" : " needs"} a value the file does not state.` : "Samples with the same material name are averaged together, if you ask for means."}</p></div>
  </main>;
}
