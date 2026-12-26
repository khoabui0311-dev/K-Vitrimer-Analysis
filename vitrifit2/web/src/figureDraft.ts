import type {Snapshot,Trace} from "./figureTransfer";

// Presentation defaults for composed figures. Coordinates, units and pins are never edited here.
type Style=Record<string,unknown>;

/** Size used until a person chooses one: one plot, or a two-column grid. */
export const autoSize=(panels:number)=>({pub_preset:"Custom",pub_w:panels===1?14:17,pub_h:panels===1?9:Math.ceil(panels/2)*9,pub_size_mode:"auto"});
export const chosenSize={pub_size_mode:"chosen"};
/** Size of a figure after adding a panel. Only a recorded automatic size may grow. A figure saved
 * before the choice was recorded keeps its size, since its origin is unknown. */
export const grownSize=(style:Style,panels:number)=>style.pub_size_mode==="auto"?autoSize(panels):{};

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
const text=(v:unknown)=>typeof v==="string"&&v?v:null;
/** Identity of the dataset behind a curve. The digest identifies content; an unsaved sheet has its own key and version. */
function source(t:Trace) {
  const digest=text(t.pin.dataset_sha256)??text(t.pin.group_sha256), sheet=text(t.pin.workbook_id);
  const version=typeof t.pin.version==="number"?"v"+t.pin.version:"";
  if(digest)return {key:digest,tag:digest.slice(0,6)};
  return sheet?{key:sheet+version,tag:sheet.slice(-6)+(version&&"-"+version)}:null;
}
/** Names carried by more than one dataset need the dataset ID as well. */
export function sharedNames(traces:Trace[]) {
  const seen=new Map<string,Set<string>>();
  for(const t of traces) {
    const id=source(t), name=sourceName(t);
    if(id&&name)seen.set(name,(seen.get(name)??new Set()).add(id.key));
  }
  return new Set([...seen].filter(([,keys])=>keys.size>1).map(([name])=>name));
}
/** Label that names its source. A name counts as present only as a whole " · " part: "1" is not named by "120 °C". */
function named(t:Trace,shared:Set<string>) {
  const name=sourceName(t), id=source(t);
  if(!name)return t.label;
  const full=shared.has(name)&&id?name+" ["+id.tag+"]":name;
  const padded=" · "+t.label+" · ";
  // Rheology labels carry the first 40 characters of a title.
  for(const part of [full,name,name.slice(0,40).trim()]) {
    const at=padded.indexOf(" · "+part+" · ");
    if(at>=0)return (padded.slice(0,at)+" · "+full+padded.slice(at+3+part.length)).slice(3,-3);
  }
  return full+" · "+t.label;
}
const written=(t:Trace,label:string):Trace=>({...t,label,auto_label:label});
/** Text written by the app, not by a person. Curves saved before auto_label existed are recognised by pattern. */
function generated(t:Trace,incoming:Set<string>) {
  if(t.auto_label!==undefined)return t.label===t.auto_label;
  const temperature=(t.pin.mapping as {temperature_c?:number}|undefined)?.temperature_c;
  return incoming.has(t.label) || t.label===t.pin.y_name ||
    (temperature!=null && t.label===temperature+" °C"+(t.role==="fit"?" fit":""));
}
/** Two listed curves of one dataset may still share a label, for example two analysis windows. */
function numbered(traces:Trace[],taken=new Set<string>()):Trace[] {
  const used=new Set(taken);
  return traces.map(t=>{
    if(!t.inLegend&&!taken.has(t.label))return t;
    let label=t.label;
    for(let n=2;used.has(label);n++)label=t.label+" (curve "+n+")";
    used.add(label);
    return written(t,label);
  });
}

/** Default labels of a newly sent plot. Labels already unique are kept as the source wrote them. */
export function transferTraces(plot:Snapshot):Trace[] {
  const owners=new Map<string,Set<string>>();
  for(const t of plot.traces)owners.set(t.label,(owners.get(t.label)??new Set()).add(source(t)?.key??""));
  const shared=sharedNames(plot.traces);
  return numbered(plot.traces.map(t=>written(t,owners.get(t.label)!.size>1?named(t,shared):t.label)));
}

/** Curves of a panel after an overlay. Existing styles and edited labels stay as they are;
 * generated labels gain their source name and added curves avoid colours already used. */
export function overlayTraces(target:Snapshot,next:Snapshot):Trace[] {
  const incoming=new Set(next.traces.map(t=>t.label));
  const shared=sharedNames([...target.traces,...next.traces]);
  const existing=target.traces.map(t=>generated(t,incoming)?written(t,named(t,shared)):t);
  const added=numbered(next.traces.map(t=>written(t,named(t,shared))),new Set(existing.map(t=>t.label)));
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
  return [...existing,...added.map(t=>{
    const parent=isSignal(t)?undefined:next.traces.find(s=>isSignal(s)&&s.axis===t.axis&&s.pin.title===t.pin.title);
    const color=parent&&inUse.has(t.color.toLowerCase())?recolor(parent.color):recolor(t.color);
    return {...t,color};
  })];
}
