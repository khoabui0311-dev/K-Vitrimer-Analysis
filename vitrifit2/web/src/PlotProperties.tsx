import {AxisFields} from "./AxisProperties";
import type {Snapshot, Trace, Axis, CurveStyle} from "./figureTransfer";
import {drawnLimits,type PanelGeometry} from "./figureAnnotations";
import {NumberField} from "./AnnotationEditor";
import {LegendFields,PanelTitle,partClass,useShowPart,type LegendPlace,type SharedLegend} from "./FigureCanvas";
import type {Pick} from "./figurePick";
import {BarFields,BarLook,CurveSource,ErrorLook,HistogramFields,InsetFields,PlacementFields} from "./PlotFields";
import {barsOn,rowText,settle,sideNames,usedSides,withBars,withMeasure} from "./genericPlot";

export const fonts=["DejaVu Sans","DejaVu Serif","DejaVu Sans Mono"];
export const column="ACS/RSC Single-Column (85 x 75 mm)";
export const spread="ACS/RSC Double-Column (170 x 140 mm)";
export const letter=(i:number)=>"("+String.fromCharCode(i+97)+")";
export const dimensions=(style:Record<string,unknown>)=>style.pub_preset===column?[85,75]:
  style.pub_preset===spread?[170,140]:[Number(style.pub_w)*10,Number(style.pub_h)*10];

export function plotStyle(t:Trace):CurveStyle {
  const {color,width,size,marker,dash,markEvery,fill,cap,hatch}=t;
  return {color,width,size,marker,dash,markEvery,fill,...(cap===undefined?{}:{cap}),...(hatch===undefined?{}:{hatch})};
}

export function gaps(plot:Snapshot) {
  let missing=0, log=0;
  if(plot.kind==="plot")return {missing,log}; // the renderer names them in its notices
  for(const t of plot.traces) if(t.visible) {
    t.x.forEach((x,i)=>{
      const y=t.y[i];
      if(x==null || y==null) missing++;
      else if((plot.axes.x.scale==="log" && x<=0)||(plot.axes[t.axis]?.scale==="log" && y<=0)) log++;
    });
  }
  return {missing,log};
}

export function PlotProperties({plot,view,change,legend,setLegend,shared,title,setTitle,sameSizes,picked,curve,pickCurve}:{
  shared:SharedLegend;title?:string;setTitle:(v?:string)=>void;sameSizes:(t:Trace)=>void;
  plot:Snapshot;view?:PanelGeometry;change:(s:Snapshot)=>void;legend:LegendPlace;setLegend:(p:Partial<LegendPlace>)=>void;
  picked:Pick|null;curve:number;pickCurve:(i:number)=>void;
}) {
  const root=useShowPart(picked);
  const index=Math.min(curve,plot.traces.length-1);
  const current=plot.traces[index];
  const generic=plot.kind==="plot", bar=generic&&current.plot!=="curve";
  const edit=(patch:Partial<Trace>,i=index)=>change({...plot,traces:plot.traces.map((t,j)=>i===j?{...t,...patch}:t)});
  const axis=(side:keyof Snapshot["axes"],patch:Partial<Axis>)=>{
    // Manual limits always start from the drawn ones, so that switching does not move the view.
    const seen=view?.[side], a=plot.axes[side];
    if(patch.rangeMode==="manual"&&seen&&a?.rangeMode==="auto"&&!(side==="x"&&plot.statistics)){
      const [min,max]=drawnLimits(seen);
      patch={...patch,min,max};
    }
    change(settle({...plot,axes:{...plot.axes,[side]:{...plot.axes[side],...patch}}}));
  };
  return <section className="fs-inspector" aria-label="Panel properties" ref={root}>
    <PanelTitle value={title} change={setTitle}/>
    <div className="fs-row"><h3>Curves</h3><span>{plot.traces.filter(t=>t.visible).length} visible</span></div>
    <div className="fs-traces">
      {plot.traces.map((t,i)=><div key={i} className={index===i?"picked":""}>
        <input type="checkbox" checked={t.visible} aria-label={"Show curve "+(i+1)} onChange={e=>edit({visible:e.target.checked},i)}/>
        <button aria-pressed={i===index} onClick={()=>pickCurve(i)} aria-label={"Edit curve "+(i+1)}>
          <span style={{background:t.color}}/>{t.label||"Untitled"}<small>{t.role==="raw"||generic?t.axis==="y3"?"Third":t.axis==="y2"?"Right":"Left":t.role}</small>
        </button>
      </div>)}
    </div>
    <div data-part="curve" className={"fs-part"+partClass(picked,"curve")}>
    <div className="fs-row">
      <label className="field fs-color">Color<input type="color" aria-label="Curve color" value={current.color} onChange={e=>edit({color:e.target.value})}/></label>
      <label className="field fs-grow">Curve label<input maxLength={140} value={current.label} onChange={e=>edit({label:e.target.value})}/></label>
    </div>
    {generic&&<CurveSource plot={plot} index={index} change={change}/>}
    {bar?<BarLook trace={current} edit={edit}/>:<><div className="fs-row">
      <label className="field">Line<select aria-label="Line style" value={current.dash} onChange={e=>edit(e.target.value==="none"?{dash:"none",markEvery:undefined}:{dash:e.target.value})}>
        {["solid","dash","dot","dashdot","none"].map(v=><option key={v}>{v}</option>)}</select></label>
      <NumberField label="Line width" text="Width (pt)" value={current.width} min={.1} max={8} change={v=>edit({width:v!})}/>
      <label className="field">Marker<select aria-label="Marker style" value={current.marker} onChange={e=>edit({marker:e.target.value})}>
        {["none","circle","square","diamond","triangle","cross"].map(v=><option key={v}>{v}</option>)}</select></label>
      <NumberField label="Marker size" text="Size (pt)" value={current.size} min={1} max={20} change={v=>edit({size:v!})}/>
      {current.marker!=="none"&&!plot.statistics&&<><label className="field">Fill<select aria-label="Marker fill" value={current.fill??""} onChange={e=>edit({fill:(e.target.value||undefined) as Trace["fill"]})}>
        <option value="">automatic</option><option>filled</option><option>open</option></select></label>
        {current.dash!=="none"&&<NumberField label="Marker spacing" text="Marker every" optional value={current.markEvery} min={1} max={10000} change={v=>edit({markEvery:v&&Math.round(v)})}/>}</>}
    </div>
    {generic&&current.errors&&<ErrorLook trace={current} edit={edit}/>}</>}
    {(current.markEvery??1)>1&&<p className="hint">Markers at 1 in {current.markEvery} points. A point that no line reaches keeps its marker. The saved data keep every point.</p>}
    {!plot.statistics&&current.role!=="marker"&&<button type="button" className="link-button" onClick={()=>sameSizes(current)}>Use this line width and marker size for all curves</button>}</div>
    {plot.bars&&<BarFields options={plot.bars} change={patch=>change(withBars(plot,patch))}/>}
    {plot.histogram&&<HistogramFields options={plot.histogram} unit={plot.histogram.unit} change={patch=>change(settle(withMeasure(plot,patch)))}/>}
    {generic&&<InsetFields plot={plot} geometry={view} change={change}/>}
    {plot.statistics && <div className="fs-row"><label className="field">Show groups as<select aria-label="Group display" value={plot.statistics.display}
      onChange={e=>change({...plot,statistics:{...plot.statistics!,display:e.target.value as "bar"|"points"}})}>
      <option value="bar">Bars, mean ± SD</option><option value="points">Points, mean ± SD</option></select></label>
      <label className="fs-check"><input type="checkbox" checked={plot.statistics.points} onChange={e=>change({...plot,statistics:{...plot.statistics!,points:e.target.checked}})}/> Show specimens</label></div>}
    {plot.kind==="FTIR" && <div className="fs-row"><label className="field">Vertical offset ({current.yUnit})<input aria-label="Curve offset" type="number" step="any"
      value={current.offset??0} onChange={e=>change({...plot,traces:plot.traces.map(t=>t.pin.analysis_id===current.pin.analysis_id&&t.pin.digest===current.pin.digest?{...t,offset:Number(e.target.value)}:t)})}/></label></div>}
    <div className={"fs-part"+partClass(picked,"legend")}><LegendFields panel={legend} view={view} set={setLegend} shared={shared}>
      <label><input type="checkbox" checked={current.inLegend} onChange={e=>edit({inLegend:e.target.checked})}/> List this curve</label></LegendFields></div>
    <h3>Axes</h3>
    {usedSides(plot).map(side=>{
      const a=plot.axes[side], label=sideNames[side], spaced=side==="x"&&(plot.statistics||plot.x_mode==="category");
      return a && <div key={side} data-part={"axis-"+side} className={"fs-axis fs-part"+partClass(picked,"axis",side)}>
        <div className="fs-row">
          <label className="field fs-grow">{label} title<input aria-label={label+" title"} value={a.title} onChange={e=>axis(side,{title:e.target.value})}/></label>
          {!spaced&&<label className="fs-check"><input type="checkbox" aria-label={label+" logarithmic"} checked={a.scale==="log"}
            onChange={e=>axis(side,{scale:e.target.checked?"log":"linear"})}/> Log</label>}
        </div>
        {spaced?<p className="hint">{plot.statistics?"Groups are evenly spaced, in the order of the list.":"Categories are evenly spaced, in the order of the rows."}</p>:<details><summary>{label} · {a.unit} · range and ticks</summary>
          <div className="fs-axis-fields"><AxisFields label={label} unit={a.unit} axis={a} change={patch=>axis(side,patch)}/></div>
          {generic&&side!=="x"&&<PlacementFields label={label} side={side} axis={a} bars={barsOn(plot,side)} change={patch=>axis(side,patch)}/>}
          <p className="hint">Limits and additive tick spacing use the displayed unit.</p>
        </details>}
      </div>;
    })}
    <details className="fs-source"><summary>Curve source and units</summary>
      <p>{current.xQuantity||"X"} ({current.xUnit}) → {current.yQuantity||"Y"} ({current.yUnit}) · {Math.max(current.x.length,current.y.length)} points</p>
      {generic&&<p>Rows {rowText(current.rows)}{Object.entries(current.errors??{}).map(([k,e])=>" · "+(k==="x"?"X error ":k==="yMinus"?"lower error ":"error ")+e.name+" ("+e.unit+")").join("")}</p>}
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
