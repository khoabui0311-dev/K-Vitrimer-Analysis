import {createContext, useContext} from "react";
import type {Data,PlotData} from "plotly.js";
import type {PlotController} from "./AxisProperties";
import {sourceView} from "./sourceView";
import {axisDefaults, overlayUnits, unitChoices, type AxisChoice, type PlotDataset} from "./axisControls";
import type {WbDataset} from "./workbookModel";
import type {Fit} from "./relaxationSeries";
import type {Regression} from "./RelaxationResults";
import {canJoin,type BarOptions,type ErrorColumn,type Inset,type HistogramOptions} from "./genericPlot";

// Composer panels hold copies of the original displayed series, never a request to refit.
export type YSide="y1"|"y2"|"y3";
export type AxisSide="x"|YSide;
export type Axis = Omit<AxisChoice,"variables"> & {title:string;
  // Plots of workbook columns only: place of a Y axis, its distance (mm, empty = automatic), and where its bars start.
  side?:"left"|"right"; offset?:number|null; color?:string; base?:string};
export type CurveStyle = {color:string; width:number; size:number; marker:string; dash:string;
  markEvery?:number; // Markers at every nth point. The line keeps every point.
  fill?:"open"|"filled"};
export type Trace = CurveStyle & {
  x:(number|null)[]; y:(number|null)[]; rows:number[]; label:string; axis:YSide; visible:boolean;
  xUnit:string; yUnit:string; xQuantity:string; yQuantity:string; inLegend:boolean;
  role:string; pin:Record<string,unknown>;
  auto_label?:string; // Default label written by the composer. A different label was typed by a person.
  stats?:{n:number;mean:number;sd:number|null}; // Group statistics as reported by the source.
  offset?:number; // Drawing only. The coordinates stay those of the saved result.
  // Plots of workbook columns only.
  plot?:"curve"|"bar"|"histogram"; step?:"after"|"before"|"middle"; categories?:(string|null)[]; cap?:number; hatch?:string;
  errors?:{y?:ErrorColumn;yMinus?:ErrorColumn;x?:ErrorColumn};
};
export type Snapshot = {kind:"workbook"|"relaxation"|"Arrhenius"|"VFT"|"DMA"|"DSC"|"TGA"|"FTIR"|"Mechanical"|"Statistics"|"plot"; axes:{x:Axis; y1:Axis; y2?:Axis; y3?:Axis};
  x_mode?:"number"|"category"|"histogram"; bars?:BarOptions; inset?:Inset; histogram?:HistogramOptions;
  traces:Trace[]; kinetics?:Omit<Regression,"csv">; statistics?:{display:"bar"|"points";points:boolean}};
/** Part of the source plot that was on screen, in the units of the transferred axes. Offered as limits, never applied by itself. */
export type SourceView=Partial<Record<AxisSide,[number,number]>>;
export type Transfer = {plot:Snapshot; name:string; more?:Snapshot[]; notes?:string[]; view?:SourceView}; // "more" are further panels of one source figure.
export const transferPlots=(t:Transfer)=>[t.plot,...(t.more??[])];
/** Checks the shape of a message from the embedded DMA & Tensile Studio. The server validates every value again. */
export function studioTransfer(data:unknown):Transfer|null {
  const t=(data as {type?:string;transfer?:{name?:unknown;panels?:unknown;notes?:unknown}}|null);
  if(t?.type!=="vitrifit-figure-transfer"||!t.transfer)return null;
  const {name,panels,notes}=t.transfer;
  const valid=(p:Snapshot)=>["Mechanical","Statistics"].includes(p?.kind)&&Array.isArray(p.traces)&&p.traces.length>0&&Boolean(p.axes?.x&&p.axes.y1);
  if(typeof name!=="string"||!Array.isArray(panels)||!panels.length||!panels.every(valid))return null;
  return {name,plot:panels[0],more:panels.slice(1),notes:Array.isArray(notes)?notes.map(String):[]};
}
export const SendPlot = createContext<((t:Transfer)=>void)|null>(null);

// Keep separate regressions in independent panels. For overlays, require a
// declared match on both axes before offering the existing panel as a target.
export function canOverlay(target:Snapshot, next:Snapshot) {
  if(target.kind!==next.kind || target.kinetics || target.traces.length+next.traces.length>80)return false;
  if(target.kind==="plot")return canJoin(target,next);
  if(["DMA","DSC","TGA"].includes(target.kind)){
    const convention=(t:Trace)=>{
      const cfg=t.pin.config as {direction?:string;sign?:string;derivative?:string}|undefined;
      return [t.pin.method,cfg?.direction,cfg?.sign,cfg?.derivative].join("|");
    };
    if(next.traces.some(t=>convention(t)!==convention(target.traces[0])))return false;
  }
  if(target.kind==="Statistics" && target.statistics?.display!==next.statistics?.display)return false;
  const units=(unit:string)=>unit==="J/m³"?[unit,"kJ/m³","MJ/m³"]:unitChoices(unit);
  return next.traces.every(t=>t.xQuantity && t.yQuantity &&
    (target.kind==="Mechanical"&&t.xUnit==="fraction"?["%","fraction"]:overlayUnits(t.xUnit,t.role)).includes(target.axes.x.unit) && units(t.yUnit).includes(target.axes[t.axis]?.unit??"") &&
    target.traces.some(v=>t.axis===v.axis && v.xQuantity.toLowerCase()===t.xQuantity.toLowerCase() &&
      v.yQuantity.toLowerCase()===t.yQuantity.toLowerCase()));
}

/** The Plotly graph that stands last before the button, in the closest part of the page that has one. */
function plotBefore(button:Element):any {
  for(let part=button.parentElement;part;part=part.parentElement){
    const plots=Array.from(part.querySelectorAll(".js-plotly-plot")).filter(p=>p.compareDocumentPosition(button)&Node.DOCUMENT_POSITION_FOLLOWING);
    if(plots.length)return plots[plots.length-1];
  }
  return null;
}
export function SendToStudio({capture}:{capture:()=>Transfer}) {
  const send=useContext(SendPlot);
  return send?<button className="subtle fs-send" onClick={e=>{
    const t=capture(), view=sourceView(plotBefore(e.currentTarget),t.plot);
    send(JSON.parse(JSON.stringify(view?{...t,view}:t)));
  }}>Send to Figure Studio</button>:null;
}
const axis=(title:string,unit:string):Axis=>({...axisDefaults(),title,unit});
const base={width:1.2,size:3,visible:true,inLegend:true,axis:"y1" as const};
export function workbookTransfer(workbook:WbDataset[],datasets:PlotDataset[],plot:PlotController):Transfer {
  const settings=plot.applied, main=datasets[0];
  const dim=(choice:AxisChoice)=>{
    const {variables,...props}=choice;
    const cols=variables.map(k=>main.variables.find(v=>v.id===k)!);
    return {...props,title:cols.map(c=>c.name).join(" / "),unit:choice.unit||cols[0].unit};
  };
  const axes={x:dim(settings.x), y1:dim(settings.y1), ...(settings.y2.variables.length?{y2:dim(settings.y2)}:{})};
  const traces:Trace[]=[];
  for(const ds of datasets){
    const sheet=workbook.find(w=>w.key===ds.id)!;
    const saved=sheet.dirty?null:sheet.saved;
    const x=ds.variables.find(v=>v.id===settings.x.variables[0])!;
    for(const side of ["y1","y2"] as const)for(const id of settings[side].variables){
      const y=ds.variables.find(v=>v.id===id)!;
      const drawn=plot.view.data[traces.length];
      traces.push({...base,axis:side,role:"raw",color:drawn.line.color,dash:drawn.line.dash,marker:"circle",
        label:drawn.name,x:[...x.values],y:[...y.values],rows:[...ds.sourceRows],xUnit:x.unit,yUnit:y.unit,
        xQuantity:x.quantity||"",yQuantity:y.quantity||"",
        pin:{workbook_id:sheet.datasetId??sheet.key,version:sheet.rev,dataset_id:saved?.id,dataset_sha256:saved?.dataset_sha256,
          file:sheet.file,title:sheet.title,x_id:x.sourceId,y_id:y.sourceId,x_name:x.name,y_name:y.name}});
    }
  }
  return {name:main.label,plot:{kind:"workbook",axes,traces}};
}
function drawnTrace(d:Data,role:string):Trace {
  const curve=d as Partial<PlotData>;
  return {...base,role,label:curve.name||role,x:Array.from(curve.x as number[]),y:Array.from(curve.y as number[]),
    rows:curve.customdata?Array.from(curve.customdata as number[]):[],xUnit:"1",yUnit:"1",xQuantity:"",yQuantity:"",
    color:String(curve.line?.color??curve.marker?.color??"#176b73"),marker:curve.mode==="lines"?"none":role==="means"?"diamond":"circle",
    dash:curve.mode==="markers"?"none":"solid",pin:{}};
}
export function overlayTransfer(items:{title:string;fit:Fit}[],normalized:boolean,data:Data[],displayUnit="s"):Transfer {
  const axes={x:axis("Elapsed time",displayUnit), y1:normalized?axis("G / G(ref)","1"):axis("Relaxation modulus","MPa")};
  const traces=data.map(d=>{
    const i=Number((d as PlotData).legendgroup);
    const {title,fit:f}=items[i];
    const role=(d as PlotData).mode==="lines"?"fit":"measured";
    const tr=drawnTrace(d,role);
    const temp=f.mapping.temperature_c;
    const duplicate=items.some((item,j)=>i!==j && item.fit.mapping.temperature_c===temp);
    const label=(duplicate?title+" · ":"")+temp+" °C";
    return {...tr,label:label+(role==="fit"?" fit":""),inLegend:role!=="fit",xUnit:"s",yUnit:axes.y1.unit,
      xQuantity:"Time",yQuantity:normalized?"Normalized modulus":"Relaxation modulus",
      pin:{title,workbook_id:f.workbook_id,dataset_id:f.dataset_id,dataset_sha256:f.dataset_sha256,source_sha256:f.source_sha256,
        run_id:f.run_id,revision_id:f.revision_id,fit_digest:f.fit_digest,definition:f.tau_definition,mapping:f.mapping,
        reference_time_s:f.results.reference_time_s,reference_modulus_mpa:f.results.reference_modulus_mpa}};
  });
  return {name:"Stress relaxation",plot:{kind:"relaxation",axes,traces}};
}
export function kineticTransfer(result:Regression,data:Data[]):Transfer {
  const {csv,...kinetics}=result;
  const kind=kinetics.report.kinetic_model as "Arrhenius"|"VFT";
  const axes={x:axis("1000 / T","K⁻¹"),y1:axis("ln(τ / s)","1")};
  const traces=data.map((d,i)=>({...drawnTrace(d,i===0?"observations":(d as PlotData).mode==="lines"?"regression":"means"),
    size:5,xUnit:"K⁻¹",xQuantity:"Scaled inverse temperature",yQuantity:"Log relaxation time",
    pin:{comparison_id:kinetics.id||undefined}}));
  return {name:kinetics.id?kinetics.name:kind,plot:{kind,axes,traces,kinetics}};
}
