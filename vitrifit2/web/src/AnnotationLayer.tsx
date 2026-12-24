import {useEffect,useRef,useState,Fragment,type PointerEvent as Pointer,type KeyboardEvent as Keys} from "react";
import {legendCorner,samePick,selectAt,type Pick} from "./figurePick";
import {create,moved,panelAt,plain,points,toPage,toPanel,typeNames,type Annotation,type AnnotationType,type PanelGeometry,type Point} from "./figureAnnotations";

type Drag={panel:number;id:string;point:number;start:Point;now:Point;moving:boolean}; // point -1 is the legend
const LEGEND=-1;
/** Handles over the rendered preview. A click picks the part under it and changes nothing. The picture itself always comes from the publication renderer. */
export function AnnotationLayer({geometry,annotations,active,tool,picked,hover,setHover,describe,pick,moveLegend,change,remove,add,endTool}:{
  geometry:PanelGeometry[];annotations:Annotation[][];active:number;picked:Pick|null;tool:AnnotationType|null;
  hover:Pick|null;setHover:(p:Pick|null)=>void;describe:(p:Pick)=>string;
  pick:(p:Pick|null,panel:number)=>void;moveLegend:(panel:number,at:[number,number])=>void;change:(panel:number,next:Annotation)=>void;
  remove:(panel:number,id:string)=>void;add:(panel:number,a:Annotation)=>void;endTool:()=>void}) {
  const layer=useRef<HTMLDivElement>(null);
  const [drag,setDrag]=useState<Drag|null>(null);
  const [draft,setDraft]=useState<{panel:number;from:Point;to:Point}|null>(null);
  const [pointer,setPointer]=useState<Point|null>(null);
  const selected=picked?.kind==="annotation"?picked.id:null;
  const select=(panel:number,id:string)=>pick({panel,kind:"annotation",id},panel);
  const page=(e:{clientX:number;clientY:number}):Point=>{
    const r=layer.current!.getBoundingClientRect();
    return {x:(e.clientX-r.left)/r.width,y:(e.clientY-r.top)/r.height};
  };
  useEffect(()=>{
    if(!drag&&!draft&&!tool)return;
    const cancel=(e:KeyboardEvent)=>{if(e.key==="Escape"){setDrag(null);setDraft(null);endTool();}};
    window.addEventListener("keydown",cancel);
    return ()=>window.removeEventListener("keydown",cancel);
  },[drag,draft,tool]);
  const down=(e:Pointer<HTMLDivElement>)=>{
    if(e.button!==0)return;
    const at=page(e), panel=panelAt(geometry,at);
    if(tool&&panel>=0){
      e.preventDefault();e.currentTarget.setPointerCapture(e.pointerId);
      setDraft({panel,from:at,to:at});
    }else if(e.target===e.currentTarget||(e.target as Element).tagName==="svg"){
      const r=layer.current!.getBoundingClientRect(), part=selectAt(geometry,at,r.width,r.height,active);
      pick(part,part.panel);
    }
  };
  const move=(e:Pointer<HTMLDivElement>)=>{
    if(draft)setDraft({...draft,to:page(e)});
    else if(drag){
      const now=page(e), r=layer.current!.getBoundingClientRect();
      setDrag({...drag,now,moving:drag.moving||Math.hypot((now.x-drag.start.x)*r.width,(now.y-drag.start.y)*r.height)>3});
    }else if(!tool){
      // The part that a click would select is named and outlined before the click.
      const at=page(e), r=layer.current!.getBoundingClientRect(), own=e.target===e.currentTarget||(e.target as Element).tagName==="svg";
      const part=own?selectAt(geometry,at,r.width,r.height,active):null;
      setPointer(part&&part.kind!=="page"?at:null);
      if(!samePick(part,hover))setHover(part);
    }
  };
  const up=()=>{
    if(draft&&tool){
      const g=geometry[draft.panel], from=toPanel(g,draft.from), to=toPanel(g,draft.to);
      const drawn=Math.hypot(to.x-from.x,to.y-from.y)>.03;
      const next=create(tool,g,from,tool==="arrow"&&drawn?to:undefined,annotations[draft.panel].map(a=>a.id));
      setDraft(null);endTool();add(draft.panel,next);
    }else if(drag){
      const a=annotations[drag.panel]?.find(v=>v.id===drag.id), r=layer.current!.getBoundingClientRect();
      const moving=drag.moving&&Math.hypot((drag.now.x-drag.start.x)*r.width,(drag.now.y-drag.start.y)*r.height)>=1; // back at the start: nothing moved
      setDrag(null);
      if(drag.point===LEGEND){
        const g=geometry[drag.panel];
        if(moving&&g?.legend)moveLegend(drag.panel,legendCorner(g,g.legend[0]+drag.now.x-drag.start.x,g.legend[1]+drag.now.y-drag.start.y));
      }else if(a&&moving)change(drag.panel,moved(a,geometry[drag.panel],drag.point,target(drag)));
    }
  };
  /** A handle keeps its distance to the pointer while it is dragged. */
  const target=(d:Drag):Point=>{
    const g=geometry[d.panel], a=annotations[d.panel].find(v=>v.id===d.id)!, at=toPage(g,points(a,g)![d.point]);
    return toPanel(g,{x:at.x+d.now.x-d.start.x,y:at.y+d.now.y-d.start.y});
  };
  const keys=(e:Keys,panel:number,a:Annotation,point:number)=>{
    const step=e.shiftKey?.05:.005, by:Record<string,Point>={ArrowLeft:{x:-step,y:0},ArrowRight:{x:step,y:0},ArrowUp:{x:0,y:step},ArrowDown:{x:0,y:-step}};
    if(e.key==="Delete"||e.key==="Backspace"){e.preventDefault();remove(panel,a.id);}
    else if(by[e.key]){
      e.preventDefault();
      const at=points(a,geometry[panel])![point];
      change(panel,moved(a,geometry[panel],point,{x:at.x+by[e.key].x,y:at.y+by[e.key].y}));
    }
  };
  const legendKeys=(e:Keys,panel:number)=>{
    const g=geometry[panel], step=e.shiftKey?.05:.005, by:Record<string,[number,number]>={ArrowLeft:[-step,0],ArrowRight:[step,0],ArrowUp:[0,step],ArrowDown:[0,-step]};
    if(!by[e.key]||!g.legend)return;
    e.preventDefault();
    const [x,y]=legendCorner(g,g.legend[0],g.legend[1]);
    moveLegend(panel,[Number((x+by[e.key][0]).toFixed(4)),Number((y+by[e.key][1]).toFixed(4))]);
  };
  const frame=(b:readonly number[])=>({left:b[0]*100+"%",top:b[1]*100+"%",width:(b[2]-b[0])*100+"%",height:(b[3]-b[1])*100+"%"});
  const strokes=(list:([number,number]|null)[])=>list.reduce((d,p,i)=>d+(p?(i&&list[i-1]?"L":"M")+p[0]+" "+p[1]:""),"");
  const percent=(p:Point)=>({left:p.x*100+"%",top:p.y*100+"%"});
  /** Outline of a part: the selected one, or the one under the pointer or under the cursor in the list. */
  const marks=(p:Pick,look:string)=>{
    const g=geometry[p.panel];
    if(!g)return null;
    const box=p.kind==="axis"?g.axes?.[p.side]:p.kind==="panel"?g.box:p.kind==="legend"?g.legend??g.shared_legend:undefined;
    if(p.kind!=="curve")return box&&(look||p.kind!=="legend")?<div className={"fs-picked"+look} style={frame(box)}/>:null;
    const own=g.curves?.filter(c=>c.index===p.index)??[], course=own.find(c=>c.points); // bars have one box each
    return <>{own.map((c,i)=>c.box&&<div key={i} className={"fs-picked"+look} style={frame(c.box)}/>)}
      {course?.points&&(course.line?<svg className={"fs-ghost picked"+look} viewBox="0 0 1 1" preserveAspectRatio="none"><path d={strokes(course.points)}/></svg>:
        course.points.map((q,i)=>q&&<i key={i} className={"fs-dot"+look} style={percent({x:q[0],y:q[1]})}/>))}</>;
  };
  return <div ref={layer} className={"fs-layer"+(tool?" placing":"")+(hover&&hover.kind!=="page"?" over":"")} aria-label="Annotation layer" onPointerLeave={()=>{setPointer(null);setHover(null);}}
    onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={()=>{setDrag(null);setDraft(null);}}>
    {geometry.length>1&&geometry[active]&&<div className="fs-active-panel" style={{...percent({x:geometry[active].box[0],y:geometry[active].box[1]}),
      width:(geometry[active].box[2]-geometry[active].box[0])*100+"%",height:(geometry[active].box[3]-geometry[active].box[1])*100+"%"}}/>}
    {picked&&marks(picked,"")}
    {hover&&!drag&&!draft&&!tool&&!samePick(hover,picked)&&<Fragment>{marks(hover," hover")}</Fragment>}
    {hover&&pointer&&!drag&&!draft&&!tool&&<span className={"fs-tip"+(pointer.x>.6?" left":"")} style={percent(pointer)}>{describe(hover)}</span>}
    {geometry.map((g,panel)=>{
      if(!g.legend)return null;
      const live=drag?.panel===panel&&drag.point===LEGEND&&drag.moving?drag:null, chosen=picked?.kind==="legend"&&picked.panel===panel;
      const [l,t,r,b]=g.legend, dx=live?live.now.x-live.start.x:0, dy=live?live.now.y-live.start.y:0;
      return <button key={"legend"+panel} type="button" className={"fs-legend"+(chosen?" picked":"")+(live?" live":"")} style={frame([l+dx,t+dy,r+dx,b+dy])}
        aria-label={"Move legend in panel "+String.fromCharCode(97+panel)} onKeyDown={e=>legendKeys(e,panel)}
        onFocus={()=>{if(!chosen)pick({panel,kind:"legend"},panel);}}
        onPointerDown={e=>{
          if(tool||e.button!==0)return;
          e.stopPropagation();layer.current!.setPointerCapture(e.pointerId);
          const now=page(e);setDrag({panel,id:"",point:LEGEND,start:now,now,moving:false});
          pick({panel,kind:"legend"},panel);
        }}/>;
    })}
    {geometry.map((g,panel)=>(annotations[panel]??[]).map(a=>{
      const at=points(a,g);
      if(!at)return null;
      const live=drag?.panel===panel&&drag.id===a.id&&drag.moving?drag:null;
      const place=at.map((p,i)=>toPage(g,live?.point===i?target(live):p));
      const [l,t,r,b]=g.box, line=a.type==="hline"?{left:l*100+"%",top:place[0].y*100+"%",width:(r-l)*100+"%"}:
        a.type==="vline"?{top:t*100+"%",left:place[0].x*100+"%",height:(b-t)*100+"%"}:null;
      const chosen=picked?.panel===panel&&a.id===selected;
      const grab=(point:number)=>(e:Pointer<HTMLElement>)=>{
        if(tool||e.button!==0)return;
        e.stopPropagation();layer.current!.setPointerCapture(e.pointerId);
        const now=page(e);setDrag({panel,id:a.id,point,start:now,now,moving:false});
        select(panel,a.id);
      };
      return <div key={panel+a.id}>
        {line&&<div className={"fs-line "+a.type+(live?" live":"")} style={line} onPointerDown={grab(0)}/>}
        {live&&a.type==="arrow"&&<svg className="fs-ghost" viewBox="0 0 1 1" preserveAspectRatio="none"><line x1={place[0].x} y1={place[0].y} x2={place[1].x} y2={place[1].y}/></svg>}
        {place.map((p,i)=><button key={i} type="button" className={"fs-handle"+(chosen?" picked":"")+(a.type==="text"&&a.align!=="center"?" beside-"+a.align:a.type==="text"?" above":"")} style={percent(p)}
          aria-label={"Move "+typeNames[a.type].toLowerCase()+" "+(plain(a.text)||a.id)+(i?" head":a.type==="arrow"?" tail":"")+" in panel "+String.fromCharCode(97+panel)}
          onPointerDown={grab(i)} onFocus={()=>{if(!chosen)select(panel,a.id);}} onKeyDown={e=>keys(e,panel,a,i)}>
          {live?.point===i&&a.text?<span>{plain(a.text)}</span>:null}</button>)}
      </div>;
    }))}
    {draft&&tool==="arrow"&&<svg className="fs-ghost" viewBox="0 0 1 1" preserveAspectRatio="none"><line x1={draft.from.x} y1={draft.from.y} x2={draft.to.x} y2={draft.to.y}/></svg>}
  </div>;
}
