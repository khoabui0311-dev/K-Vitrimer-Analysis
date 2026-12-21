import type {Selection,Refusal,BoundResult} from "./ftirWavenumberSelection";

const how={exact:"exact measured point",nearest:"nearest measured point",tie_inward:"midpoint → inside",end_half_step:"within half an end step"};
const point=(p:BoundResult,lines:number[])=>`${p.wavenumber} cm⁻¹ · ${how[p.how]} · physical line ${lines[p.row]}`;

export default function FtirWavenumberRange({title,values,onChange,selection,lines,busy}: {
  title:string;values:string[];onChange:(index:number,value:string)=>void;
  selection:Selection|Refusal;lines:number[];busy:boolean;
}){
  const id=title.toLowerCase().replaceAll(" ","-");
  return <fieldset className="ftir-range"><legend>{title}</legend>
    <div className="controls">{["lower","upper"].map((bound,i)=><label className="field" key={bound}>
      {title} {bound} (cm⁻¹)
      <input inputMode="decimal" value={values[i]} disabled={busy} placeholder={i===0?"e.g. 1700":"e.g. 1750"}
        aria-describedby={id+"-selection"} onChange={e=>onChange(i,e.target.value)}/>
    </label>)}</div>
    <p id={id+"-selection"} className={selection.ok?"hint":"warning"} aria-live="polite">
      {selection.ok?<>Selected: {point(selection.low,lines)} → {point(selection.high,lines)}{title.endsWith("band")?` · ${selection.points} measured points`:""}</>:
        values.every(v=>!v.trim())?"Enter bounds to see the selected measured wavenumbers.":selection.message}
    </p>
  </fieldset>;
}
