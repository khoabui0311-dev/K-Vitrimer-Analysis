import {useEffect,useRef,useState,type PointerEvent as Pointer,type KeyboardEvent as Keys} from "react";
import {create,moved,panelAt,plain,points,toPage,toPanel,typeNames,type Annotation,type AnnotationType,type PanelGeometry,type Point} from "./figureAnnotations";

type Drag={panel:number;id:string;point:number;start:Point;now:Point;moving:boolean};
/** Handles over the rendered preview. The picture itself always comes from the publication renderer. */
export function AnnotationLayer({geometry,annotations,active,selected,tool,select,choosePanel,change,remove,add,endTool}:{
  geometry:PanelGeometry[];annotations:Annotation[][];active:number;selected:string|null;tool:AnnotationType|null;
  select:(panel:number,id:string|null)=>void;choosePanel:(panel:number)=>void;change:(panel:number,next:Annotation)=>void;
  remove:(panel:number,id:string)=>void;add:(panel:number,a:Annotation)=>void;endTool:()=>void}) {
  const layer=useRef<HTMLDivElement>(null);
  const [drag,setDrag]=useState<Drag|null>(null);
  const [draft,setDraft]=useState<{panel:number;from:Point;to:Point}|null>(null);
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
      if(panel>=0&&panel!==active)choosePanel(panel);
      select(panel>=0?panel:active,null);
    }
  };
  const move=(e:Pointer<HTMLDivElement>)=>{
    if(draft)setDraft({...draft,to:page(e)});
    else if(drag){
      const now=page(e), r=layer.current!.getBoundingClientRect();
      setDrag({...drag,now,moving:drag.moving||Math.hypot((now.x-drag.start.x)*r.width,(now.y-drag.start.y)*r.height)>3});
    }
  };
  const up=()=>{
    if(draft&&tool){
      const g=geometry[draft.panel], from=toPanel(g,draft.from), to=toPanel(g,draft.to);
      const drawn=Math.hypot(to.x-from.x,to.y-from.y)>.03;
      const next=create(tool,g,from,tool==="arrow"&&drawn?to:undefined,annotations[draft.panel].map(a=>a.id));
      setDraft(null);endTool();add(draft.panel,next);
    }else if(drag){
      const a=annotations[drag.panel].find(v=>v.id===drag.id);
      setDrag(null);
      if(a&&drag.moving)change(drag.panel,moved(a,geometry[drag.panel],drag.point,target(drag)));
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
  const percent=(p:Point)=>({left:p.x*100+"%",top:p.y*100+"%"});
  return <div ref={layer} className={"fs-layer"+(tool?" placing":"")} aria-label="Annotation layer"
    onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={()=>{setDrag(null);setDraft(null);}}>
    {geometry.length>1&&geometry[active]&&<div className="fs-active-panel" style={{...percent({x:geometry[active].box[0],y:geometry[active].box[1]}),
      width:(geometry[active].box[2]-geometry[active].box[0])*100+"%",height:(geometry[active].box[3]-geometry[active].box[1])*100+"%"}}/>}
    {geometry.map((g,panel)=>(annotations[panel]??[]).map(a=>{
      const at=points(a,g);
      if(!at)return null;
      const live=drag?.panel===panel&&drag.id===a.id&&drag.moving?drag:null;
      const place=at.map((p,i)=>toPage(g,live?.point===i?target(live):p));
      const [l,t,r,b]=g.box, line=a.type==="hline"?{left:l*100+"%",top:place[0].y*100+"%",width:(r-l)*100+"%"}:
        a.type==="vline"?{top:t*100+"%",left:place[0].x*100+"%",height:(b-t)*100+"%"}:null;
      const picked=panel===active&&a.id===selected;
      const grab=(point:number)=>(e:Pointer<HTMLElement>)=>{
        if(tool||e.button!==0)return;
        e.stopPropagation();layer.current!.setPointerCapture(e.pointerId);
        const now=page(e);setDrag({panel,id:a.id,point,start:now,now,moving:false});
        if(panel!==active)choosePanel(panel);
        select(panel,a.id);
      };
      return <div key={panel+a.id}>
        {line&&<div className={"fs-line "+a.type+(live?" live":"")} style={line} onPointerDown={grab(0)}/>}
        {live&&a.type==="arrow"&&<svg className="fs-ghost" viewBox="0 0 1 1" preserveAspectRatio="none"><line x1={place[0].x} y1={place[0].y} x2={place[1].x} y2={place[1].y}/></svg>}
        {place.map((p,i)=><button key={i} type="button" className={"fs-handle"+(picked?" picked":"")+(a.type==="text"&&a.align!=="center"?" beside-"+a.align:a.type==="text"?" above":"")} style={percent(p)}
          aria-label={"Move "+typeNames[a.type].toLowerCase()+" "+(plain(a.text)||a.id)+(i?" head":a.type==="arrow"?" tail":"")+" in panel "+String.fromCharCode(97+panel)}
          onPointerDown={grab(i)} onFocus={()=>{if(!picked){if(panel!==active)choosePanel(panel);select(panel,a.id);}}} onKeyDown={e=>keys(e,panel,a,i)}>
          {live?.point===i&&a.text?<span>{plain(a.text)}</span>:null}</button>)}
      </div>;
    }))}
    {draft&&tool==="arrow"&&<svg className="fs-ghost" viewBox="0 0 1 1" preserveAspectRatio="none"><line x1={draft.from.x} y1={draft.from.y} x2={draft.to.x} y2={draft.to.y}/></svg>}
  </div>;
}
