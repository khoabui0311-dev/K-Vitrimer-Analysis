import {axisDefaults,displayValues,unitFactor} from "./axisControls.ts";
import type {Axis,Trace,Transfer} from "./figureTransfer";
import type {RheologyRun,RheologyResults} from "./rheologyTypes";

const signals={
  storage_modulus_pa:["G′","Storage modulus","Pa"],
  loss_modulus_pa:["G″","Loss modulus","Pa"],
  complex_modulus_pa:["|G*|","Complex modulus magnitude","Pa"],
  tan_delta:["tan δ","Loss factor","1"],
  complex_viscosity_pa_s:["|η*|","Complex viscosity magnitude","Pa·s"],
} as const;
type Signal=keyof typeof signals;
export const modes={
  sweep:"G′, G″ and tan δ",
  moduli:"G′ and G″",
  complex:"Complex modulus |G*|",
  lossFactor:"Loss factor tan δ",
  viscosity:"Complex viscosity |η*|",
};
export type Display={
  mode:keyof typeof modes;xUnit:string;modulusUnit:string;viscosityUnit:string;
  logX:boolean;logY:boolean;logTan:boolean;
};
export function defaults(xUnit:string,modulusUnit:string):Display {
  return {mode:"sweep",xUnit,modulusUnit,viscosityUnit:"Pa·s",logX:true,logY:true,logTan:false};
}
const fields:Record<Display["mode"],Signal[]>={
  sweep:["storage_modulus_pa","loss_modulus_pa","tan_delta"],
  moduli:["storage_modulus_pa","loss_modulus_pa"],
  complex:["complex_modulus_pa"],lossFactor:["tan_delta"],viscosity:["complex_viscosity_pa_s"],
};
const colors=["#126a77","#ba581d","#5556a8","#ae3c74","#408345","#2c6dad","#643e27","#95701c"];
const xTitle=(unit:string)=>unit==="rad/s"||unit==="Hz"?"Frequency":
  unit==="%"||unit==="fraction"?"Strain amplitude":"Stress amplitude";
const axis=(title:string,unit:string,log:boolean):Axis=>({...axisDefaults(),title,unit,scale:log?"log":"linear"});

export function rheologyAxes(d:Display) {
  const x=axis(xTitle(d.xUnit),d.xUnit,d.logX);
  const tan=axis("tan δ","1",d.logTan);
  const y1=d.mode==="lossFactor"?tan:d.mode==="viscosity"?axis("|η*|",d.viscosityUnit,d.logY):
    axis(d.mode==="complex"?"|G*|":"G′ and G″",d.modulusUnit,d.logY);
  return {x,y1,...(d.mode==="sweep"?{y2:tan}:{})};
}

// Display-only transforms. Strain conversion stays local so the workbook's
// independent transmittance declarations keep their previous meaning.
export function shown(values:(number|null)[],unit:string,target:Axis) {
  const scale=unit==="%" && target.unit==="fraction" ? 0.01 :
    unit==="fraction" && target.unit==="%" ? 100 : unitFactor(unit,target.unit);
  return displayValues(values.map(v=>v??NaN),target,1/scale).y;
}

function series(result:RheologyResults,signal:Signal) {
  const source=result[signal], rows:number[]=[], x:(number|null)[]=[], y:(number|null)[]=[];
  if(!source || source.length!==result.source_rows.length || result.x.length!==source.length)
    throw Error("Rheology series and workbook rows must have the same length.");
  const gaps=new Set(result.masked_brackets?.map(pair=>pair.join("/")));
  result.source_rows.forEach((row,i)=>{
    if(i>0&&gaps.has(result.source_rows[i-1]+"/"+row)) {
      // Mark a path break at the left boundary. No fabricated observation.
      rows.push(result.source_rows[i-1]);x.push(null);y.push(null);
    }
    rows.push(row);x.push(result.x[i]);y.push(source[i]);
  });
  return {rows,x,y};
}

export function rheologyTransfer(reports:RheologyRun[],display:Display):Transfer {
  const first=reports[0];
  if(!first||reports.some(r=>r.results.x_unit!==first.results.x_unit||r.config.method!==first.config.method))
    throw Error("Compare sweeps with the same method and amplitude type.");
  const axes=rheologyAxes(display);
  // Keep the temperature visible for long workbook titles. Distinguish
  // same-named replicates without changing their saved sample identities.
  const labels=reports.map(r=>{
    const temp=r.config.conditions.temperature_c;
    return [r.sample_name?.slice(0,40),r.title.slice(0,40),temp==null?"":temp+" °C"]
      .filter(Boolean).join(" · ");
  });
  const traces:Trace[]=reports.flatMap((run,i)=>{
    const {id,dataset_id,dataset_sha256,source_sha256,workbook_id,sample_id,sample_name,title,digest,config,results}=run;
    const base=labels[i];
    const label=labels.indexOf(base)===labels.lastIndexOf(base)?base:base+" (#"+(i+1)+")";
    const pin={rheology_id:id,dataset_id,dataset_sha256,source_sha256,workbook_id,sample_id,sample_name,title,
      digest,config,engine:run.engine,selection_sha256:run.selection_sha256};
    return fields[display.mode].map((signal,j):Trace=>{
      const [symbol,yQuantity,yUnit]=signals[signal];
      return {...series(results,signal),xUnit:results.x_unit,xQuantity:xTitle(results.x_unit),yUnit,yQuantity,
        label:(label?label+" · ":"")+symbol,role:"rheology",visible:true,inLegend:true,
        axis:display.mode==="sweep"&&signal==="tan_delta"?"y2":"y1",
        color:colors[(reports.length===1?j:i)%colors.length],width:1.5,size:4,
        marker:["circle","square","diamond"][j],dash:["solid","dash","dot"][j],pin:{...pin,signal}};
    });
  });
  return {name:"Rheology · "+first.title,plot:{kind:"workbook",axes,traces}};
}
