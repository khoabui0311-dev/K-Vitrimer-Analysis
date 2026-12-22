// FTIR selections, result rows and figure transfer for the Workbook. Pure functions, no React.
// Limits are wavenumbers as decimal text. The server maps them to observed rows and does all calculations.
import {snapDrag} from "./ftirBandPlot.ts";
import {axisDefaults} from "./axisControls.ts";
import type {Trace,Transfer} from "./figureTransfer";

export type Pair=[string,string];
export type Band={name:string;anchors:Pair;band:Pair;peak?:string};
export type FtirSettings={method:"spectrum";columns:{wave:string;signal:string};convert?:string;bands:{anchors:Pair;band:Pair;peak?:string;name?:string}[];
  range?:Pair;polarity?:string;reference?:number;normalize?:string;tolerance:string};
type Cell={exact:string;float:number|null};
export type Measured={signal_type:string;reference:number|null;
  bands:{feature:string;peak_wavenumber_cm_inv:Cell;peak_height:Cell;signed_area:Cell}[];
  ratios:{target:number;reference:number;quantity:string;ratio:Cell}[]};
type Series={x:number[];y:number[];role:string;rows:number[];name:string;unit:string};
export type FtirReport={technique:"FTIR";method:string;label:string;title:string;config:FtirSettings;series:Series[];construction:Measured;
  metrics:{name:string;value:number;unit:string}[];warnings:string[];definition:string;digest:string;conditions:Record<string,unknown>;
  dataset_sha256:string;analysis_id?:string;dataset_id?:string;specimen_id?:string;created_at?:string};
type Amount={before:number;after:number;change:number;percent:number|null};
export type Change={bands:{position_cm_inv:Omit<Amount,"percent">&{sampling_step:number;within_sampling:boolean};height:Amount;area:Amount}[];
  ratios:(Amount&{target:number;quantity:string})[]};
export type Part="band"|"anchors"|"range"|"peak"|"zoom";

export const MAX_SPECTRA=8;
// Fixed order, checked for colour-vision separation. A spectrum keeps its colour when others are hidden.
export const COLORS=["#257de0","#f47230","#00b894","#f2a600","#ee7fac","#008a17","#6a4ce2","#ec4647"];
const units:Record<string,string>={absorbance:"AU",transmittance_percent:"%",arbitrary:"a.u."};

/** The measured axis without gaps, for snapping. */
export const finiteAxis=(x:(number|null)[])=>x.filter((v):v is number=>v!=null);

/** Two dragged positions become two observed wavenumbers, low first. */
export function snapPair(x:(number|null)[],a:number,b:number,minPoints:number):Pair {
  const r=snapDrag(finiteAxis(x),a,b,minPoints);
  if(!r.ok)throw Error(r.message);
  return r.values;
}
const near=(axis:number[],v:number)=>axis.reduce((best,x)=>Math.abs(x-v)<Math.abs(best-v)?x:best,axis[0]);
const low=(p:Pair)=>Math.min(+p[0],+p[1]), high=(p:Pair)=>Math.max(+p[0],+p[1]);
export const complete=(p:Pair)=>p.every(v=>v.trim()!==""&&Number.isFinite(+v));

/** Set integration limits or baseline anchors. Anchors follow only when the limits would leave them. */
export function setPart(band:Band,part:"band"|"anchors",pair:Pair):Band {
  const next={...band,[part]:pair};
  if(part==="band"&&(!complete(band.anchors)||low(band.anchors)>low(pair)||high(band.anchors)<high(pair)))
    next.anchors=complete(band.anchors)?[String(Math.min(low(band.anchors),low(pair))),String(Math.max(high(band.anchors),high(pair)))]:pair;
  return next;
}
/** A clicked peak. Without limits yet it proposes ±20 cm⁻¹ around the point, which stay visible and editable. */
export function setPeak(x:(number|null)[],band:Band,at:number):Band {
  const axis=finiteAxis(x), peak=near(axis,at);
  if(complete(band.band)&&low(band.band)<=peak&&peak<=high(band.band))return {...band,peak:String(peak)};
  const limits=snapPair(x,peak-20,peak+20,3);
  return {...band,peak:String(peak),band:limits,anchors:limits};
}
export const emptyBand=():Band=>({name:"",anchors:["",""],band:["",""]});

export function settings(columns:{wave:string;signal:string},bands:Band[],o:{convert?:string;range?:Pair;polarity?:string;reference?:number;
  normalize?:string;tolerance:string}):FtirSettings {
  if(!bands.length)throw Error("Add a band on the graph first.");
  const text=(p:Pair)=>p.map(v=>v.trim()) as Pair;
  bands.forEach((b,i)=>{if(!complete(b.band)||!complete(b.anchors))throw Error(`Band ${i+1} needs integration limits and two baseline anchors.`);});
  const range=o.range?.some(v=>v.trim())?text(o.range):undefined;
  if(range&&!complete(range))throw Error("Enter both ends of the spectrum range, or leave both empty.");
  return {method:"spectrum",columns,tolerance:o.tolerance.trim(),...(o.convert?{convert:o.convert}:{}),...(range?{range}:{}),
    ...(o.polarity?{polarity:o.polarity}:{}),...(o.reference?{reference:o.reference}:{}),...(o.normalize&&o.reference?{normalize:o.normalize}:{}),
    bands:bands.map(b=>({anchors:text(b.anchors),band:text(b.band),...(b.peak?{peak:b.peak}:{}),...(b.name.trim()?{name:b.name.trim()}:{})}))};
}

export type Row={label:string;unit:string;digits:number;cells:{value:number|null;change?:number;percent?:number|null;note?:string}[]};
/** One row per measured quantity and one cell per spectrum. Changes come from the server and refer to the first spectrum. */
export function resultRows(reports:FtirReport[],changes:Change[]):Row[] {
  const first=reports[0];
  if(!first)return [];
  const ref=first.config.reference, unit=units[first.construction.signal_type];
  const name=(i:number)=>`B${i+1}`+(first.config.bands[i]?.name?" "+first.config.bands[i].name:"")+(ref===i+1?" (ref)":"");
  const rows:Row[]=[];
  const add=(label:string,u:string,digits:number,value:(m:Measured)=>number|null|undefined,change:(c:Change)=>Partial<Amount>&{within_sampling?:boolean}|undefined)=>
    rows.push({label,unit:u,digits,cells:reports.map((r,j)=>{
      const c=j&&changes[j-1]?change(changes[j-1]):undefined;
      return {value:value(r.construction)??null,...(c?{change:c.change,percent:c.percent,...(c.within_sampling&&c.change?{note:"within one sampling step"}:{})}:{})};
    })});
  first.construction.bands.forEach((b,i)=>{
    add(`${name(i)} position`,"cm⁻¹",7,m=>m.bands[i]?.peak_wavenumber_cm_inv.float,c=>c.bands[i]?.position_cm_inv);
    add(`${name(i)} ${b.feature} height`,unit,5,m=>m.bands[i]?.peak_height.float,c=>c.bands[i]?.height);
    add(`${name(i)} area`,unit+"·cm⁻¹",5,m=>m.bands[i]?.signed_area.float,c=>c.bands[i]?.area);
  });
  first.construction.ratios.forEach((q,k)=>add(`${name(q.target)} / B${q.reference+1} ${q.quantity}`,"",5,
    m=>m.ratios[k]?.ratio.float,c=>c.ratios[k]));
  return rows;
}
export function resultCsv(reports:FtirReport[],changes:Change[]):string {
  const cell=(v:unknown)=>{
    const text=String(v??""), safe=typeof v==="string"&&/^[=+\-@]/.test(text)?"'"+text:text;
    return '"'+safe.replaceAll('"','""')+'"';
  };
  const lines:unknown[][]=[["spectrum","result","value","unit","change_vs_first","percent_change_vs_first","conversion","dataset_sha256","analysis_id","digest"]];
  const rows=resultRows(reports,changes);
  reports.forEach((r,j)=>rows.forEach(q=>{const c=q.cells[j];
    lines.push([r.title,q.label,c.value,q.unit||"1",c.change,c.percent,r.conditions.conversion,r.dataset_sha256,r.analysis_id,r.digest]);}));
  return "\ufeff"+lines.map(l=>l.map(cell).join(",")).join("\r\n")+"\r\n";
}

/** Plotted signals must share one unit. Others are named, not redrawn on a false scale. */
export const sameSignal=(a:FtirReport,b:FtirReport)=>a.construction.signal_type===b.construction.signal_type&&a.series[0].unit===b.series[0].unit;

export function ftirTransfer(reports:FtirReport[],step:number,reverse=true,colors=COLORS):Transfer {
  const first=reports[0], signal=first.series[0];
  const quantity=signal.name;
  const axis=(title:string,unit:string)=>({...axisDefaults(),title,unit});
  const traces:Trace[]=reports.flatMap((r,i)=>{
    // Exact constructions stay in the saved revision. Plotted values travel in x and y, without the offset.
    const {series,construction,...rest}=r, {rows,...pin}=rest as typeof rest&{rows?:number[]};
    return series.map((s,j)=>{
      const main=s.role==="signal", dot=s.role==="marker";
      return {x:s.x,y:s.y,rows:s.rows,role:s.role,xUnit:"cm⁻¹",yUnit:s.unit,xQuantity:"Wavenumber",yQuantity:quantity,axis:"y1" as const,
        label:main?r.title:r.title+" · "+s.name,visible:true,inLegend:main,color:colors[i%colors.length],
        width:main?1.5:1,marker:dot?"diamond":"none",size:dot?5:3,dash:dot?"none":main?"solid":"dash",
        ...(step*i?{offset:step*i}:{}),pin:{...pin,series_index:j}};
    });
  });
  return {name:"FTIR · "+first.title,plot:{kind:"FTIR",traces,axes:{x:{...axis("Wavenumber","cm⁻¹"),reverse},
    y1:axis(quantity+(step&&reports.length>1?", offset for clarity":""),signal.unit)}}};
}
