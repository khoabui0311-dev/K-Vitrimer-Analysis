import {useState} from "react";
import Plot from "react-plotly.js";
import type {Data,Layout} from "plotly.js";
import {SendToStudio,type Axis} from "./figureTransfer";
import {unitChoices} from "./axisControls";
import {defaults,modes,rheologyAxes,rheologyTransfer,shown,type Display} from "./rheologyFigure";
import {clickedRow,draggedRows} from "./rheologyPick";
import type {RheologyRun} from "./rheologyTypes";

export type RheologyView={
  rows:number[];x:(number|null)[];gp:(number|null)[];gpp:(number|null)[];
  xUnit:string;modulusUnit:string;kind:"frequency"|"amplitude";
};
type PreviewProps={view:RheologyView;selected:number[];excluded?:number[];
  onRange:(rows:number[])=>void;onPoint:(row:number)=>void};

function Controls({display:d,change,frequency,preview=false}:{
  display:Display;change:(d:Display)=>void;frequency:boolean;preview?:boolean;
}) {
  const select=(key:"xUnit"|"modulusUnit"|"viscosityUnit",label:string,units=unitChoices(d[key]))=>
    <label className="field">{label}
      <select value={d[key]} onChange={e=>change({...d,[key]:e.target.value})}>
        {units.map(u=><option key={u}>{u}</option>)}
      </select>
    </label>;
  const toggle=(key:"logX"|"logY"|"logTan",label:string)=><label className="th-check">
    <input type="checkbox" checked={d[key]} onChange={e=>change({...d,[key]:e.target.checked})}/>{label}
  </label>;
  return <div className="th-regions">
    {!preview&&<label className="field">Signals
      <select value={d.mode} onChange={e=>change({...d,mode:e.target.value as Display["mode"]})}>
        {Object.entries(modes).map(([v,label])=>(frequency||v!=="viscosity")&&<option key={v} value={v}>{label}</option>)}
      </select>
    </label>}
    {select("xUnit",frequency?"Frequency display":"Amplitude display",["%","fraction"].includes(d.xUnit)?["%","fraction"]:undefined)}
    {d.mode==="viscosity"?select("viscosityUnit","Viscosity display"):d.mode!=="lossFactor"&&select("modulusUnit","Modulus display")}
    {toggle("logX","Log X")}
    {d.mode!=="lossFactor"&&toggle("logY",d.mode==="viscosity"?"Log |η*|":"Log modulus")}
    {(d.mode==="sweep"||d.mode==="lossFactor")&&toggle("logTan","Log tan δ")}
  </div>;
}

const axisLabel=(a:Axis)=>a.title+(a.unit==="1"?"":" ("+a.unit+")");
function layout({x,y1,y2}:ReturnType<typeof rheologyAxes>):Partial<Layout> {
  const axis=(a:Axis)=>({title:{text:axisLabel(a),standoff:10},type:a.scale,automargin:true,gridcolor:"#e5ebee"});
  return {autosize:true,margin:{l:65,r:y2?65:20,t:24,b:55},paper_bgcolor:"#fff",plot_bgcolor:"#fff",
    font:{family:"Arial",size:12,color:"#253e50"},xaxis:axis(x),yaxis:axis(y1),
    ...(y2?{yaxis2:{...axis(y2),overlaying:"y" as const,side:"right" as const,showgrid:false}}:{}),
    hovermode:"closest",showlegend:true,legend:{orientation:"h",y:-.22,x:0,font:{size:11},itemclick:false,itemdoubleclick:false}};
}
const hover=(x:Axis,y:Axis)=>"Workbook row %{customdata}<br>%{x:.6g} "+x.unit+
  " · %{y:.6g} "+(y.unit==="1"?"":y.unit)+"<extra>%{fullData.name}</extra>";
const config={displaylogo:false,responsive:true,modeBarButtonsToRemove:["lasso2d" as const]};
const style={width:"100%",height:405};

export function RheologyPreview(props:PreviewProps) {
  return <Preview key={props.view.xUnit+"/"+props.view.modulusUnit} {...props}/>;
}

function Preview({view,selected,excluded=[],onRange,onPoint}:PreviewProps) {
  const [d,change]=useState<Display>({...defaults(view.xUnit,view.modulusUnit),mode:"moduli"});
  const axes=rheologyAxes(d),x=shown(view.x,view.xUnit,axes.x);
  const omit=new Set(excluded),active=new Set(selected);
  const data:Data[]=[];
  let gaps=0;
  [view.gp,view.gpp].forEach((raw,i)=>{
    const y=shown(raw,view.modulusUnit,axes.y1),name=i?"G″":"G′",color=i?"#ba581d":"#126a77";
    const common={type:"scatter" as const,x,customdata:view.rows,connectgaps:false,hovertemplate:hover(axes.x,axes.y1)};
    gaps+=y.filter((v,j)=>v==null||x[j]==null).length;
    data.push({...common,name,mode:"lines+markers",y:y.map((v,j)=>omit.has(view.rows[j])?null:v),
      line:{color,width:1},marker:{color,symbol:i?"square":"circle",size:view.rows.map(r=>active.has(r)?8:5),
        opacity:view.rows.map(r=>active.has(r)?1:.3)}});
    if(omit.size)data.push({...common,name:name+" excluded",mode:"markers",showlegend:false,
      y:y.map((v,j)=>omit.has(view.rows[j])?v:null),marker:{symbol:"x",size:9,color:"#b2374b"}});
  });
  const drag:Partial<Layout>&{selections:never[]}={...layout(axes),dragmode:"select",selectdirection:"h",
    selections:[],selectionrevision:JSON.stringify([selected,excluded,d])};
  return <>
    <Controls display={d} change={change} frequency={view.kind==="frequency"} preview/>
    <div className="sr-chart" aria-label="Rheology workbook selection">
      <Plot data={data} layout={drag} config={config} style={style} useResizeHandler
        onSelected={event=>{
          const rows=draggedRows(event?.points??[],view.rows);
          if(rows.length)onRange(rows);
        }}
        onClick={event=>{
          const row=clickedRow(event);
          if(row!==null)onPoint(row);
        }}/>
      <div className="th-readout">Drag horizontally to select rows. Click a marker to exclude or restore it.
        {" "}Bright markers show the selection. Red crosses mark exclusions.
        {gaps>0&&<> {gaps} missing or unplottable signal values.</>}</div>
    </div>
  </>;
}

export function RheologyPlot({reports}:{reports:RheologyRun[]}) {
  if(!reports.length)return null;
  const {config:c,results}=reports[0];
  if(reports.some(r=>r.results.x_unit!==results.x_unit||r.config.method!==c.method))
    return <p role="alert" className="warning">Compare sweeps with the same method and amplitude type.</p>;
  return <Results key={c.x_unit+"/"+c.modulus_unit} reports={reports}/>;
}

function Results({reports}:{reports:RheologyRun[]}) {
  const first=reports[0].config;
  const [d,change]=useState(()=>defaults(first.x_unit,first.modulus_unit));
  const transfer=rheologyTransfer(reports,d),{axes,traces}=transfer.plot;
  let gaps=0,empty=false,count=0;
  const data:Data[]=traces.map(t=>{
    const a=axes[t.axis]!,x=shown(t.x,t.xUnit,axes.x),y=shown(t.y,t.yUnit,a);
    const hidden=x.filter((v,i)=>v==null||y[i]==null).length;
    count+=x.length;gaps+=hidden;
    if(hidden===x.length)empty=true;
    return {type:"scatter",mode:"lines+markers",x,y,customdata:t.rows,name:t.label,connectgaps:false,
      yaxis:t.axis==="y1"?"y":"y2",line:{color:t.color,width:t.width,dash:t.dash as "solid"|"dash"|"dot"},
      marker:{color:t.color,symbol:t.marker,size:t.size+2},hovertemplate:hover(axes.x,a)};
  });
  const limit=traces.length>80||count>100000;
  return <>
    <Controls display={d} change={change} frequency={first.method==="frequency_sweep"}/>
    <div className="sr-chart" aria-label="Rheology results">
      <Plot data={data} layout={layout(axes)} config={config} style={style} useResizeHandler/>
      {gaps>0&&<div className="th-readout">{gaps} breaks across curves from masks or values outside the displayed scales.
        {" "}Canonical results are unchanged.</div>}
    </div>
    {empty?<p className="warning">A curve has no visible values. Try linear axes or another display unit.</p>:
      limit?<p className="warning">Select fewer sweeps for Figure Studio (80 traces and 100,000 coordinates per composition).</p>:
      <SendToStudio capture={()=>transfer}/>}
  </>;
}
