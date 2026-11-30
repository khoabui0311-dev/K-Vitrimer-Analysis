import {useState} from "react";
import Plot from "react-plotly.js";
import {api,errorMessage} from "./api";

type Report={schema:string;source:string;core_head:string;inputs:unknown;result:{
  threshold_temperature_c:number;threshold_pa_s:number;quantity:string;activation_energy_kj_mol:number;
  r_squared:number;intercept_ln_pa_s:number;slope_k:number;window_c:number[];
  extrapolated:boolean;distance_outside_window_c:number;tg_check:string;
  per_temperature:{temperature_c:number;tau_s:number;modulus_pa:number;eta_pa_s:number}[];
  warnings:string[];caveats:string[];
}};
const fmt=(x:number)=>Number(x.toPrecision(6)).toString();
const num=(s:string)=>{
  if(!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(s.trim())||!Number.isFinite(Number(s)))
    throw Error("Enter finite decimal numbers (dot decimal, no missing cells).");
  if(Number(s)===0&&/[1-9]/.test(s.trim().split(/[eE]/)[0]))throw Error("Nonzero input underflows to zero.");
  return Number(s);
};
export default function MaxwellTvCalculator(){
  const [rows,setRows]=useState(""),[unit,setUnit]=useState(""),[kind,setKind]=useState(""),
    [source,setSource]=useState(""),[conversion,setConversion]=useState(""),[threshold,setThreshold]=useState(""),
    [tg,setTg]=useState(""),[extrapolation,setExtrapolation]=useState(""),[confirm,setConfirm]=useState(false),
    [report,setReport]=useState<Report|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const clear=()=>{setReport(null);setError("");};
  const edit=(set:(v:string)=>void,v:string)=>{set(v);setConfirm(false);clear();};
  async function calculate(){
    clear();setBusy(true);
    try{
      if(!unit||!kind||!source||!conversion||!extrapolation||!confirm)throw Error("Declare all options and confirm the single Maxwell model.");
      if(rows.length>12000)throw Error("Input exceeds 12,000 characters.");
      const parsed=rows.trim().split(/\r?\n/).map((line,i)=>{
        const cells=line.split(",");
        if(cells.length!==3)throw Error("Row "+(i+1)+": expected temperature, tau, modulus.");
        const [temperature_c,tau_s,modulus]=cells.map(num);
        return {temperature_c,tau_s,modulus};
      });
      const req={rows:parsed,modulus_unit:unit,modulus_kind:kind,modulus_source:source,
        tensile_to_shear:conversion==="none"?null:conversion,complete_relaxation_assumed:confirm,
        source_model:"Maxwell",time_unit:"s",threshold_pa_s:num(threshold),
        allow_extrapolation:extrapolation==="yes",glass_transition_c:tg.trim()?num(tg):null};
      setReport(await api<Report>("/tv/maxwell-equivalent","POST",req));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function download(){
    if(!report)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="vitrifit-maxwell-equivalent-threshold.json";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const r=report?.result;
  return <section className="card"><h2>Maxwell-equivalent Tv · manual calculator</h2>
    <p className="hint">Separate from saved-fit prediction. Enter characteristic times from fully relaxing single Maxwell fits only. This calculator cannot verify your source fits. It fits ln(Gτ) against 1/T; it does not compute integral viscosity for KWW or multimode relaxation.</p>
    <fieldset disabled={busy}>
      <legend>Declared input series</legend>
      <label className="field">Temperature (°C), characteristic τ (s), modulus — comma separated, no header
        <textarea rows={6} maxLength={12000} placeholder={"130,3e6,1.2\n150,1e6,1.1\n170,3e5,1.0"} value={rows} onChange={e=>edit(setRows,e.target.value)}/>
      </label>
      <p className="hint">3–64 distinct temperatures. Repeat the same modulus on each row only if that assumption is appropriate. Average replicates explicitly beforehand.</p>
      <div className="controls">
        <label className="field">Modulus unit<select value={unit} onChange={e=>edit(setUnit,e.target.value)}><option value="">Choose</option><option>Pa</option><option>MPa</option></select></label>
        <label className="field">Modulus kind<select value={kind} onChange={e=>{edit(setKind,e.target.value);setConversion("");}}><option value="">Choose</option><option value="shear">Shear G</option><option value="tensile">Tensile E</option></select></label>
        <label className="field">Modulus source<select value={source} onChange={e=>edit(setSource,e.target.value)}><option value="">Choose</option><option value="loading_origin_amplitude">Loading-origin amplitude</option><option value="declared_storage_modulus_proxy">Rubbery storage modulus proxy</option></select></label>
        <label className="field">Conversion<select value={conversion} onChange={e=>edit(setConversion,e.target.value)}><option value="">Choose</option><option value="none">None</option><option disabled={kind!=="tensile"} value="isotropic_incompressible_E_over_3">E/3 (isotropic incompressible assumption)</option></select></label>
        <label className="field">Threshold (Pa·s)<input value={threshold} placeholder="1e12 (convention)" onChange={e=>edit(setThreshold,e.target.value)}/></label>
        <label className="field">Tg (°C), optional<input value={tg} onChange={e=>edit(setTg,e.target.value)}/></label>
        <label className="field">Extrapolation<select value={extrapolation} onChange={e=>edit(setExtrapolation,e.target.value)}><option value="">Choose</option><option value="no">Refuse outside measured temperatures</option><option value="yes">Allow and label extrapolation</option></select></label>
      </div>
      <label><input type="checkbox" checked={confirm} onChange={e=>{setConfirm(e.target.checked);clear();}}/> I declare that all input τ values are single Maxwell characteristic times with zero equilibrium plateau, I accept the stated modulus basis and conversion, and I understand the threshold is operational.</label>
      <p><button className="primary" disabled={!confirm||busy} onClick={calculate}>Calculate Maxwell-equivalent threshold</button></p>
    </fieldset>
    {busy&&<p role="status">Calculating…</p>}{error&&<p className="error" role="alert">{error}</p>}
    {r&&<>
      <h3>Threshold temperature: {fmt(r.threshold_temperature_c)} °C</h3>
      <p>{r.quantity.replaceAll("_"," ")} · {r.extrapolated?"Extrapolated (not measured)":"Within input temperature window"} · Tg check: {r.tg_check.replaceAll("_"," ")}</p>
      <div className="stats"><div><strong>{fmt(r.activation_energy_kj_mol)} kJ/mol</strong><small>Apparent Ea</small></div><div><strong>{fmt(r.r_squared)}</strong><small>R²</small></div><div><strong>{fmt(r.threshold_pa_s)} Pa·s</strong><small>Declared threshold</small></div></div>
      <Plot data={[
        {type:"scatter",mode:"markers",name:"Input characteristic viscosity",x:r.per_temperature.map(p=>1000/(p.temperature_c+273.15)),y:r.per_temperature.map(p=>Math.log(p.eta_pa_s))},
        {type:"scatter",mode:"lines",name:"Fit within input window",x:r.window_c.map(t=>1000/(t+273.15)),y:r.window_c.map(t=>r.intercept_ln_pa_s+r.slope_k/(t+273.15))},
        {type:"scatter",mode:"markers",name:r.extrapolated?"Extrapolated threshold":"Threshold",x:[1000/(r.threshold_temperature_c+273.15)],y:[Math.log(r.threshold_pa_s)]}
      ]} layout={{height:350,autosize:true,xaxis:{title:{text:"1000/T (K⁻¹)"}},yaxis:{title:{text:"ln(characteristic viscosity / Pa·s)"}},margin:{l:65,r:20,t:20,b:65}}} useResizeHandler style={{width:"100%"}} config={{displaylogo:false,responsive:true}}/>
      <table><thead><tr><th>Temperature (°C)</th><th>τ (s)</th><th>Effective modulus (Pa)</th><th>Gτ or Eτ (Pa·s)</th></tr></thead><tbody>{r.per_temperature.map(p=><tr key={p.temperature_c}><td>{fmt(p.temperature_c)}</td><td>{fmt(p.tau_s)}</td><td>{fmt(p.modulus_pa)}</td><td>{fmt(p.eta_pa_s)}</td></tr>)}</tbody></table>
      {[...r.warnings,...r.caveats].map((s,i)=><p key={i} className="hint">{s}</p>)}
      <button className="subtle" onClick={download}>Download inputs and result JSON</button>
    </>}
  </section>;
}
