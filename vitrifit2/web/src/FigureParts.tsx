import type {ReactNode} from "react";
import {samePick,type Pick} from "./figurePick";

export type PartRow={pick:Pick;name:string;text:string;detail?:string;color?:string;showName?:string;shown?:boolean;show?:(v:boolean)=>void};
/** Every part of the figure by name. Choosing one here does the same as clicking it on the figure. */
export function FigureParts({panels,active,target,select,setHover,page,children,footer}:{
  panels:{name:string;detail:string;curves:PartRow[];others:PartRow[]}[];active:number;target:Pick;page:string;
  select:(p:Pick,byKey:boolean)=>void;setHover:(p:Pick|null)=>void;children?:ReactNode;footer?:ReactNode}) {
  const over=(p:Pick)=>({onMouseEnter:()=>setHover(p),onMouseLeave:()=>setHover(null),onFocus:()=>setHover(p),onBlur:()=>setHover(null)});
  const row=(r:PartRow,i:number)=>{
    const chosen=samePick(r.pick,target);
    return <div key={i} className={chosen?"picked":""}>
      {r.show&&<input type="checkbox" checked={r.shown} aria-label={r.showName??"Show curve "+(i+1)} onChange={e=>r.show!(e.target.checked)}/>}
      <button type="button" aria-pressed={chosen} data-selected={chosen||undefined} aria-label={r.name} title={r.text+(r.detail?" · "+r.detail:"")} {...over(r.pick)} onClick={e=>select(r.pick,e.detail===0)}>
        {r.color&&<span style={{background:r.color}}/>}<b>{r.text}{r.detail&&<small>{r.detail}</small>}</b></button></div>;
  };
  return <nav className="fs-parts" aria-label="Figure parts">
    <button type="button" className="fs-part-row" aria-label="Page and style" aria-pressed={target.kind==="page"} data-selected={target.kind==="page"||undefined}
      onClick={e=>select({panel:active,kind:"page"},e.detail===0)}>Page and style<small>{page}</small></button>
    <div className="fs-tabs">{panels.map((p,i)=>{
      const pick:Pick={panel:i,kind:"panel"}, chosen=samePick(pick,target);
      return <div key={i} className={i===active?"active":""}>
        <button type="button" className="fs-part-row" aria-pressed={i===active} aria-current={chosen||undefined} data-selected={chosen||undefined} {...over(pick)} onClick={e=>select(pick,e.detail===0)}>
          {p.name}<small aria-hidden="true">{p.detail}</small></button>
        {i===active&&<>
          {p.curves.length>0&&<div className="fs-traces" role="group" aria-label="Curves">{p.curves.map(row)}</div>}
          {p.others.length>0&&<div className="fs-sides" role="group" aria-label="Axes and legend">{p.others.map(row)}</div>}
          {children}</>}
      </div>;})}</div>
    {footer}
  </nav>;
}
