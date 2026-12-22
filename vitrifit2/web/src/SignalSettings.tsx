import {useState} from "react";
import type {Scan,Selection,Span} from "./ThermalPlot";

export const tgaMethods:Record<string,string>={
  mass:"Mass, residue & thresholds",steps:"Mass-loss steps",dtg:"Calculated DTG · raw or smoothed",supplied:"Instrument DTG",
  tangent:"Onset · two lines",maxdtg:"Onset · DTG tangent"
};
const parseList=(text:string,label:string,max=Infinity)=>{
  const values=text.split(",").map(s=>s.trim());
  if(values.some(v=>!v||!Number.isFinite(+v)||+v<=0&&max===100||+v>=max))
    throw Error("Enter comma-separated "+label+".");
  return values.map(Number);
};
export function parseWindow(text:string){
  const v=+text;
  if(!text.trim()||!Number.isFinite(v)||v<=0||v>10)throw Error("Enter a smoothing window above 0 and up to 10 °C.");
  return v;
}
// "12, 40-45" → workbook rows. Returns undefined while the text is incomplete.
function parseRows(text:string){
  const rows:number[]=[];
  for(const part of text.split(",").map(s=>s.trim()).filter(Boolean)){
    const m=/^(\d+)(?:\s*[-–]\s*(\d+))?$/.exec(part);
    if(!m)return undefined;
    const from=+m[1], to=+(m[2]??m[1]);
    if(from<1||to<from||to-from>5000)return undefined;
    for(let r=from;r<=to;r++)rows.push(r);
  }
  return rows;
}

// The graph edits one active step. The others remain visible and keep their
// original workbook row identities when a different step is selected.
export function useSignalSettings(method:string){
  const steps=method==="steps", tga=method in tgaMethods;
  const [spans,setSpans]=useState<Span[]>([]);
  const [index,select]=useState(0);
  const [gas,setGas]=useState("");
  const [clock,setClock]=useState(false);
  const [derivative,setDerivative]=useState("temperature");
  const [sign,setSign]=useState("");
  const [thresholds,setThresholds]=useState("5, 10, 50");
  const [residue,setResidue]=useState("");
  const [skip,setSkip]=useState("");
  const [percentPlot,setPercentPlot]=useState(false);
  const [reference,setReference]=useState("");
  const [row,setRow]=useState<number>();
  const [tol,setTol]=useState("1e-9");
  const [smooth,setSmooth]=useState(false);
  const [width,setWidth]=useState("1");
  const byTime=method==="dtg"&&derivative==="time";
  const fields=["t","mass",...(method==="supplied"?["dtg"]:[]),...(clock||byTime?["time"]:[])];
  const tied=["dtg","supplied","maxdtg"].includes(method);
  const isRatio=(q?:string)=>["relative mass","mass percentage"].includes(q?.toLowerCase()??"");
  const normalize=(q?:string)=>percentPlot&&!isRatio(q)&&method!=="supplied";
  const needsRef=(q?:string)=>isRatio(q)||steps||method==="mass"||normalize(q);
  const masks=method==="mass"||steps||method==="dtg"&&smooth;
  const excluded=masks?parseRows(skip):[];
  function reset(span:Span){setSpans([span]);select(0);setRow(undefined);setSkip("");}
  function clear(){
    setReference("");setGas("");setClock(false);setSign("");setRow(undefined);select(0);setSpans([]);
    setResidue("");setSkip("");setPercentPlot(false);setSmooth(false);setWidth("1");
  }
  function restore(c:Selection){
    setGas(c.gas??"");setTol(String(c.tolerance??1e-9));setRow(c.reference_row);
    setReference(c.reference_row?"row":c.mass?"manual":"");
    setClock(!!c.columns.time);setSign(c.method==="supplied"?c.derivative??"":"");
    setDerivative(c.method==="dtg"?c.derivative??"temperature":"temperature");
    setThresholds(c.thresholds?.join(", ")??"");setResidue(c.residue_at_c?.join(", ")??"");
    setSkip(c.excluded_rows?.join(", ")??"");setPercentPlot(!!c.normalize);
    setSmooth(!!c.smoothing);setWidth(String(c.smoothing?.window_c??1));
    select(0);setSpans(c.windows??[[c.first,c.last]]);
  }
  function controls(scan:Scan){
    return <>
      {spans.map((b,i)=><button type="button" className="subtle" key={i} aria-pressed={i===index} onClick={()=>select(i)}>
        Step {i+1} · {b.join("–")}</button>)}
      <button type="button" className="subtle" disabled={spans.length>=50}
        onClick={()=>{select(spans.length);setSpans([...spans,[scan.first,scan.last]]);}}>+ Add step</button>
      {spans.length>1&&<button className="link-button" onClick={()=>{setSpans(spans.filter((_,i)=>i!==index));select(0);}}>Remove selected</button>}
    </>;
  }
  function options(massQ:string|undefined,massField:React.ReactNode){
    const percent=isRatio(massQ);
    if(!tga)return null;
    return <>
      <label className="field">Constant atmosphere<input aria-label="Atmosphere" placeholder="e.g. N₂" maxLength={80}
        value={gas} onChange={e=>setGas(e.target.value)}/></label>
      {needsRef(massQ)&&<>
        {percent?<p className="hint">Enter the instrument mass defining 100%. The recorded curve stays on its original basis.</p>:
          <label className="field">Reference for 100%<select aria-label="Mass reference" value={reference}
            onChange={e=>{setReference(e.target.value);setRow(undefined);}}>
            <option value="">Choose basis…</option><option value="first">{steps?"First row of scan":"First row in selection"}</option>
            <option value="row">Click an initial mass</option><option value="manual">Declared mass</option>
          </select></label>}
        {(percent||reference==="manual")&&massField}
        {!percent&&reference==="row"&&(row?<button className="link-button" onClick={()=>setRow(undefined)}>Change reference · row {row}</button>:
          <p className="hint">Click a mass observation to set the reference.</p>)}
      </>}
      {method==="mass"&&<>
        <label className="field">Loss thresholds (%)<input aria-label="Loss thresholds" value={thresholds}
          onChange={e=>setThresholds(e.target.value)} placeholder="5, 10, 50"/></label>
        <label className="field">Residue at (°C)<input aria-label="Residue temperatures" value={residue}
          onChange={e=>setResidue(e.target.value)} placeholder="Optional, e.g. 600"/></label></>}
      {method==="dtg"&&<label className="field">Differentiate by<select aria-label="Derivative axis" value={derivative}
        onChange={e=>setDerivative(e.target.value)}>
        <option value="temperature">Temperature · dm/dT</option><option value="time">Elapsed time · dm/dt</option>
      </select></label>}
      {method==="dtg"&&<label className="field">Smoothing<select aria-label="DTG smoothing" value={smooth?"local":""}
        onChange={e=>setSmooth(!!e.target.value)}>
        <option value="">None · three-point derivative</option><option value="local">Local quadratic</option>
      </select></label>}
      {method==="dtg"&&smooth&&<label className="field">Window · full width (°C)<input type="number" step="any" min="0" max="10"
        aria-label="Smoothing window" value={width} onChange={e=>setWidth(e.target.value)}/>
        <small>Suggested 1 °C. The result compares 0.5, 1 and 2 °C. The mass curve is not changed.</small></label>}
      {method==="supplied"&&<label className="field">Supplied sign<select value={sign} aria-label="DTG sign" onChange={e=>setSign(e.target.value)}>
        <option value="">Declare sign…</option><option value="signed">Signed derivative · loss negative</option>
        <option value="loss_positive">Loss positive</option></select></label>}
      <details><summary>Analysis settings</summary>
        {!percent&&method!=="supplied"&&<label className="th-check"><input type="checkbox" checked={percentPlot}
          onChange={e=>setPercentPlot(e.target.checked)}/>Plot as % of the reference</label>}
        <label className="th-check"><input type="checkbox" checked={clock||byTime} disabled={byTime}
          onChange={e=>setClock(e.target.checked)}/>Include elapsed time</label>
        {masks&&<label className="field">Excluded rows<input aria-label="Excluded rows" value={skip}
          onChange={e=>setSkip(e.target.value)} placeholder="e.g. 12, 40–45"/></label>}
        {tied&&<label className="field">Relative tie tolerance<input type="number" step="any" min={0} max={1}
          value={tol} onChange={e=>setTol(e.target.value)}/></label>}
        <p className="hint">Use a single heating pass under one atmosphere. Smoothing is off unless you choose it.
          {masks&&" Excluded rows stay in the workbook and are never interpolated or smoothed across."}</p>
      </details>
    </>;
  }
  function configure(c:Selection,massQ:string|undefined,mass:string,unit:string){
    if(tied){
      if(!tol.trim()||!Number.isFinite(+tol)||+tol<0||+tol>=1)throw Error("Check the relative tie tolerance.");
      c.tolerance=+tol;
    }
    if(!gas.trim())throw Error("Declare a constant atmosphere for this heating interval.");
    c.gas=gas.trim();
    if(steps)c.windows=spans; // Keep the original pass. A late first step must not move the initial mass.
    if(needsRef(massQ)){
      if(isRatio(massQ)||reference==="manual"){
        if(!Number.isFinite(+mass)||+mass<=0)throw Error("Provide the positive mass defining 100%.");
        c.mass={value:+mass,unit};
      }else if(reference==="first")c.reference_row=c.first;
      else if(reference==="row"&&row)c.reference_row=row;
      else throw Error("Set the initial mass reference.");
    }
    if(normalize(massQ))c.normalize=true;
    if(method==="mass"){
      if(thresholds.trim())c.thresholds=parseList(thresholds,"losses between 0 and 100%",100);
      if(residue.trim())c.residue_at_c=parseList(residue,"residue temperatures in °C");
    }
    if(!excluded)throw Error("Enter excluded rows as numbers or ranges, for example 12, 40–45.");
    if(excluded.length)c.excluded_rows=excluded;
    if(method==="dtg"){
      c.derivative=derivative;
      if(smooth)c.smoothing={method:"local_quadratic",order:2,window_c:parseWindow(width)};
    }
    if(method==="supplied"){
      if(!sign)throw Error("Declare the sign convention of supplied DTG.");
      c.derivative=sign;
    }
  }
  return {steps,masks,multi:steps,fields,controls,options,configure,restore,clear,reset,excluded,exclude:(rows:number[])=>setSkip(rows.join(", ")),
    change:(span:Span)=>setSpans(spans.map((v,i)=>i===index?span:v)),span:spans[index],anchors:spans,
    pickingRef:(q?:string)=>tga&&needsRef(q)&&!isRatio(q)&&reference==="row"&&!row,setRow,
    resetReference:()=>{setReference("");setRow(undefined);}};
}
