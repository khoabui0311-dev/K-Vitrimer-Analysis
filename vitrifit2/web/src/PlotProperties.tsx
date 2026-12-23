import {useState} from "react";
import {AxisFields} from "./AxisProperties";
import type {Snapshot, Trace, Axis, CurveStyle} from "./figureTransfer";
import {valueAt,type PanelGeometry} from "./figureAnnotations";

export const fonts=["DejaVu Sans","DejaVu Serif","DejaVu Sans Mono"];
export const column="ACS/RSC Single-Column (85 x 75 mm)";
export const spread="ACS/RSC Double-Column (170 x 140 mm)";
export const letter=(i:number)=>"("+String.fromCharCode(i+97)+")";
export const dimensions=(style:Record<string,unknown>)=>style.pub_preset===column?[85,75]:
  style.pub_preset===spread?[170,140]:[Number(style.pub_w)*10,Number(style.pub_h)*10];

export function plotStyle(t:Trace):CurveStyle {
  const {color,width,size,marker,dash}=t;
  return {color,width,size,marker,dash};
}

export function gaps(plot:Snapshot) {
  let missing=0, log=0;
  for(const t of plot.traces) if(t.visible) {
    t.x.forEach((x,i)=>{
      const y=t.y[i];
      if(x==null || y==null) missing++;
      else if((plot.axes.x.scale==="log" && x<=0)||(plot.axes[t.axis]?.scale==="log" && y<=0)) log++;
    });
  }
  return {missing,log};
}

export function PlotProperties({plot,view,change,legend,position,setLegend}:{
  plot:Snapshot;view?:PanelGeometry;change:(s:Snapshot)=>void;legend:boolean;position:string;setLegend:(show:boolean,location:string)=>void;
}) {
  const [picked,pick]=useState(0);
  const index=Math.min(picked,plot.traces.length-1);
  const current=plot.traces[index];
  const edit=(patch:Partial<Trace>,i=index)=>change({...plot,traces:plot.traces.map((t,j)=>i===j?{...t,...patch}:t)});
  const axis=(side:keyof Snapshot["axes"],patch:Partial<Axis>)=>{
    // Manual limits start from the drawn ones, so that the figure stays valid while they are edited.
    const seen=view?.[side], a=plot.axes[side];
    if(patch.rangeMode==="manual"&&seen&&a&&a.min===""&&a.max===""&&plot.kind!=="Statistics"){
      const ends=[valueAt(0,seen),valueAt(1,seen)].sort((p,q)=>p-q);
      if(ends[0]<ends[1])patch={...patch,min:String(ends[0]),max:String(ends[1])};
    }
    change({...plot,axes:{...plot.axes,[side]:{...plot.axes[side],...patch}}});
  };
  return <section className="fs-inspector" aria-label="Panel properties">
    <div className="fs-row"><h3>Curves</h3><span>{plot.traces.filter(t=>t.visible).length} visible</span></div>
    <div className="fs-traces">
      {plot.traces.map((t,i)=><div key={i} className={index===i?"picked":""}>
        <input type="checkbox" checked={t.visible} aria-label={"Show curve "+(i+1)} onChange={e=>edit({visible:e.target.checked},i)}/>
        <button aria-pressed={i===index} onClick={()=>pick(i)} aria-label={"Edit curve "+(i+1)}>
          <span style={{background:t.color}}/>{t.label||"Untitled"}<small>{t.role==="raw"?t.axis==="y2"?"Right":"Left":t.role}</small>
        </button>
      </div>)}
    </div>
    <div className="fs-row">
      <label className="field fs-color">Color<input type="color" aria-label="Curve color" value={current.color} onChange={e=>edit({color:e.target.value})}/></label>
      <label className="field fs-grow">Curve label<input maxLength={140} value={current.label} onChange={e=>edit({label:e.target.value})}/></label>
    </div>
    <div className="fs-row">
      <label className="field">Line<select aria-label="Line style" value={current.dash} onChange={e=>edit({dash:e.target.value})}>
        {["solid","dash","dot","dashdot","none"].map(v=><option key={v}>{v}</option>)}</select></label>
      <label className="field">Width (pt)<input aria-label="Line width" type="number" step=".1" min=".1" max="8" value={current.width} onChange={e=>edit({width:Number(e.target.value)})}/></label>
      <label className="field">Marker<select aria-label="Marker style" value={current.marker} onChange={e=>edit({marker:e.target.value})}>
        {["none","circle","square","diamond","triangle","cross"].map(v=><option key={v}>{v}</option>)}</select></label>
      <label className="field">Size (pt)<input aria-label="Marker size" type="number" step=".5" min="1" max="20" value={current.size} onChange={e=>edit({size:Number(e.target.value)})}/></label>
    </div>
    {plot.statistics && <div className="fs-row"><label className="field">Show groups as<select aria-label="Group display" value={plot.statistics.display}
      onChange={e=>change({...plot,statistics:{...plot.statistics!,display:e.target.value as "bar"|"points"}})}>
      <option value="bar">Bars, mean ± SD</option><option value="points">Points, mean ± SD</option></select></label>
      <label className="fs-check"><input type="checkbox" checked={plot.statistics.points} onChange={e=>change({...plot,statistics:{...plot.statistics!,points:e.target.checked}})}/> Show specimens</label></div>}
    {plot.kind==="FTIR" && <div className="fs-row"><label className="field">Vertical offset ({current.yUnit})<input aria-label="Curve offset" type="number" step="any"
      value={current.offset??0} onChange={e=>change({...plot,traces:plot.traces.map(t=>t.pin.analysis_id===current.pin.analysis_id&&t.pin.digest===current.pin.digest?{...t,offset:Number(e.target.value)}:t)})}/></label></div>}
    <div className="fs-row">
      <label><input type="checkbox" checked={legend} onChange={e=>setLegend(e.target.checked,position)}/> Legend</label>
      {legend && <><select aria-label="Legend position" value={position} onChange={e=>setLegend(true,e.target.value)}>
        {["best","upper left","upper right","lower left","lower right","below"].map(v=><option key={v}>{v}</option>)}</select>
        <label><input type="checkbox" checked={current.inLegend} onChange={e=>edit({inLegend:e.target.checked})}/> List this curve</label></>}
    </div>
    <h3>Axes</h3>
    {(["x","y1","y2"] as const).map(side=>{
      const a=plot.axes[side], label=side==="x"?"X":side==="y1"?"Left Y":"Right Y";
      return a && <div key={side} className="fs-axis">
        <div className="fs-row">
          <label className="field fs-grow">{label} title<input aria-label={label+" title"} value={a.title} onChange={e=>axis(side,{title:e.target.value})}/></label>
          {!(side==="x"&&plot.statistics)&&<label className="fs-check"><input type="checkbox" aria-label={label+" logarithmic"} checked={a.scale==="log"}
            onChange={e=>axis(side,{scale:e.target.checked?"log":"linear"})}/> Log</label>}
        </div>
        {side==="x"&&plot.statistics?<p className="hint">Groups are evenly spaced, in the order of the list.</p>:<details><summary>{label} · {a.unit} · range and ticks</summary>
          <div className="fs-axis-fields"><AxisFields label={label} unit={a.unit} axis={a} change={patch=>axis(side,patch)}/></div>
          <p className="hint">Limits and additive tick spacing use the displayed unit.</p>
        </details>}
      </div>;
    })}
    <details className="fs-source"><summary>Curve source and units</summary>
      <p>{current.xQuantity||"X"} ({current.xUnit}) → {current.yQuantity||"Y"} ({current.yUnit}) · {current.x.length} points</p>
      {current.stats && <p>n = {current.stats.n} · mean = {current.stats.mean} · SD = {current.stats.sd??"not defined"} ({current.yUnit}, n − 1)</p>}
      {(["members","skipped"] as const).map(k=>Array.isArray(current.pin[k])&&(current.pin[k] as {title?:string;dataset_sha256?:string}[]).map((m,i)=>
        <p key={k+i}>{k==="members"?"Specimen":"Without a valid value"} · {m.title} · {m.dataset_sha256}</p>))}
      {Object.entries(current.pin).filter(([,v])=>typeof v==="string"||typeof v==="number").map(([k,v])=>
        <p key={k}>{k.replaceAll("_"," ")} · {String(v)}</p>)}
      {plot.kinetics && <>
        <p>{plot.kinetics.run_ids.length} selected fits · {plot.kinetics.report.arrhenius_policy??"individual observations"}</p>
        {Object.entries(plot.kinetics.inputs).map(([id,input])=><p key={id}>{input.revision_id?
          "Run "+id+" · revision "+input.revision_id+" · dataset "+input.dataset_id:"Workbook "+input.workbook_id}</p>)}
      </>}
    </details>
  </section>;
}
