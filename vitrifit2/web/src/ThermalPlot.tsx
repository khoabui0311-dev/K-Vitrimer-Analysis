import Plot from "react-plotly.js";
import type {Data, Layout} from "plotly.js";
import {trimRegion} from "./trimRegion";
import {axisDefaults} from "./axisControls";
import {fmt} from "./relaxationSeries";
import type {Trace, Transfer} from "./figureTransfer";

export type Technique="DMA"|"DSC"|"TGA";
export type WorkbookTechnique=Technique|"FTIR";
export type Span=[number,number];
export type Scan={first:number;last:number;direction:string;label?:string;start?:number;repeats?:number[]};
export type TraceView={cycles?:Scan[];t:(number|null)[];scans:Scan[];curves:{y:(number|null)[];unit:string;name:string}[]};
export type CycleRule={reversal_threshold_c:number;min_span_c:number};
type Input={value:number;unit:string};
export type Selection=Scan & {method:string;columns:Record<string,string>;a?:Span;b?:Span;c?:Span;specific?:boolean;reversal_tolerance_c?:number;rate?:Input;
  mass?:Input;sign?:string;energy?:boolean;gas?:string;thresholds?:number[];reference_row?:number;
  windows?:Span[];derivative?:string;tolerance?:number;smoothing?:{method:"local_quadratic";order:number;window_c:number};
  inflection?:{order:number;window_c:number};cycle_rule?:CycleRule;passes_confirmed?:boolean;
  normalize?:boolean;residue_at_c?:number[];excluded_rows?:number[];
  frequency_hz?:number;baseline?:string;target_c?:number;picked_row?:number};
type Series={x:number[];y:number[];role:"signal"|"marker"|"baseline"|"reference";rows:number[];name:string;unit:string};
export type Report={label?:string;construction?:unknown;technique:Technique;method:string;config:Selection;series:Series[];title:string;
  definition:string;metrics:{name:string;value:number;unit:string}[];warnings:string[];digest:string;
  analysis_id?:string;dataset_id?:string;specimen_id?:string;dataset_sha256:string;workbook_id:string;
  conditions:Record<string,unknown>;conversions:Record<string,{from:string;to:string}>;source_sha256?:string;
  rows:number[];created_at?:string;parent_id?:string;peak_row?:number;
  sensitivity?:{noise_sensitive:boolean;reasons:string[];windows:({window_c:number;status:string}&Record<string,number|string>)[]}};

const colors=["#126a77","#ba581d","#5556a8","#ae3c74","#408345","#2c6dad",
  "#643e27","#95701c","#305045","#935688","#335588","#ad3629"];
const axis=(title:string,unit:string)=>({...axisDefaults(),title,unit});
const quantity=(unit:string,name:string)=>unit==="1"?"Loss factor":unit==="MPa"?
  (name.includes("E″")?"Loss modulus":"Storage modulus"):unit==="mW"?"Heat flow":"Mass-normalized heat flow";
const signals=(r:Report)=>r.series.filter(s=>s.role==="signal");
export const compatible=(r:Report,s:Report)=>r.technique===s.technique && r.method===s.method &&
  signals(r).map(x=>x.unit).join()===signals(s).map(x=>x.unit).join() &&
  r.config.derivative===s.config.derivative &&
  r.config.direction===s.config.direction && r.config.sign===s.config.sign && r.config.energy===s.config.energy;

export function thermalTransfer(reports:Report[],log=false):Transfer {
  // Signals sharing a unit share the left axis. Only a different unit opens the right one.
  const first=reports[0], left=signals(first)[0], right=signals(first).find(s=>s.unit!==left.unit);
  const tga=first.technique==="TGA", xQuantity="Temperature", xUnit="°C";
  const yTitle=(first.method==="cycles"?quantity(left.unit,left.name):left.name)+(first.config.sign==="endo-up"?" · endo ↑":first.config.sign==="endo-down"?" · endo ↓":"");
  const traces:Trace[]=reports.flatMap((r,i)=>{
    // Keep exact calculations in the revision instead of copying every
    // derivative into every marker. The plotted values already travel in x/y.
    const {series,rows,warnings,construction,...pin}=r;
    const named=new Set<string>();
    return series.map((s,j)=>{
      const repeated=named.has(s.name);
      named.add(s.name);
      const secondary=right && s.unit===right.unit;
      const marker=s.role==="marker", base=s.role==="baseline"||s.role==="reference";
      const signal=secondary?right:left;
      const yQuantity=tga?(secondary?"DTG":s.unit==="%"?"Relative mass":"Mass"):quantity(s.unit,signal.name);
      const label=reports.length>1?r.title+" · "+s.name.replace("Storage modulus E′","E′").replace("Tα · tan δ peak","Tα"):s.name;
      const color=colors[(r.method==="cycles"?i*3+named.size-1:i*2+(secondary?1:0))%colors.length];
      return {x:s.x,y:s.y,rows:s.rows,xUnit,yUnit:s.unit,role:s.role,
        xQuantity,yQuantity,axis:secondary?"y2" as const:"y1" as const,
        label,visible:true,inLegend:!repeated&&!base&&(!tga||!marker||reports.length===1),color:reports.length>1?color:base?(j%2?"#7356ae":"#508541"):marker?"#b2374b":color,
        width:base?1:1.55,marker:marker?"diamond":"none",size:marker?7:3,dash:base?"dash":marker?"none":"solid",
        pin:{...pin,...(!tga?{construction}:{}),warnings,series_index:j}};
    });
  });
  return {name:first.technique+" · "+first.title,plot:{kind:first.technique,traces,axes:{
    x:{...axis(xQuantity,xUnit),reverse:first.config.direction==="cooling"},
    y1:{...axis(yTitle,left.unit),scale:log?"log":"linear"},...(right?{y2:axis(right.name,right.unit)}:{})}}};
}

// Display only: the area between the measured signal and its endpoint baseline.
const areaMethods=["melting","crystallization","cold_crystallization"];
const areaBetween=(x:(number|null)[],y:(number|null)[],color:string):Data=>({type:"scatter",mode:"lines",name:"Integrated area",
  x:[...x,x[0]],y:[...y,y[0]],fill:"toself",fillcolor:color+"24",line:{width:0},hoverinfo:"skip",showlegend:false});

type Props={passes?:Scan[];anchors?:Span[];excluded?:number[];view:TraceView;scan:Scan;span:Span;region:Span;windows:Span[];target?:number;baseline:boolean;
  change:(span:Span)=>void;pick?:(r:number)=>void;reports:Report[];log:boolean};
export function ThermalPlot({passes,anchors,excluded,view,scan,span,region,windows,target,baseline,change,pick,reports,log}:Props){
  const{t,curves}=view;
  const unitX="°C";
  const from=scan.first-1, temperatures=t.slice(from,scan.last);
  const first=t[span[0]-1], last=t[span[1]-1];
  const low=Math.min(first??NaN,last??NaN),high=Math.max(first??NaN,last??NaN);
  const {trimShapes,trimHandles}=trimRegion(low,high);
  const rowAt=(v:number)=>{
    let row=0,dist=Infinity;
    temperatures.forEach((value,i)=>{if(value!=null && Math.abs(value-v)<dist){row=scan.first+i;dist=Math.abs(value-v);}});
    return row;
  };
  function setBounds(a:number,b:number) {
    const x=rowAt(a),y=rowAt(b);
    if(x&&y&&x!==y)change([Math.min(x,y),Math.max(x,y)]);
  }
  const axes=(name:string,unit:string)=>({title:{text:name+(unit==="1"?"":" ("+unit+")"),standoff:10},
    gridcolor:"#e5ebee",zerolinecolor:"#d4dee2",automargin:true});
  const selected=reports.length>0||!!passes;
  const data:Data[]=reports.length?[]:passes?passes.map((p,i)=>({
    type:"scatter",mode:"lines",name:p.label,x:t.slice(p.first-1,p.last),y:curves[0].y.slice(p.first-1,p.last),
    customdata:t.slice(p.first-1,p.last).map((_,j)=>j+p.first),connectgaps:false,line:{color:colors[i%colors.length],width:1.8},
    hovertemplate:"Workbook row %{customdata} · %{x:.6g} °C · %{y:.6g} "+curves[0].unit+"<extra>%{fullData.name}</extra>"
  })):curves.map((s,i)=>({
    type:"scatter",mode:"lines+markers",name:s.name,x:temperatures,y:s.y.slice(from,scan.last),
    customdata:temperatures.map((_,j)=>j+scan.first),connectgaps:false,yaxis:i?"y2":"y",
    line:{color:colors[i],width:1.8},marker:{size:4},
    hovertemplate:"Workbook row %{customdata} · %{x:.6g} "+unitX+" · %{y:.6g} "+s.unit+"<extra>%{fullData.name}</extra>"
  }));
  if(reports.length) {
    const {plot}=thermalTransfer(reports);
    reports.forEach((r,i)=>{
      if(areaMethods.includes(r.method))data.push(areaBetween(r.series[0].x,r.series[0].y,colors[i*2%colors.length]));
    });
    for(const s of plot.traces){
      const signal=s.role==="signal", dot=s.role==="marker";
      data.push({type:"scatter",mode:dot?"markers":"lines",name:s.label,x:s.x,y:s.y,
        yaxis:s.axis==="y1"?"y":"y2",showlegend:s.inLegend,
        line:{color:s.color,dash:signal?"solid":"dash",width:s.width},marker:{color:s.color,size:10,symbol:"diamond"},
        customdata:s.rows,hovertemplate:(s.rows.length?"Row %{customdata} · ":"")+"%{x:.6g} "+unitX+" · %{y:.6g} "+s.yUnit+"<extra>%{fullData.name}</extra>"});
    }
  }
  if(!selected&&excluded?.length)data.push({type:"scatter",mode:"markers",name:"Excluded",x:excluded.map(r=>t[r-1]),
    y:excluded.map(r=>curves[0].y[r-1]),marker:{size:9,symbol:"x",color:"#b2374b"}});
  if(!selected&&anchors)for(const limits of anchors)data.push({type:"scatter",mode:"lines+markers",
    name:"Anchors",showlegend:false,x:limits.map(r=>t[r-1]),y:limits.map(r=>curves[0].y[r-1]),
    line:{color:"#7356ae",dash:"dash"},marker:{size:7,symbol:"diamond"}});
  if(!selected&&baseline)data.push(areaBetween(t.slice(region[0]-1,region[1]),curves[0].y.slice(region[0]-1,region[1]),"#7356ae"),{type:"scatter",mode:"lines",name:"Endpoint baseline",
    x:region.map(r=>t[r-1]),y:region.map(r=>curves[0].y[r-1]),line:{color:"#7356ae",dash:"dash"}});
  const shapes:Partial<Layout>["shapes"]=selected?[]:[...trimShapes];
  if(!selected)for(const w of windows){
    if(w===span)continue;
    const x0=t[w[0]-1],x1=t[w[1]-1];
    if(x0!=null&&x1!=null)shapes.push({type:"rect",x0,x1,y0:0,y1:1,yref:"paper",layer:"below",
      fillcolor:w===region?"transparent":"rgba(14,132,119,.10)",line:{color:"#448984",width:1,dash:"dot"}});
  }
  if(!selected && target!=null)shapes.push({type:"line",x0:target,x1:target,y0:0,y1:1,yref:"paper",line:{color:"#b2374b",dash:"dot"}});
  const serial=[scan.first,scan.last,...span,...region,selected].join("-");
  const layout:Partial<Layout>&{selections:never[]}={autosize:true,paper_bgcolor:"#fff",plot_bgcolor:"#fff",
    font:{family:"Arial",size:12,color:"#253e50"},margin:{l:65,r:curves.length===2?65:20,t:24,b:50},
    xaxis:{...axes("Temperature",unitX),autorange:scan.direction==="cooling"?"reversed":true},
    yaxis:{...axes(reports[0]?.method==="cycles"?quantity(curves[0].unit,""):curves[0].name,curves[0].unit),type:log?"log":"linear"},
    ...(curves[1]?{yaxis2:{...axes(curves[1].name,curves[1].unit),overlaying:"y" as const,side:"right" as const,showgrid:false}}:{}),
    hovermode:"closest",showlegend:true,legend:{orientation:"h",y:-.22,x:0,font:{size:11}},
    dragmode:selected?"zoom":"select",selectdirection:"h",shapes,selections:[],editrevision:serial,selectionrevision:serial};
  return <div className="sr-chart" aria-label="Thermal graph">
    <Plot data={data} layout={layout} config={{displaylogo:false,responsive:true,modeBarButtonsToRemove:["lasso2d"]}}
      style={{width:"100%",height:405}} useResizeHandler
      onSelected={event=>{
        const xs=event?.range?.x;
        if(!selected && xs?.length===2)setBounds(xs[0],xs[1]);
      }}
      onClick={event=>{
        const p=event.points?.[0];
        if(!selected&&pick&&p&&p.curveNumber<curves.length&&typeof p.pointIndex==="number")pick(scan.first+p.pointIndex);
      }}
      onRelayout={e=>{
        if(selected)return;
        const values=e as Record<string,unknown>;
        trimHandles.forEach((handle,i)=>{
          const x=values["shapes["+i+"].x0"]??values["shapes["+i+"].x1"];
          if(handle&&typeof x==="number")setBounds(handle==="start"?x:low,handle==="end"?x:high);
        });
      }}/>
    {!selected && <div className="th-readout">Rows {span[0]}–{span[1]} · {fmt(first)} → {fmt(last)} {unitX} · {span[1]-span[0]+1} observations</div>}
  </div>;
}
