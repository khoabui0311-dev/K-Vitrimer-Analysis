import {useContext,useEffect,useMemo,useRef,useState} from "react";
import {WorkbookReturns} from "./workbookReturns";
import StatusLabel from "./StatusLabel";
import {api,errorMessage} from "./api";
import {columnTitle,fmt} from "./relaxationSeries";
import {contractDataset,setColumn,type ContractDataset,type WbDataset} from "./workbookModel";
import {SendToStudio} from "./figureTransfer";
import {download} from "./RelaxationResults";
import {FtirPlot,type Spectrum} from "./FtirPlot";
import {COLORS,MAX_SPECTRA,complete,emptyBand,ftirTransfer,resultCsv,resultRows,sameSignal,setPart,setPeak,settings,snapPair,
  type Band,type Change,type FtirReport,type Pair,type Part} from "./ftirBands";

const ROOT="/v2/numeric";
const WAVE=["wavenumber"], SIGNAL=["absorbance","transmittance","arbitrary intensity"];
// What the user may declare for a column without a quantity. Nothing is guessed from names or values.
const RECORDED:[string,string,string][]=[["Absorbance","AU","Absorbance (AU)"],["Transmittance","%","Transmittance (%)"],
  ["Transmittance","fraction","Transmittance (fraction, 0–1)"],["Arbitrary intensity","a.u.","Arbitrary intensity (a.u.)"]];
type Props={visible:boolean;datasets:WbDataset[];active:string;sampleId?:string;initialId?:string;consumed?:()=>void;
  setBusy:(v:boolean,failure?:string)=>void;chooseLibrary:()=>void;updateSheet:(d:WbDataset)=>void;
  saveSheet:(d:WbDataset)=>Promise<string>;loadSheets:(ids:string[])=>Promise<WbDataset[]>;edit:(key:string)=>void};
type Traced={x:(number|null)[];y:(number|null)[];signal:string;title:string;unit:string;missing:number;missing_rows:number[]};
type Columns={wave:string;signal:string};
// sheet is the state the numbers were calculated from.
type Result={key:string;sheet:WbDataset;report:FtirReport};
type LibraryItem={id:string;label:string;specimen:string;technique:string};
type Specimen={specimen_id:string;label:string};
const kindOf=(d:WbDataset,c:Columns)=>d.columns.find(x=>x.key===c.signal)?.quantity.trim().toLowerCase()??"";
const blank:Pair=["",""];

export default function WorkbookFtir({visible,datasets,active,sampleId,initialId,consumed,setBusy,chooseLibrary,updateSheet,saveSheet,loadSheets,edit}:Props){
  const [chosen,choose]=useState<string[]>([]);
  const [focusKey,setFocus]=useState("");
  const [picked,setPicked]=useState<Record<string,Partial<Columns>>>({});
  const [traces,setTraces]=useState<Record<string,Traced|string>>({});
  const [convert,setConvert]=useState("");
  const [polarity,setPolarity]=useState("");
  const [bands,setBands]=useState<Band[]>([]);
  const [index,setIndex]=useState(0);
  const [part,setMode]=useState<Part>("band");
  const [range,setRange]=useState<Pair>(blank);
  const [reference,setReference]=useState<number>();
  const [normalize,setNormalize]=useState("");
  const [tolerance,setTolerance]=useState("1e-9");
  const [offset,setOffset]=useState("0"), [reverse,setReverse]=useState(true);
  const [results,setResults]=useState<Result[]>([]);
  const [failed,setFailed]=useState<Record<string,string>>({});
  const [changes,setChanges]=useState<Change[]>([]), [compareError,setCompareError]=useState("");
  const [saved,setSaved]=useState<LibraryItem[]>([]), [specimens,setSpecimens]=useState<Specimen[]>([]);
  const [specimen,chooseSpecimen]=useState(""), [newLabel,setLabel]=useState(""), [reload,refresh]=useState(0);
  const [busy,working]=useState(false), [error,setError]=useState(""), [notice,setNotice]=useState("");
  const done=results.length>0;
  const returned=useContext(WorkbookReturns);

  const first=useRef(false);
  useEffect(()=>{
    if(!visible){first.current=false;return;}
    if(first.current)return;
    first.current=true;
    const open=chosen.filter(k=>datasets.some(d=>d.key===k));
    if(!results.length)choose(open.length?open:active?[active]:[]);
  },[visible]);
  const sheets=chosen.flatMap(k=>datasets.find(d=>d.key===k)??[]);
  const columnsOf=(d:WbDataset):Columns=>{
    const only=(names:string[])=>{const hits=d.columns.filter(c=>names.includes(c.quantity.trim().toLowerCase()));return hits.length===1?hits[0].key:"";};
    const p=picked[d.key]??{};
    const valid=(k?:string)=>k&&d.columns.some(c=>c.key===k)?k:undefined;
    return {wave:valid(p.wave)??only(WAVE),signal:valid(p.signal)??only(SIGNAL)};
  };
  // A conversion applies only to spectra recorded in the other form. Arbitrary intensity is never converted.
  const convertFor=(d:WbDataset,c:Columns)=>{
    const kind=kindOf(d,c);
    return convert==="absorbance"&&kind==="transmittance"||convert==="transmittance_percent"&&kind==="absorbance"?convert:"";
  };
  const contracts=useMemo(()=>new Map(sheets.map(d=>[d.key,contractDataset(d,undefined,"workbook")])),
    [sheets.map(d=>d.key+":"+d.rev).join()]);
  const request=JSON.stringify(sheets.map(d=>{const c=columnsOf(d);return [d.key,d.rev,c,convertFor(d,c),d.columns.map(x=>[x.quantity,x.unit])];}));
  useEffect(()=>{
    if(!visible||done)return;
    let live=true;
    void Promise.all(sheets.map(async d=>{
      const c=columnsOf(d), dataset=contracts.get(d.key);
      if(!c.wave||!c.signal||!SIGNAL.includes(kindOf(d,c)))return [d.key,"Assign the wavenumber and signal columns."] as const;
      if(!dataset)return [d.key,"Check the sheet size and number of columns."] as const;
      try{return [d.key,await api<Traced>(ROOT+"/ftir/trace","POST",{dataset,config:{method:"spectrum",columns:c,convert:convertFor(d,c)||null}})] as const;}
      catch(e){return [d.key,errorMessage(e)] as const;}
    })).then(all=>{if(live)setTraces(Object.fromEntries(all));});
    return ()=>{live=false;};
  },[request,visible,done]);
  useEffect(()=>{
    let live=true;
    setSaved([]);setSpecimens([]);
    if(!visible||!sampleId)return;
    Promise.all([api<LibraryItem[]>(ROOT+"/samples/"+sampleId+"/thermal"),api<{specimens:Specimen[]}>("/v2/samples/"+sampleId+"/profile")])
      .then(([items,profile])=>{if(live){setSaved(items.filter(i=>i.technique==="FTIR"));setSpecimens(profile.specimens);}})
      .catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[visible,sampleId,reload,returned]);
  useEffect(()=>{chooseSpecimen("");setLabel("");},[sampleId]);

  const color=(key:string)=>COLORS[Math.max(0,datasets.findIndex(d=>d.key===key))%COLORS.length];
  const colors=useMemo(()=>{
    // Workbook order gives each sheet its colour. Two shown spectra never share one.
    const used=new Set<string>(), map=new Map<string,string>();
    for(const key of [...chosen,...results.map(r=>r.key)]){
      if(map.has(key))continue;
      let c=color(key);
      if(used.has(c))c=COLORS.find(v=>!used.has(v))??c;
      used.add(c);map.set(key,c);
    }
    return map;
  },[chosen.join(),results.map(r=>r.key).join(),datasets.map(d=>d.key).join()]);
  const ready=sheets.flatMap(d=>{const t=traces[d.key];return t&&typeof t!=="string"&&t.x.some((v,i)=>v!=null&&t.y[i]!=null)?[{d,t}]:[];});
  const focus=ready.find(r=>r.d.key===focusKey)??ready[0];
  const spectra:Spectrum[]=ready.filter(r=>r.t.unit===focus?.t.unit).map(({d,t})=>({key:d.key,title:d.title,color:colors.get(d.key)!,x:t.x,y:t.y,name:t.title,unit:t.unit}));
  const otherUnit=ready.filter(r=>r.t.unit!==focus?.t.unit);
  const arbitrary=focus?.t.signal==="arbitrary", absorbance=focus?.t.signal==="absorbance";
  const step=Number.isFinite(+offset)&&offset.trim()?+offset:0;
  const shown=results.filter(r=>sameSignal(results[0].report,r.report));
  const kinds=new Set(ready.map(r=>kindOf(r.d,columnsOf(r.d))));

  async function run(task:()=>Promise<void>){
    working(true);setBusy(true);setError("");setNotice("");
    try{await task();}catch(e){setError(errorMessage(e));setBusy(false,errorMessage(e));}
    finally{working(false);setBusy(false);}
  }
  const attempt=(task:()=>void)=>{setError("");try{task();}catch(e){setError(errorMessage(e));}};
  const change=(i:number,b:Band)=>setBands(bands.map((old,j)=>j===i?b:old));
  function select(a:number,b:number){
    if(!focus)return;
    attempt(()=>{
      if(part==="range"){setRange(snapPair(focus.t.x,a,b,3));return;}
      if(part!=="band"&&part!=="anchors")return;
      const pair=snapPair(focus.t.x,a,b,part==="band"?3:2);
      if(bands[index])change(index,setPart(bands[index],part,pair));
      else{setBands([...bands,setPart(emptyBand(),part,pair)]);setIndex(bands.length);}
    });
  }
  function peakAt(x:number){
    if(!focus)return;
    attempt(()=>{
      const inside=bands.findIndex(b=>complete(b.band)&&Math.min(+b.band[0],+b.band[1])<=x&&x<=Math.max(+b.band[0],+b.band[1]));
      if(inside>=0){change(inside,setPeak(focus.t.x,bands[inside],x));setIndex(inside);return;}
      if(bands.length>=12)throw Error("One analysis holds up to twelve bands.");
      const open=bands.findIndex(b=>!complete(b.band)), next=setPeak(focus.t.x,bands[open]??emptyBand(),x);
      if(open>=0){change(open,next);setIndex(open);}else{setBands([...bands,next]);setIndex(bands.length);}
    });
  }
  function removeBand(i:number){
    setBands(bands.filter((_,j)=>j!==i));setIndex(Math.max(0,index>=i?index-1:index));
    setReference(reference===i+1?undefined:reference&&reference>i+1?reference-1:reference);
  }
  function assign(d:WbDataset,field:keyof Columns,key:string){
    setPicked({...picked,[d.key]:{...picked[d.key],[field]:key}});
    const i=d.columns.findIndex(c=>c.key===key);
    if(field==="wave"&&i>=0&&!d.columns[i].quantity.trim())updateSheet(setColumn(d,i,{quantity:"Wavenumber"}));
  }
  const declare=(d:WbDataset,key:string,patch:{quantity?:string;unit:string})=>updateSheet(setColumn(d,d.columns.findIndex(c=>c.key===key),patch));

  async function compareAll(list:Result[]){
    setChanges([]);setCompareError("");
    if(list.length<2)return;
    try{setChanges((await api<{changes:Change[]}>(ROOT+"/ftir/compare","POST",{before:list[0].report.construction,after:list.slice(1).map(r=>r.report.construction)})).changes);}
    catch(e){setCompareError(errorMessage(e));}
  }
  function analyze(){
    void run(async()=>{
      const next:Result[]=[], errors:Record<string,string>={};
      if(!ready.length)throw Error("Select at least one spectrum with assigned columns.");
      if(offset.trim()&&!Number.isFinite(+offset))throw Error("Enter a finite display offset.");
      const configs=ready.map(({d})=>{
        const c=columnsOf(d);
        return {d,config:settings(c,bands,{convert:convertFor(d,c),range,polarity:kindOf(d,c)==="arbitrary intensity"?polarity:"",reference,normalize,tolerance})};
      });
      for(const {d,config} of configs){
        const source=d.saved&&!d.dirty?d.saved:null;
        try{
          const dataset=source?(await api<{dataset:ContractDataset}>(ROOT+"/datasets/"+source.id)).dataset:contracts.get(d.key);
          const r=await api<FtirReport>(ROOT+"/ftir/analyze","POST",{dataset,config});
          next.push({key:d.key,sheet:d,report:{...r,title:d.title,dataset_id:source?.id}});
        }catch(e){errors[d.key]=errorMessage(e);}
      }
      setFailed(errors);setResults(next);
      // A failed first spectrum must not silently hand its reference role to the next one.
      if(errors[ready[0].d.key]){setChanges([]);setCompareError(next.length>1?`“${ready[0].d.title}” is the first spectrum and has no result, so no changes are shown.`:"");}
      else await compareAll(next);
      // Another tool may be opened by the time this ends. It then says which spectra have no result.
      if(Object.keys(errors).length)setBusy(false,Object.entries(errors).map(([k,text])=>`“${ready.find(r=>r.d.key===k)?.d.title}”: ${text}`).join(" "));
    });
  }
  function save(which:Result[]){
    if(!sampleId){chooseLibrary();setError("Choose or create a project and sample in Library.");return;}
    void run(async()=>{
      let id=specimen, list=results;
      if(!id&&!newLabel.trim())throw Error("Choose a specimen or enter a new specimen label.");
      for(const item of which){
        const d=datasets.find(x=>x.key===item.key);
        if(!d)throw Error("Reopen the workbook sheet before saving.");
        if(d.saved&&!d.dirty&&d.saved.sampleId!==sampleId)throw Error(`“${d.title}” belongs to another sample. Select its project and sample.`);
      }
      if(!id){
        id=(await api<{id:string}>("/v2/samples/"+sampleId+"/specimens","POST",{label:newLabel.trim()})).id;
        chooseSpecimen(id);setLabel("");
      }
      try{
        for(const item of which){
          const datasetId=await saveSheet(datasets.find(x=>x.key===item.key)!);
          const r=await api<FtirReport>(ROOT+"/datasets/"+datasetId+"/thermal","POST",{specimen_id:id,digest:item.report.digest,config:item.report.config});
          list=list.map(x=>x===item?{...x,report:r}:x);
        }
      }finally{setResults(list);refresh(n=>n+1);}
      setNotice(`Saved ${which.length} revision${which.length>1?"s":""}. A saved revision is never changed.`);
    });
  }
  function open(id:string){
    if(!id)return;
    void run(async()=>{
      if(results.some(r=>r.report.analysis_id===id))return;
      if(results.length>=MAX_SPECTRA)throw Error("Show up to eight spectra.");
      const r=await api<FtirReport>(ROOT+"/thermal/revisions/"+id);
      const [sheet]=await loadSheets([r.dataset_id!]);
      const c=r.config, next=[...results,{key:sheet.key,sheet,report:r}];
      setPicked(p=>({...p,[sheet.key]:c.columns}));
      if(!results.length){
        setBands(c.bands.map(b=>({name:b.name??"",anchors:b.anchors,band:b.band,peak:b.peak})));setIndex(0);
        setRange(c.range??blank);setReference(c.reference);setNormalize(c.normalize??"");setConvert(c.convert??"");
        setPolarity(c.polarity??"");setTolerance(c.tolerance);setFailed({});
        choose([sheet.key]);chooseSpecimen(r.specimen_id??"");
      }else choose(old=>old.includes(sheet.key)?old:[...old,sheet.key]);
      setFocus(sheet.key);setResults(next);await compareAll(next);
    });
  }
  const opened=useRef("");
  useEffect(()=>{if(initialId&&opened.current!==initialId){opened.current=initialId;open(initialId);consumed?.();}},[initialId]);
  function back(){setResults([]);setChanges([]);setCompareError("");setFailed({});setNotice("");setError("");}

  if(!visible)return null;
  const rows=resultRows(shown.map(r=>r.report),shown.length===results.length?changes:[]);
  const unsaved=results.filter(r=>!r.report.analysis_id);
  // A new title or column name changes no value. Cells, quantities and units do.
  const meaning=(d:WbDataset)=>JSON.stringify(d.columns.map(c=>[c.key,c.quantity,c.unit]));
  const edited=(r:Result)=>datasets.some(d=>d.key===r.key&&d.rev!==r.sheet.rev&&(d.cells!==r.sheet.cells||meaning(d)!==meaning(r.sheet)));
  const band=bands[index];
  const pairField=(label:string,pair:Pair,set:(p:Pair)=>void)=><div className="ft-pair"><span>{label}</span>
    {([0,1] as const).map(k=><input key={k} inputMode="decimal" aria-label={label+(k?" to":" from")} value={pair[k]} placeholder={k?"to":"from"}
      onChange={e=>set(k?[pair[0],e.target.value]:[e.target.value,pair[1]])}/>)}</div>;
  const modes:[Part,string][]=[["band","Integration limits"],["anchors","Baseline anchors"],["peak","Pick peak"],["range","Spectrum range"],["zoom","Zoom"]];

  const failures=Object.entries(failed).map(([k,text])=><p className="warning" role="alert" key={k}>{datasets.find(d=>d.key===k)?.title}: {text}</p>);
  return <fieldset className="sr th-work ft-work" aria-label="FTIR workbook analysis" disabled={busy}>
    <div className="sr-title"><h2>FTIR spectra</h2>
      <label className="field">{done?"Add saved result":"Saved results"}<select aria-label="Saved FTIR results" value="" onChange={e=>open(e.target.value)}>
        <option value="">{sampleId?(saved.length?"Open…":"None in this sample"):"Choose a sample in Library"}</option>
        {saved.map(s=><option value={s.id} key={s.id}>{s.label} · {s.specimen} · {s.id.slice(0,6)}</option>)}</select></label>
    </div>
    {error&&<p role="alert" className="warning">{error}</p>}
    {notice&&<p role="status" className="success">{notice}</p>}
    {!datasets.length&&!done?<p>Open one or more spectra as workbook datasets, or choose a saved sample in Library.</p>:<div className="th-layout">
      <section>{!done?<div className="th-panel">
        <h3>Spectra</h3>
        <p className="hint">The first selected spectrum is the reference for changes, for example before treatment.</p>
        {datasets.map(d=>{
          const at=chosen.indexOf(d.key), on=at>=0, c=columnsOf(d), t=traces[d.key];
          const signal=d.columns.find(x=>x.key===c.signal), wave=d.columns.find(x=>x.key===c.wave);
          return <div key={d.key} className="ft-spectrum">
            <label className="th-check"><input type="checkbox" checked={on} disabled={!on&&chosen.length>=MAX_SPECTRA} aria-label={"Use "+d.title}
              onChange={e=>choose(e.target.checked?[...chosen,d.key]:chosen.filter(k=>k!==d.key))}/>
              {on&&<i style={{background:colors.get(d.key)}}/>}<span>{d.title}</span>{at===0&&chosen.length>1&&<small>first</small>}</label>
            {on&&at>0&&<button type="button" className="link-button" onClick={()=>choose([d.key,...chosen.filter(k=>k!==d.key)])}>Make first</button>}
            {on&&<details open={typeof t==="string"||undefined}><summary>Columns and units</summary>
              <label className="field">Wavenumber<select aria-label={"Wavenumber column of "+d.title} value={c.wave} onChange={e=>assign(d,"wave",e.target.value)}>
                <option value="">Select column…</option>{d.columns.map((x,i)=><option key={x.key} value={x.key}
                  disabled={!!x.quantity.trim()&&!WAVE.includes(x.quantity.trim().toLowerCase())}>{columnTitle(d,i)}</option>)}</select></label>
              {wave&&!wave.unit.trim()&&<label className="field">Wavenumber unit<select aria-label={"Wavenumber unit of "+d.title} value="" onChange={e=>declare(d,c.wave,{unit:e.target.value})}>
                <option value="">Declare unit…</option><option>cm⁻¹</option><option>m⁻¹</option></select></label>}
              <label className="field">Signal<select aria-label={"Signal column of "+d.title} value={c.signal} onChange={e=>assign(d,"signal",e.target.value)}>
                <option value="">Select column…</option>{d.columns.map((x,i)=><option key={x.key} value={x.key}
                  disabled={!!x.quantity.trim()&&!SIGNAL.includes(x.quantity.trim().toLowerCase())}>{columnTitle(d,i)}</option>)}</select></label>
              {signal&&!SIGNAL.includes(signal.quantity.trim().toLowerCase())&&<label className="field">Recorded as<select aria-label={"Recorded signal of "+d.title} value=""
                onChange={e=>{const r=RECORDED[+e.target.value];if(r)declare(d,c.signal,{quantity:r[0],unit:signal.unit.trim()||r[1]});}}>
                <option value="">Declare signal…</option>{RECORDED.map((r,i)=><option key={i} value={i}>{r[2]}</option>)}</select></label>}
              {typeof t==="string"&&<p className="hint">{t}</p>}
              <button type="button" className="link-button" onClick={()=>edit(d.key)}>Edit sheet</button>
            </details>}
            {on&&t&&typeof t!=="string"&&t.missing>0&&<p className="warning">{t.missing} row(s) without a plottable value, first at row {t.missing_rows[0]}. Shown as gaps.</p>}
          </div>;
        })}
        {(kinds.has("transmittance")||kinds.has("absorbance"))&&<label className="field">Analyse as<select aria-label="Signal conversion" value={convert} onChange={e=>setConvert(e.target.value)}>
          <option value="">As recorded</option>
          <option value="absorbance">Absorbance · A = −log₁₀(%T/100)</option>
          <option value="transmittance_percent">Transmittance · %T = 100·10^(−A)</option></select></label>}
        {arbitrary&&<label className="field">Bands point<select aria-label="Band polarity" value={polarity} onChange={e=>setPolarity(e.target.value)}>
          <option value="">Declare…</option><option value="peak">Up (peaks)</option><option value="dip">Down (dips)</option></select></label>}
        <h3>Bands</h3>
        {!bands.length&&<p className="hint">Drag across a band on the graph, or use Pick peak and click it.</p>}
        <div className="th-regions" role="group" aria-label="Bands">
          {bands.map((b,i)=><button type="button" className="subtle" key={i} aria-pressed={i===index} onClick={()=>setIndex(i)}>
            B{i+1}{b.name?" "+b.name:""}{reference===i+1?" · ref":""}</button>)}
          {!!bands.length&&<button type="button" className="subtle" disabled={bands.length>=12} onClick={()=>{setBands([...bands,emptyBand()]);setIndex(bands.length);setMode("band");}}>+ Band</button>}
        </div>
        {band&&<>
          {pairField("Integration (cm⁻¹)",band.band,p=>change(index,{...band,band:p}))}
          {pairField("Baseline (cm⁻¹)",band.anchors,p=>change(index,{...band,anchors:p}))}
          {band.peak&&<p className="hint">Picked peak {band.peak} cm⁻¹ <button type="button" className="link-button" onClick={()=>change(index,{...band,peak:undefined})}>Clear</button></p>}
          <label className="field">Your label<input aria-label="Band label" maxLength={40} value={band.name} placeholder="Optional" onChange={e=>change(index,{...band,name:e.target.value})}/></label>
          <button type="button" className="link-button" onClick={()=>removeBand(index)}>Remove B{index+1}</button>
        </>}
        {bands.length>1&&<label className="field">Reference band<select aria-label="Reference band" value={reference??""} disabled={!absorbance}
          onChange={e=>{setReference(+e.target.value||undefined);if(!e.target.value)setNormalize("");}}>
          <option value="">None</option>{bands.map((b,i)=><option key={i} value={i+1}>B{i+1}{b.name?" "+b.name:""}</option>)}</select>
          {!absorbance&&<small>Ratios need absorbance. {arbitrary?"Arbitrary intensity has no ratio here.":"Choose Analyse as Absorbance."}</small>}</label>}
        {!!reference&&absorbance&&<label className="field">Plot normalized to<select aria-label="Normalization" value={normalize} onChange={e=>setNormalize(e.target.value)}>
          <option value="">Not normalized</option><option value="height">B{reference} height</option><option value="area">B{reference} area</option></select></label>}
        <details><summary>Analysis settings</summary>
          {pairField("Spectrum range (cm⁻¹)",range,setRange)}
          <label className="field">Relative tie tolerance<input aria-label="Tie tolerance" value={tolerance} onChange={e=>setTolerance(e.target.value)}/></label>
          <p className="hint">No smoothing. Limits use the nearest observed points of each spectrum. Gaps are not bridged.</p></details>
        <button className="primary" disabled={!ready.length||!bands.length} onClick={analyze}>Analyze {ready.length>1?ready.length+" spectra":""}</button>
        {failures}
      </div>:<div className="th-panel">
        <h3>Results</h3>
        {results.map(r=><div key={r.report.digest+r.key} className="ft-spectrum"><div className="th-check"><i style={{background:colors.get(r.key)}}/><span>{r.report.title}</span></div>
          <small><StatusLabel status={edited(r)?"stale":r.report.analysis_id?"current":"draft"}/> {r.report.analysis_id?"Saved · "+r.report.analysis_id.slice(0,8):"Not saved"}
            {results.length>1&&<> · <button type="button" className="link-button" onClick={()=>{const next=results.filter(x=>x!==r);setResults(next);void compareAll(next);}}>Hide</button></>}</small>
          {edited(r)&&<p className="warning">The sheet was edited after this result. The numbers belong to the earlier values. Choose Edit selections and analyze again.</p>}</div>)}
        {failures}
        {!!unsaved.length&&<div className="th-save">
          <label className="field">Specimen<select aria-label="FTIR specimen" value={specimen} onChange={e=>chooseSpecimen(e.target.value)}>
            <option value="">New specimen…</option>{specimens.map(s=><option value={s.specimen_id} key={s.specimen_id}>{s.label}</option>)}</select></label>
          {!specimen&&<input aria-label="New FTIR specimen" placeholder="New specimen label" value={newLabel} onChange={e=>setLabel(e.target.value)}/>}
          <button className="primary" onClick={()=>save(unsaved)}>Save {unsaved.length>1?unsaved.length+" revisions":"revision"}</button>
          {unsaved.length>1&&unsaved.map(r=><button type="button" className="link-button" key={r.key} onClick={()=>save([r])}>Save only {r.report.title}</button>)}</div>}
        {[...new Set(results.flatMap(r=>r.report.warnings.map(w=>(results.length>1?r.report.title+": ":"")+w)))].map(w=><p className="sr-warn" key={w}>{w}</p>)}
        <p className="hint">{results[0].report.definition}</p>
        <details><summary>Method and conditions</summary><pre>{JSON.stringify(results.map(r=>({spectrum:r.report.title,conditions:r.report.conditions,settings:r.report.config,digest:r.report.digest})),null,2)}</pre></details>
        <button className="subtle" onClick={back}>Edit selections</button>
      </div>}</section>
      <section>
        <div className="th-regions ft-tools">
          {!done&&<>{focus&&spectra.length>1&&<label className="field">Select on<select aria-label="Active spectrum" value={focus.d.key} onChange={e=>setFocus(e.target.value)}>
            {spectra.map(s=><option key={s.key} value={s.key}>{s.title}</option>)}</select></label>}
            {modes.map(([id,text])=><button type="button" key={id} className="subtle" aria-pressed={part===id} onClick={()=>setMode(id)}>{text}</button>)}</>}
          <label className="field ft-offset">Display offset<input type="number" step="any" aria-label="Display offset" value={offset} onChange={e=>setOffset(e.target.value)}/></label>
          <label className="th-check"><input type="checkbox" checked={reverse} onChange={e=>setReverse(e.target.checked)}/>High → low cm⁻¹</label>
        </div>
        {!done&&!!otherUnit.length&&<p className="warning">Not drawn, different signal: {otherUnit.map(r=>r.d.title).join(", ")}. Choose one form under Analyse as.</p>}
        {done&&shown.length<results.length&&<p className="warning">Not drawn, different signal or normalization: {results.filter(r=>!shown.includes(r)).map(r=>r.report.title).join(", ")}.</p>}
        {done||spectra.length?<FtirPlot spectra={spectra} focus={focus?.d.key} reports={shown.map(r=>r.report)} reportColors={shown.map(r=>colors.get(r.key)!)}
          step={step} reverse={reverse} bands={bands} index={index} reference={reference} range={range} part={part}
          onRange={select} onPeak={peakAt} onEdit={(which,pair)=>focus&&band&&attempt(()=>change(index,setPart(band,which,snapPair(focus.t.x,pair[0],pair[1],which==="band"?3:2))))}/>
          :<p className="th-placeholder">Select a spectrum and assign its columns to display it.</p>}
        {!done&&!!spectra.length&&<p className="hint">{part==="peak"?"Click a peak. Without limits it proposes ±20 cm⁻¹; adjust them.":part==="zoom"?"Drag to zoom. Double-click to reset.":
          `Drag to set the ${part==="band"?"integration limits":part==="anchors"?"baseline anchors":"spectrum range"}. To move a baseline anchor line or the band, click it once and drag it.`}</p>}
        {done&&<>
          <div className="sr-line"><SendToStudio capture={()=>ftirTransfer(shown.map(r=>r.report),step,reverse,shown.map(r=>colors.get(r.key)!))}/>
            <button type="button" className="link-button" onClick={()=>download(new Blob([resultCsv(shown.map(r=>r.report),changes)],{type:"text/csv"}),"FTIR-results.csv")}>Results CSV</button>
            <button type="button" className="link-button" onClick={()=>download(new Blob([JSON.stringify(shown.map(r=>r.report),null,2)],{type:"application/json"}),"FTIR-results.json")}>Results JSON</button></div>
          {compareError&&<p className="warning" role="alert">Comparison unavailable. {compareError}</p>}
          <div className="th-table"><table aria-label="FTIR results"><thead><tr><th>Result</th>{shown.map((r,j)=><th key={r.key+r.report.digest}><i style={{background:colors.get(r.key)}}/>{r.report.title}
            {j>0&&!!changes.length&&<small> · change vs first</small>}</th>)}</tr></thead>
            <tbody>{rows.map(q=><tr key={q.label}><th scope="row">{q.label}{q.unit&&<small> ({q.unit})</small>}</th>{q.cells.map((c,j)=><td key={j}>{fmt(c.value,q.digits)}
              {c.change!=null&&<small title={c.note}> · {c.change>0?"+":""}{fmt(c.change,3)}{c.percent!=null?` (${c.percent>0?"+":""}${fmt(c.percent,3)} %)`:""}{c.note?" *":""}</small>}</td>)}</tr>)}</tbody></table></div>
          {rows.some(q=>q.cells.some(c=>c.note))&&<p className="hint">* Within one sampling step.</p>}
          {!!changes.length&&<p className="hint">Heights and areas compare amounts only at equal film thickness and contact. Band ratios reduce this dependence.</p>}
        </>}
      </section>
    </div>}
    {busy&&<p role="status">Working…</p>}
  </fieldset>;
}
