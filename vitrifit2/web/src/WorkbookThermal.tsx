import {useContext,useEffect,useMemo,useRef,useState} from "react";
import {WorkbookReturns} from "./workbookReturns";
import StatusLabel from "./StatusLabel";
import {api,errorMessage} from "./api";
import {columnTitle,fmt} from "./relaxationSeries";
import {setColumn,contractDataset,type WbDataset,type ContractDataset} from "./workbookModel";
import {SendToStudio} from "./figureTransfer";
import {download} from "./RelaxationResults";
import {compatible,thermalTransfer,ThermalPlot,type Report,type Scan,type Selection,type Span,type Technique,type TraceView} from "./ThermalPlot";

import {parseWindow,tgaMethods,useSignalSettings} from "./SignalSettings";

const ROOT="/v2/numeric";
const methods:Record<Technique,Record<string,string>>={
  DMA:{tan:"Tan δ peak · measured",ratio:"Tan δ peak · E″ / E′",loss:"Loss modulus peak",
    onset:"Storage modulus onset",point:"Storage at temperature",plateau:"Rubbery interval · storage"},
  DSC:{step:"Glass transition · midpoint",melting:"Melting peak",crystallization:"Crystallization peak",
    cold_crystallization:"Cold crystallization · heating",cycles:"Thermal cycles · overlay"},
  TGA:tgaMethods
};
const quantities:Record<string,string[]>={
  mass:["Mass","Relative mass","Mass percentage"],time:["Time"],dtg:["DTG"],
  t:["Temperature"],tan:["Loss factor (tan δ)","Loss factor","Tan delta","Tan δ"],storage:["Storage modulus"],
  loss:["Loss modulus"],heat:["Heat flow","Mass-normalized heat flow"]
};
type Props={visible:boolean;technique:Technique|null;datasets:WbDataset[];active:string;sampleId?:string;
  initialId?:string;consumed?:()=>void;
  setBusy:(v:boolean,failure?:string)=>void;chooseLibrary:()=>void;updateSheet:(d:WbDataset)=>void;
  saveSheet:(d:WbDataset)=>Promise<string>;loadSheets:(ids:string[])=>Promise<WbDataset[]>;edit:(key:string)=>void};
type LibraryItem={id:string;label:string;created_at:string;specimen:string};
type Specimen={specimen_id:string;label:string};
type Pick="region"|"a"|"b"|"c";
type Windows=Record<Pick,Span>;
const windows=(span:Span,onset:boolean,cooling:boolean):Windows=>{
  const [a,b]=span, n=Math.max(3,Math.floor((b-a)*.2)),mid=Math.floor((b-a)/2);
  const c:Span=[a+mid-Math.floor(n/2),a+mid+Math.ceil(n/2)];
  return {region:span,c,a:onset&&cooling?[b-n,b]:[a,a+n],b:onset?c:[b-n,b]};
};
const number=(s:string,label:string)=>{
  const v=Number(s);
  if(!s.trim()||!Number.isFinite(v))throw Error("Enter a finite "+label+".");
  return v;
};

// Differences are plain subtractions between results of one metric name and unit.
function ComparisonTable({reports}:{reports:Report[]}){
  const [base,...rest]=reports;
  const names=[...new Set(reports.flatMap(r=>r.metrics.map(m=>m.name+"\t"+m.unit)))];
  const value=(r:Report,key:string)=>r.metrics.find(m=>m.name+"\t"+m.unit===key)?.value;
  const csv=()=>{
    const cell=(v:unknown)=>{
      const text=String(v??""), safe=typeof v==="string"&&/^[=+\-@]/.test(text)?"'"+text:text;
      return '"'+safe.replaceAll('"','""')+'"';
    };
    const lines=[["dataset","method","result","value","unit","difference_vs_first","analysis_id","digest"],
      ...reports.flatMap(r=>r.metrics.map(m=>{
        const ref=value(base,m.name+"\t"+m.unit);
        return [r.title,r.method,m.name,m.value,m.unit,r===base||ref==null?"":m.value-ref,r.analysis_id,r.digest];
      }))];
    download(new Blob(["\ufeff"+lines.map(l=>l.map(cell).join(",")).join("\r\n")],{type:"text/csv"}),base.technique+"-comparison.csv");
  };
  return <><div className="th-table"><table aria-label="Comparison table"><thead><tr><th>Result</th><th>{base.title}</th>
    {rest.map(r=><th key={r.digest}>{r.title} · Δ vs first</th>)}</tr></thead>
    <tbody>{names.map(key=>{
      const [name,unit]=key.split("\t"), ref=value(base,key);
      const show=(v?:number)=>v==null?"–":fmt(v,6)+(unit==="1"?"":" "+unit);
      return <tr key={key}><th scope="row">{name}</th><td>{show(ref)}</td>{rest.map(r=>{
        const v=value(r,key);
        return <td key={r.digest}>{show(v)}{v!=null&&ref!=null&&<small> · {v>=ref?"+":""}{fmt(v-ref,4)}</small>}</td>;
      })}</tr>;
    })}</tbody></table></div>
    <button className="link-button" onClick={csv}>Comparison CSV</button></>;
}

// The same analysis with other smoothing windows, stored with the result.
function SensitivityTable({check}:{check:NonNullable<Report["sensitivity"]>}){
  const names=[...new Set(check.windows.flatMap(w=>Object.keys(w)))].filter(k=>k!=="window_c"&&k!=="status");
  return <div className="th-table"><table aria-label="Smoothing window comparison"><thead><tr><th>Window (°C)</th>
    {names.map(n=><th key={n}>{n}</th>)}</tr></thead>
    <tbody>{check.windows.map(w=><tr key={w.window_c}><th scope="row">{w.window_c}</th>
      {names.some(n=>w[n]!=null)?names.map(n=><td key={n}>{fmt(w[n] as number,5)}</td>):<td colSpan={names.length||1}>{w.status}</td>}</tr>)}</tbody></table></div>;
}

export default function WorkbookThermal({visible,technique,datasets,active,sampleId,initialId,consumed,edit,updateSheet,saveSheet,loadSheets,chooseLibrary,setBusy}:Props){
  const returned=useContext(WorkbookReturns);
  const [key,setKey]=useState(active);
  const [method,setMethod]=useState("tan");
  const [mapping,map]=useState<Record<string,string>>({});
  const [dual,setDual]=useState(false);
  const [normalized,setNormalized]=useState(false);
  const [scanIndex,selectScan]=useState(0);
  const [direction,setDirection]=useState("heating");
  const [trace,setTrace]=useState<TraceView|null>(null);
  const [ranges,setRanges]=useState<Windows>(windows([1,4],false,false));
  const [pick,setPick]=useState<Pick>("region");
  const [target,setTarget]=useState("");
  const [peak,setPeak]=useState<number>();
  const [rate,setRate]=useState(""), [rateUnit,setRateUnit]=useState("°C/min");
  const [mass,setMass]=useState(""), [massUnit,setMassUnit]=useState("mg");
  const [perGram,setPerGram]=useState(false), [transition,setTransition]=useState(false);
  const [steep,setSteep]=useState(false), [steepWidth,setSteepWidth]=useState("1");
  const [passes,setPasses]=useState<number[]>([]);
  const [least,setLeast]=useState("5"), [turn,setTurn]=useState("1"), [confirmed,confirm]=useState(false);
  const [jitter,setJitter]=useState("");
  const [energy,setEnergy]=useState(false), [sign,setSign]=useState("");
  const [frequency,setFrequency]=useState("");
  const [baseline,setBaseline]=useState(false);
  const [busy,working]=useState(false), [error,setError]=useState("");
  const [report,setReport]=useState<Report|null>(null);
  const restore=useRef<Selection|null>(null);
  const [compared,compare]=useState<Report[]>([]);
  const [saved,setSaved]=useState<LibraryItem[]>([]);
  const [specimens,setSpecimens]=useState<Specimen[]>([]);
  const [specimen,choose]=useState("");
  const [newLabel,setLabel]=useState("");
  const [reload,refresh]=useState(0);
  const [log,setLog]=useState(false);
  const dma=technique==="DMA",step=method==="step", onset=method==="onset",cycles=method==="cycles",point=method==="point";
  const signal=useSignalSettings(method);
  const tga=technique==="TGA";
  const [basis,setBasis]=useState(0);
  const tangent=method==="tangent"||method==="maxdtg";
  const pair=step||onset||tangent;
  const isPeak=["dtg","maxdtg","supplied","melting","crystallization","cold_crystallization","tan","ratio","loss"].includes(method);
  const d=datasets.find(x=>x.key===key);
  const dataset=useMemo(()=>d&&technique?contractDataset(d,undefined,"workbook"):null,[d,technique]);

  function start(next:string){
    restore.current=null;
    setMethod(next);setTrace(null);setReport(null);setError("");setPeak(undefined);setTarget("");
    setBaseline(false);setLog(next==="onset");setPick("region");confirm(false);
  }
  function focus(id:string,next=method){
    signal.clear();setBasis(0);
    setKey(id);map({});start(next);setEnergy(false);setPerGram(false);setTransition(false);setSteep(false);setSteepWidth("1");setLeast("5");setTurn("1");setSign("");setRate("");setMass("");setFrequency("");
    choose("");setLabel("");
  }
  useEffect(()=>{
    if(technique){
      focus(active||datasets[0]?.key||"",Object.keys(methods[technique])[0]);
      setDual(false);setNormalized(false);
      compare(old=>old.filter(r=>r.technique===technique));
    }
  },[technique]);
  useEffect(()=>{
    let live=true;
    setSaved([]);setSpecimens([]);
    if(!technique||!sampleId)return;
    Promise.all([api<LibraryItem[]>(ROOT+"/samples/"+sampleId+"/thermal"),
      api<{specimens:Specimen[]}>("/v2/samples/"+sampleId+"/profile")]).then(([history,profile])=>{
        if(live){setSaved(history);setSpecimens(profile.specimens);}
      }).catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[technique,sampleId,reload,returned]);
  useEffect(()=>{choose("");setLabel("");},[sampleId]);

  const fields=tga?signal.fields:["t",...(!dma?["heat"]:method==="ratio"?["storage","loss"]:method==="tan"?
    (dual?["storage","tan"]:["tan"]):method==="loss"?["loss"]:["storage"])];
  const columns:Record<string,string>={};
  for(const name of fields){
    const hits=d?.columns.filter(c=>quantities[name].some(q=>q.toLowerCase()===c.quantity.trim().toLowerCase()))??[];
    columns[name]=mapping[name]??(hits.length===1?hits[0].key:"");
  }
  const massQ=d?.columns.find(c=>c.key===columns.mass)?.quantity.trim();
  const refPick=signal.pickingRef(massQ);
  const heat=d?.columns.find(c=>c.key===columns.heat);
  const specific=heat?.quantity.trim().toLowerCase()===quantities.heat[1].toLowerCase();
  const tolerance=dma&&jitter.trim()&&+jitter>0?+jitter:undefined;
  // Sent only when changed from the backend defaults, 5 °C and 1 °C.
  const rule=cycles&&(+least!==5||+turn!==1)?{min_span_c:+least,reversal_threshold_c:+turn}:undefined;
  const mappingKey=JSON.stringify({columns,method,tolerance,rule});
  const scan=trace?.scans[scanIndex]??{first:1,last:trace?.t.length??0,direction:"undetermined"};
  const chosen=(trace?.cycles??[]).filter((_,i)=>passes.includes(i));
  function resetScan(s:Scan){
    const span:Span=[s.start??s.first,s.last];
    if(tga)signal.reset(span);
    setDirection(s.direction==="undetermined"?"heating":s.direction);
    setRanges(windows(span,onset||tangent,s.direction==="cooling"));
    setPick("region");setPeak(undefined);setTarget("");setBaseline(false);setError("");
  }
  useEffect(()=>{
    if(!technique||report)return;
    let live=true;
    setTrace(null);setError("");confirm(false);
    if(!dataset||Object.values(columns).some(v=>!v)||!methods[technique][method])return;
    api<TraceView>(ROOT+"/thermal/trace","POST",{dataset,config:{method,columns,...(tolerance?{reversal_tolerance_c:tolerance}:{}),...(rule?{cycle_rule:rule}:{})}}).then(view=>{
      if(!live)return;
      setTrace(view);selectScan(0);setPasses((view.cycles??[]).map((_,i)=>i));
      const c=restore.current;
      if(c){
        restore.current=null;
        selectScan(Math.max(0,view.scans.findIndex(s=>s.first<=c.first&&s.last>=c.last)));
        if(tga)signal.restore(c);
        setDirection(c.direction);
        const w=windows([c.first,c.last],onset,c.direction==="cooling");
        setRanges({...w,a:c.a??w.a,b:c.b??w.b,c:c.c??w.c});setTransition(!!c.c);setSteep(!!c.inflection);setSteepWidth(String(c.inflection?.window_c??1));setPerGram(!!c.specific);setJitter(String(c.reversal_tolerance_c??""));
        if(cycles)setPasses((view.cycles??[]).flatMap((p,i)=>c.windows?.some(v=>v[0]===p.first)?[i]:[]));setPick("region");
        setRate(String(c.rate?.value??""));setRateUnit(c.rate?.unit??"°C/min");
        setMass(String(c.mass?.value??""));setMassUnit(c.mass?.unit??"mg");
        setSign(c.sign??"");setEnergy(!!c.energy);setFrequency(String(c.frequency_hz??""));
        setBaseline(c.baseline==="endpoint_chord");setTarget(String(c.target_c??""));setPeak(c.picked_row);
        return;
      }
      // The longest pass is the useful default. A short settling pass often comes first.
      const longest=view.scans.reduce((best,s,i,all)=>s.last-s.first>all[best].last-all[best].first?i:best,0);
      selectScan(longest);
      resetScan(view.scans[longest]??{first:1,last:view.t.length,direction:"undetermined"});
    }).catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[mappingKey,dataset,technique,!!report]);

  function assign(field:string,id:string){
    if(field==="mass")signal.resetReference();
    map({...mapping,[field]:id});
    if(!d)return;
    const i=d.columns.findIndex(c=>c.key===id);
    if(i>=0&&!d.columns[i].quantity.trim()){
      const quantity=quantities[field][field==="mass"?basis:field==="heat"&&normalized?1:0];
      updateSheet(setColumn(d,i,{quantity,...(field==="tan"&&!d.columns[i].unit.trim()?{unit:"1"}:{})}));
    }
  }
  async function run(task:()=>Promise<void>){
    working(true);setBusy(true);setError("");
    try{await task();}catch(e){setError(errorMessage(e));setBusy(false,errorMessage(e));}
    finally{working(false);setBusy(false);}
  }
  function analyze(){
    if(!d||!dataset||!trace)return;
    void run(async()=>{
      const config:Selection={method,columns,direction,first:ranges.region[0],last:ranges.region[1]};
      if(tga)signal.configure(config,massQ,mass,massUnit);
      else config.energy=!dma&&!cycles&&energy;
      if(cycles){
        if(chosen.length<2)throw Error("Select at least two passes.");
        Object.assign(config,{direction:"cycles",first:Math.min(...chosen.map(p=>p.first)),last:Math.max(...chosen.map(p=>p.last)),
          windows:chosen.map(p=>[p.first,p.last]),passes_confirmed:confirmed,...(rule?{cycle_rule:rule}:{})});
      }
      if(tolerance)config.reversal_tolerance_c=tolerance;
      if(step&&transition)config.c=ranges.c;
      if(step&&steep)config.inflection={order:2,window_c:parseWindow(steepWidth)};
      if(pair){config.a=ranges.a;config.b=ranges.b;}
      if(point)config.target_c=number(target,"target temperature");
      if((isPeak||method==="mass")&&peak!=null)config.picked_row=peak;
      if(!tga&&!cycles&&(rate||config.energy))config.rate={value:number(rate,"constant scan rate"),unit:rateUnit};
      if(dma&&frequency)config.frequency_hz=number(frequency,"frequency");
      if(!dma&&!tga){
        if(sign)config.sign=sign;
        if(!step&&!cycles&&baseline)config.baseline="endpoint_chord";
        if(perGram&&!specific)config.specific=true;
        if((config.energy||config.specific)&&!specific)config.mass={value:number(mass,"sample mass"),unit:massUnit};
      }
      const source=d.saved&&!d.dirty?d.saved:null;
      const snapshot=source?(await api<{dataset:ContractDataset}>(ROOT+"/datasets/"+source.id)).dataset:dataset;
      const r=await api<Report>(ROOT+"/thermal/analyze","POST",{dataset:snapshot,config});
      setReport({...r,title:d.title,dataset_id:source?.id});
    });
  }
  function save(){
    if(!d||!report)return;
    if(!sampleId){chooseLibrary();setError("Choose or create a project and sample in Library.");return;}
    void run(async()=>{
      if(d.saved&&!d.dirty&&sampleId!==d.saved.sampleId)throw Error("Select the original dataset’s project and sample.");
      const datasetId=await saveSheet(d);
      let id=specimen;
      if(!id){
        if(!newLabel.trim())throw Error("Choose a specimen or enter a new specimen label.");
        id=(await api<{id:string}>("/v2/samples/"+sampleId+"/specimens","POST",{label:newLabel.trim()})).id;
        choose(id);setLabel("");refresh(n=>n+1);
      }
      const r=await api<Report>(ROOT+"/datasets/"+datasetId+"/thermal","POST",
        {specimen_id:id,digest:report.digest,config:report.config});
      compare(old=>old.map(p=>p.digest===r.digest?r:p));setReport(r);refresh(n=>n+1);
    });
  }
  function open(id:string){
    if(!id)return;
    void run(async()=>{
      const r=await api<Report>(ROOT+"/thermal/revisions/"+id);
      const [sheet]=await loadSheets([r.dataset_id!]);
      focus(sheet.key,r.method);if(tga)signal.restore(r.config);map(r.config.columns);setDual(r.method==="tan"&&!!r.config.columns.storage);
      choose(r.specimen_id!);setJitter(String(r.config.reversal_tolerance_c??""));
      setLeast(String(r.config.cycle_rule?.min_span_c??5));setTurn(String(r.config.cycle_rule?.reversal_threshold_c??1));setReport(r);
    });
  }
  const opened=useRef("");
  useEffect(()=>{
    if(initialId&&opened.current!==initialId){
      opened.current=initialId;open(initialId);consumed?.();
    }
  },[initialId]);
  function updateRegion(span:Span){
    setError("");setPeak(undefined);setBaseline(false);
    if(signal.multi){signal.change(span);return;}
    setRanges(pick==="region"?windows(span,onset||tangent,direction==="cooling"):{...ranges,[pick]:span});
  }

  if(!technique||!visible)return null;
  const results=report?[report,...compared.filter(x=>x.digest!==report.digest&&compatible(report,x))]:[];
  const stored=[...compared].some(x=>x.digest===report?.digest);
  const shown=[...compared,...(report&&!stored?[report]:[])];
  const view=report?{
    t:report.series[0].x,curves:report.series.filter((s,i,all)=>s.role==="signal"&&all.findIndex(v=>v.unit===s.unit)===i),scans:[]
  }:trace;
  const ready=!!trace&&!!dataset;
  const hasLog=onset||point||method==="plateau"||(method==="tan"&&dual);
  const repeats=(scan.repeats??[]).filter(r=>r>ranges.region[0]&&r<ranges.region[1]);
  const labels={region:"Analysis region",a:tangent?"Initial baseline":onset?"Glassy line":"Pre baseline",
    c:"Manual tangent",b:tangent?(method==="maxdtg"?"DTG window":"Loss line"):onset?"Transition line":"Post baseline"};
  const condition=(label:string,value:string,set:(v:string)=>void,unit:string,setUnit:(v:string)=>void,units:string[])=>
    <div className="th-condition"><label className="field">{label}<input type="number" step="any" min="0" aria-label={label}
      value={value} onChange={e=>set(e.target.value)}/></label>
      <select aria-label={label+" unit"} value={unit} onChange={e=>setUnit(e.target.value)}>
        {units.map(u=><option key={u}>{u}</option>)}</select></div>;
  const rateField=condition("Scan rate",rate,setRate,rateUnit,setRateUnit,["°C/min","K/min","°C/s","K/s"]);
  return <fieldset className="sr th-work" aria-label={technique+" workbook analysis"} disabled={busy}>
    <div className="sr-title"><h2>{tga?"Thermogravimetric analysis":dma?"Dynamic mechanical analysis":"Differential scanning calorimetry"}</h2>
      <label className="field">Workbook dataset<select aria-label="Thermal dataset" value={key} onChange={e=>focus(e.target.value)}>
        {datasets.map(s=><option key={s.key} value={s.key}>{s.title}</option>)}</select></label>
      <label className="field">Analysis<select aria-label="Thermal method" value={method} onChange={e=>start(e.target.value)}>
        {Object.entries(methods[technique]).map(([id,label])=><option value={id} key={id}>{label}</option>)}</select></label>
      <label className="field">Saved revisions<select aria-label="Saved thermal results" value={report?.analysis_id??""} onChange={e=>open(e.target.value)}>
        <option value="">{sampleId?"Open result…":"Choose a sample in Library"}</option>
        {saved.filter(item=>item.label.startsWith(technique+" ·")).map(s=><option value={s.id} key={s.id}>{s.label} · {s.specimen} · {s.id.slice(0,6)}</option>)}
      </select></label>
    </div>
    {error&&<p role="alert" className="warning">{error}</p>}
    {!d?<p>Open a workbook dataset or choose a saved sample in Library.</p>:<div className="th-layout">
      <section>
      {!report?<div className="th-panel">
        <h3>Signals</h3>
        {method==="tan"&&<label className="th-check"><input type="checkbox" checked={dual} onChange={e=>setDual(e.target.checked)}/>Show E′ on a separate axis</label>}
        {tga&&!massQ&&<label className="field">Recorded mass
          <select aria-label="Recorded quantity" value={basis} onChange={e=>setBasis(+e.target.value)}>
            {quantities.mass.map((q,i)=><option key={q} value={i}>{q}</option>)}
          </select></label>}
        {!tga&&!dma&&!heat&&<label className="field">Recorded heat flow<select aria-label="Heat flow basis" value={normalized?"specific":"total"} onChange={e=>setNormalized(e.target.value==="specific")}>
          <option value="total">Total · W or mW</option><option value="specific">Mass-normalized · W/g or equivalent</option>
        </select></label>}
        {fields.map(name=>{
          const title=name==="mass"?(massQ||quantities.mass[basis]):
            quantities[name][name==="heat"&&(specific||(!heat&&normalized))?1:0];
          return <label className="field" key={name}>{title}<select aria-label={"Map "+name} value={columns[name]} onChange={e=>assign(name,e.target.value)}>
            <option value="">Select column…</option>
            {d.columns.map((c,i)=><option key={c.key} value={c.key}
              disabled={!!c.quantity.trim()&&!quantities[name].some(q=>q.toLowerCase()===c.quantity.trim().toLowerCase())}>
              {columnTitle(d,i)}{!c.quantity.trim()?" · assign":""}</option>)}
          </select></label>;
        })}
        <p className="hint">Selecting an unassigned column sets its workbook quantity. Check units in the sheet. <button className="link-button" onClick={()=>edit(d.key)}>Edit sheet</button></p>
        {cycles&&trace&&<div role="group" aria-label="Passes"><p className="hint">{trace.cycles?.length?"Passes to compare. Check the proposed names.":`No heating or cooling pass of at least ${least} °C was found.`}</p>
          {trace.cycles?.map((p,i)=><label className="th-check" key={i}><input type="checkbox" checked={passes.includes(i)}
            onChange={e=>{confirm(false);setPasses(e.target.checked?[...passes,i]:passes.filter(v=>v!==i));}}/>{p.label} · rows {p.first}–{p.last}</label>)}
          {!!trace.cycles?.length&&<label className="th-check"><input type="checkbox" checked={confirmed}
            onChange={e=>confirm(e.target.checked)}/>I checked these passes against the instrument method</label>}</div>}
        {cycles&&<details open={!!rule||undefined}><summary>Pass rule</summary>
          <label className="field">Minimum span (°C)<input type="number" step="any" min="0.01" aria-label="Minimum pass span" value={least} onChange={e=>setLeast(e.target.value)}/></label>
          <label className="field">Reversal (°C)<input type="number" step="any" min="0.01" aria-label="Pass reversal" value={turn} onChange={e=>setTurn(e.target.value)}/></label>
          <p className="hint">Heuristics that only propose and name passes. Defaults are 5 °C and 1 °C. The values used are saved.</p></details>}
        {!cycles&&trace&&trace.scans.length>1&&<label className="field">Scan · choose one pass<select aria-label="Scan segment" value={scanIndex}
          onChange={e=>{selectScan(+e.target.value);resetScan(trace.scans[+e.target.value]);}}>
          {trace.scans.map((s,i)=><option key={i} value={i}>{i+1} · {s.label??s.direction} · rows {s.first}–{s.last}</option>)}
        </select></label>}
        {tga?<>
          {trace&&<p className="hint">Temperature · {direction}</p>}
          {signal.options(massQ,condition("Reference mass",mass,setMass,massUnit,setMassUnit,["mg","g","µg"]))}
        </>:!cycles&&<label className="field">Direction<select aria-label="Scan direction" value={direction} onChange={e=>setDirection(e.target.value)}>
          <option value="heating">Heating</option><option value="cooling">Cooling</option></select></label>}
        {point&&<label className="field">Target temperature (°C)<input type="number" step="any" value={target} onChange={e=>setTarget(e.target.value)}/></label>}
        {!tga&&!dma&&<>
          <label className="field">Endothermic direction<select aria-label="Endotherm" value={sign} onChange={e=>setSign(e.target.value)}>
            <option value="">{step&&!energy?"Optional for midpoint":cycles?"Optional" :"Choose convention…"}</option><option value="endo-up">Endotherm up</option><option value="endo-down">Endotherm down</option></select></label>
          {step&&<label className="th-check"><input type="checkbox" checked={transition} onChange={e=>{setTransition(e.target.checked);setPick(e.target.checked?"c":"region");}}/>Onset and endset · manual tangent</label>}
          {step&&<label className="th-check"><input type="checkbox" checked={steep} onChange={e=>setSteep(e.target.checked)}/>Onset and endset · inflection tangent</label>}
          {step&&steep&&<label className="field">Inflection window · full width (°C)<input type="number" step="any" min="0" max="10" aria-label="Inflection window"
            value={steepWidth} onChange={e=>setSteepWidth(e.target.value)}/><small>Local quadratic slope. Suggested 1 °C, compared at 0.5, 1 and 2 °C.</small></label>}
          {!step&&!cycles&&<label className="th-check"><input type="checkbox" checked={baseline} onChange={e=>setBaseline(e.target.checked)}/>Use straight baseline through selected endpoints</label>}
          {!cycles&&<label className="th-check"><input type="checkbox" checked={energy} onChange={e=>setEnergy(e.target.checked)}/>{step?"Calculate apparent ΔCp":"Calculate window ΔH"} · constant rate</label>}
          {energy&&!cycles&&rateField}
          {(energy&&!cycles||perGram)&&!specific&&condition("Sample mass",mass,setMass,massUnit,setMassUnit,["mg","g","µg"])}
          {!specific&&<details open={perGram||undefined}><summary>Analysis settings</summary><label className="th-check"><input type="checkbox" checked={perGram}
            onChange={e=>setPerGram(e.target.checked)}/>Plot total heat flow per gram · W/g</label></details>}
        </>}
        {!tga&&!energy&&!cycles&&<details><summary>Optional experimental conditions</summary>{rateField}
          {dma&&<label className="field">Frequency (Hz)<input type="number" step="any" value={frequency} onChange={e=>setFrequency(e.target.value)}/></label>}
        </details>}
        {dma&&trace&&<details open={!!jitter||trace.scans.length>6||undefined}><summary>Advanced · temperature reversals</summary>
          <label className="field">Accept temperature reversals below (°C)
          <input type="number" step="any" min="0.001" max="5" aria-label="Reversal tolerance" placeholder="Strict" value={jitter} onChange={e=>setJitter(e.target.value)}/>
          <small>{!jitter&&trace.scans.length>1?`Small reversals may split this data: ${trace.scans.length} passes. `:""}Empty means strict. From 0.001 to 5 °C. Every observation is kept in recorded order and the tolerance is saved.</small></label></details>}
        {!cycles&&scan.start&&<p className="hint">Starts at row {scan.start}, after repeated temperatures while the scan settles.</p>}
        {signal.masks&&!!repeats.length&&!signal.excluded?.length&&<p className="warning">Temperature repeats or falls at {repeats.length} row(s) in the selection.{" "}
          <button className="link-button" onClick={()=>signal.exclude(repeats)}>Exclude {repeats.length===1?"row "+repeats[0]:"these rows"}</button></p>}
        <button className="primary" disabled={!ready||busy||cycles&&(chosen.length<2||!confirmed)} onClick={analyze}>Analyze</button>
      </div>:<div className="th-panel">
        <h3>{report.analysis_id?"Saved result · "+report.analysis_id.slice(0,8):"Analysis result"} <StatusLabel status={report.analysis_id?"current":"draft"}/></h3>
        <p className="hint">{report.method==="cycles"?"Acquisition order":report.config.direction} · rows {report.config.first}–{report.config.last}{report.peak_row?" · peak row "+report.peak_row:""}</p>
        {tga&&<p>{report.label} · {report.config.gas}</p>}
        {report.config.sign&&<p>{report.config.sign==="endo-up"?"Endotherm up":"Endotherm down"}
          {report.config.rate&&" · "+report.config.rate.value+" "+report.config.rate.unit}
          {report.config.mass&&" · "+report.config.mass.value+" "+report.config.mass.unit}</p>}
        {report.metrics.map(m=><div className="th-value" key={m.name}><span>{m.name}</span><b>{fmt(m.value,6)} {m.unit==="1"?"":m.unit}</b></div>)}
        {report.sensitivity&&<SensitivityTable check={report.sensitivity}/>}
        <p>{report.definition}</p>
        {report.warnings.map(w=><p key={w} className="sr-warn">{w}</p>)}
        <details><summary>Source, conditions and conversions</summary>
          <pre>{JSON.stringify({dataset:report.dataset_id??report.workbook_id,parent:report.parent_id,sha256:report.dataset_sha256,
            conversions:report.conversions,conditions:report.conditions,selection:report.config},null,2)}</pre>
        </details>
        <div className="sr-line"><button className="subtle" onClick={()=>{restore.current=report.config;setReport(null);}}>Adjust region</button>
          <button className="link-button" onClick={()=>download(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}),technique+"-result.json")}>Result JSON</button></div>
        {!report.analysis_id&&<div className="th-save">
          {sampleId?<><label className="field">Specimen<select value={specimen} aria-label="Thermal specimen" onChange={e=>choose(e.target.value)}>
            <option value="">Create new specimen</option>{specimens.map(s=><option key={s.specimen_id} value={s.specimen_id}>{s.label}</option>)}
          </select></label>
          {!specimen&&<label className="field">New specimen label<input maxLength={200} value={newLabel} onChange={e=>setLabel(e.target.value)}/></label>}
          <button className="primary" disabled={busy||(!specimen&&!newLabel.trim())} onClick={save}>Save result</button></>:
          <button className="primary" onClick={chooseLibrary}>Choose library destination</button>}
        </div>}
      </div>}
      </section>
      <section>
        {view?<><div className="th-regions">
          {report?<strong>{report.title}</strong>:signal.multi?signal.controls(scan):(cycles?[]:pair?(step&&transition?["region","a","b","c"] as const:["region","a","b"] as const):["region"] as const).map(k=>
            <button key={k} className="subtle" aria-pressed={pick===k} onClick={()=>setPick(k)}>{labels[k]} · {ranges[k].join("–")}</button>)}
          {hasLog&&<label className="th-check"><input type="checkbox" checked={log} onChange={e=>setLog(e.target.checked)}/>Log E′</label>}
          {!report&&!cycles&&<button className="link-button" onClick={()=>resetScan(scan)}>Reset region</button>}
        </div>
        {!report&&!cycles&&<p className="hint">Drag across the curve, or click a dashed boundary and then drag it.{pair?" Check each line window.":""}
          {signal.steps?" Select steps in acquisition order.":""}
          {refPick?" Click the reference mass.":point||method==="mass"?" Click a measured point.":isPeak?" Click a point to check a candidate peak.":""}
          {peak!=null&&<button className="link-button" onClick={()=>setPeak(undefined)}>Clear pick · row {peak}</button>}</p>}
        {!report&&view.t.includes(null)&&<p className="warning">Missing or invalid temperatures break the scan. Check the original sheet and the selected rows.</p>}
        <ThermalPlot view={view} passes={!report&&cycles?chosen:undefined} excluded={signal.excluded}
          scan={report?report.config:scan} span={(signal.multi&&signal.span)||ranges[pick]} region={ranges.region} baseline={baseline}
          windows={signal.multi?signal.anchors:pair?[ranges.region,ranges.a,ranges.b,...(step&&transition?[ranges.c]:[])]:[]}
          pick={point||isPeak||refPick||method==="mass"?r=>{
            if(refPick)signal.setRow(r);
            else if(point)setTarget(String(view.t[r-1]));
            else setPeak(r);
            setError("");
          }:undefined}
          target={point&&target?+target:peak!=null?view.t[peak-1]??undefined:undefined} change={updateRegion} reports={results} log={log&&hasLog}/>
        {report&&<div className="sr-actions"><SendToStudio capture={()=>thermalTransfer(results,log&&hasLog)}/>
          <button className="subtle" disabled={stored||compared.length>=5} onClick={()=>compare([...compared,report])}>{stored?"Pinned":"Pin for comparison"}</button></div>}
        </>:<p className="th-placeholder">{dataset?"Choose the signal columns to display the scan.":"Check the sheet size and number of columns."}</p>}
        {!!compared.length&&<div className="th-compare">
          <h3>Comparison</h3><p className="hint">Choose another dataset and analyze the same method to overlay. Compare conditions before interpreting differences.</p>
          {shown.map(r=><div className="sr-line" key={r.digest}>
            <strong>{r.title}</strong>
            <span>{r.label??methods[technique][r.method]}{r.method==="cycles"?"":" · "+r.config.direction} · {fmt(r.series[0].x[0])} → {fmt(r.series.filter(s=>s.role==="signal").at(-1)!.x.at(-1)!)} °C{r.config.gas&&" · "+r.config.gas}
              {r.config.frequency_hz&&" · "+r.config.frequency_hz+" Hz"}
              {r.config.rate&&" · "+r.config.rate.value+" "+r.config.rate.unit}</span>
            {report&&!compatible(report,r)&&<span>Separate axes or methods · hidden</span>}
            {compared.includes(r)&&<button className="link-button" onClick={()=>compare(compared.filter(v=>v!==r))}>Unpin</button>}
          </div>)}
          <ComparisonTable reports={shown}/>
        </div>}
      </section>
    </div>}
    {busy&&<p role="status">Working…</p>}
  </fieldset>;
}
