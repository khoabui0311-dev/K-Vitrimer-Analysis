import {ExploratoryChoice,unqualifiedReason,unqualifiedRuns} from "./Qualification";
import {useContext, useEffect, useMemo, useState} from "react";
import {WorkbookReturns} from "./workbookReturns";
import StatusLabel from "./StatusLabel";
import {api, apiBlob, errorMessage} from "./api";
import {newKey, type WbDataset} from "./workbookModel";
import {columnTitle, fitRequest, fmt, fromFit, initialPrep, LEGACY, MEANS, modelLabel, models, multi,
  prepare, type Fit, type Mapping, type Method, type Prep} from "./relaxationSeries";
import {Overlay, RegionChart} from "./RelaxationCharts";
import {download, FitDetail, KineticResult, type Regression} from "./RelaxationResults";

const ROOT = "/v2/numeric";
const steps = ["Prepare", "Fit & Overlay", "Kinetics"];
type Stored = {run_id:string; model:string; mapping:Mapping; tau_s:number};
type Analysis = {id:string; name:string; model:string; count:number};
type Entry = {rev:number; prep:Prep; fit?:Fit; request?:ReturnType<typeof fitRequest>["mapping"]; token?:string};
type Props = {
  datasets:WbDataset[]; visible:boolean; active:string; sampleId:string;
  updateSheet:(d:WbDataset)=>void; edit:(key:string)=>void; setBusy:(v:boolean,failure?:string)=>void; chooseLibrary:()=>void;
  saveSheet:(d:WbDataset,token:string)=>Promise<string>; loadSheets:(ids:string[])=>Promise<WbDataset[]>;
};
const asEntry = (d:WbDataset,fit:Fit):Entry => ({rev:d.rev,prep:fromFit(fit),fit});
const defaultMethod:Method = {model:"Single_KWW",component:"characteristic",plateau_mode:"Zero",fixed:""};

export default function WorkbookRelaxation({datasets, visible, active, sampleId, edit, updateSheet, saveSheet, loadSheets, setBusy, chooseLibrary}:Props) {
  const returned = useContext(WorkbookReturns);
  const [step,setStep] = useState(0);
  const [entries,setEntries] = useState<Record<string,Entry>>({});
  const [selected,setSelected] = useState<string[]|null>(null);
  const [focus,setFocus] = useState("");
  useEffect(()=>{ if(!visible) setFocus(active); },[visible,active]);
  const [normalized,setNormalized] = useState(false);
  const [method,setMethod] = useState(defaultMethod);
  const [model,setModel] = useState("Arrhenius");
  const [policy,setPolicy] = useState(MEANS);
  const [name,setName] = useState("");
  const [saved,setSaved] = useState<Analysis[]>([]);
  const [history,setHistory] = useState<Stored[]>([]);
  const [result,setResult] = useState<{key:string; data:Regression}|null>(null);
  const [doing,setDoing] = useState("");
  const [notice,setNotice] = useState("");
  const [error,setError] = useState("");

  const rows = datasets.map(d => {
    const entry:Entry = entries[d.key]?.rev===d.rev ? entries[d.key] : {rev:d.rev,prep:initialPrep(d)};
    return {d, ...entry, selected: selected===null || selected.includes(d.key)};
  });
  const chosen = rows.filter(r=>r.selected);
  const fitted = rows.flatMap(r=>r.fit?[{...r,fit:r.fit}]:[]);
  const series = fitted.filter(r=>r.selected);
  const current = rows.find(r=>r.d.key===focus) ?? rows.find(r=>r.d.key===active) ?? rows[0];
  const d = current?.d, p = current?.prep;
  const storedId = d?.dirty ? null : d?.saved?.id;
  const selectionKey = (ids:string[],used:string[],m=model,pol=policy) => JSON.stringify([m,pol,ids.slice().sort(),used.slice().sort()]);
  // Sheets whose unqualified times the researcher chose to use.
  const [exploratory,setExploratory]=useState<string[]>([]);
  const uses=series.map(r=>exploratory.includes(r.d.key) && !!unqualifiedReason(r.fit.mapping.model,r.fit.results));
  const key = selectionKey(series.map(r=>r.fit.run_id ?? r.token!),series.filter((_,i)=>uses[i]).map(r=>r.fit.run_id ?? r.token!));
  const shown = result?.key===key && chosen.length===series.length ? result.data : null;
  const problem = new Set(series.map(r=>r.fit.tau_definition)).size>1 ? "Choose fits with one model and time definition." :
    new Set(series.map(r=>r.fit.mapping.plateau_mode)).size>1 ? "Choose a consistent plateau policy." :
    new Set(series.flatMap(r=>r.d.saved && !r.d.dirty?[r.d.saved.sampleId]:[])).size>1 ? "Select one sample for kinetics." :
    new Set(series.map(r=>r.fit.workbook_id)).size!==series.length ? "Select only one revision of each workbook dataset." :
    series.some(r=>r.fit.is_current===false) ? "A selected revision is stale. Review and refit before recalculating." : "";
  const display = useMemo(()=>{
    if(!visible || !d || step!==0) return {};
    try {return {curve:prepare(d,p)};} catch(e) {return {message:errorMessage(e)};}
  },[visible,step,d,p]);
  useEffect(()=>{
    let live=true;
    setHistory([]);
    if(visible && storedId) api<Stored[]>(ROOT+"/datasets/"+storedId+"/relaxation-fits")
      .then(items=>{if(live)setHistory(items);}).catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[visible,storedId,current?.fit?.run_id]);
  useEffect(()=>{
    let live=true;
    setSaved([]);
    if(visible && sampleId) api<Analysis[]>(ROOT+"/samples/"+sampleId+"/kinetics")
      .then(items=>{if(live)setSaved(items);}).catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[sampleId,visible,result?.data.id,returned]);
  // Prepare Data can supersede a saved fit while this workbook is kept. Only its state is read again, never its numbers.
  useEffect(()=>{
    const ids=[...new Set(Object.values(entries).flatMap(e=>e.fit?.run_id??[]))];
    if(!returned || !ids.length) return;
    let live=true;
    Promise.all(ids.map(id=>api<Fit>(ROOT+"/relaxation-fits/"+id))).then(fits=>{
      const state=new Map(fits.map(f=>[f.run_id,f.is_current]));
      if(live)setEntries(old=>Object.fromEntries(Object.entries(old).map(([k,e])=>
        [k,e.fit?.run_id&&state.has(e.fit.run_id)?{...e,fit:{...e.fit,is_current:state.get(e.fit.run_id)}}:e])));
    }).catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[returned]);
  if(!visible) return null;

  function change(patch:Partial<Prep>, keys=[d.key]) {
    const updates=rows.filter(r=>keys.includes(r.d.key)).map(r=>[r.d.key,{rev:r.d.rev,prep:{...r.prep,...patch}}]);
    setEntries(old=>({...old,...Object.fromEntries(updates)}));
    setNotice("");setError("");
  }
  // Explicit bulk declaration. Only fill empty quantities at identical name/unit positions.
  function copyRoles() {
    const indices = [p.time,p.modulus].map(id=>d.columns.findIndex(c=>c.key===id));
    const targets=chosen.filter(r=>r.d.key!==d.key);
    const compatible=targets.filter(r=>indices.every(i=>{
      const c=r.d.columns[i], source=d.columns[i];
      return c && source.name.trim() && c.name===source.name && c.unit===source.unit &&
        (!c.quantity.trim() || c.quantity===source.quantity);
    }) && indices.some(i=>!r.d.columns[i].quantity.trim()));
    if(!compatible.length) {setNotice("No matching blank quantities. Existing declarations were kept.");return;}
    const summary=indices.map(i=>columnTitle(d,i)+" → "+d.columns[i].quantity).join("\n");
    if(!window.confirm("Declare these quantities for "+compatible.length+" matching dataset(s)?\n"+summary+
      "\n"+compatible.map(r=>r.d.title).join(", "))) return;
    const updated:Record<string,Entry>={};
    for(const r of compatible) {
      const sheet={...r.d,dirty:true,rev:r.rev+1,columns:r.d.columns.map((c,i)=>
        indices.includes(i)?{...c,quantity:d.columns[i].quantity}:c)};
      updateSheet(sheet);
      updated[sheet.key]={rev:sheet.rev,prep:{...r.prep,time:sheet.columns[indices[0]].key,modulus:sheet.columns[indices[1]].key}};
    }
    setEntries(old=>({...old,...updated}));
    setNotice("Applied quantities to "+compatible.length+" matching dataset(s). Other declarations were kept.");
  }
  function toggle(id:string) {
    setSelected(chosen.some(r=>r.d.key===id) ? chosen.filter(r=>r.d.key!==id).map(r=>r.d.key) : [...chosen.map(r=>r.d.key),id]);
    setError(""); setNotice("");
  }
  async function run(label:string, task:()=>Promise<void>) {
    setDoing(label); setBusy(true); setError("");setNotice("");
    try {await task();} catch(e) {setError(errorMessage(e));setBusy(false,errorMessage(e));} finally {setBusy(false);setDoing("");}
  }
  function batch() {
    void run("Checking selection",async()=>{
      const inputs=chosen.map(row=>{
        try {return {...row,body:fitRequest(row.d,row.prep,method)};}
        catch(e) {throw new Error(row.d.title+" · "+errorMessage(e));}
      });
      const next:Record<string,Entry>={};
      for(const row of inputs) {
        setDoing("Fitting "+row.d.title);
        try {
          const fit=await api<Fit>(ROOT+"/relaxation/preview","POST",row.body);
          next[row.d.key]={rev:row.rev,prep:row.prep,request:row.body.mapping,token:newKey("fit"),fit};
        } catch(e) {throw new Error(row.d.title+" · "+errorMessage(e)+" No batch results were replaced.");}
      }
      setEntries(old=>({...old,...next})); setFocus(inputs[0].d.key); setStep(1);
    });
  }
  async function persist() {
    const ids:string[]=[];
    const unsaved=series.filter(r=>!r.fit.saved);
    if(sampleId && unsaved.some(r=>r.d.saved && !r.d.dirty && r.d.saved.sampleId!==sampleId))
      throw new Error("A selected dataset is already stored in another sample. Select its original sample to save the fit.");
    if(unsaved.some(r=>!r.d.saved || r.d.dirty) && !sampleId) {
      chooseLibrary(); throw new Error("Choose a project and sample in Library to save the selected data and fits.");
    }
    for(const row of series) {
      if(row.fit.run_id) {ids.push(row.fit.run_id);continue;}
      const token=row.token!;
      setDoing("Saving "+row.d.title);
      const datasetId=await saveSheet(row.d,"data-"+token);
      const fit=await api<Fit>(ROOT+"/datasets/"+datasetId+"/relaxation-fits","POST",
        {request_id:token,mapping:row.request,fit_digest:row.fit.fit_digest});
      ids.push(fit.run_id!);
      setEntries(old=>({...old,[row.d.key]:asEntry(row.d,fit)}));
    }
    return ids;
  }
  const loadFit=(id:string)=>api<Fit>(ROOT+"/relaxation-fits/"+id);
  function openFit(id:string) {
    void run("Opening saved revision",async()=>{
      const fit=await loadFit(id);
      if(fit.dataset_id!==storedId) throw new Error("This revision belongs to another dataset.");
      setEntries(old=>({...old,[d.key]:asEntry(d,fit)}));
      setSelected([...new Set([...chosen.map(r=>r.d.key),d.key])]);
      setStep(1);setFocus(d.key);setNotice("Opened the pinned fit without recalculating.");
    });
  }
  function openSeries(id:string) {
    void run("Opening saved series",async()=>{
      const data=await api<Regression>(ROOT+"/relaxation/kinetics/"+id);
      const fits=await Promise.all(data.run_ids.map(loadFit));
      const sheets=await loadSheets(fits.map(f=>f.dataset_id!));
      setEntries(old=>({...old,...Object.fromEntries(sheets.map((sheet,i)=>[sheet.key,asEntry(sheet,fits[i])]))}));
      setFocus(sheets[0].key); setSelected(sheets.map(s=>s.key));
      const m=data.report.kinetic_model, pol=data.report.arrhenius_policy ?? MEANS;
      setModel(m);setPolicy(pol);setName(data.name);setStep(2);
      const used=unqualifiedRuns(data.report);
      setExploratory(sheets.filter((_,i)=>used.includes(data.run_ids[i])).map(s=>s.key));
      setResult({key:selectionKey(data.run_ids,used,m,pol),data});
      setNotice("Reopened the saved regression and its original fit revisions. No fits were recalculated.");
    });
  }
  function calculate(save=false) {
    void run(save?"Saving series":"Calculating "+model,async()=>{
      const allSaved=series.every(r=>r.fit.saved);
      if(!allSaved && series.some(r=>r.fit.saved) && !save)
        throw new Error("Save the remaining fits in Fit & Overlay before combining them with historical runs.");
      if(save && series.some(r=>r.d.saved&&!r.d.dirty&&r.d.saved.sampleId!==sampleId) &&
        series.some(r=>!r.d.saved||r.d.dirty)) throw new Error("Choose the original sample before saving this series.");
      const ids=save?await persist():allSaved?series.map(r=>r.fit.run_id!):undefined;
      const previews=ids?undefined:series.map(({d,fit:f})=>({
        workbook_id:f.workbook_id, title:d.title, model:f.mapping.model, component:f.mapping.component,
        plateau_mode:f.mapping.plateau_mode,temperature_c:f.mapping.temperature_c,tau_s:f.results.tau_s,
        flags:f.results.flags,flag_codes:f.results.flag_codes,mode_resolution:f.results.mode_resolution??null,r2:f.results.r2}));
      const data=await api<Regression>(ROOT+"/relaxation/kinetics","POST",
        {kinetic_model:model,arrhenius_policy:policy,run_ids:ids,previews,exploratory_run_ids:(ids??series.map(r=>r.fit.workbook_id)).filter((_,i)=>uses[i]),capture:!save,preview_id:save?shown?.report.preview_id:undefined,
         name:save?(name.trim()||model+" series"):undefined});
      setResult({key:ids?selectionKey(ids,ids.filter((_,i)=>uses[i])):key,data});
      if(save) setNotice("Saved “"+data.name+"” with "+data.run_ids.length+" fit revisions in the library.");
    });
  }
  function exportFit(f:Fit) {
    void run("Exporting measurements",async()=>{
      const blob=f.saved?await apiBlob(ROOT+"/relaxation-fits/"+f.run_id+"/export.csv"):
        new Blob([f.csv!],{type:"text/csv"});
      download(blob,"relaxation-"+(f.run_id??f.workbook_id)+".csv");
    });
  }

  const scale=<select className="sr-scale" aria-label="Curve display" value={normalized?"ratio":"raw"} onChange={e=>setNormalized(e.target.value==="ratio")}>
    <option value="raw">Absolute · MPa</option><option value="ratio">Normalized · G/G(ref)</option></select>;
  const inspect=series.find(s=>s.d.key===d?.key) ?? series[0];
  const curve=display.curve;
  const fields=(["start","end","first","last","excluded"] as const);
  const options=d?.columns.map((c,i)=><option key={c.key} value={c.key}>{columnTitle(d,i)}</option>);
  const fitButton=<button className="primary" disabled={!chosen.length} onClick={batch}>Fit selected ({chosen.length})</button>;
  const selectAll=<button className="link-button" onClick={()=>setSelected(chosen.length===rows.length?[]:null)}>
    {chosen.length===rows.length?"Clear selection":"Select all"}</button>;
  const title=(i:number)=> <button key={i} aria-pressed={i===step} className={i===step?"current":""} onClick={()=>{setStep(i);setError("");setNotice("");}}>
    <span>{i+1}</span>{steps[i]}</button>;
  return <fieldset className="sr" disabled={!!doing} aria-label="Stress relaxation workspace">
    <div className="sr-title"><h2>Stress relaxation</h2>
      <nav aria-label="Relaxation stages">{steps.map((_,i)=>title(i))}</nav>
      {saved.length>0 && <select aria-label="Saved kinetics" value="" onChange={e=>{if(e.target.value)openSeries(e.target.value);}}>
        <option value="">Saved series ({saved.length})</option>
        {saved.map(s=><option key={s.id} value={s.id}>{s.name} · {s.model} · {s.count} fits · {s.id.slice(0,6)}</option>)}</select>}
    </div>
    {doing && <p className="loading" role="status">{doing}…</p>}
    {error && <div role="alert" className="error">{error}</div>}
    {notice && <p className="success" role="status">{notice}</p>}
    {!d ? <p className="muted">Open datasets in the workbook, or choose a sample in Library to reopen a saved series.</p> : <>
    {step===0 && <div className="sr-prepare">
      <section>
        <div className="sr-line"><h3>Temperature series</h3>{selectAll}</div>
        <div className="sr-scroll"><table className="results" aria-label="Prepare datasets">
          <thead><tr><th>Use</th><th>Workbook dataset</th><th>Temp.</th><th>Unit</th></tr></thead>
          <tbody>{rows.map(r=><tr key={r.d.key} className={r.d.key===d.key?"sr-active":""}>
            <td><input aria-label={"Use "+r.d.title} type="checkbox" checked={r.selected} onChange={()=>toggle(r.d.key)}/></td>
            <td><button className="link-button" onClick={()=>setFocus(r.d.key)}>{r.d.title}</button></td>
            <td><input className="sr-temp" inputMode="decimal" aria-label={"Temperature "+r.d.title} value={r.prep.temp}
              onChange={e=>change({temp:e.target.value},[r.d.key])} placeholder="Enter"/></td>
            <td><select aria-label={"Unit "+r.d.title} value={r.prep.unit} onChange={e=>change({unit:e.target.value},[r.d.key])}><option>°C</option><option>K</option></select></td>
          </tr>)}</tbody>
        </table></div>
        <div className="sr-line"><h3>{d.title}</h3><button className="link-button" onClick={()=>edit(d.key)}>Edit workbook</button></div>
        <div className="sr-fields">
          <label className="field">Time → s<select value={p.time} onChange={e=>change({time:e.target.value,start:"",end:""})}><option value="">Choose time</option>{options}</select></label>
          <label className="field">Modulus → MPa<select value={p.modulus} onChange={e=>change({modulus:e.target.value})}><option value="">Choose modulus</option>{options}</select></label>
        </div>
        {curve && chosen.length>1 && <button className="link-button" onClick={copyRoles}>Apply quantities to matching blanks</button>}
        {history.length>0 && <label className="field">Saved fits of this dataset<select aria-label="Saved fit" value="" onChange={e=>{if(e.target.value)openFit(e.target.value);}}>
          <option value="">Open a revision…</option>{history.map(h=><option key={h.run_id} value={h.run_id}>{modelLabel(h.model)} · {h.mapping.temperature_c} °C · τ {fmt(h.tau_s)} s · {h.run_id.slice(0,7)}</option>)}</select></label>}
        <p className="hint">Only explicit Time and Relaxation modulus columns are preselected. Enter the experimental temperature for each selected dataset.</p>
      </section>
      <section>
        <div className="sr-line"><h3>Retained interval</h3>{scale}</div>
        {display.message && <p className="warning">{display.message}</p>}
        {curve && <>
          <RegionChart key={d.key} prep={curve} normalized={normalized} change={change}/>
          <p className="hint">Drag across the plot or move a dashed boundary. Elapsed time keeps the loading origin.</p>
          <div className="sr-bounds">
            {fields.map((field,i)=><label className="field" key={field}>{["Start (s)","End (s)","First row","Last row","Exclude rows"][i]}
              <input aria-label={["Start (s)","End (s)","First row","Last row","Exclude rows"][i]}
                value={p[field]} placeholder={[fmt(curve.bounds.start_s),fmt(curve.bounds.end_s),"1",String(curve.points.length),"e.g. 8, 24"][i]}
                onChange={e=>change({[field]:e.target.value})}/></label>)}
          </div>
          {curve.problem?<p className="warning">{curve.problem}</p>:<p className="sr-meta">{curve.selected.length} retained · {curve.omit.size} excluded explicitly · G(ref) {fmt(curve.ref.g)} MPa at {fmt(curve.ref.t)} s</p>}
          <div className="sr-line"><button className="link-button" onClick={()=>change({start:"",end:"",first:"",last:"",excluded:""})}>Reset region</button>
            {chosen.length>1 && <button className="link-button" disabled={!!curve.problem} onClick={()=>change({start:String(curve.bounds.start_s),end:String(curve.bounds.end_s)},chosen.map(r=>r.d.key))}>Apply interval to selected</button>}</div>
        </>}
      </section>
    </div>}
    {step===0 && <div className="sr-actions"><button className="primary" disabled={!chosen.length} onClick={()=>setStep(1)}>Continue to Fit &amp; Overlay →</button></div>}

    {step===1 && <>
      <div className="sr-controls">
        <label className="field">Model for next fit<select aria-label="Relaxation model" value={method.model}
          onChange={e=>{const model=e.target.value;setMethod({...defaultMethod,model,component:multi(model)?"slow":"characteristic"});}}>
          {models.map(m=><option key={m} value={m}>{modelLabel(m)}</option>)}</select></label>
        {multi(method.model) && <label className="field">τ for kinetics<select aria-label="Time component" value={method.component}
          onChange={e=>setMethod({...method,component:e.target.value})}><option value="slow">Slow mode</option><option value="fast">Fast mode</option></select></label>}
        <details className="sr-advanced"><summary>Plateau · {method.plateau_mode}</summary>
          {method.model==="Dual_KWW"?<p className="hint">Dual KWW uses zero plateau only.</p>:<div className="sr-line">
            <label className="field">Plateau<select aria-label="Plateau mode" value={method.plateau_mode} onChange={e=>setMethod({...method,plateau_mode:e.target.value})}>
              <option>Zero</option><option>Fit</option><option>Fixed</option></select></label>
            {method.plateau_mode==="Fixed" && <label className="field">G∞ (MPa)<input aria-label="Fixed plateau" inputMode="decimal" value={method.fixed} onChange={e=>setMethod({...method,fixed:e.target.value})}/></label>}
          </div>}
          {method.plateau_mode==="Fit" && <p className="hint">Fit G∞ / G(ref) between 0 and 1, excluding 1.</p>}
        </details>
        {fitButton}
        {series.some(r=>!r.fit.saved) && <button className="subtle" onClick={()=>run("Saving fits",async()=>{await persist();setNotice("Saved selected datasets and fit revisions.");})}>Save datasets &amp; fits</button>}
      </div>
    </>}
    {step>0 && <>
      <div className="sr-line"><h3>{step===1?"Measured curves and fits":"Fitted times for one sample"}</h3>
        <span className="hint">{step===1?"Tick curves to fit or overlay. Select a dataset name for parameters.":"Choose a consistent fitted τ. Observed crossings stay separate."}</span>
        {selectAll}</div>
      <div className="sr-scroll"><table className="results" aria-label="Series fits">
        <thead><tr><th>Use</th><th>Dataset</th><th>Temperature</th><th>Fitted model</th><th>τ (s)</th><th>β</th><th>R²</th><th>Retained / grid</th><th>Revision</th></tr></thead>
        <tbody>{rows.map(({d:sheet,fit,prep,selected})=>{
          const r=fit?.results;
          return <tr key={sheet.key} className={inspect?.d.key===sheet.key?"sr-active":""}>
            <td><input aria-label={"Use "+sheet.title} type="checkbox" checked={selected} onChange={()=>toggle(sheet.key)}/></td>
            <td><button className="link-button" onClick={()=>{setFocus(sheet.key);if(!fit)setStep(0);else {if(!selected)toggle(sheet.key); setStep(1);}}}>{sheet.title}</button></td>
            <td>{fit?fmt(fit.mapping.temperature_c,7)+" °C":prep.temp?prep.temp+" "+prep.unit:"—"}</td>
            <td>{fit?modelLabel(fit.mapping.model)+(multi(fit.mapping.model)?" · "+fit.mapping.component:""):"Ready to prepare"}</td>
            <td>{fmt(r?.tau_s,6)}</td><td>{fmt(r?.beta)}</td><td>{fmt(r?.r2,6)}</td>
            <td>{r?r.retained_points+" / "+r.fit_time_s.length:"—"}</td>
            <td>{!fit?"—":<><StatusLabel status={fit.is_current===false?"stale":fit.saved?"current":"draft"}/> {fit.revision_id?.slice(0,7)??"Preview"}</>}</td>
          </tr>;
        })}</tbody></table></div>
      {step===1 && inspect && <>
        <div className="sr-line"><h3>Overlay · {series.length} {series.length===1?"curve":"curves"}</h3>
          <span className="hint">Points show retained observations. Lines join evaluated model points.</span>{scale}</div>
        <div className="sr-pair">
          <div><Overlay normalized={normalized} items={series.map(row=>({title:row.d.title,fit:row.fit}))}/>
          {series.filter(s=>s.fit.grid.status!=="available").map(s=><p className="warning" key={s.d.key}>No verified fit grid for {s.d.title} · {s.fit.grid.status}</p>)}</div>
          <FitDetail title={inspect.d.title} fit={inspect.fit} csv={()=>exportFit(inspect.fit)}/>
        </div>
        <div className="sr-actions"><button className="primary" disabled={series.length<2} onClick={()=>{setSelected(series.map(r=>r.d.key));setStep(2);}}>Use overlay in Kinetics →</button></div>
      </>}
      {step===2 && <>
        <div className="sr-controls">
          <label className="field">Kinetic model<select aria-label="Kinetic model" value={model} onChange={e=>{setModel(e.target.value); setPolicy(MEANS);setNotice("");}}>
            <option>Arrhenius</option><option>VFT</option></select></label>
          {model==="Arrhenius" ? <label className="field">Replicate weighting<select aria-label="Replicate weighting" value={policy} onChange={e=>{setPolicy(e.target.value);setNotice("");}}>
            <option value={MEANS}>Equal temperature · mean ln(τ)</option><option value={LEGACY}>Individual observations · legacy</option></select></label> :
            <p className="hint">VFT weights individual observations. At least four distinct temperatures are required.</p>}
          <button className="primary" disabled={!!problem||series.length<2||chosen.length!==series.length} onClick={()=>calculate()}>Calculate {model}</button>
        </div>
        <ExploratoryChoice chosen={exploratory} onChange={setExploratory}
          items={series.map(r=>({id:r.d.key,label:r.d.title+" · "+r.fit.mapping.temperature_c+" °C",reason:unqualifiedReason(r.fit.mapping.model,r.fit.results)}))}/>
        {chosen.length!==series.length && <p className="warning">Fit or deselect the unanalysed datasets.</p>}
        {problem && <p className="warning">{problem}</p>}
        {!problem && series.length>0 && <p className="sr-meta">{modelLabel(series[0].fit.mapping.model)} · {series[0].fit.mapping.component??"characteristic"} τ · {series[0].fit.mapping.plateau_mode} plateau · {series.length} selected · one sample per series</p>}
        {shown && <>
          <KineticResult data={shown} stale={series.some(r=>r.fit.is_current===false)}/>
          {!shown.id && shown.report.samples.some(s=>s.fit_available) && <div className="sr-controls">
            <label className="field">Series name<input aria-label="Series name" maxLength={200} value={name} onChange={e=>setName(e.target.value)} placeholder={model+" series"}/></label>
            <button className="primary" disabled={!!problem} onClick={()=>calculate(true)}>Save series to library</button>
            <span className="hint">Includes selected datasets, fits and the regression from the saved runs.</span>
          </div>}
        </>}
      </>}
    </>}
    </>}
  </fieldset>;
}
