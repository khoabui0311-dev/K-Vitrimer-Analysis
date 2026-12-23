import {useRef,type ReactNode} from "react";
import {NumberField} from "./AnnotationEditor";

export type Journal={id:string;name:string;single:[number,number];double:[number,number];suggest:{single:number;double:number};url:string;verified:boolean;basis:string};
export type StudioOptions={fonts:{family:string;source:"bundled"|"system"}[];journals:Journal[]};
export type Check={rule:string;status:"PASS"|"FAIL"|"WARN"|"UNKNOWN";detail:string};
type Style=Record<string,unknown>;
const words={FAIL:"Fix",WARN:"Check",UNKNOWN:"Not verified",PASS:"OK"};
export const PT_PER_MM=72/25.4;

export function Preflight({checks,journal}:{checks:Check[];journal?:Journal}) {
  const order={FAIL:0,WARN:1,UNKNOWN:2,PASS:3}, count=(s:Check["status"])=>checks.filter(c=>c.status===s).length;
  return <details className="fs-preflight" open={count("FAIL")>0}>
    <summary>Preflight · {count("FAIL")?count("FAIL")+" to fix":"nothing to fix"}{count("WARN")?" · "+count("WARN")+" to check":""} · {count("UNKNOWN")} not verified</summary>
    <ul>{[...checks].sort((a,b)=>order[a.status]-order[b.status]).map(c=><li key={c.rule} className={c.status.toLowerCase()}>
      <strong>{words[c.status]}</strong><span>{c.rule[0].toUpperCase()+c.rule.slice(1)}. {c.detail}</span></li>)}</ul>
    <p>These checks advise. They do not certify that a journal accepts the figure.{journal&&<> Source: <a href={journal.url} target="_blank" rel="noreferrer">{journal.name}</a></>}</p>
  </details>;
}

/** Page spacing and panel letters. An empty field keeps the automatic value. */
export function LayoutFields({style,set}:{style:Style;set:(v:Style)=>void}) {
  const field=(key:string,label:string,suffix:string,min:number,max:number)=><NumberField label={label} suffix={suffix} min={min} max={max} optional
    value={style[key] as number|undefined} change={v=>set({[key]:v})}/>;
  return <details className="fs-spacing"><summary>Spacing, panel letters and axis lines</summary>
    <div className="fs-row fs-coordinates">{field("pub_margin_mm","Page margin","mm",0,25)}{field("pub_gap_x_mm","Gap between columns","mm",0,40)}{field("pub_gap_y_mm","Gap between rows","mm",0,40)}
      {field("pub_axis_lw","Axis line","pt",.25,3)}</div>
    <div className="fs-row"><label className="field">Panel letters<select aria-label="Panel letters" value={String(style.pub_panel_label??"(a)")} onChange={e=>set({pub_panel_label:e.target.value})}>
      {["(a)","a","a)","(A)","A","none"].map(v=><option key={v}>{v}</option>)}</select></label>
      {field("pub_panel_sz","Letter size","pt",4,30)}
      <label className="fs-check"><input type="checkbox" checked={style.pub_panel_bold!==false} onChange={e=>set({pub_panel_bold:e.target.checked})}/> Bold letters</label></div>
    <p className="hint">Gaps are measured between axis labels, not between plot areas. Plot areas in a row or column stay aligned and equal in size.</p>
  </details>;
}

const SYMBOLS=["α","β","γ","δ","ε","η","θ","λ","μ","ν","ρ","σ","τ","φ","ω","Δ","Ω","°","′","″","·","×","±","−","≤","≥","→","Å"];
/** Inserts markup or a symbol at the cursor of the text field used last. */
export function SymbolBar({last}:{last:()=>HTMLInputElement|null}) {
  const insert=(before:string,after="")=>{
    const input=last();
    if(!input||!input.isConnected)return;
    const from=input.selectionStart??input.value.length, to=input.selectionEnd??from, picked=input.value.slice(from,to);
    const next=input.value.slice(0,from)+before+picked+after+input.value.slice(to);
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(input,next);
    input.dispatchEvent(new Event("input",{bubbles:true}));
    input.focus();
    const at=from+before.length+picked.length+(picked?after.length:0);
    input.setSelectionRange(at,at);
  };
  const key=(label:ReactNode,name:string,before:string,after="")=><button key={name} type="button" aria-label={name} title={name} onMouseDown={e=>e.preventDefault()} onClick={()=>insert(before,after)}>{label}</button>;
  return <div className="fs-symbols" role="toolbar" aria-label="Scientific text">
    {key(<>x<sub>2</sub></>,"Subscript","_{","}")}{key(<>x<sup>2</sup></>,"Superscript","^{","}")}{key(<i>x</i>,"Italic","<i>","</i>")}
    {SYMBOLS.map(s=>key(s,"Insert "+s,s))}</div>;
}
export function useLastInput() {
  const ref=useRef<HTMLInputElement|null>(null);
  return {last:()=>ref.current,onFocus:(e:{target:EventTarget})=>{const t=e.target as HTMLInputElement;if(t.tagName==="INPUT"&&t.type==="text"&&t.inputMode!=="decimal")ref.current=t;}};
}
