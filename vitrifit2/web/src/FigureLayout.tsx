import Remembered from "./Remembered";
import {useRef,type ReactNode} from "react";
import {NumberField} from "./AnnotationEditor";

export type Journal={id:string;name:string;single:[number,number];double:[number,number];suggest:{single:number;double:number};url:string;verified:boolean;basis:string};
export type StudioOptions={fonts:{family:string;source:"bundled"|"system"}[];journals:Journal[]};
export type Check={rule:string;status:"PASS"|"FAIL"|"WARN"|"UNKNOWN"|"INFO";detail:string};
type Style=Record<string,unknown>;
const words={FAIL:"Fix",WARN:"Check",UNKNOWN:"Not verified",PASS:"OK",INFO:"Note"};
export const PT_PER_MM=72/25.4;

export function Preflight({checks,journal}:{checks:Check[];journal?:Journal}) {
  const order={FAIL:0,WARN:1,UNKNOWN:2,INFO:3,PASS:4}, count=(s:Check["status"])=>checks.filter(c=>c.status===s).length;
  return <details className="fs-preflight" open={count("FAIL")>0}>
    <summary>Preflight · {count("FAIL")?count("FAIL")+" to fix":"nothing to fix"}{count("WARN")?" · "+count("WARN")+" to check":""} · {count("UNKNOWN")} not verified</summary>
    <ul>{[...checks].sort((a,b)=>order[a.status]-order[b.status]).map(c=><li key={c.rule} className={c.status.toLowerCase()}>
      <strong>{words[c.status]}</strong><span>{c.rule[0].toUpperCase()+c.rule.slice(1)}. {c.detail}</span></li>)}</ul>
    <p>These checks advise. They do not certify that a journal accepts the figure.{journal&&<> Source: <a href={journal.url} target="_blank" rel="noreferrer">{journal.name}</a></>}</p>
  </details>;
}

/** What the chosen file format does to lines and text, beside the export button. Without checks the draft is not the exported figure. */
export function ExportNotes({fmt,checks,outlines}:{fmt:string;checks?:Check[];outlines:boolean}) {
  if(fmt!=="svg"&&fmt!=="pdf")return null;
  const of=(rule:string)=>checks?.find(c=>c.rule===rule)?.detail;
  const text=of("text in files"), svg=outlines?"SVG text is written as shapes.":"The SVG names its font but does not contain it.";
  return <p className="hint fs-export-notes">{of("line vertices")??"Points that would not change the printed line can be left out of SVG and PDF. The saved data keep every point."} {fmt==="svg"?text??svg:"Fonts are part of the PDF."}</p>;
}

/** Page spacing and panel letters. An empty field keeps the automatic value. */
export function LayoutFields({style,set,area}:{style:Style;set:(v:Style)=>void;area?:[number,number]}) {
  const field=(key:string,label:string,suffix:string,min:number,max:number)=><NumberField label={label} suffix={suffix} min={min} max={max} optional
    value={style[key] as number|undefined} change={v=>set({[key]:v})}/>;
  return <Remembered id="figure-spacing" className="fs-spacing" title="Spacing, panel letters and axis lines">
    <div className="fs-row fs-coordinates">{field("pub_margin_mm","Page margin","mm",0,25)}{field("pub_gap_x_mm","Gap between columns","mm",0,40)}{field("pub_gap_y_mm","Gap between rows","mm",0,40)}
      {field("pub_axis_lw","Axis line","pt",.25,3)}</div>
    <div className="fs-row"><label className="field">Panel letters<select aria-label="Panel letters" value={String(style.pub_panel_label??"(a)")} onChange={e=>set({pub_panel_label:e.target.value})}>
      {["(a)","a","a)","(A)","A","none"].map(v=><option key={v}>{v}</option>)}</select></label>
      {field("pub_panel_sz","Letter size","pt",4,30)}
      <label className="fs-check"><input type="checkbox" checked={style.pub_panel_bold!==false} onChange={e=>set({pub_panel_bold:e.target.checked})}/> Bold letters</label></div>
    <div className="fs-row fs-coordinates">{field("pub_plot_w_mm","Plot area width","mm",10,380)}{field("pub_plot_h_mm","Plot area height","mm",10,380)}</div>
    {area&&<p className="hint">Plot area now {area[0].toFixed(2)} × {area[1].toFixed(2)} mm. A chosen size applies to every panel.</p>}
    <div className="fs-row"><label className="field">Ticks<select aria-label="Tick direction" value={String(style.pub_tick_dir??"")} onChange={e=>set({pub_tick_dir:e.target.value||undefined})}>
      <option value="">automatic</option><option value="in">inside</option><option value="out">outside</option><option value="inout">across</option></select></label>
      {field("pub_tick_len","Tick length","pt",0,12)}
      <label className="field">Minor ticks<select aria-label="Minor ticks" value={style.pub_minor_ticks===undefined?"":String(style.pub_minor_ticks)} onChange={e=>set({pub_minor_ticks:e.target.value?e.target.value==="true":undefined})}>
        <option value="">automatic</option><option value="true">on</option><option value="false">off</option></select></label>
      <label className="fs-check"><input type="checkbox" checked={Boolean(style.pub_rel_mirror)} onChange={e=>set({pub_rel_mirror:e.target.checked})}/> Ticks on all sides</label></div>
    <label className="fs-check"><input type="checkbox" checked={Boolean(style.pub_all_vertices)} onChange={e=>set({pub_all_vertices:e.target.checked||undefined})}/> Write every data point into SVG and PDF</label>
    <label className="fs-check"><input type="checkbox" checked={Boolean(style.pub_svg_outlines)} onChange={e=>set({pub_svg_outlines:e.target.checked||undefined})}/> SVG text as outlines</label>
    <p className="hint">Without this, points that would not change the printed line are left out of the file. The saved data always keep them.</p>
    <p className="hint">Gaps are measured between axis labels, not between plot areas. Plot areas in a row or column stay aligned and equal in size.</p>
  </Remembered>;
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
