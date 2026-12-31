import {useState} from "react";
import {SIGNALS, X_UNITS, missing, type Analysis, type FigureSettings, type Pick, type Spectrum} from "./model.ts";
import {likely} from "./propose.ts";
import {ColumnPick, RowsPick} from "../../columns.tsx";
import {Chip, TextInput} from "../../ui.tsx";
import type {Step} from "../../method.ts";

const KEY = Object.fromEntries(Object.entries(SIGNALS).map(([k, text]) => [text, k]));

export default function DataStep({doc, setAnalysis, grids, add, paste, go, notes}: Step<Analysis, FigureSettings>) {
  const all = doc.analysis.spectra, [open, setOpen] = useState(""), [filled, setFilled] = useState("");
  const cellsOf = (s: Spectrum) => grids[s.pick.source]?.find(g => g.sheet === s.pick.sheet)?.cells ?? [];
  const edit = (ids: string[], f: (s: Spectrum) => Spectrum) => setAnalysis(x => ({...x, spectra: x.spectra.map(s => ids.includes(s.id) ? f(s) : s)}));
  const pick = (s: Spectrum, patch: Partial<Pick>) => {
    // A unit chosen for one spectrum is also set for the others whose file states none. They stay unconfirmed, so it can still be corrected.
    // Another column is other data, so it is confirmed again.
    const other = "x_column" in patch || "y_column" in patch, key = other ? undefined : (["x_unit", "signal"] as const).find(k => k in patch), others = key && !s.pick[key] ? all.filter(o => o.id !== s.id && !o.pick[key] && !o.confirmed) : [];
    setFilled(key && others.length ? `${key === "signal" ? SIGNALS[patch.signal!] : patch.x_unit} was also set for ${others.length} other spectr${others.length > 1 ? "a" : "um"} whose file does not state it. Check the list.` : "");
    edit([s.id], o => ({...o, pick: {...o.pick, ...patch}, ...(other ? {confirmed: false} : {})}));
    if (key) edit(others.map(o => o.id), o => ({...o, pick: {...o.pick, [key]: patch[key]}}));
  };
  const remove = (s: Spectrum) => setAnalysis(x => {
    const {[s.id]: _, ...traces} = x.traces, {[s.id]: __, ...results} = x.results;
    return {...x, traces, results, spectra: x.spectra.filter(o => o.id !== s.id), settings: x.settings.compare_to === s.id ? {...x.settings, compare_to: null} : x.settings};
  });
  const incomplete = all.filter(s => missing(s).length), waiting = all.filter(s => !s.confirmed), files = Object.keys(doc.sources).length;
  // What the files leave open, with what their values look like. One click accepts it for all of them.
  const guesses = all.filter(s => !s.pick.x_unit || !s.pick.signal).map(s => ({s, l: likely(cellsOf(s), s)})).filter(({s, l}) => !s.pick.x_unit && l.x_unit || !s.pick.signal && l.signal);
  const g = guesses[0], alike = guesses.filter(o => o.l.x_unit === g.l.x_unit && o.l.signal === g.l.signal && !o.s.pick.x_unit === !g.s.pick.x_unit && !o.s.pick.signal === !g.s.pick.signal);
  const offer = g ? [!g.s.pick.x_unit && g.l.x_unit, !g.s.pick.signal && g.l.signal && SIGNALS[g.l.signal]].filter(Boolean).join(" and ") : "";
  const accept = () => { setFilled(""); for (const {s, l} of alike) edit([s.id], o => ({...o, pick: {...o.pick, x_unit: o.pick.x_unit || l.x_unit, signal: o.pick.signal || l.signal}})); };
  const confirm = () => { setAnalysis(x => ({...x, spectra: x.spectra.map(s => ({...s, confirmed: true, doubts: []}))})); go("Bands"); };
  return <main>
    <header className="title"><div><h1>Check the data</h1>
      <p>{files} file{files === 1 ? "" : "s"}, {all.length} spectr{all.length === 1 ? "um" : "a"}. Check the columns and what they hold. The original files stay unchanged.</p></div>
      <div className="actions"><button onClick={add}>Add files</button><button onClick={paste}>Paste data</button></div></header>
    {notes.length > 0 && <ul className="notes" role="status">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
    {g && <div className="notes ask" role="status"><span>{alike.length === 1 ? `${g.s.name} does` : `${alike.length} spectra do`} not state everything. The values ({g.l.range}) look like {offer}. Is that right?</span><button onClick={accept}>Yes, use {offer}</button></div>}
    {filled && <p className="notes" role="status">{filled}</p>}
    <div className="scroll ir-data"><table className="data"><thead><tr><th>Spectrum</th><th>Position</th><th>Signal</th><th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{all.map(s => { const need = missing(s), cells = cellsOf(s), p = s.pick; return [<tr key={s.id}>
        <td><TextInput aria-label={`Name of ${s.name}`} value={s.name} onChange={v => v.trim() && edit([s.id], o => ({...o, name: v.trim().slice(0, 200)}))}/><small>{doc.sources[p.source]?.name}{p.sheet && grids[p.source]?.length > 1 ? `, sheet ${p.sheet}` : ""}, rows {p.first_row} to {p.last_row}</small></td>
        <td><ColumnPick what="Position" of={s.name} cells={cells} firstRow={p.first_row} column={p.x_column} unit={p.x_unit} units={X_UNITS} onColumn={(v, u) => pick(s, {x_column: v, x_unit: u})} onUnit={v => pick(s, {x_unit: v})}/></td>
        <td><ColumnPick what="Signal" of={s.name} cells={cells} firstRow={p.first_row} column={p.y_column} unit={SIGNALS[p.signal] ?? ""} units={Object.values(SIGNALS)} onColumn={(v, u) => pick(s, {y_column: v, signal: KEY[u] ?? ""})} onUnit={v => pick(s, {signal: KEY[v]})}/></td>
        <td>{need.length ? <Chip kind="warn">Enter {need[0]}</Chip> : s.confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={s.doubts.length ? "warn" : "plain"}>{s.doubts.length ? "Please check" : "Read from file"}</Chip>}
          {s.evidence && <small>File states {s.evidence}</small>}{s.doubts.map(d => <small key={d} className="doubt">{d}</small>)}</td>
        <td className="actions"><button className="link" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? "" : s.id)}>Rows</button><button className="link" aria-label={`Remove ${s.name}`} onClick={() => remove(s)}>Remove</button></td></tr>,
        open === s.id && <tr key={s.id + "-rows"}><td colSpan={5}><RowsPick pick={p} cells={cells} used={[p.x_column, p.y_column]} change={v => pick(s, v)}/></td></tr>]; })}</tbody></table></div>
    <div className="next">{waiting.length ? <button className="primary" disabled={incomplete.length > 0} onClick={confirm}>Confirm {waiting.length === 1 ? "this spectrum" : `${waiting.length} spectra`} and continue</button>
      : <button className="primary" disabled={!all.length} onClick={() => go("Bands")}>Continue to the spectra</button>}
      <p>{incomplete.length ? `${incomplete.length} spectr${incomplete.length > 1 ? "a need" : "um needs"} something the file does not state.` : ""}</p></div>
  </main>;
}
