import {useMemo,useState} from "react";
import {AxisChoice,PlotDataset,PlotSettings,buildPlot,unitChoices} from "./axisControls";

export function usePlotProperties(datasets:PlotDataset[],defaults:PlotSettings,sourceKey:string,onApply?:(settings:PlotSettings)=>void){
  const [state,setState]=useState({key:sourceKey,draft:defaults,applied:defaults,revision:0,error:""});
  const current=state.key===sourceKey?state:{key:sourceKey,draft:defaults,applied:defaults,revision:state.revision+1,error:""};
  if(state.key!==sourceKey)setState(current);
  const update=(draft:PlotSettings)=>setState({...current,draft,error:""});
  const apply=(draft=current.draft)=>{
    const errors=buildPlot(draft,datasets).errors;
    setState({...current,draft,...(errors.length?{error:errors.join(" ")}:{applied:structuredClone(draft),revision:current.revision+1,error:""})});
    if(!errors.length)onApply?.(draft);
  };
  const reset=(key:keyof PlotSettings)=>{
    const auto={rangeMode:"auto" as const,min:"",max:"",tickSpacing:""};
    setState({...current,draft:{...current.draft,[key]:{...current.draft[key],...auto}},
      applied:{...current.applied,[key]:{...current.applied[key],...auto}},revision:current.revision+1,error:""});
  };
  const view=useMemo(()=>buildPlot(current.applied,datasets),[current.applied,datasets]);
  return {...current,update,apply,reset,view,pending:JSON.stringify(current.draft)!==JSON.stringify(current.applied),uirevision:sourceKey+":"+current.revision};
}
export type PlotController=ReturnType<typeof usePlotProperties>;
export default function AxisProperties({controller,datasets,collapsed=false,fixedVariables=false}:{controller:PlotController;datasets:PlotDataset[];collapsed?:boolean;fixedVariables?:boolean}){
  const c=controller,catalog=datasets[0]?.variables??[];
  function change(key:keyof PlotSettings,patch:Partial<AxisChoice>){c.update({...c.draft,[key]:{...c.draft[key],...patch}});}
  return <details className="axis-properties" open={!collapsed}><summary>Axis Properties</summary>
    <p className="hint">Display only. Analysis columns, selected source rows and results stay unchanged.</p>
    {(["x","y1","y2"] as const).map(key=>{
      const axis=c.draft[key],label=key.toUpperCase(),unit=axis.unit||catalog.find(v=>v.id===axis.variables[0])?.unit||"";
      return <details key={key} className="axis-editor" open={key==="x"}><summary>{label} · {axis.variables.length?axis.variables.map(id=>catalog.find(v=>v.id===id)?.name).join(" / "):"Off"}</summary>
        {fixedVariables?null:key==="x"?<label className="field">X variable<select value={axis.variables[0]??""} onChange={e=>change(key,{variables:[e.target.value],unit:"",rangeMode:"auto",min:"",max:"",tickSpacing:"",reverse:catalog.find(v=>v.id===e.target.value)?.unit==="cm⁻¹"})}>
          {catalog.map(v=><option key={v.id} value={v.id}>{v.name} ({v.unit})</option>)}</select></label>:
          <fieldset><legend>{label} variables{key==="y2"?" (optional)":""}</legend>{catalog.map(v=><label key={v.id} className="axis-trace"><input type="checkbox" aria-label={`${label} ${v.name}`} checked={axis.variables.includes(v.id)} onChange={e=>change(key,{variables:e.target.checked?[...axis.variables,v.id]:axis.variables.filter(id=>id!==v.id),unit:"",rangeMode:"auto",min:"",max:"",tickSpacing:""})}/>{v.name} ({v.unit})</label>)}</fieldset>}
        {!!axis.variables.length&&<>
          <AxisFields label={label} axis={axis} unit={unit} change={patch=>change(key,patch)}/>
          <button className="subtle" onClick={()=>c.reset(key)}>Reset {label} to automatic range</button>
        </>}
      </details>;
    })}
    <p className="hint">Enter limits and tick spacing in displayed units, including on logarithmic axes. Tick spacing is additive; leave blank for automatic log ticks.</p>
    {c.error&&<p role="alert" className="warning">{c.error} Plot retains the last valid display.</p>}
    {c.pending&&<p className="hint">Display changes not yet applied.</p>}
    <button className="subtle" onClick={()=>c.apply()}>Apply display settings</button>
    {c.view.warnings.map(w=><p className="warning" key={w}>{w}</p>)}
    {!fixedVariables&&c.view.errors.map(e=><p className="warning" role="alert" key={e}>{e}</p>)}
  </details>;
}


// The same display-unit, range and tick controls edit a transferred Composer panel.
export function AxisFields({label,axis,unit,change}:{label:string;axis:Omit<AxisChoice,"variables">;unit:string;
  change:(patch:Partial<Omit<AxisChoice,"variables">>)=>void}){
  return <>
          <label className="field">{label} display unit<select value={unit} onChange={e=>change({unit:e.target.value,rangeMode:"auto",min:"",max:"",tickSpacing:""})}>{unitChoices(unit).map(u=><option key={u}>{u}</option>)}</select></label>
          <label className="field">{label} scale<select value={axis.scale} onChange={e=>change({scale:e.target.value as AxisChoice["scale"]})}><option value="linear">Linear</option><option value="log">Logarithmic</option></select></label>
          <label className="field">{label} range<select value={axis.rangeMode} onChange={e=>change({rangeMode:e.target.value as AxisChoice["rangeMode"]})}><option value="auto">Auto</option><option value="manual">Manual</option></select></label>
          <div className="axis-limits">{(["min","max"] as const).map(k=><label className="field" key={k}>{label} {k==="min"?"minimum":"maximum"} ({unit})<input type="text" inputMode="decimal" disabled={axis.rangeMode==="auto"} value={axis[k]} onChange={e=>change({[k]:e.target.value})}/></label>)}</div>
          <label className="field">{label} tick spacing ({unit})<input type="text" inputMode="decimal" value={axis.tickSpacing} placeholder="Automatic" onChange={e=>change({tickSpacing:e.target.value})}/></label>
          <label className="axis-trace"><input type="checkbox" checked={axis.reverse} onChange={e=>change({reverse:e.target.checked})}/>{label} reverse axis</label>
  </>;
}
