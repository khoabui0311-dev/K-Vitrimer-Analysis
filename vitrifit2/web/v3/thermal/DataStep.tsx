/** Checking the columns, units and conditions of curves over temperature. A method names its columns and adds its own cells. */
import {Fragment, useState, type ReactNode} from "react";
import {ColumnPick, RowsPick} from "../columns.tsx";
import {Check, Chip, TextInput} from "../ui.tsx";
import type {Step} from "../method.ts";
import {readable, removeCurve, type Analysis, type CurveBase, type Pick} from "./model.ts";
import "./thermal.css";

export type ColumnSpec = {key: string; title: string; units: string[]};
export type Cell<C> = {title: string; view: (c: C, set: (patch: Partial<C>) => void) => ReactNode};
export function DataStep<C extends CurveBase>({step, columns, optional = [], cells: own, missing, next, extra, hint}: {step: Step<Analysis<C, any>, any>; columns: ColumnSpec[]; optional?: ColumnSpec[];
  cells: Cell<C>[]; missing: (c: C) => string[]; next: string; hint: string; extra?: (c: C, cells: string[][], set: (patch: Partial<C>) => void) => ReactNode}) {
  const {doc, setAnalysis, grids, add, paste, go, notes} = step, a = doc.analysis, [open, setOpen] = useState(""), [filled, setFilled] = useState("");
  const cellsOf = (c: C) => grids[c.pick.source]?.find(s => s.sheet === c.pick.sheet)?.cells ?? [];
  const pick = (c: C, patch: Partial<Pick>) => ({...c, pick: {...c.pick, ...patch}});
  // What is chosen for one curve is also offered to the others that state nothing. They can still be corrected before confirming.
  const setUnit = (c: C, spec: ColumnSpec, unit: string) => {
    const others = c.pick.columns[spec.key].unit ? [] : a.curves.filter(o => o.id !== c.id && !o.confirmed && o.pick.columns[spec.key] && !o.pick.columns[spec.key].unit).map(o => o.id);
    if (others.length) setFilled(`${unit} was also set for ${others.length} other curve${others.length > 1 ? "s" : ""} whose file states no unit. Check them in the list.`);
    setAnalysis(x => ({...x, curves: x.curves.map(o => o.id === c.id || others.includes(o.id) ? pick(o, {columns: {...o.pick.columns, [spec.key]: {...o.pick.columns[spec.key], unit}}}) : o)}));
  };
  const edit = (c: C, patch: Partial<C>) => {
    const key = Object.keys(patch)[0] as keyof C, value = patch[key], empty = (o: C) => o[key] === "" || o[key] === null;
    const others = empty(c) && value !== null && key !== "name" ? a.curves.filter(o => o.id !== c.id && !o.confirmed && empty(o) && o.pick.columns.mass?.unit === c.pick.columns.mass?.unit).map(o => o.id) : [];
    if (others.length) setFilled(`This was also set for ${others.length} other curve${others.length > 1 ? "s" : ""} without a value. Check them in the list.`); else setFilled("");
    setAnalysis(x => ({...x, curves: x.curves.map(o => o.id === c.id || others.includes(o.id) ? {...o, ...patch} : o)}));
  };
  // Another column is other data, so the curve is confirmed again.
  const change = (c: C, patch: Partial<Pick>) => { setFilled(""); setAnalysis(x => ({...x, curves: x.curves.map(o => o.id === c.id ? {...pick(o, patch), ...("columns" in patch ? {confirmed: false} : {})} : o)})); };
  const need = (c: C) => [...columns, ...optional].flatMap(s => c.pick.columns[s.key] && !c.pick.columns[s.key].unit ? [`${s.title.toLowerCase()} unit`] : [])
    .concat(new Set(Object.values(c.pick.columns).map(v => v.at)).size < Object.keys(c.pick.columns).length ? ["different columns"] : [], missing(c));
  const files = Object.keys(doc.sources).length, waiting = a.curves.filter(c => !c.confirmed), incomplete = a.curves.filter(c => need(c).length);
  const confirm = () => { setAnalysis(x => ({...x, curves: x.curves.map(c => ({...c, confirmed: true, doubts: []}))})); go(next); };
  const column = (c: C, s: ColumnSpec) => <ColumnPick what={s.title} of={c.name} cells={cellsOf(c)} firstRow={c.pick.first_row} column={c.pick.columns[s.key].at} unit={c.pick.columns[s.key].unit} units={s.units}
    onColumn={(at, unit) => change(c, {columns: {...c.pick.columns, [s.key]: {at, unit}}})} onUnit={u => setUnit(c, s, u)}/>;
  return <main className="thermal">
    <header className="title"><div><h1>Check the data</h1><p>{files} file{files === 1 ? "" : "s"}, {a.curves.length} curve{a.curves.length === 1 ? "" : "s"}. Check columns and units before analysing. The original files stay unchanged.</p></div>
      <div className="actions"><button onClick={add}>Add files</button><button onClick={paste}>Paste data</button></div></header>
    {notes.length > 0 && <ul className="notes" role="status">{notes.map(n => <li key={n}>{n}</li>)}</ul>}
    {filled && <p className="notes" role="status">{filled}</p>}
    <div className="scroll"><table className="data"><thead><tr><th>Curve</th>{columns.map(s => <th key={s.key}>{s.title}</th>)}{own.map(s => <th key={s.title}>{s.title}</th>)}<th>Check</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{a.curves.map(c => { const wants = need(c), set = (p: Partial<C>) => edit(c, p); return <Fragment key={c.id}><tr>
        <td><TextInput aria-label={`Name of ${c.name}`} value={c.name} onChange={v => v.trim() && edit(c, {name: v.trim().slice(0, 200)} as Partial<C>)}/>
          <small>{doc.sources[c.pick.source]?.name}{c.pick.sheet ? `, sheet ${c.pick.sheet}` : ""}, rows {c.pick.first_row} to {c.pick.last_row}</small></td>
        {columns.map(s => <td key={s.key}>{column(c, s)}</td>)}
        {own.map(s => <td key={s.title}>{s.view(c, set)}</td>)}
        <td>{wants.length ? <Chip kind="warn">Enter {wants[0]}</Chip> : c.confirmed ? <Chip kind="good">Confirmed</Chip> : <Chip kind={c.doubts.length ? "warn" : "plain"}>{c.doubts.length ? "Please check" : "Read from file"}</Chip>}
          {c.doubts.map(d => <small key={d} className="doubt">{d}</small>)}{c.evidence.map(d => <small key={d}>{d}</small>)}</td>
        <td className="actions"><button className="link" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? "" : c.id)}>Rows</button>
          <button className="link" aria-label={`Remove ${c.name}`} onClick={() => setAnalysis(x => removeCurve(x, c.id))}>Remove</button></td></tr>
        {open === c.id && <tr><td colSpan={columns.length + own.length + 3}>
          {(optional.length > 0 || extra) && <div className="more">{optional.map(s => <div key={s.key}><Check label={`${s.title} column`} checked={Boolean(c.pick.columns[s.key])} onChange={on => {
            const {[s.key]: _, ...rest} = c.pick.columns, used = Object.values(rest).map(v => v.at), free = (cellsOf(c)[0] ?? []).findIndex((_, i) => !used.includes(i));
            change(c, {columns: on ? {...rest, [s.key]: {at: Math.max(0, free), unit: ""}} : rest}); }}/>{c.pick.columns[s.key] && column(c, s)}</div>)}
            {extra?.(c, cellsOf(c), set)}</div>}
          <RowsPick pick={c.pick} cells={cellsOf(c)} used={Object.values(c.pick.columns).map(v => v.at)} change={p => change(c, p as Partial<Pick>)}/></td></tr>}
      </Fragment>; })}</tbody></table></div>
    <div className="next">{waiting.length ? <button className="primary" disabled={incomplete.length > 0 || !a.curves.length} onClick={confirm}>Confirm {waiting.length === 1 ? "this curve" : `${waiting.length} curves`} and continue</button>
      : <button className="primary" disabled={!a.curves.length || incomplete.length > 0} onClick={() => go(next)}>Continue</button>}
      {waiting.length > 0 && <button disabled={!a.curves.some(readable)} onClick={() => go(next)}>View without confirming</button>}
      <p>{incomplete.length ? `${incomplete.length} curve${incomplete.length > 1 ? "s need" : " needs"} a value the file does not state.` : hint}</p></div>
  </main>;
}
