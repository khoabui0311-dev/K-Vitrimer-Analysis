import type {ReactNode} from "react";
import {NumberField} from "./AnnotationEditor";
import type {PanelGeometry} from "./figureAnnotations";
import type {Axis,Snapshot,Trace,YSide} from "./figureTransfer";
import {accepts,defaultSide,measureNames,sideNames,typeNames,typeOf,withAxis,withType,Y_SIDES,type BarOptions,type Inset,type Bins,type HistogramOptions,type PlotType} from "./genericPlot";

// Controls of plots of workbook columns. The Workbook builder and Figure Studio show the same ones.
type Edit=(patch:Partial<Trace>)=>void;

/** Plot type and Y axis of one curve. The values and rows stay the same. */
export function CurveSource({plot,index,change}:{plot:Snapshot;index:number;change:(p:Snapshot)=>void}) {
  const t=plot.traces[index];
  if(plot.histogram)return null;
  return <div className="fs-row">
    <label className="field">Plot type<select aria-label="Curve plot type" value={typeOf(t)} onChange={e=>change(withType(plot,index,e.target.value as PlotType))}>
      {(["line","scatter","linesymbol","step","bar"] as const).map(k=><option key={k} value={k}>{typeNames[k]}</option>)}</select></label>
    {t.step&&<label className="field">Step<select aria-label="Step position" value={t.step} onChange={e=>change({...plot,traces:plot.traces.map((v,i)=>i===index?{...v,step:e.target.value as Trace["step"]}:v)})}>
      <option value="after">after the point</option><option value="before">before the point</option><option value="middle">halfway</option></select></label>}
    <label className="field">Y axis<select aria-label="Curve Y axis" value={t.axis} onChange={e=>change(withAxis(plot,index,e.target.value as YSide))}>
      {Y_SIDES.map(s=><option key={s} value={s} disabled={!accepts(plot,index,s)}>{sideNames[s]}{accepts(plot,index,s)?"":" · other unit"}</option>)}</select></label>
  </div>;
}
export function BarLook({trace:t,edit}:{trace:Trace;edit:Edit}) {
  return <div className="fs-row">
    <NumberField label="Outline width" text="Outline (pt)" value={t.width} min={.1} max={8} change={v=>edit({width:v!})}/>
    <label className="field">Fill<select aria-label="Bar fill" value={t.fill??"filled"} onChange={e=>edit({fill:e.target.value as Trace["fill"]})}><option>filled</option><option>open</option></select></label>
    <label className="field">Pattern<select aria-label="Bar pattern" value={t.hatch??"none"} onChange={e=>edit({hatch:e.target.value})}>
      {["none","diagonal","cross","dots"].map(v=><option key={v}>{v}</option>)}</select></label>
    {t.plot==="bar"&&<NumberField label="Error bar ends" text="Error ends (pt)" value={t.cap??2.5} min={0} max={20} change={v=>edit({cap:v})}/>}
  </div>;
}
export const ErrorLook=({trace:t,edit}:{trace:Trace;edit:Edit})=><div className="fs-row">
  <NumberField label="Error bar ends" text="Error ends (pt)" value={t.cap??2.5} min={0} max={20} change={v=>edit({cap:v})}/></div>;

const Choice=({label,value,set,children}:{label:string;value:string;set:(v:string)=>void;children:ReactNode})=>
  <label className="field">{label}<select aria-label={label} value={value} onChange={e=>set(e.target.value)}>{!value&&<option value="">Choose…</option>}{children}</select></label>;

export function BarFields({options:o,change}:{options:BarOptions;change:(p:Partial<BarOptions>)=>void}) {
  return <div className="fs-row pb-bars">
    <Choice label="Bars show" value={o.basis} set={v=>change({basis:v as BarOptions["basis"]})}>
      <option value="values">Single values</option><option value="mean">Mean of repeated rows</option><option value="sum">Sum of repeated rows</option><option value="count">Number of values</option></Choice>
    {o.basis==="mean"&&<Choice label="Error of the mean" value={o.error} set={v=>change({error:v as BarOptions["error"]})}>
      <option value="none">None</option><option value="sd">± SD (n − 1)</option><option value="se">± standard error</option><option value="ci95">95 % confidence</option></Choice>}
    <Choice label="Several series" value={o.arrangement} set={v=>change({arrangement:v as BarOptions["arrangement"]})}><option value="grouped">Side by side</option><option value="stacked">Stacked</option></Choice>
    <NumberField label="Bar width" text="Width (0–1)" value={o.width} min={.05} max={1} change={v=>change({width:v!})}/>
    <NumberField label="Bar spacing" text="Spacing" value={o.gap} min={0} max={.9} change={v=>change({gap:v!})}/>
  </div>;
}
const edgeList=(text:string)=>text.split(/[;,\s]+/).filter(Boolean).map(Number);
export function HistogramFields({options:o,unit,change}:{options:Omit<HistogramOptions,"unit">;unit:string;change:(p:Partial<HistogramOptions>)=>void}) {
  const b=o.bins, set=(bins:Bins)=>change({bins}), shown=["","1","unit not set"].includes(unit)?"":" ("+unit+")";
  return <div className="fs-row pb-bars">
    <Choice label="Bins by" value={b.mode} set={v=>set({mode:v as Bins["mode"]})}><option value="count">Number of bins</option><option value="width">Bin width</option><option value="edges">Bin edges</option></Choice>
    {b.mode==="count"&&<NumberField key="count" label="Number of bins" text="Bins" value={b.count} min={1} max={1000} change={v=>set({mode:"count",count:v&&Math.round(v)})}/>}
    {b.mode==="width"&&<NumberField key="width" label="Bin width" text={"Width"+shown} value={b.width} min={Number.MIN_VALUE} max={Number.MAX_VALUE} change={v=>set({mode:"width",width:v})}/>}
    {b.mode==="edges"&&<label className="field fs-grow">Edges{shown}<input key="edges" aria-label="Bin edges" defaultValue={b.edges?.join("; ")} placeholder="0; 10; 20; 50"
      onChange={e=>{const v=edgeList(e.target.value);set({mode:"edges",...(v.length>1&&v.every(Number.isFinite)?{edges:v}:{})});}}/></label>}
    <Choice label="Height" value={o.measure} set={v=>change({measure:v as HistogramOptions["measure"]})}>{Object.entries(measureNames).map(([k,n])=><option key={k} value={k}>{n}</option>)}</Choice>
    <Choice label="Several series" value={o.arrangement} set={v=>change({arrangement:v as HistogramOptions["arrangement"]})}><option value="overlay">Overlaid</option><option value="stacked">Stacked</option><option value="grouped">Side by side</option></Choice>
  </div>;
}
/** An inset that enlarges a part of the plot. It starts with the current limits of the plot. */
export function InsetFields({plot,geometry,change}:{plot:Snapshot;geometry?:PanelGeometry;change:(p:Snapshot)=>void}) {
  const inset=plot.inset, sides=Y_SIDES.filter(s=>plot.traces.some(t=>t.axis===s&&t.visible&&t.plot!=="bar"));
  if(plot.x_mode!=="number"||!sides.length&&!inset)return null;
  const set=(p:Partial<Inset>)=>change({...plot,inset:{...inset!,...p}});
  const middle=(s?:{min:number;max:number;scale:string}):[string,string]=>{
    if(!s)return ["",""];
    const to=(f:number)=>s.scale==="log"?s.min*Math.pow(s.max/s.min,f):s.min+(s.max-s.min)*f, [a,b]=[to(.4),to(.6)].sort((p,q)=>p-q);
    return [String(+a.toPrecision(3)),String(+b.toPrecision(3))];
  };
  return <details><summary>Inset{inset?" · on":""}</summary>
    <label className="fs-check"><input type="checkbox" aria-label="Show an inset" checked={!!inset} onChange={e=>change({...plot,inset:e.target.checked?{box:[.6,.55,.36,.38],axis:sides[0],x:middle(geometry?.x),y:middle(geometry?.[sides[0]])}:undefined})}/>Enlarge a part of the plot</label>
    {inset&&<><div className="fs-row">{(["x","y"] as const).flatMap(k=>[0,1].map(i=><label className="field" key={k+i}>{k.toUpperCase()} {i?"to":"from"}<input inputMode="decimal" aria-label={`Inset ${k.toUpperCase()} ${i?"to":"from"}`} value={inset[k][i]}
        onChange={e=>set({[k]:inset[k].map((v,j)=>i===j?e.target.value:v)})}/></label>))}
      {sides.length>1&&<label className="field">Y axis<select aria-label="Inset Y axis" value={inset.axis} onChange={e=>set({axis:e.target.value as YSide,y:middle(geometry?.[e.target.value as YSide])})}>{sides.map(s=><option key={s} value={s}>{sideNames[s]}</option>)}</select></label>}</div>
      <div className="fs-row">{["Left","Bottom","Width","Height"].map((n,i)=><NumberField key={n} label={"Inset "+n.toLowerCase()} text={n+" (%)"} value={+(inset.box[i]*100).toFixed(2)} min={i<2?0:10} max={100}
        change={v=>set({box:inset.box.map((b,j)=>i===j?v!/100:b) as Inset["box"]})}/>)}</div>
      <p className="hint">Place in percent of the plot area, from its lower left corner. The inset draws the same points.</p></>}
  </details>;
}
/** Place, colour and bar start of one Y axis. */
export function PlacementFields({label,side,axis,bars,change}:{label:string;side:YSide;axis:Axis;bars:boolean;change:(p:Partial<Axis>)=>void}) {
  return <div className="fs-row">
    <label className="field">Side<select aria-label={label+" side"} value={axis.side??defaultSide(side)} onChange={e=>change({side:e.target.value as Axis["side"]})}><option value="left">Left</option><option value="right">Right</option></select></label>
    {side!=="y1"&&<NumberField label={label+" distance"} text="Distance (mm)" optional value={axis.offset??undefined} min={0} max={60} change={v=>change({offset:v})}/>}
    <label className="field fs-color">Color<input type="color" aria-label={label+" color"} value={axis.color??"#000000"} onChange={e=>change({color:e.target.value})}/></label>
    {axis.color&&<button type="button" className="link-button" onClick={()=>change({color:undefined})}>Black</button>}
    {bars&&<NumberField label={label+" bar start"} text="Bars start at" optional value={axis.base?Number(axis.base):undefined} change={v=>change({base:v===undefined?undefined:String(v)})}/>}
  </div>;
}
