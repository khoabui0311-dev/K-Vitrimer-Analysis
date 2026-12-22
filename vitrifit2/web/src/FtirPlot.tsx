import Plot from "react-plotly.js";
import type {Data,Layout} from "plotly.js";
import {selectWavenumberWindow} from "./ftirWavenumberSelection";
import {selectionShapes,shapeEdits,type ShapeRole} from "./ftirBandPlot";
import {complete,finiteAxis,ftirTransfer,type Band,type FtirReport,type Pair,type Part} from "./ftirBands";

export type Spectrum={key:string;title:string;color:string;x:(number|null)[];y:(number|null)[];name:string;unit:string};
type Props={spectra:Spectrum[];focus?:string;reports:FtirReport[];reportColors:string[];step:number;reverse:boolean;
  bands:Band[];index:number;reference?:number;range:Pair;part:Part;
  onRange:(a:number,b:number)=>void;onPeak:(x:number)=>void;onEdit:(part:"band"|"anchors",pair:[number,number])=>void};

/** Spectra on a reversed wavenumber axis. The vertical offset shifts the drawing only. */
export function FtirPlot({spectra,focus,reports,reportColors,step,reverse,bands,index,reference,range,part,onRange,onPeak,onEdit}:Props){
  const done=reports.length>0;
  const shift=(y:(number|null)[],d:number)=>d?y.map(v=>v==null?null:v+d):y;
  const data:Data[]=[], shapes:Partial<Layout>["shapes"]=[], notes:Partial<Layout>["annotations"]=[];
  let roles:(ShapeRole|null)[]=[], yName=spectra[0]?.name??"", yUnit=spectra[0]?.unit??"";
  const hover=(unit:string)=>"%{x:.7g} cm⁻¹ · %{customdata[1]:.5g} "+unit+" · row %{customdata[0]}<extra>%{fullData.name}</extra>";
  if(done){
    const {plot}=ftirTransfer(reports,step,reverse,reportColors);
    yName=plot.axes.y1.title;yUnit=plot.axes.y1.unit;
    for(const t of plot.traces){
      const dot=t.role==="marker";
      data.push({type:"scatter",mode:dot?"markers":"lines",name:t.label,x:t.x,y:shift(t.y,t.offset??0),showlegend:t.inLegend,
        customdata:t.y.map((v,i)=>[t.rows[i]??"–",v]) as unknown as number[],hovertemplate:hover(t.yUnit),
        line:{color:t.color,width:t.role==="signal"?2:1.2,dash:t.role==="signal"?"solid":"dash"},
        marker:{color:t.color,size:9,symbol:"diamond",line:{color:"#fff",width:1.5}}} as Data);
    }
  }else{
    spectra.forEach((s,i)=>data.push({type:"scatter",mode:"lines",name:s.title,x:s.x,y:shift(s.y,i*step),connectgaps:false,
      customdata:s.y.map((v,j)=>[j+1,v]) as unknown as number[],hovertemplate:hover(s.unit),
      line:{color:s.color,width:s.key===focus?2.2:1.6}} as Data));
    if(step&&spectra.length>1)yName+=", offset for clarity";
    const k=spectra.findIndex(s=>s.key===focus), s=spectra[k];
    const seen=s?s.x.flatMap((v,i)=>v!=null&&s.y[i]!=null?[i]:[]):[];
    if(s&&seen.length>2){
      const axis=seen.map(i=>s.x[i]!), signal=seen.map(i=>s.y[i]!+k*step);
      bands.forEach((b,i)=>{
        const set=reference===i+1?"reference" as const:"target" as const;
        const pick=(p:Pair,n:number)=>complete(p)?selectWavenumberWindow(axis,p[0],p[1],{minPoints:n}):{ok:false as const,code:"input_missing" as const,message:""};
        const drawn=selectionShapes(set,pick(b.band,3),pick(b.anchors,2),axis,signal,true);
        drawn.shapes.forEach((shape,j)=>{
          const role=drawn.roles[j], active=i===index;
          if(!active&&role.part!=="band"&&role.part!=="baseline")return;
          // The stored limits may sit between two observations of this spectrum; draw the observations used.
          shapes.push({...shape,editable:active&&role.part!=="baseline",opacity:active?1:.55,
            // A dashed line cannot be grabbed in its gaps.
            ...(active&&role.part.startsWith("anchor")?{line:{...shape.line,width:4,dash:"solid"}}:{})});
          roles.push(active?role:null);
        });
        if(complete(b.band))notes.push({x:(+b.band[0]+ +b.band[1])/2,y:1,yref:"paper",yanchor:"bottom",showarrow:false,
          text:`B${i+1}${reference===i+1?" ref":""}`,font:{size:11,color:"#253e50"}});
        if(b.peak&&i===index)notes.push({x:+b.peak,y:signal[axis.indexOf(finiteAxis(axis).reduce((m,v)=>Math.abs(v-+b.peak!)<Math.abs(m-+b.peak!)?v:m,axis[0]))],
          text:"picked",showarrow:true,arrowhead:2,ay:-28,ax:0,font:{size:11,color:"#253e50"}});
      });
    }
    if(complete(range))for(const v of range){shapes.push({type:"line",xref:"x",yref:"paper",x0:+v,x1:+v,y0:0,y1:1,line:{color:"#496675",width:1,dash:"dot"}});roles.push(null);}
  }
  const axes={gridcolor:"#e5ebee",zerolinecolor:"#d4dee2",automargin:true};
  const revision=JSON.stringify([bands,index,range,part,done]);
  const layout:Partial<Layout>&{selections:never[]}={autosize:true,paper_bgcolor:"#fff",plot_bgcolor:"#fff",font:{family:"Arial",size:12,color:"#253e50"},
    margin:{l:70,r:20,t:30,b:50},xaxis:{...axes,title:{text:"Wavenumber (cm⁻¹)",standoff:10},autorange:reverse?"reversed":true},
    yaxis:{...axes,title:{text:yName+(yUnit&&yUnit!=="1"?` (${yUnit})`:""),standoff:10}},
    hovermode:part==="peak"&&!done?"x":"closest",showlegend:data.length>1,legend:{orientation:"h",y:-.2,x:0,font:{size:11}},
    dragmode:done||part==="zoom"||part==="peak"?"zoom":"select",selectdirection:"h",shapes,annotations:notes,
    selections:[],uirevision:String(reverse),editrevision:revision,selectionrevision:revision};
  return <div className="sr-chart" aria-label="FTIR graph">
    <Plot data={data} layout={layout} config={{displaylogo:false,responsive:true,modeBarButtonsToRemove:["lasso2d"]}}
      style={{width:"100%",height:430}} useResizeHandler
      onSelected={e=>{const xs=e?.range?.x;if(!done&&xs?.length===2)onRange(xs[0],xs[1]);}}
      onClick={e=>{
        if(done||part!=="peak")return;
        const p=e.points?.find(q=>spectra[q.curveNumber]?.key===focus)??e.points?.[0];
        if(typeof p?.x==="number")onPeak(p.x);
      }}
      onRelayout={e=>{
        if(done)return;
        for(const [i,moved] of shapeEdits(e as Record<string,unknown>)){
          const role=roles[i], b=bands[index];
          if(!role||!b||role.part==="baseline")continue;
          const key=role.part==="band"?"band":"anchors";
          const pair=[Math.min(+b[key][0],+b[key][1]),Math.max(+b[key][0],+b[key][1])] as [number,number];
          if(role.part==="band")onEdit("band",[moved.x0??pair[0],moved.x1??pair[1]]);
          else{const v=moved.x0??moved.x1;if(v!=null)onEdit("anchors",role.part==="anchor-low"?[v,pair[1]]:[pair[0],v]);}
        }
      }}/>
  </div>;
}
