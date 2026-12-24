import {useEffect,useRef,type ReactNode} from "react";
import {AnnotationLayer} from "./AnnotationLayer";
import {NumberField} from "./AnnotationEditor";
import type {Annotation,AnnotationType,PanelGeometry} from "./figureAnnotations";
import {legendCorner,type Pick} from "./figurePick";

export type LegendPlace={legend:boolean;legend_position:string;legend_at?:[number,number]};
/** Preview with everything that can be clicked, dragged or typed on it. Transferred and calculated panels share it. */
export function FigureCanvas({url,alt,valid,width,height,geometry,annotations,active,picked,tool,pick,setTool,annotate,place}:{
  url:string;alt:string;valid:boolean;width:number;height:number;geometry?:PanelGeometry[];annotations:Annotation[][];active:number;picked:Pick|null;tool:AnnotationType|null;
  pick:(p:Pick|null,panel:number)=>void;setTool:(t:AnnotationType|null)=>void;annotate:(panel:number,list:Annotation[])=>void;place:(panel:number,at:[number,number])=>void}) {
  return <div className="fs-canvas" style={{aspectRatio:width+"/"+height,["--ratio" as string]:width/height}}>
    <img style={{opacity:valid?1:.35}} alt={alt} src={url} draggable={false}/>
    {geometry&&<AnnotationLayer geometry={geometry} annotations={annotations} active={active} picked={picked} tool={tool} pick={pick} moveLegend={place} endTool={()=>setTool(null)}
      change={(i,next)=>annotate(i,annotations[i].map(a=>a.id===next.id?next:a))}
      remove={(i,id)=>{annotate(i,annotations[i].filter(a=>a.id!==id));pick(null,i);}}
      add={(i,a)=>{annotate(i,[...annotations[i],a]);pick({panel:i,kind:"annotation",id:a.id},i);}}/>}
  </div>;
}

const POSITIONS=["best","upper left","upper right","lower left","lower right","below"];
export type SharedLegend={value:string;columns?:number;set:(v:Record<string,unknown>)=>void};
export function LegendFields({panel,view,set,shared,children}:{panel:LegendPlace;view?:PanelGeometry;set:(p:Partial<LegendPlace>)=>void;shared:SharedLegend;children?:ReactNode}) {
  const at=panel.legend_at??[0,1];
  // The free position starts where the legend is drawn now.
  const choose=(value:string)=>set(value==="custom"?{legend_position:value,legend_at:view?.legend?legendCorner(view,view.legend[0],view.legend[1]):[.02,.98]}:{legend_position:value,legend_at:undefined});
  return <div data-part="legend"><div className="fs-row">
    <label className="field">Legends<select aria-label="Legends" value={shared.value} onChange={e=>shared.set({pub_shared_legend:e.target.value||undefined})}>
      <option value="">One in each panel</option><option value="below">One for the figure, below</option><option value="above">One for the figure, above</option><option value="right">One for the figure, right</option></select></label>
    {(shared.value==="below"||shared.value==="above")&&<NumberField label="Legend columns" text="Columns" optional value={shared.columns} min={1} max={6} change={v=>shared.set({pub_legend_cols:v&&Math.round(v)})}/>}
    </div><div className="fs-row">
    <label><input type="checkbox" checked={panel.legend} onChange={e=>set({legend:e.target.checked})}/> {shared.value?"List this panel":"Legend"}</label>
    {panel.legend&&shared.value&&children}
    {panel.legend&&!shared.value&&<><select aria-label="Legend position" value={panel.legend_position} onChange={e=>choose(e.target.value)}>
      {POSITIONS.map(v=><option key={v}>{v}</option>)}<option value="custom">free position</option></select>{children}</>}
    </div>
    {shared.value&&<p className="hint">Equal entries are listed once. The same name with another look gets its panel letter.</p>}
    {panel.legend&&!shared.value&&panel.legend_position==="custom"&&<><div className="fs-row fs-coordinates">
      <NumberField label="Legend left" value={at[0]} min={-1} max={2} change={v=>v!=null&&set({legend_at:[v,at[1]]})}/>
      <NumberField label="Legend top" value={at[1]} min={-1} max={2} change={v=>v!=null&&set({legend_at:[at[0],v]})}/></div>
      <p className="hint">Upper left corner of the legend, 0 to 1 across the plot area. Drag it on the preview or use the arrow keys.</p></>}
  </div>;
}

/** Brings the controls of the part picked on the figure into view. */
export function useShowPart(picked:Pick|null) {
  const root=useRef<HTMLElement>(null);
  useEffect(()=>{
    if(!picked||picked.kind==="annotation")return;
    const part=root.current?.querySelector(`[data-part="${picked.kind==="axis"?"axis-"+picked.side:picked.kind}"]`);
    if(!part)return;
    if(picked.kind==="axis")part.querySelector("details")?.setAttribute("open","");
    part.scrollIntoView({block:"nearest"});
  },[picked]);
  return root;
}
export const partClass=(picked:Pick|null,kind:Pick["kind"],side?:string)=>picked?.kind===kind&&(picked.kind!=="axis"||picked.side===side)?" fs-chosen":"";

export const PanelTitle=({value,change}:{value?:string;change:(v?:string)=>void})=><div className="fs-row"><label className="field fs-grow">Panel title
  <input aria-label="Panel title" maxLength={200} value={value??""} placeholder="None" onChange={e=>change(e.target.value||undefined)}/></label></div>;
