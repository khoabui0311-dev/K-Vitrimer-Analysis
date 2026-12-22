import type {Snapshot,Trace} from "./figureTransfer";

// Presentation defaults for composed figures. Coordinates, units and pins are never edited here.
type Style=Record<string,unknown>;

/** Size used until a person chooses one: one plot, or a two-column grid. */
export const autoSize=(panels:number)=>({pub_preset:"Custom",pub_w:panels===1?14:17,pub_h:panels===1?9:Math.ceil(panels/2)*9});
export const isAutoSize=(style:Style,panels:number)=>
  Object.entries(autoSize(panels)).every(([key,value])=>style[key]===value);

const PALETTE=["#126a77","#ba581d","#5556a8","#ae3c74","#408345","#2c6dad","#95701c","#935688","#643e27","#ad3629","#305045","#335588"];
const rgb=(hex:string)=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16));
const gap=(a:string,b:string)=>Math.hypot(...rgb(a).map((v,i)=>v-rgb(b)[i]));
function hue(i:number) {
  const h=(i*137.508)%360, l=[.36,.5,.62][i%3], a=.65*Math.min(l,1-l);
  return "#"+[0,8,4].map(n=>{
    const k=(n+h/30)%12;
    return Math.round(255*(l-a*Math.max(-1,Math.min(k-3,9-k,1)))).toString(16).padStart(2,"0");
  }).join("");
}
const CANDIDATES=[...PALETTE,...Array.from({length:240},(_,i)=>hue(i))];
/** First colour clearly apart from those in use, or the farthest one when a panel is very full. */
function unusedColor(used:string[]) {
  const distance=(c:string)=>Math.min(...used.map(u=>gap(c,u)));
  return CANDIDATES.find(c=>distance(c)>=60) ??
    CANDIDATES.reduce((best,c)=>distance(c)>distance(best)?c:best);
}

const sourceName=(t:Trace)=>String(t.pin.title||t.pin.sample_name||t.pin.file||"").trim().slice(0,60);
const named=(t:Trace)=>{
  const name=sourceName(t);
  return name && !t.label.includes(name)?name+" · "+t.label:t.label;
};
/** Text written by a transfer, not by a person. */
function generated(t:Trace,incoming:Set<string>) {
  const temperature=(t.pin.mapping as {temperature_c?:number}|undefined)?.temperature_c;
  return incoming.has(t.label) || t.label===t.pin.y_name ||
    (temperature!=null && t.label===temperature+" °C"+(t.role==="fit"?" fit":""));
}

/** Curves of a panel after an overlay. Existing styles and edited labels stay as they are;
 * generated labels gain their source name and added curves avoid colours already used. */
export function overlayTraces(target:Snapshot,next:Snapshot):Trace[] {
  const incoming=new Set(next.traces.map(t=>t.label));
  const existing=target.traces.map(t=>generated(t,incoming)?{...t,label:named(t)}:t);
  const taken=new Set(existing.map(t=>t.label));
  const labels=new Map<string,string>();
  const label=(t:Trace)=>{
    const base=named(t);
    if(!labels.has(base)) {
      let value=base;
      for(let n=2;taken.has(value);n++)value=base+" ("+n+")";
      labels.set(base,value);
    }
    return labels.get(base)!;
  };
  const inUse=new Set(existing.map(t=>t.color.toLowerCase()));
  const all=[...inUse,...next.traces.map(t=>t.color.toLowerCase())];
  const colors=new Map<string,string>();
  const recolor=(value:string)=>{
    const old=value.toLowerCase();
    if(!inUse.has(old))return value;
    if(!colors.has(old)) {
      const color=unusedColor(all);
      colors.set(old,color);all.push(color);
    }
    return colors.get(old)!;
  };
  // Signals first, so markers and baselines can follow the curve they belong to.
  const isSignal=(t:Trace)=>!["marker","baseline","reference"].includes(t.role);
  next.traces.filter(isSignal).forEach(t=>recolor(t.color));
  return [...existing,...next.traces.map(t=>{
    const parent=isSignal(t)?undefined:next.traces.find(s=>isSignal(s)&&s.axis===t.axis&&s.pin.title===t.pin.title);
    const color=parent&&inUse.has(t.color.toLowerCase())?recolor(parent.color):recolor(t.color);
    return {...t,label:label(t),color};
  })];
}
