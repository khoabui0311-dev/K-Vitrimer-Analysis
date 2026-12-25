/** Plots of any workbook columns. Pure functions only: a draft of column choices becomes one frozen plot for the
 * Figure Composer, and the editor changes that plot. No value is averaged, sorted, smoothed or converted here.
 * What bars and bins show is calculated by the publication renderer from the chosen rows. */
import type {Axis,AxisSide,Snapshot,Trace,YSide} from "./figureTransfer.tsx";
import {axisDefaults,unitFactor} from "./axisControls.ts";
import {NO_UNIT,cellNumber,columnLabel,type WbDataset} from "./workbookModel.ts";

export type PlotType="line"|"scatter"|"linesymbol"|"step"|"bar"|"histogram";
export type BarOptions={arrangement:"grouped"|"stacked";basis:""|"values"|"mean"|"sum"|"count";error:""|"none"|"sd"|"se"|"ci95";width:number;gap:number};
export type Bins={mode:""|"count"|"width"|"edges";count?:number;width?:number;edges?:number[]};
export type HistogramOptions={bins:Bins;measure:"count"|"percent"|"density";arrangement:"overlay"|"stacked"|"grouped";unit:string;
  /** Values on a bin edge are compared as written. Plots without it come from a version that rounded the edges. */rule?:"decimal";/** Times in min and h are read as whole milliseconds where they are the stored number of one. */times?:"ms"};
/** An enlarged part of the same plot. Place in fractions of the plot area from its lower left corner, limits as typed. */
export type Inset={box:[number,number,number,number];axis:YSide;x:[string,string];y:[string,string]};
export type ErrorColumn={values:(number|null)[];unit:string;name:string;id:string};
/** One curve. Columns are named by their stable keys; "row" as X is the row number. */
export type SeriesDraft={id:string;sheet:string;x:string;y:string;yerr:string;yminus:string;xerr:string;rows:string;type:""|PlotType;axis:YSide;label:string};
export type PlotDraft={type:PlotType;positions:"number"|"category";series:SeriesDraft[];bars:BarOptions;histogram:Omit<HistogramOptions,"unit">;
  axes:Partial<Record<AxisSide,Partial<Axis>>>};

export const typeNames:Record<PlotType,string>={line:"Line",scatter:"Scatter",linesymbol:"Line + symbol",step:"Step",bar:"Bars",histogram:"Histogram"};
export const sideNames:Record<AxisSide,string>={x:"X",y1:"Left Y",y2:"Right Y",y3:"Third Y"};
export const Y_SIDES=["y1","y2","y3"] as const;
export const defaultSide=(s:YSide)=>s==="y1"?"left":"right";
export const measureNames={count:"Count",percent:"Percent",density:"Density"};
const COLORS=["#126a77","#ba581d","#5556a8","#ae3c74","#408345","#2c6dad","#95701c","#935688"];
const MARKERS=["circle","square","triangle","diamond"];

export const newSeries=(sheet:WbDataset|undefined,id:string,y?:string):SeriesDraft=>({id,sheet:sheet?.key??"",x:sheet?.plot.x??"",y:y??"",
  yerr:"",yminus:"",xerr:"",rows:"",type:"",axis:"y1",label:""});
export function newDraft(sheet:WbDataset|undefined):PlotDraft {
  const chosen=sheet?[...sheet.plot.y,...sheet.plot.y2]:[];
  const series=(chosen.length?chosen:[""]).map((y,i)=>({...newSeries(sheet,"s"+(i+1),y),axis:(sheet?.plot.y2.includes(y)?"y2":"y1") as YSide}));
  return {type:"linesymbol",positions:"number",series,bars:{arrangement:"grouped",basis:"",error:"",width:.8,gap:.05},
    histogram:{bins:{mode:""},measure:"count",arrangement:"overlay"},axes:{}};
}
export const nextId=(d:PlotDraft)=>"s"+(1+Math.max(0,...d.series.map(s=>Number(s.id.slice(1)))));

/** "1-20, 25" as row numbers in the order of the sheet. Empty means every row. */
export function parseRows(text:string,total:number):number[] {
  if(!text.trim())return Array.from({length:total},(_,i)=>i+1);
  const rows=new Set<number>();
  for(const part of text.split(/[,;]/).map(p=>p.trim()).filter(Boolean)) {
    const m=/^(\d+)(?:\s*[-–:]\s*(\d+))?$/.exec(part);
    if(!m)throw Error(`“${part}” is not a row or a range such as 1-20.`);
    const from=Number(m[1]),to=Number(m[2]??m[1]);
    if(from<1||to<from||to>total)throw Error(`Rows ${part} are outside 1-${total}.`);
    for(let r=from;r<=to;r++)rows.add(r);
  }
  if(!rows.size)throw Error("Choose at least one row.");
  return [...rows].sort((a,b)=>a-b);
}
export function rowText(rows:number[]) {
  const parts:string[]=[];
  for(let i=0;i<rows.length;) {
    let j=i;
    while(rows[j+1]===rows[j]+1)j++;
    parts.push(j>i?rows[i]+"-"+rows[j]:String(rows[i]));
    i=j+1;
  }
  return parts.join(", ");
}
/** Rows of a sheet without the empty ones at its end. */
export function usedRows(d:WbDataset) {
  let end=d.cells.length;
  while(end>1&&d.cells[end-1].every(c=>!c.trim()))end--;
  return end;
}
const at=(d:WbDataset,key:string)=>d.columns.findIndex(c=>c.key===key);
const unitOf=(d:WbDataset,i:number)=>d.columns[i].unit.trim()||NO_UNIT;

/** One curve per entry of a column, each with the row numbers it had. */
export function splitBy(draft:PlotDraft,id:string,sheet:WbDataset,column:string):PlotDraft {
  const s=draft.series.find(v=>v.id===id)!, j=at(sheet,column), groups=new Map<string,number[]>();
  for(const r of parseRows(s.rows,usedRows(sheet))) {
    const name=(sheet.cells[r-1][j]??"").trim();
    if(name)groups.set(name,[...(groups.get(name)??[]),r]);
  }
  if(!groups.size)throw Error(`“${columnLabel(sheet.columns[j],j)}” has no entries in these rows.`);
  if(draft.series.length-1+groups.size>80)throw Error(`“${columnLabel(sheet.columns[j],j)}” has ${groups.size} different entries. A plot takes up to 80 curves.`);
  const next={...draft,series:[...draft.series]};
  const parts=[...groups].map(([label,rows],i)=>({...s,id:i?"s"+(Number(nextId(draft).slice(1))+i-1):s.id,label,rows:rowText(rows)}));
  next.series.splice(draft.series.indexOf(s),1,...parts);
  return next;
}

const LOOK:Record<PlotType,Partial<Trace>>={line:{plot:"curve",marker:"none",dash:"solid",step:undefined},scatter:{plot:"curve",dash:"none",step:undefined,markEvery:undefined},
  linesymbol:{plot:"curve",dash:"solid",step:undefined},step:{plot:"curve",marker:"none",dash:"solid",step:"after"},bar:{plot:"bar"},histogram:{plot:"histogram"}};
export const typeOf=(t:Trace):PlotType=>t.plot==="bar"||t.plot==="histogram"?t.plot:t.step?"step":t.dash==="none"?"scatter":t.marker==="none"?"line":"linesymbol";

/** Y title and unit of a histogram or of counted rows follow from what is shown. */
export function settle(p:Snapshot):Snapshot {
  if(p.kind!=="plot"||!p.histogram)return p;
  const x=p.axes.x.unit, unit=p.histogram.measure==="count"?"1":p.histogram.measure==="percent"?"%":["","1",NO_UNIT].includes(x)?"1":"1/"+x;
  return p.axes.y1.unit===unit?p:{...p,axes:{...p.axes,y1:{...p.axes.y1,unit,rangeMode:"auto",min:"",max:"",tickSpacing:"",base:undefined}}};
}
export const fits=(from:string,to:string)=>{try{unitFactor(from,to);return true;}catch{return false;}};
const counted=(p:Pick<Snapshot,"bars">,t:Pick<Trace,"plot">)=>t.plot==="bar"&&p.bars?.basis==="count";
const quantity=(t:Trace)=>t.yQuantity||String(t.pin.y_name??t.label);
const autoAxis=(title:string,unit:string):Axis=>({...axisDefaults(),title,unit});
const yAxis=(p:Pick<Snapshot,"bars">,on:Trace[]):Axis=>on.some(t=>counted(p,t))?autoAxis("Number of values","1"):
  autoAxis([...new Set(on.map(quantity))].slice(0,3).join(" / "),on[0].yUnit);

/** The chosen columns as one plot, or the reasons why it cannot be drawn yet. */
export function buildPlotFromColumns(draft:PlotDraft,sheets:WbDataset[]):{plot?:Snapshot;errors:string[];warnings:string[]} {
  const errors:string[]=[], warnings:string[]=[], traces:Trace[]=[];
  const histogram=draft.type==="histogram", mode=histogram?"histogram":draft.positions;
  if(!draft.series.length)errors.push("Add a curve.");
  const hasBars=!histogram&&draft.series.some(s=>(s.type||draft.type)==="bar");
  draft.series.forEach((s,i)=>{
    const name=s.label.trim()||"Curve "+(i+1), sheet=sheets.find(d=>d.key===s.sheet);
    const fail=(text:string)=>{errors.push(name+" · "+text);};
    if(!sheet){fail("Its sheet was closed. Choose another one.");return;}
    const type=histogram?"histogram":(s.type&&s.type!=="histogram"?s.type:draft.type);
    const find=(key:string,what:string,required=true)=>{
      const j=key?at(sheet,key):-1;
      if(j<0&&(required||key))fail(key?`The ${what} column was removed. Choose another one.`:`Choose the ${what} column.`);
      return j;
    };
    const before=errors.length;
    const yj=find(s.y,histogram?"values":"Y"), rowX=s.x==="row"&&mode==="number", xj=histogram||rowX?-1:find(s.x,mode==="category"?"category":"X");
    // Hidden choices of another plot type stay in the draft and are not used.
    const ej=histogram?-1:find(s.yerr,"error",false), mj=histogram||!s.yerr?-1:find(s.yminus,"lower error",false), xe=histogram||type==="bar"||mode!=="number"?-1:find(s.xerr,"X error",false);
    let rows:number[]=[];
    try{rows=parseRows(s.rows,usedRows(sheet));}catch(e){fail((e as Error).message);}
    if(errors.length>before)return;
    const values=(j:number)=>rows.map(r=>cellNumber(sheet.cells[r-1][j]??""));
    const text=(j:number)=>rows.map(r=>(sheet.cells[r-1][j]??"").trim()||null);
    const label=(j:number)=>columnLabel(sheet.columns[j],j);
    for(const j of new Set([yj,...(mode==="number"?[xj]:[]),ej,mj,xe].filter(v=>v>=0))) {
      const bad=rows.filter(r=>(sheet.cells[r-1][j]??"").trim()&&cellNumber(sheet.cells[r-1][j])===null);
      if(bad.length)warnings.push(`${sheet.title} · ${bad.length} cell(s) of “${label(j)}” are not numbers (first: row ${bad[0]}, “${sheet.cells[bad[0]-1][j].trim().slice(0,20)}”) and stay empty.`);
    }
    const saved=sheet.dirty?null:sheet.saved, column=(j:number)=>sheet.columns[j];
    const error=(j:number):ErrorColumn=>({values:values(j),unit:unitOf(sheet,j),name:label(j),id:column(j).key});
    const source=histogram?yj:xj;
    traces.push({x:histogram?values(yj):mode==="category"?[]:rowX?[...rows]:values(xj),y:histogram?[]:values(yj),rows,
      ...(mode==="category"?{categories:text(xj)}:{}),
      ...(ej>=0?{errors:{y:error(ej),...(mj>=0?{yMinus:error(mj)}:{}),...(xe>=0?{x:error(xe)}:{})}}:xe>=0?{errors:{x:error(xe)}}:{}),
      color:COLORS[i%COLORS.length],width:1.2,size:4,dash:"solid",visible:true,inLegend:true,
      label:s.label.trim()||(new Set(draft.series.map(v=>v.sheet)).size>1?sheet.title+" · ":"")+label(yj),
      axis:histogram?"y1":s.axis,role:"data",xUnit:rowX?"1":unitOf(sheet,source),yUnit:unitOf(sheet,yj),
      xQuantity:rowX?"Row number":column(source).quantity.trim(),yQuantity:column(yj).quantity.trim(),
      pin:{workbook_id:sheet.datasetId??sheet.key,version:sheet.rev,dataset_id:saved?.id,dataset_sha256:saved?.dataset_sha256,file:sheet.file,title:sheet.title,
        x_id:rowX?"row":column(source).key,y_id:column(yj).key,x_name:rowX?"Row number":label(source),y_name:label(yj)},
      marker:MARKERS[i%MARKERS.length],...LOOK[type]} as Trace);
  });
  if(hasBars) {
    if(!draft.bars.basis)errors.push("Choose what the bars show.");
    if(draft.bars.basis==="mean"&&!draft.bars.error)errors.push("Choose the error bars of the means, or none.");
    if(draft.bars.basis&&draft.bars.basis!=="values"&&traces.some(t=>t.plot==="bar"&&t.errors))errors.push("An error column belongs to single values. Let the bars show single values, or remove the error column.");
  }
  const bins=draft.histogram.bins;
  if(histogram&&(!bins.mode||bins[bins.mode]===undefined))errors.push("Choose the bins of the histogram.");
  if(errors.length||!traces.length)return {errors:[...new Set(errors)],warnings:[...new Set(warnings)]};

  const shell={bars:hasBars?{...draft.bars,error:draft.bars.basis==="mean"?draft.bars.error:"none" as const}:undefined};
  const x=traces[0], xName=mode==="number"||histogram?[...new Set(traces.map(t=>t.xQuantity||String(t.pin.x_name)))].slice(0,3).join(" / "):x.xQuantity||String(x.pin.x_name);
  const used=Y_SIDES.filter(side=>traces.some(t=>t.axis===side));
  const axes={x:autoAxis(xName,mode==="category"&&x.xUnit===NO_UNIT?"1":x.xUnit),y1:autoAxis("","1")} as Snapshot["axes"];
  for(const side of used)axes[side]=histogram?autoAxis(measureNames[draft.histogram.measure],"1"):
    {...yAxis(shell,traces.filter(t=>t.axis===side)),...(used.length>1?{color:traces.find(t=>t.axis===side)!.color}:{})};
  for(const side of ["x",...used] as AxisSide[])axes[side]={...axes[side]!,...draft.axes[side]};
  if(mode==="category")Object.assign(axes.x,{scale:"linear",rangeMode:"auto",min:"",max:"",tickSpacing:""});
  for(const t of traces) {
    if(mode!=="category"&&!fits(t.xUnit,axes.x.unit))errors.push(`“${t.label}” has X in ${t.xUnit}, the X axis is in ${axes.x.unit}. Choose columns of one quantity.`);
    if(!histogram&&!counted(shell,t)&&!fits(t.yUnit,axes[t.axis]!.unit))errors.push(`“${t.label}” is in ${t.yUnit}, the ${sideNames[t.axis]} axis is in ${axes[t.axis]!.unit}. Assign it to another axis.`);
    for(const [k,e] of Object.entries(t.errors??{}))if(!fits(e.unit,k==="x"?t.xUnit:t.yUnit))errors.push(`“${t.label}”: the error column “${e.name}” is in ${e.unit}, the values are in ${k==="x"?t.xUnit:t.yUnit}.`);
  }
  if(errors.length)return {errors,warnings:[...new Set(warnings)]};
  const plot=settle({kind:"plot",x_mode:mode,axes,traces,...(shell.bars?{bars:shell.bars}:{}),
    ...(histogram?{histogram:{...draft.histogram,unit:x.xUnit,rule:"decimal" as const,times:"ms" as const}}:{})});
  return {plot,errors,warnings:[...new Set(warnings)]};
}

// ------------------------------------------------------------------ changes in Figure Studio
const change=(p:Snapshot,i:number,patch:Partial<Trace>)=>p.traces.map((t,j)=>i===j?{...t,...patch}:t);
/** Another plot type for one curve. Its values and rows stay as they are. */
export function withType(p:Snapshot,i:number,type:PlotType):Snapshot {
  const t=p.traces[i], look={...LOOK[type]};
  if((type==="scatter"||type==="linesymbol")&&t.marker==="none")look.marker=MARKERS[i%MARKERS.length];
  if((type==="line"||type==="linesymbol"||type==="step")&&t.dash!=="none")look.dash=t.dash;
  const bars=type==="bar"&&!p.bars?{bars:{arrangement:"grouped" as const,basis:"values" as const,error:"none" as const,width:.8,gap:.05}}:{};
  return {...p,...bars,traces:change(p,i,look)};
}
export type AxisProposal={assign:Record<string,YSide>;axes:{side:YSide;unit:string;names:string[]}[];unset:string[];units:number};
/** Y axes that keep different units apart, for curves that now share an axis although their units do not fit. It is only
 * an offer: nothing is assigned here. A column without a unit is named and stays where it is. Null: nothing to separate. */
export function proposeAxes(draft:PlotDraft,sheets:WbDataset[]):AxisProposal|null {
  if(draft.type==="histogram")return null;
  const curves=draft.series.flatMap((s,i)=>{
    const sheet=sheets.find(d=>d.key===s.sheet), j=sheet?at(sheet,s.y):-1;
    if(j<0)return [];
    const counts=(s.type||draft.type)==="bar"&&draft.bars.basis==="count";
    return [{s,unit:counts?"1":unitOf(sheet!,j),name:s.label.trim()||columnLabel(sheet!.columns[j],j)||"Curve "+(i+1)}];
  });
  const apart=(a:string,b:string)=>a===NO_UNIT||b===NO_UNIT?a!==b:!fits(a,b);
  if(!curves.some((a,i)=>curves.some((b,j)=>j<i&&a.s.axis===b.s.axis&&apart(a.unit,b.unit))))return null;
  const groups:{unit:string;curves:typeof curves}[]=[];
  for(const c of curves.filter(v=>v.unit!==NO_UNIT)) {
    const group=groups.find(g=>!apart(g.unit,c.unit));
    if(group)group.curves.push(c);else groups.push({unit:c.unit,curves:[c]});
  }
  const unset=curves.filter(c=>c.unit===NO_UNIT).map(c=>c.name), axes=groups.slice(0,3).map((g,i)=>({side:Y_SIDES[i],unit:g.unit,names:g.curves.map(c=>c.name)}));
  return {axes:groups.length>3?[]:axes,unset,units:groups.length,
    assign:groups.length>3?{}:Object.fromEntries(groups.flatMap((g,i)=>g.curves.map(c=>[c.s.id,Y_SIDES[i]])))};
}
/** The proposal, once a person has accepted it. Limits, unit and title typed for an axis go when other curves move onto it. */
export function withProposal(draft:PlotDraft,p:AxisProposal):PlotDraft {
  const on=(series:SeriesDraft[],side:YSide)=>series.filter(s=>s.axis===side).map(s=>s.id).join();
  const series=draft.series.map(s=>p.assign[s.id]?{...s,axis:p.assign[s.id]}:s), axes={...draft.axes};
  for(const side of Y_SIDES)if(on(series,side)!==on(draft.series,side))delete axes[side];
  return {...draft,series,axes};
}
/** Another rule for what bars show. Counts have an axis of their own kind, all other rules keep the unit of the values. */
export function withBars(p:Snapshot,patch:Partial<BarOptions>):Snapshot {
  const next={...p,bars:{...p.bars!,...patch}}, axes={...p.axes};
  // The error of a mean is asked for, each time means are chosen.
  if(patch.basis&&patch.basis!==p.bars!.basis)next.bars.error=patch.basis==="mean"?"":"none";
  if((next.bars.basis==="count")!==(p.bars!.basis==="count"))for(const side of Y_SIDES) {
    const on=p.traces.filter(t=>t.axis===side);
    if(on.length&&on.every(t=>t.plot==="bar"))axes[side]={...yAxis(next,on),side:axes[side]?.side,offset:axes[side]?.offset,color:axes[side]?.color};
  }
  return {...next,axes};
}
/** Whether a curve can stand on an axis: it is free, or it shows a compatible unit. */
export function accepts(p:Snapshot,i:number,side:YSide) {
  const others=p.traces.filter((t,j)=>j!==i&&t.axis===side), a=p.axes[side], t=p.traces[i];
  return !p.histogram&&(!others.length||!a||(counted(p,t)?a.unit==="1":fits(t.yUnit,a.unit)));
}
/** Assign a curve to a Y axis. An axis without other curves takes its title and unit from the curve. */
export function withAxis(p:Snapshot,i:number,side:YSide):Snapshot {
  if(p.traces[i].axis===side||!accepts(p,i,side))return p;
  const t=p.traces[i], old=p.axes[side], free=!p.traces.some((o,j)=>j!==i&&o.axis===side);
  const keep=old&&(counted(p,t)?old.unit==="1":fits(t.yUnit,old.unit));
  const next=free&&!keep?{...yAxis(p,[t]),side:old?.side,offset:old?.offset,color:t.color}:old;
  return {...p,axes:{...p.axes,[side]:next},traces:change(p,i,{axis:side})};
}
export const barsOn=(p:Snapshot,side:YSide)=>p.traces.some(t=>t.axis===side&&(t.plot==="bar"||t.plot==="histogram"));
/** An automatic title follows the measure. A typed one stays. */
export function withMeasure(p:Snapshot,patch:Partial<HistogramOptions>):Snapshot {
  const old=p.histogram!, y=p.axes.y1, auto=y.title===measureNames[old.measure];
  return {...p,histogram:{...old,...patch,rule:"decimal"},...(patch.measure&&auto?{axes:{...p.axes,y1:{...y,title:measureNames[patch.measure]}}}:{})};
}
export const usedSides=(p:Snapshot)=>(["x",...Y_SIDES] as AxisSide[]).filter(s=>p.axes[s]&&(p.kind!=="plot"||s==="x"||p.traces.some(t=>t.axis===s)));
/** A second plot can join when it has the same kind of X, the same rules and units that fit. */
export const canJoin=(a:Snapshot,b:Snapshot)=>a.x_mode===b.x_mode&&!a.histogram&&JSON.stringify(a.bars??b.bars)===JSON.stringify(b.bars??a.bars)&&!(b.bars&&!a.bars)&&
  b.traces.every(t=>(a.x_mode==="category"||fits(t.xUnit,a.axes.x.unit))&&a.axes[t.axis]&&(counted(b,t)?a.axes[t.axis]!.unit==="1":fits(t.yUnit,a.axes[t.axis]!.unit)));
