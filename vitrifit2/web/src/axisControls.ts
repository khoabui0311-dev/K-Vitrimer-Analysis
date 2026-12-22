// Display-only model. Values, row identity, analysis mappings and results are never edited.
import {DMA_UNITS} from "./dmaFigure.ts";

export type AxisSettings={scale:"linear"|"log";rangeMode:"auto"|"manual";min:string;max:string;tickSpacing:string;reverse:boolean};
export type PlotVariable={id:string;quantity?:string;sourceId?:string;name:string;unit:string;values:readonly number[];dash?:"solid"|"dot"|"dash";displayOffset?:number;unshiftedValues?:readonly number[]};
export type PlotDataset={id:string;label:string;variables:PlotVariable[];sourceRows:readonly number[];physicalRows?:readonly number[];mode?:"lines"|"markers"|"lines+markers";color?:string;markerSize?:number};
export type AxisChoice=AxisSettings&{variables:string[];unit:string};
export type PlotSettings={x:AxisChoice;y1:AxisChoice;y2:AxisChoice};
export const axisDefaults=():AxisSettings=>({scale:"linear",rangeMode:"auto",min:"",max:"",tickSpacing:"",reverse:false});
const groups:Record<string,Record<string,number>>={modulus:DMA_UNITS,power:{W:1,mW:.001},mass:{mg:1,g:1000,"µg":.001},massRate:{"mg/s":1,"mg/min":1/60},percentRate:{"%/s":1,"%/min":1/60},specificPower:{"W/g":1,"mW/mg":1},
  temperature:{"°C":1},time:{s:1,min:60,h:3600},dimensionless:{"1":1,dimensionless:1},row:{row:1},
  frequency:{Hz:2*Math.PI,"rad/s":1},viscosity:{"Pa·s":1,"mPa·s":.001,"kPa·s":1e3},
  wavenumber:{"cm-1":1,"cm⁻¹":1},wavelength:{"µm":1},absorbance:{AU:1},transmittance_percent:{"%":1},transmittance_fraction:{fraction:1}};
export function unitChoices(unit:string){return Object.values(groups).find(g=>unit in g)?Object.keys(Object.values(groups).find(g=>unit in g)!):[unit];}
// Units in which a transferred curve can join an existing panel. Strain amplitude may be
// shown in % or as a fraction. Other % data (transmittance) keep their own declaration.
export function overlayUnits(unit:string,role:string){
  return role==="rheology"&&(unit==="%"||unit==="fraction")?["%","fraction"]:unitChoices(unit);
}
export function unitFactor(from:string,to:string){
  if(from===to)return 1;
  const group=Object.values(groups).find(g=>from in g&&to in g);
  if(!group)throw Error(`Incompatible display units: ${from} and ${to}.`);
  return group[from]/group[to];
}
export type Variable={label:string;dimension:string;unit:string;values:readonly number[];rows?:readonly number[]};
export type CoreAxis={scale:"linear"|"log";range:readonly number[]|null;reversed:boolean;tickSpacing?:number|null};
export type CoreSettings={x:CoreAxis&{variable:string;unit?:string};y1:CoreAxis&{variables:string[];unit:string};y2:(CoreAxis&{variables:string[];unit:string})|null};
export function displayValues(values:readonly number[],axis:Pick<CoreAxis,"scale">,factor=1){
  if(!Number.isFinite(factor)||factor<=0)throw Error("Display conversion factor must be finite and positive.");
  const hidden={nonfinite:0,nonpositive_on_log:0,underflow:0};
  const y=values.map(v=>{
    const n=v/factor;
    if(typeof v!=="number"||!Number.isFinite(v)||!Number.isFinite(n)){hidden.nonfinite++;return null;}
    if(v!==0&&n===0){hidden.underflow++;return null;}
    if(axis.scale==="log"&&n<=0){hidden.nonpositive_on_log++;return null;}
    return n;
  });
  return {y,hidden};
}
const numeric=(s:string)=>s.trim()!==""&&Number.isFinite(Number(s))?Number(s):NaN;
// CHP-ASSEMBLY-01: a unit outside the known groups is its own single-unit dimension ("custom:<unit>").
// It plots only in that exact unit and never shares an axis with another unit; nothing is converted.
const dimension=(unit:string)=>Object.keys(groups).find(k=>unit in groups[k])??(unit?"custom:"+unit:"unknown");
const unitsOf=(dim:string)=>groups[dim]??(dim.startsWith("custom:")?{[dim.slice(7)]:1}:undefined);
export function validateAxisSettings(settings:CoreSettings,variables:Record<string,Variable>){
  const errors:{axis:string;code:string}[]=[];
  const add=(axis:string,code:string)=>errors.push({axis,code});
  for(const key of ["x","y1","y2"] as const){
    const axis=settings[key];if(!axis)continue;
    const ids=key==="x"?[settings.x.variable]:(axis as CoreSettings["y1"]).variables;
    if(!Array.isArray(ids)||ids.length===0)add(key,"no_variable");
    const known=(ids??[]).filter(id=>id in variables);
    if(known.length!==(ids??[]).length)add(key,"unknown_variable");
    const dims=new Set(known.map(id=>variables[id].dimension));
    if(dims.size>1)add(key,"mixed_dimensions_on_axis");
    else if(dims.size===1){
      const units=unitsOf([...dims][0]),unit=axis.unit??variables[known[0]].unit;
      if(!units||!(unit in units))add(key,"unit_not_valid_for_variable");
    }
    if(!["linear","log"].includes(axis.scale))add(key,"unknown_scale");
    if(typeof axis.reversed!=="boolean")add(key,"reversed_not_boolean");
    if(axis.range!==null){
      if(!Array.isArray(axis.range)||axis.range.length!==2)add(key,"range_shape");
      else if(axis.range.some(n=>typeof n!=="number"||!Number.isFinite(n)))add(key,"range_not_finite");
      else {
        if(axis.range[0]>=axis.range[1])add(key,"range_not_increasing");
        if(axis.scale==="log"&&axis.range[0]<=0)add(key,"log_range_nonpositive");
      }
    }
    if(axis.tickSpacing!=null){
      if(!Number.isFinite(axis.tickSpacing)||axis.tickSpacing<=0)add(key,"tick_spacing_positive");
      else {
        let lo=Infinity,hi=-Infinity;
        for(const id of known)for(const value of variables[id].values){
          let n=value;
          try{n*=unitFactor(variables[id].unit,axis.unit??variables[id].unit);}catch{continue;}
          if(Number.isFinite(n)&&(axis.scale!=="log"||n>0)){lo=Math.min(lo,n);hi=Math.max(hi,n);}
        }
        if(axis.range?.length===2){lo=axis.range[0];hi=axis.range[1];}
        if(hi>lo&&(!Number.isFinite((hi-lo)/axis.tickSpacing)||(hi-lo)/axis.tickSpacing>1000))add(key,"too_many_ticks");
      }
    }
  }
  const ys=[...(settings.y1.variables??[]),...(settings.y2?.variables??[])];
  if(new Set(ys).size!==ys.length)add("y","duplicate_y_variable");
  if(ys.includes(settings.x.variable))add("y","same_variable_on_x_and_y");
  return errors.length?{ok:false as const,errors}:{ok:true as const};
}
const explanations:Record<string,string>={
  no_variable:"Select at least one variable.",unknown_variable:"Unknown display variable.",
  mixed_dimensions_on_axis:"Incompatible variable dimensions on one axis.",unit_not_valid_for_variable:"Incompatible display unit for the selected variable.",
  unknown_scale:"Choose linear or logarithmic scale.",reversed_not_boolean:"Reverse axis must be a boolean.",
  range_shape:"Supply both minimum and maximum.",range_not_finite:"Minimum and maximum must be finite numbers.",
  range_not_increasing:"Minimum must be less than maximum.",log_range_nonpositive:"Logarithmic limits must both be positive (displayed values, not exponents).",
  tick_spacing_positive:"Tick spacing must be finite and positive.",too_many_ticks:"Tick spacing would create more than 1000 intervals; use a larger spacing or automatic ticks.",
  duplicate_y_variable:"A variable cannot appear on both Y axes or more than once.",same_variable_on_x_and_y:"Choose different variables for X and Y."};
export function axisLayout(settings:CoreSettings,variables:Record<string,Variable>){
  const checked=validateAxisSettings(settings,variables);
  if(!checked.ok)throw Error(checked.errors.map(e=>`${e.axis.toUpperCase()}: ${explanations[e.code]}`).join(" "));
  const layout:Record<string,any>={};
  for(const key of ["x","y1","y2"] as const){
    const a=settings[key];if(!a)continue;
    const ids=key==="x"?[settings.x.variable]:(a as CoreSettings["y1"]).variables;
    const unit=a.unit??variables[ids[0]].unit;
    const out:any={type:a.scale,autorange:a.reversed?"reversed":true,tickmode:"auto",automargin:true,title:{text:ids.map(id=>variables[id].label).join(" / ")+` (${unit})`}};
    if(a.range){const r=a.range.map(n=>a.scale==="log"?Math.log10(n):n);out.range=a.reversed?r.reverse():r;out.autorange=false;}
    if(a.tickSpacing!=null){out.tickmode="linear";out.dtick=a.scale==="log"?"L"+a.tickSpacing:a.tickSpacing;out.tick0=a.range?.[0]??0;}
    if(key==="y2")Object.assign(out,{overlaying:"y",side:"right",showgrid:false});
    layout[key==="x"?"xaxis":key==="y1"?"yaxis":"yaxis2"]=out;
  }
  return layout;
}
export function initialPlotSettings(x:string,y1:string[],y2:string[]=[],log=false,reverse=false):PlotSettings{
  const make=(variables:string[]):AxisChoice=>({...axisDefaults(),variables,unit:""});
  return {x:{...make([x]),reverse},y1:{...make(y1),scale:log?"log":"linear"},y2:make(y2)};
}
export function buildPlot(settings:PlotSettings,datasets:readonly PlotDataset[]){
  const errors:string[]=[],warnings:string[]=[],data:any[]=[];let axes:Record<string,any>={};
  const catalog=datasets[0]?.variables??[];
  if(!datasets.length)return {data,axes,errors,warnings};
  const vars:Record<string,Variable>=Object.fromEntries(catalog.map(v=>[v.id,{label:v.name,dimension:dimension(v.unit),unit:v.unit,values:v.values}]));
  const coreAxis=(a:AxisChoice):CoreAxis=>({scale:a.scale,range:a.rangeMode==="auto"?null:[numeric(a.min),numeric(a.max)],reversed:a.reverse,
    tickSpacing:a.tickSpacing.trim()?numeric(a.tickSpacing):null});
  const y=(a:AxisChoice)=>({...coreAxis(a),variables:a.variables,unit:a.unit||catalog.find(v=>v.id===a.variables[0])?.unit||""});
  const core:CoreSettings={x:{...coreAxis(settings.x),variable:settings.x.variables[0],unit:settings.x.unit||catalog.find(v=>v.id===settings.x.variables[0])?.unit},y1:y(settings.y1),y2:settings.y2.variables.length?y(settings.y2):null};
  if([settings.x,settings.y1,settings.y2].some(a=>a.tickSpacing.trim()))for(const v of catalog){
    let lo=Infinity,hi=-Infinity,posLo=Infinity,posHi=-Infinity;
    for(const ds of datasets){const other=ds.variables.find(w=>w.id===v.id);if(!other)continue;
      try{const factor=unitFactor(other.unit,v.unit);for(const value of other.values){const n=value*factor;if(!Number.isFinite(n))continue;
        lo=Math.min(lo,n);hi=Math.max(hi,n);if(n>0){posLo=Math.min(posLo,n);posHi=Math.max(posHi,n);}}}catch{/* unit validation below */}}
    vars[v.id]={...vars[v.id],values:[lo,hi,posLo,posHi].filter(Number.isFinite)};
  }
  if(settings.x.variables.length!==1)errors.push("X requires one variable.");
  try{axes=axisLayout(core,vars);}catch(e){errors.push((e as Error).message);}
  // Every overlay may have a different extent or declared unit. Validate each,
  // including automatic tick density, before accepting a shared axis layout.
  for(const ds of datasets.slice(1)){
    const overlay=Object.fromEntries(ds.variables.map(v=>[v.id,{label:v.name,dimension:dimension(v.unit),unit:v.unit,values:v.values}]));
    const check=validateAxisSettings(core,overlay);
    if(!check.ok)errors.push(...check.errors.map(e=>`${ds.label} · ${e.axis.toUpperCase()}: ${explanations[e.code]}`));
  }
  if(errors.length)return {data,axes,errors,warnings};
  for(const key of ["x","y1","y2"] as const){
    if(datasets.some(ds=>ds.variables.some(v=>settings[key].variables.includes(v.id)&&v.displayOffset!==undefined))){
      const axis=axes[key==="x"?"xaxis":key==="y1"?"yaxis":"yaxis2"];
      if(axis)axis.title.text+=" + display offset";
    }
  }
  const converted=new Map<string,(number|null)[]>();
  for(const key of ["x","y1","y2"] as const){
    const choice=settings[key];
    const unit=choice.unit||catalog.find(v=>v.id===choice.variables[0])?.unit||"";
    for(const id of choice.variables)for(const ds of datasets){
      const v=ds.variables.find(v=>v.id===id);
      if(!v){errors.push(`${key.toUpperCase()}: variable ${id} is not available in ${ds.label}.`);continue;}
      try{
        const shown=displayValues(v.values,choice,1/unitFactor(v.unit,unit));
        converted.set(key+":"+ds.id+":"+id,shown.y);
        const total=Object.values(shown.hidden).reduce((a,b)=>a+b,0);
        if(total)warnings.push(`${key.toUpperCase()} · ${ds.label} · ${v.name}: ${total} value(s) appear as gaps${shown.hidden.nonpositive_on_log?` (${shown.hidden.nonpositive_on_log} zero/negative on logarithmic scale)`:" (nonfinite or unrepresentable in this unit)"}. Source rows and results are unchanged.`);
      }catch(e){errors.push(`${key.toUpperCase()}: ${(e as Error).message}`);}
    }
  }
  for(const ds of datasets)for(const key of ["y1","y2"] as const)for(const id of settings[key].variables){
    const x=converted.get("x:"+ds.id+":"+settings.x.variables[0]),y=converted.get(key+":"+ds.id+":"+id);
    if(!x||!y)continue;
    if(x.length!==y.length||x.length!==ds.sourceRows.length||ds.sourceRows.some(n=>!Number.isSafeInteger(n)||n<0)){
      errors.push(`${ds.label}: variable vectors must share the same source rows.`);continue;
    }
    const xv=ds.variables.find(v=>v.id===settings.x.variables[0])!,yv=ds.variables.find(v=>v.id===id)!;
    const factor=(v:PlotVariable,a:AxisChoice)=>unitFactor(v.unit,a.unit||catalog.find(w=>w.id===a.variables[0])!.unit);
    const xf=factor(xv,settings.x),yf=factor(yv,settings[key]);
    const shifted=xv.displayOffset!==undefined||yv.displayOffset!==undefined;
    const offsetNote=shifted?`X offset ${xv.displayOffset===undefined?"none":xv.displayOffset*xf}; Y offset ${yv.displayOffset===undefined?"none":yv.displayOffset*yf}`:"";
    data.push({x:[...x],y:[...y],customdata:ds.sourceRows.map((row,i)=>[row,ds.physicalRows?.[i]??row,...(shifted?[
      (xv.unshiftedValues?.[i]??xv.values[i])*xf,(yv.unshiftedValues?.[i]??yv.values[i])*yf,(xv.displayOffset??0)*xf,(yv.displayOffset??0)*yf]:[])]),
      name:(datasets.length>1?ds.label+" · ":"")+(catalog.find(v=>v.id===id)?.name??id),type:"scatter",mode:ds.mode??"lines",connectgaps:false,
      line:{color:ds.color??["#176b73","#387caa","#b77924"][data.length%3],width:2,dash:yv.dash??"solid"},marker:{size:ds.markerSize??4,color:ds.color??["#176b73","#387caa","#b77924"][data.length%3]},
      meta:{offsetDisclosure:offsetNote},yaxis:key==="y2"?"y2":"y",hovertemplate:"Display: %{x}, %{y}"+(shifted?"<br>Unshifted: %{customdata[2]}, %{customdata[3]}<br>Offset: %{customdata[4]}, %{customdata[5]}":"")+"<br>Source row %{customdata[0]} · physical row %{customdata[1]}<extra>%{fullData.name}</extra>"});
  }
  return {data,axes,errors:[...new Set(errors)],warnings:[...new Set(warnings)]};
}
export function selectedSourceRows(points:readonly {customdata?:unknown}[]){
  const rows=points.map(p=>Array.isArray(p.customdata)?p.customdata[0]:null).filter((n):n is number=>Number.isSafeInteger(n)&&n>=0);
  if(new Set(rows).size<2)return null;
  return {row_start:Math.min(...rows),row_end:Math.max(...rows)};
}
