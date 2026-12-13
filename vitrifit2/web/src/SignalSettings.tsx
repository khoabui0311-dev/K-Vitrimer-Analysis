import {useState} from "react";
import type {Band,Scan,Selection,Span} from "./ThermalPlot";

export const tgaMethods:Record<string,string>={
  mass:"Mass, residue & thresholds",steps:"Mass-loss steps",dtg:"Calculated DTG",supplied:"Supplied DTG",
  tangent:"Onset · two lines",maxdtg:"Onset · DTG tangent"
};
const band=(span:Span):Band=>({anchors:span,band:span});
const selectionLabel=(i:number,ir:boolean)=>(ir?"Band ":"Step ")+(i+1);

// The graph edits one active span. The other windows remain visible and keep
// their original workbook row identities when a different window is selected.
export function useSignalSettings(method:string){
  const ir=method==="bands", steps=method==="steps", tga=method in tgaMethods;
  const [bands,setBands]=useState<Band[]>([]);
  const [index,select]=useState(0);
  const [area,editArea]=useState(false);
  const [ref,setRef]=useState("");
  const [convert,setConvert]=useState("");
  const [gas,setGas]=useState("");
  const [clock,setClock]=useState(false);
  const [derivative,setDerivative]=useState("temperature");
  const [sign,setSign]=useState("");
  const [thresholds,setThresholds]=useState("5, 10, 50");
  const [reference,setReference]=useState("");
  const [row,setRow]=useState<number>();
  const [tol,setTol]=useState("1e-9");
  const selected=bands[index];
  const multi=ir||steps;
  const byTime=method==="dtg"&&derivative==="time";
  const fields=ir?["wave","signal"]:["t","mass",...(method==="supplied"?["dtg"]:[]),...(clock||byTime?["time"]:[])];
  const tied=ir||["dtg","supplied","maxdtg"].includes(method);
  const isRatio=(q?:string)=>["relative mass","mass percentage"].includes(q?.toLowerCase()??"");
  const needsRef=(q?:string)=>isRatio(q)||steps||method==="mass";
  function reset(span:Span){
    setBands([band(span)]);select(0);editArea(false);setRef("");setRow(undefined);
  }
  function clear(){
    setReference("");setGas("");setClock(false);setConvert("");setSign("");setRow(undefined);
    setRef("");select(0);setBands([]);editArea(false);
  }
  function restore(c:Selection){
    setGas(c.gas??"");setTol(String(c.tolerance??1e-9));setRow(c.reference_row);
    setReference(c.reference_row?"row":c.mass?"manual":"");
    setClock(!!c.columns.time);setSign(c.method==="supplied"?c.derivative??"":"");
    setDerivative(c.method==="dtg"?c.derivative??"temperature":"temperature");
    setThresholds(c.thresholds?.join(", ")??"");setRef(c.reference?.toString()??"");
    setConvert(c.convert??"");select(0);editArea(false);
    setBands(c.bands??c.windows?.map(band)??[band([c.first,c.last])]);
  }
  function update(b:Band){setBands(bands.map((v,i)=>i===index?b:v));}
  function change(span:Span){
    if(area)update({...selected,band:span,picked_row:undefined});
    else update(band(span));
  }
  function add(span:Span){
    select(bands.length);setBands([...bands,band(span)]);editArea(false);
  }
  function remove(){
    setBands(bands.filter((_,i)=>i!==index));select(0);editArea(false);setRef("");
  }
  function choose(i:number){select(i);editArea(false);}
  function controls(scan:Scan){
    return <>
      {bands.map((b,i)=><button type="button" className="subtle" key={i} aria-pressed={i===index} onClick={()=>choose(i)}>
        {selectionLabel(i,ir)}{ref===String(i+1)?" · ref":""} · {b.anchors.join("–")}</button>)}
      <button type="button" className="subtle" disabled={bands.length>=(ir?12:50)}
        onClick={()=>add([scan.first,scan.last])}>{ir?"+ Add band":"+ Add step"}</button>
      {bands.length>1&&<button className="link-button" onClick={remove}>Remove selected</button>}
      {ir&&selected&&<div className="th-regions">
        <button className="subtle" aria-pressed={!area} onClick={()=>editArea(false)}>Anchors</button>
        <button className="subtle" aria-pressed={area} onClick={()=>editArea(true)}>Integration · {selected.band.join("–")}</button>
      </div>}
    </>;
  }
  function options(massQ:string|undefined,signalQ:string|undefined,massField:React.ReactNode){
    const percent=isRatio(massQ), native=signalQ?.toLowerCase()==="absorbance";
    const ratios=native?!convert:convert==="absorbance";
    return <>
      {ir&&<>
        <label className="field">Signal convention<select aria-label="Signal conversion" value={convert}
          onChange={e=>{setConvert(e.target.value);setRef("");}}>
          <option value="">As recorded</option>
          {native?<option value="transmittance_percent">A → %T</option>:<option value="absorbance">T → absorbance</option>}
        </select></label>
        {convert&&<p className="hint">{native?"%T = 100 × 10⁻ᴬ":"A = −log₁₀(T as a fraction). All T must be positive."}</p>}
        {bands.length>1&&(ratios?<label className="field">Reference for height and area<select aria-label="Reference band"
          value={ref} onChange={e=>setRef(e.target.value)}>
          <option value="">No ratios</option>
          {bands.map((_,i)=><option value={i+1} key={i}>Band {i+1}</option>)}
        </select></label>:<p className="hint">Band ratios require absorbance. Convert explicitly to enable them.</p>)}
      </>}
      {tga&&<>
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
        {method==="mass"&&<label className="field">Loss thresholds (%)<input aria-label="Loss thresholds" value={thresholds}
          onChange={e=>setThresholds(e.target.value)} placeholder="5, 10, 50"/></label>}
        {method==="dtg"&&<label className="field">Differentiate by<select aria-label="Derivative axis" value={derivative}
          onChange={e=>setDerivative(e.target.value)}>
          <option value="temperature">Temperature · dm/dT</option><option value="time">Elapsed time · dm/dt</option>
        </select></label>}
        {method==="supplied"&&<label className="field">Supplied sign<select value={sign} aria-label="DTG sign" onChange={e=>setSign(e.target.value)}>
          <option value="">Declare sign…</option><option value="signed">Signed derivative · loss negative</option>
          <option value="loss_positive">Loss positive</option></select></label>}
      </>}
      <details><summary>Analysis settings</summary>
        {tga&&<label className="th-check"><input type="checkbox" checked={clock||byTime} disabled={byTime}
          onChange={e=>setClock(e.target.checked)}/>Include elapsed time</label>}
        {tied&&<label className="field">Relative tie tolerance<input type="number" step="any" min={0} max={1}
          value={tol} onChange={e=>setTol(e.target.value)}/></label>}
        <p className="hint">{ir?"Signed area between the selected limits. Adjust anchors before narrowing integration.":
          "Use a single heating pass under one atmosphere. Calculated DTG uses three points with no smoothing."}</p>
      </details>
    </>;
  }
  function configure(c:Selection,massQ:string|undefined,mass:string,unit:string){
    if(tied){
      if(!tol.trim()||!Number.isFinite(+tol)||+tol<0||+tol>=1)throw Error("Check the relative tie tolerance.");
      c.tolerance=+tol;
    }
    if(ir){
      c.bands=bands;if(ref)c.reference=+ref;if(convert)c.convert=convert;
      return;
    }
    if(!gas.trim())throw Error("Declare a constant atmosphere for this heating interval.");
    c.gas=gas.trim();
    if(steps){
      c.windows=bands.map(b=>b.anchors);
      // Keep the original pass. A late first window must not move the initial mass.
    }
    if(needsRef(massQ)){
      if(isRatio(massQ)||reference==="manual"){
        if(!Number.isFinite(+mass)||+mass<=0)throw Error("Provide the positive mass defining 100%.");
        c.mass={value:+mass,unit};
      }else if(reference==="first")c.reference_row=c.first;
      else if(reference==="row"&&row)c.reference_row=row;
      else throw Error("Set the initial mass reference.");
    }
    if(method==="mass"&&thresholds.trim()){
      const values=thresholds.split(",").map(s=>Number(s.trim()));
      if(values.some(v=>!Number.isFinite(v)||v<=0||v>=100))throw Error("Enter comma-separated losses between 0 and 100%.");
      c.thresholds=values;
    }
    if(method==="dtg")c.derivative=derivative;
    if(method==="supplied"){
      if(!sign)throw Error("Declare the sign convention of supplied DTG.");
      c.derivative=sign;
    }
  }
  return {ir,steps,tga,multi,fields,controls,options,configure,restore,clear,reset,change,area,
    span:area?selected?.band:selected?.anchors, anchors:bands.map(b=>b.anchors),picked:selected?.picked_row,
    pickingRef:(q?:string)=>tga&&needsRef(q)&&!isRatio(q)&&reference==="row"&&!row,
    setRow,pickBand:(r?:number)=>update({...selected,picked_row:r}),
    resetConversion:()=>{setConvert("");setRef("");setReference("");setRow(undefined);}};
}
