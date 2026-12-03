/** Canonical conditions edit the same JSON object; absent values remain absent. */
export default function DmaConditions({value,onChange,disabled}:{value:string;onChange:(s:string)=>void;disabled:boolean}){
  let obj:Record<string,unknown>;
  try {obj=JSON.parse(value);if(!obj||typeof obj!=="object"||Array.isArray(obj))throw Error();}
  catch {return <p className="warning">Correct Conditions JSON before using the structured fields.</p>;}
  const set=(key:string,v:unknown)=>{const next={...obj};if(v==="")delete next[key];else next[key]=v;onChange(JSON.stringify(next,null,2));};
  return <fieldset className="dma-conditions"><legend>DMA measurement conditions · optional, never assumed</legend>
    <div className="controls">{[["frequency_hz","Frequency (Hz)"],["strain_amplitude_percent","Strain amplitude (%)"],["heating_rate_c_min","Heating / cooling rate magnitude (°C/min)"]].map(([key,label])=>
      <label className="field" key={key}>{label}<input type="number" step="any" min="0" placeholder="Not recorded" disabled={disabled} value={typeof obj[key]==="number"?String(obj[key]):""} onChange={e=>set(key,e.target.value===""?"":Number(e.target.value))}/>{key in obj&&typeof obj[key]!=="number"&&<small className="warning">Existing unstructured value: {String(obj[key])}; review JSON.</small>}</label>)}
    <label className="field">Deformation mode<select disabled={disabled} value={typeof obj.deformation_mode==="string"?obj.deformation_mode:""} onChange={e=>set("deformation_mode",e.target.value)}><option value="">Not recorded</option>{["tension","single_cantilever","dual_cantilever","three_point_bending","shear","compression"].map(v=><option key={v} value={v}>{v.replaceAll("_"," ")}</option>)}</select></label></div>
    <p className="hint">Enter measured conditions only. Advanced JSON retains other recorded keys. Unknown conditions cannot establish compatibility.</p>
  </fieldset>;
}
