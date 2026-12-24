import {useRef} from "react";
import type {HeaderLayout} from "./workbookModel";
import {QUANTITY_SUGGESTIONS, UNIT_SUGGESTIONS, columnLetter} from "./workbookModel";
import {type ColumnChoice, type SampleChoice, type TemperatureChoice, changed, openQuestions, readColumns, readSample, readTemperature} from "./importProposals";

/** What one file states about its columns and test, with the source of each value. Every field can be corrected before it is accepted. */
export type Proposal = {columns: ColumnChoice[]; temperature: TemperatureChoice; sample: SampleChoice};
export function propose(source: {grid: string[][]; file?: File}, layout: HeaderLayout): Proposal {
  const columns = readColumns(source.grid, layout), stem = source.file?.name.replace(/\.[^.]+$/, "") ?? "";
  return {columns, temperature: readTemperature(stem, source.grid, layout, columns), sample: readSample(stem, source.grid, layout)};
}
export const hasProposal = (p: Proposal) => p.columns.some(c => c.quantity) || !!p.temperature.value || !!p.temperature.question || !!p.sample.value;
export const columnText = (c: ColumnChoice, i: number) => `${columnLetter(i)} ${c.quantity || c.name || "unnamed"}${c.unit ? ` (${c.unit})` : ""}`;
export const proposalText = (p: Proposal) => [...p.columns.flatMap((c, i) => c.quantity ? [columnText(c, i)] : []),
  ...(p.temperature.value ? [`${p.temperature.value} ${p.temperature.unit}`] : []), ...(p.sample.value ? [`sample ${p.sample.value}`] : [])].join(" · ") || "see below";

export function TemperatureField({value: t, onChange, name, disabled}: {value: TemperatureChoice; onChange: (t: TemperatureChoice) => void; name: string; disabled?: boolean}) {
  const input = useRef<HTMLInputElement>(null), open = !!t.question && !t.value.trim();
  return <div className="wb-temp"><span>
    <input ref={input} className="sr-temp" inputMode="decimal" placeholder="not set" aria-label={"Temperature" + name} value={t.value} disabled={disabled}
      onChange={e => onChange({...t, value: e.target.value, evidence: "entered by you"})}/>
    <select aria-label={"Temperature unit" + name} value={t.unit} disabled={disabled} onChange={e => onChange({...t, unit: e.target.value, evidence: t.value ? "entered by you" : ""})}><option>°C</option><option>K</option></select></span>
    {open && <small className="warn-text">{name ? "Enter it. The reason is beside it." : t.question}</small>}
    {open && !disabled && t.readings.map(r => <button key={r.value + r.unit} className="link-button" onClick={() => { onChange({...t, ...r, evidence: "chosen by you"}); input.current?.focus(); }}>Use {r.value} {r.unit}</button>)}
    {t.value && t.evidence && <small>{t.evidence}</small>}</div>;
}
export function SampleField({value: s, onChange, name, disabled}: {value: SampleChoice; onChange: (s: SampleChoice) => void; name: string; disabled?: boolean}) {
  return <div className="wb-temp"><input aria-label={"Sample name" + name} placeholder="not set" maxLength={200} value={s.value} disabled={disabled}
    onChange={e => onChange({value: e.target.value, evidence: "entered by you"})}/>{s.value && s.evidence && <small>{s.evidence}</small>}</div>;
}
export function ColumnFields({columns, setColumns}: {columns: ColumnChoice[]; setColumns: (c: ColumnChoice[]) => void}) {
  const set = (i: number, patch: Partial<ColumnChoice>) => setColumns(columns.map((c, j) => j === i ? changed(c, patch, "entered by you") : c));
  return <div className="preview-table"><table className="results wb-columns" aria-label="Columns">
    <datalist id="import-quantities">{QUANTITY_SUGGESTIONS.map(q => <option key={q} value={q}/>)}</datalist>
    <datalist id="import-units">{UNIT_SUGGESTIONS.map(u => <option key={u} value={u}/>)}</datalist>
    <thead><tr><th>Column</th><th>Quantity</th><th>Unit</th><th>Where this comes from</th></tr></thead>
    <tbody>{columns.map((c, i) => { const open = openQuestions(c), letter = columnLetter(i);
      const missing = [...(!c.quantity.trim() && !open.some(q => q.field === "quantity") ? ["no quantity"] : []), ...(!c.unit.trim() && !open.some(q => q.field === "unit") ? ["no unit"] : [])];
      return <tr key={i}><td>{letter} · {c.name || "unnamed"}</td>
        <td><input list="import-quantities" aria-label={"Quantity of column " + letter} placeholder="not set" value={c.quantity} onChange={e => set(i, {quantity: e.target.value})}/></td>
        <td><input list="import-units" size={7} aria-label={"Unit of column " + letter} placeholder="not set" value={c.unit} onChange={e => set(i, {unit: e.target.value})}/></td>
        <td>{c.evidence.join("; ")}{open.map(q => <div className="warn-text" key={q.text}>{q.text}</div>)}
          {missing.length > 0 && <div className="hint">The file states {missing.join(" and ")} that VitriFit can read. Enter {missing.length > 1 ? "them" : "it"} here, or later in the table.</div>}</td></tr>; })}</tbody>
  </table></div>;
}
export default function ProposalFields({proposal: p, setProposal}: {proposal: Proposal; setProposal: (p: Proposal) => void}) {
  return <>
    <ColumnFields columns={p.columns} setColumns={columns => setProposal({...p, columns})}/>
    <div className="wb-single"><label>Temperature</label><TemperatureField name="" value={p.temperature} onChange={temperature => setProposal({...p, temperature})}/>
      <label>Sample name</label><SampleField name="" value={p.sample} onChange={sample => setProposal({...p, sample})}/></div>
  </>;
}
