/** Further moduli, yield and declared corrections of one specimen. Nothing here is on until the researcher sets it. */
import {useState} from "react";
import {Check, Field, NumberInput, Select} from "../../ui.tsx";
import {shown, type Item} from "../dma/studio.tsx";
import {corrects, fromPercent, toPercent, type Analysis, type Mechanics, type Specimen} from "./model.ts";

const number = (label: string, value: number, change: (v: number) => void, percent = true) => <Field label={label}>{id => <NumberInput id={id} value={percent ? toPercent(value) : value} onChange={v => v !== null && change(percent ? fromPercent(v) : v)}/>}</Field>;

/** The zero of each axis and the compliance of the machine. Tests to the break and loading cycles use the same ones. */
export function Zeros({c, displacement, correct}: {c: Mechanics["corrections"]; displacement: boolean; correct: (patch: Partial<Mechanics["corrections"]>) => void}) {
  // Compliance needs a number, a unit and a declaration, so nothing is applied before all of it is given.
  const [value, setValue] = useState<number | null>(null), [unit, setUnit] = useState("");
  return <>
    <Check label="Zero of strain" checked={Boolean(c.strain_zero)} onChange={on => correct({strain_zero: on ? {value: 0, unit: "%"} : null})}/>
    {c.strain_zero && ("value" in c.strain_zero ? number(`Strain to take off (${c.strain_zero.unit})`, c.strain_zero.value, v => correct({strain_zero: {value: v, unit: (c.strain_zero as {unit: string}).unit}}), false) : <small>The strain of file row {c.strain_zero.row_id} is taken off.</small>)}
    <Check label="Zero of stress" checked={Boolean(c.stress_zero)} onChange={on => correct({stress_zero: on ? {value: 0, unit: "MPa"} : null})}/>
    {c.stress_zero && ("value" in c.stress_zero ? number(`Stress to take off (${c.stress_zero.unit})`, c.stress_zero.value, v => correct({stress_zero: {value: v, unit: (c.stress_zero as {unit: string}).unit}}), false) : <small>The stress of file row {c.stress_zero.row_id} is taken off.</small>)}
    {c.compliance ? <p>Machine compliance {c.compliance.value} {c.compliance.unit} is taken off the crosshead displacement. <button className="link" onClick={() => correct({compliance: null})}>Remove</button></p>
      : <fieldset><legend>Machine compliance</legend><div className="two"><Field label="Value">{id => <NumberInput id={id} min={0} value={value} onChange={setValue}/>}</Field><Select label="Unit" value={unit} options={[["", "Unit?"], ["mm/N", "mm/N"], ["µm/N", "µm/N"], ["mm/kN", "mm/kN"]]} onChange={setUnit}/></div>
        <p>Only for strain from the crosshead that the instrument has not corrected yet.</p><button disabled={value === null || !unit || !displacement} onClick={() => correct({compliance: {value: value!, unit, signal: "crosshead", already_applied: false}})}>Take it off</button></fieldset>}
  </>;
}

export default function MoreMethods({s, a, items, set, choose}: {s: Specimen; a: Analysis; items: Item[]; set: (m: Mechanics) => void; choose: (k: number) => void}) {
  const m = s.mechanics, c = m.corrections, put = (patch: Partial<Mechanics>) => set({...m, ...patch}), correct = (patch: Partial<Mechanics["corrections"]>) => put({corrections: {...c, ...patch}});
  const offset = items.find(i => i.quantity === "offset_yield_stress"), found: {strain: number; stress: number}[] = offset?.candidates ?? [];
  return <><details open={Boolean(m.secant || m.tangent || m.offset_yield || m.observed_yield) || undefined}><summary>More moduli and yield</summary>
    <Check label="Offset yield" checked={Boolean(m.offset_yield)} onChange={on => put({offset_yield: on ? {offset: .002} : null})}/>
    {m.offset_yield && <>{number("Offset (% strain)", m.offset_yield.offset, offset => put({offset_yield: {offset}}))}{!s.modulus && <small>Set the E window first. The offset line is parallel to it.</small>}
      {found.length > 1 && <Select label="The line crosses the curve several times" value={m.offset_yield.choose == null ? "" : String(m.offset_yield.choose)} options={[["", "Choose a crossing…"], ...found.map((x, i): [string, string] => [String(i), `${i + 1}: ${shown(x.strain, "1", "%")} %, ${shown(x.stress, "Pa")} MPa`])]}
        onChange={v => v && choose(Number(v))}/>}</>}
    <Check label="Observed yield (first drop in stress)" checked={Boolean(m.observed_yield)} onChange={on => put({observed_yield: on ? {min_drop: .01, unit: "MPa"} : null})}/>
    {m.observed_yield && number("Smallest drop that counts (MPa)", m.observed_yield.min_drop, min_drop => put({observed_yield: {min_drop, unit: "MPa"}}), false)}
    <Check label="Secant modulus" checked={Boolean(m.secant)} onChange={on => put({secant: on ? {strain_a: 0, strain_b: .01, reference: "origin"} : null})}/>
    {m.secant && <><Select label="Line from" value={m.secant.reference} options={[["origin", "The origin"], ["curve", "A point of the curve"]]} onChange={reference => put({secant: {...m.secant!, reference}})}/>
      <div className="two">{m.secant.reference === "curve" && number("From strain (%)", m.secant.strain_a, strain_a => put({secant: {...m.secant!, strain_a}}))}{number("To strain (%)", m.secant.strain_b, strain_b => put({secant: {...m.secant!, strain_b}}))}</div></>}
    <Check label="Tangent modulus" checked={Boolean(m.tangent)} onChange={on => put({tangent: on ? {strain_center: .01, half_width: .005} : null})}/>
    {m.tangent && <div className="two">{number("At strain (%)", m.tangent.strain_center, strain_center => put({tangent: {...m.tangent!, strain_center}}))}{number("± (%)", m.tangent.half_width, half_width => put({tangent: {...m.tangent!, half_width}}))}</div>}
  </details>
  <details open={corrects(s) || undefined}><summary>Corrections</summary>
    <p>They make a second curve. The measured curve stays as it is.</p>
    <Check label="Toe compensation, with the E window" checked={c.toe} onChange={toe => correct({toe})}/>
    <Zeros key={s.id} c={c} displacement={s.pick.strain_from !== "strain"} correct={correct}/>
    {a.results[s.id]?.corrected?.history?.map(h => <small key={h.kind}>{h.formula}{h.warnings.map(w => <span key={w} className="doubt"> {w}</span>)}</small>)}
  </details></>;
}
