import {useTimeAxis} from "./useTimeAxis";
import {timeDisplay,type TimeUnit} from "./timeDisplay";
import {clickedRow} from "./relaxationPick";
import {SendToStudio,overlayTransfer} from "./figureTransfer";
import Plot from "react-plotly.js";
import {useRef, useState} from "react";
import type {Data, Layout} from "plotly.js";
// @ts-ignore the existing bundled renderer is also the SVG exporter
import Plotly from "plotly.js/dist/plotly";
import {trimRegion} from "./trimRegion";
import {curveDisplayData} from "./comparisonCurveDisplay";
import {fmt, type Fit, type Prep, type prepare} from "./relaxationSeries";

const colors = ["#146e76", "#bc611e", "#425ebb", "#943f79", "#739329", "#35789d", "#8b553b", "#455164"];
const line = (color:string) => ({color, width:2.2});
const marker = (color:string) => ({color, size:5, opacity:.72});
/** The plot fits below the controls on a low screen. The exported figure keeps its own fixed size. */
const fitting = (height:number) => Math.max(240,Math.min(height,window.innerHeight-425));
type Pick = {prep:ReturnType<typeof prepare>; change:(p:Partial<Prep>)=>void};

function Chart({data, title, x, y, pick, height=fitting(360), timeUnit}:{
  data:Data[]; title:string; x:string; y:string; pick?:Pick; height?:number; timeUnit?:TimeUnit;
}) {
  const ref = useRef<any>(null);
  const [row,setRow] = useState<number|null>(null);
  const point = row==null ? null : pick?.prep.points[row-1];
  const [error,setError] = useState(false);
  const {start_s:start,end_s:end} = pick?.prep.bounds ?? {start_s:0,end_s:0};
  const clock=timeDisplay(timeUnit??"s");
  const source=pick?.prep.points.flatMap(point=>point.t==null?[]:[point.t]);
  const {trimShapes,trimHandles} = trimRegion(clock.display(start),clock.display(end));
  const axis = (text:string) => ({title:{text,standoff:10},gridcolor:"#e5ebee",zerolinecolor:"#d4dee2",automargin:true});
  const layout:Partial<Layout> = {
    autosize:true, paper_bgcolor:"#fff", plot_bgcolor:"#fff", font:{family:"Arial",size:12,color:"#253e50"},
    margin:{l:65,r:22,t:20,b:55}, xaxis:axis(x), yaxis:axis(y), hovermode:"closest",
    legend:{orientation:"h",y:-.22,x:0,font:{size:11}}, showlegend:true,
    ...(pick ? {dragmode:"select" as const,selectdirection:"h" as const,shapes:trimShapes,
      editrevision:start+"-"+end,selectionrevision:start+"-"+end,selections:[]} : {}),
  };
  return <div className="sr-chart" aria-label={title}>
    <Plot key={timeUnit} data={data} layout={layout} useResizeHandler style={{width:"100%",height}}
      onInitialized={(_,gd)=>{ref.current=gd;}}
      onClick={pick ? event=>setRow(clickedRow(event)) : undefined}
      onSelected={event=>{
        const xs=event?.range?.x;
        if(!pick || !xs || xs.length<2) return;
        pick.change({start:String(Math.max(0,clock.seconds(Math.min(...xs),source))),end:String(clock.seconds(Math.max(...xs),source))});
        const gd=ref.current;
        if(gd) setTimeout(()=>{if(gd.layout?.selections?.length) Plotly.relayout(gd,{selections:[]});},0);
      }}
      onRelayout={event=>{
        if(!pick) return;
        const changes=event as Record<string,unknown>;
        trimHandles.forEach((side,i)=>{
          const coordinate=changes[`shapes[${i}].x0`]??changes[`shapes[${i}].x1`];
          if(side && typeof coordinate==="number" && Number.isFinite(coordinate)){
            const t=clock.seconds(coordinate,source);
            pick.change(side==="start"?{start:String(Math.min(end,Math.max(0,t)))}:{end:String(Math.max(start,t))});
          }
        });
      }}
      config={{responsive:true,displaylogo:false,toImageButtonOptions:{format:"svg",filename:title}}}/>
    {pick && <div className="hint" aria-live="polite">
      {point?.t!=null && point.g!=null ? <>
        Workbook row {point.row} · {fmt(point.t)} s · {fmt(point.g)} MPa{" "}
        <button type="button" className="link-button" disabled={point.t<0 || point.t>end}
          onClick={()=>pick.change({start:String(point.t)})}>Use as start</button>
        <button type="button" className="link-button" disabled={point.t<start}
          onClick={()=>pick.change({end:String(point.t)})}>Use as end</button>
      </> : "Click a measured point to inspect its workbook row."}
    </div>}
    <button className="link-button" onClick={()=>Plotly.downloadImage(ref.current,{format:"svg",filename:title,width:1200,height:750})
      .catch(()=>setError(true))}>Export SVG</button>
    {error && <span role="alert">Could not export SVG.</span>}
  </div>;
}

export function RegionChart({prep,change,normalized}:Pick & {normalized:boolean}) {
  const clock=useTimeAxis();
  const kept=new Set(prep.selected);
  const reference=normalized ? prep.ref?.g : 1;
  if(!reference || reference<=0) return <p className="warning">Choose a positive reference point or switch to raw modulus.</p>;
  const data:Data[] = ["Retained","Outside interval","Excluded"].map((name,i)=>{
    const rows=prep.points.filter(p=>(prep.omit.has(p.row)?2:kept.has(p.row)?0:1)===i && p.t!=null && p.g!=null);
    return {type:"scatter",mode:"markers",name, x:rows.map(p=>clock.display(p.t!)),y:rows.map(p=>p.g!/reference),
      customdata:rows.map(p=>p.row),hovertemplate:"Row %{customdata} · %{x:.6g} "+clock.unit+" · %{y:.6g}<extra>%{fullData.name}</extra>",
      marker:{color:["#126d76","#a7b6c4","#d35e32"][i],size:i===2?9:5,symbol:i===2?"x":"circle"}};
  });
  return <>{clock.selector}<Chart timeUnit={clock.unit} data={data} pick={{prep,change}} title="Retained interval" x={clock.label("Elapsed time")} y={normalized?"G / G(ref)":"Relaxation modulus (MPa)"} height={fitting(320)}/></>;
}

export function Overlay({items,normalized}:{items:{title:string;fit:Fit}[];normalized:boolean}) {
  const clock=useTimeAxis();
  const traces:Data[]=items.flatMap(({title,fit},i)=>{
    const {results:r,grid,selection}=fit;
    const g=fit.modulus_mpa.filter((_,j)=>fit.mask[j]);
    const v=curveDisplayData({modulus_mpa:g, normalized_modulus:g.map(m=>m/r.reference_modulus_mpa),
      excluded_normalized_modulus:[],fit_absolute_status:grid.status,fit_absolute_prediction_mpa:grid.absolute_mpa,
      fit_normalized_prediction:r.fit_normalized_prediction},normalized?"normalized":"absolute_mpa");
    const color=colors[i%colors.length], group=String(i);
    const hovertemplate="Workbook row %{customdata} · %{x:.5g} "+clock.unit+" · %{y:.5g}<extra>%{fullData.name}</extra>";
    const name=title+" · "+fmt(fit.mapping.temperature_c)+" °C";
    const data:Data[]=[{type:"scatter",mode:"markers",x:fit.time_s.filter((_,j)=>fit.mask[j]), y:v.retained,
      marker:marker(color),name,customdata:selection.rows,legendgroup:group,hovertemplate}];
    if(grid.status==="available") data.push({type:"scatter",mode:"lines",x:r.fit_time_s,y:v.fit,customdata:grid.rows,
      name:name+" fit",showlegend:false,line:line(color),legendgroup:group,hovertemplate});
    return data;
  });
  // Transfer the canonical traces to Studio and convert only Plotly's copy.
  const displayed=traces.map(trace=>({...trace,x:clock.values((trace as {x:number[]}).x)}));
  return <>{clock.selector}<Chart timeUnit={clock.unit} title="Relaxation overlay" x={clock.label("Elapsed time")} y={normalized?"G / G(ref)":"Relaxation modulus (MPa)"} data={displayed as Data[]}/>
    <SendToStudio capture={()=>overlayTransfer(items,normalized,traces,clock.unit)}/></>;
}

export function KineticPlot({traces,title}:{traces:Data[];title:string}) {
  return <Chart title={title} x="1000 / T (K⁻¹)" y="ln(τ / s)" data={traces} height={fitting(355)}/>;
}
