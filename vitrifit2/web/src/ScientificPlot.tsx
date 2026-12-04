import Plot from "react-plotly.js";
import {useRef} from "react";
// @ts-ignore: the same Plotly bundle react-plotly.js renders with (no separate type package).
import Plotly from "plotly.js/dist/plotly";
import type {PlotController} from "./AxisProperties";

/** Display and SVG use the same validated layout and copied point arrays. */
/** `interaction` (CL-66): an explicit drag mode, shapes that can be dragged (edits.shapePosition) and
 * revision keys so that the shapes and the selection box always follow the props, not stale GUI state. */
export type PlotInteraction={dragmode:"zoom"|"pan"|"select";shapes:any[];onSelected:(event:any)=>void;onRelayout:(event:any)=>void;revision:string};
export default function ScientificPlot({controller,filename,onSelected,shapes=[],interaction}:{controller:PlotController;filename:string;onSelected?:(event:any)=>void;shapes?:any[];interaction?:PlotInteraction}){
  const c=controller,graph=useRef<any>(null);
  // CL-66: after a selection drag has been read, remove Plotly's selection outline so that its
  // resize handles never cover the band and anchor shapes.
  const selected=interaction&&((event:any)=>{
    interaction.onSelected(event);
    if(event?.range&&graph.current)setTimeout(()=>{
      const gd=graph.current;if(!gd)return;
      if(gd.layout?.selections?.length)Plotly.relayout(gd,{selections:[]});
      gd._fullLayout?._deactivateSelection?.(gd);   // Plotly's own handler for "deactivate the active selection"
    },0);
  });
  const escape=(s:string)=>s.replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;");
  const gaps=c.view.data.map((t,i)=>({name:t.name,index:i+1,x:t.x.filter((v:unknown)=>v===null).length,y:t.y.filter((v:unknown)=>v===null).length})).filter(t=>t.x||t.y);
  const offsets=c.view.data.flatMap((t,i)=>t.meta?.offsetDisclosure?[`Series ${i+1} (${escape(t.name.slice(0,22))}): ${escape(t.meta.offsetDisclosure)}`]:[]);
  const caption=[...(gaps.length?["Display gaps (source unchanged)",...gaps.map(t=>`Series ${t.index} (${escape(t.name.slice(0,22))}): X ${t.x}, Y ${t.y}`)]:[]),
    ...(offsets.length?["Display offsets (source unchanged)",...offsets]:[])];
  return <Plot data={c.view.errors.length?[]:c.view.data} layout={{autosize:true,uirevision:c.uirevision,
    margin:{l:65,r:c.applied.y2.variables.length?65:20,t:40,b:caption.length?63+12*caption.length:50},legend:{orientation:"h",y:1.2,x:0},
    annotations:caption.length?[{xref:"paper",yref:"paper",x:0,y:0,yshift:-55,xanchor:"left",yanchor:"top",showarrow:false,align:"left",font:{size:10},text:caption.join("<br>")}]:[],
    paper_bgcolor:"#fff",plot_bgcolor:"#fff",font:{family:"Arial",size:12,color:"#111"},
    ...(onSelected?{dragmode:"select",selectdirection:"h",shapes}:{}),
    ...(interaction?{dragmode:interaction.dragmode,selectdirection:"h",shapes:interaction.shapes,editrevision:interaction.revision,selectionrevision:interaction.revision,selections:[]}:{}),
    ...c.view.axes} as any}
    onSelected={selected||onSelected} onDeselect={()=>(selected||onSelected)?.({points:[]})}
    onInitialized={(_f:any,gd:any)=>{graph.current=gd;}} onUpdate={(_f:any,gd:any)=>{graph.current=gd;}}
    onRelayout={interaction?.onRelayout} useResizeHandler style={{width:"100%",height:caption.length?`${268+12*caption.length}px`:"clamp(210px, 32vh, 330px)"}}
    config={{responsive:true,displaylogo:false,...(interaction?{edits:{shapePosition:true}}:{}),modeBarButtonsToRemove:c.view.errors.length?["toImage"]:[],toImageButtonOptions:{format:"svg",filename,width:1200,height:800,scale:1}}}/>;
}
