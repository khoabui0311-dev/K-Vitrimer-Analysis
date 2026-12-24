import {useEffect,useRef,useState,type KeyboardEvent as Keys,type PointerEvent as Pointer,type ReactNode} from "react";

type Panes={left:number;right:number;hideLeft?:boolean;hideRight?:boolean};
const KEY="vitrifit-figure-panes", START:Panes={left:206,right:316}, LIMITS={left:[150,360],right:[230,520]} as const;
const read=():Panes=>{try{return {...START,...JSON.parse(localStorage.getItem(KEY)??"{}")};}catch{return START;}};

/** True while the window is too low to show the warnings below the figure without making it small. */
export function useLowWindow():boolean {
  const [query]=useState(()=>window.matchMedia("(max-height:700px)"));
  const [low,setLow]=useState(query.matches);
  useEffect(()=>{const change=()=>setLow(query.matches);query.addEventListener("change",change);return ()=>query.removeEventListener("change",change);},[query]);
  return low;
}

/** The figure in the middle, its parts on the left and the settings of the selected part on the right. The three areas
 * scroll on their own, so the bar above them and the line below them stay in view. */
export function FigureWorkspace({bar,left,right,children,foot,full,visible,focus=false}:{bar:ReactNode;left:ReactNode;right:ReactNode;children:ReactNode;foot?:ReactNode;full:boolean;visible:boolean;/** Both sides start folded. What is folded here is not remembered. */focus?:boolean}) {
  const [kept,setPanes]=useState(read), root=useRef<HTMLDivElement>(null);
  const FOLDED={hideLeft:true,hideRight:true}, [folds,setFolds]=useState(FOLDED);
  useEffect(()=>setFolds(FOLDED),[focus]);
  const panes:Panes=focus?{...kept,...folds}:kept;
  const set=(p:Partial<Panes>)=>focus&&("hideLeft" in p||"hideRight" in p)?setFolds(old=>({...old,...p})):keep(p);
  const keep=(p:Partial<Panes>)=>setPanes(old=>{
    const next={...old,...p};
    try{localStorage.setItem(KEY,JSON.stringify(next));}catch{/* private window: not remembered */}
    return next;
  });
  // The workspace ends at the lower edge of the window, whatever stands above it.
  useEffect(()=>{
    const el=root.current, page=el?.closest("main");
    if(!visible||!full||!el||!page)return;
    const fit=()=>{const top=Math.round(el.getBoundingClientRect().top+window.scrollY);if(top>0)el.style.setProperty("--fs-top",top+"px");};
    const watch=new ResizeObserver(fit);
    fit();watch.observe(page);window.addEventListener("resize",fit);
    return ()=>{watch.disconnect();window.removeEventListener("resize",fit);};
  },[visible,full]);
  const edge=(side:"left"|"right")=>{
    const hidden=side==="left"?"hideLeft":"hideRight", [min,max]=LIMITS[side], sign=side==="left"?1:-1, what=side==="left"?"part list":"settings";
    const size=(v:number)=>set({[side]:Math.round(Math.min(max,Math.max(min,v)))});
    const drag=(e:Pointer<HTMLDivElement>)=>{
      if(e.button!==0||panes[hidden])return;
      const el=e.currentTarget, from=e.clientX, start=(side==="left"?el.parentElement!.previousElementSibling:el.parentElement!.nextElementSibling)!.getBoundingClientRect().width;
      e.preventDefault();el.setPointerCapture(e.pointerId);
      const move=(m:globalThis.PointerEvent)=>size(start+sign*(m.clientX-from));
      const end=()=>{el.removeEventListener("pointermove",move);el.removeEventListener("pointerup",end);el.removeEventListener("pointercancel",end);};
      el.addEventListener("pointermove",move);el.addEventListener("pointerup",end);el.addEventListener("pointercancel",end);
    };
    const keys=(e:Keys)=>{
      const by=e.key==="ArrowLeft"?-16:e.key==="ArrowRight"?16:0;
      if(by&&!panes[hidden]){e.preventDefault();size(panes[side]+sign*by);}
    };
    return <div className="fs-edge">
      <button type="button" aria-expanded={!panes[hidden]} aria-label={(panes[hidden]?"Show ":"Hide ")+what} title={(panes[hidden]?"Show ":"Hide ")+what}
        onClick={()=>set({[hidden]:!panes[hidden]})}>{(side==="left")===!panes[hidden]?"‹":"›"}</button>
      {!panes[hidden]&&<div role="separator" tabIndex={0} aria-orientation="vertical" aria-label={"Width of the "+what} aria-valuemin={min} aria-valuemax={max} aria-valuenow={panes[side]}
        onKeyDown={keys} onDoubleClick={()=>set({[side]:START[side]})} onPointerDown={drag}/>}
    </div>;
  };
  return <div className={"fs-workspace"+(full?" full":"")} ref={root} style={{["--left" as string]:panes.left+"px",["--right" as string]:panes.right+"px"}}>
    <div className="fs-bar" role="group" aria-label="Figure actions">{bar}</div>
    <div className={"fs-layout"+(panes.hideLeft?" no-left":"")+(panes.hideRight?" no-right":"")}>
      <div className="fs-left" hidden={panes.hideLeft}>{left}</div>
      {edge("left")}
      <div className="fs-artwork">{children}</div>
      {edge("right")}
      <div className="fs-right" hidden={panes.hideRight}>{right}</div>
    </div>
    {foot&&<div className="fs-foot">{foot}</div>}
  </div>;
}
