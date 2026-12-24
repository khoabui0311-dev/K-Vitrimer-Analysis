import {autoSize,grownSize} from "./figureDraft.ts";

// What this computer remembers between figures: unsaved drafts, and the page size and type a person chose last.
type Style=Record<string,unknown>;

// ------------------------------------------------------------------ page size and type for the next figure
/** Presentation only. Scales, limits, units, text mode and what is written into files are never carried over. */
const LOOK=["pub_relfont_family","pub_rel_lbl_sz","pub_rel_num_sz","pub_rellegfont","pub_axis_lw","pub_tick_dir","pub_tick_len","pub_panel_label","pub_panel_sz","pub_panel_bold"];
const SIZE=["pub_preset","pub_w","pub_h","pub_journal","pub_journal_column"];
export type Remembered={look:Style;size?:Style&{panels:number}};
const KEY="vitrifit-figure-style";
type Store=Pick<Storage,"getItem"|"setItem"|"removeItem">;

export function remembered(store:Store=localStorage):Remembered|null {
  try{
    const value=JSON.parse(store.getItem(KEY)??"null") as Remembered|null;
    return value&&typeof value.look==="object"&&value.look?value:null;
  }catch{return null;}
}
/** Keeps what a person changed by hand in a figure with `panels` panels. `style` is the figure after the change. */
export function remember(changed:Style,style:Style,panels:number,store:Store=localStorage) {
  const look=LOOK.filter(k=>k in changed), sized=SIZE.some(k=>k in changed);
  if(!look.length&&!sized)return;
  const old=remembered(store)??{look:{}}, next:Remembered={...old,look:{...old.look}};
  for(const k of look)if(style[k]==null)delete next.look[k];else next.look[k]=style[k];
  const auto=autoSize(panels), usual=!style.pub_journal&&["pub_preset","pub_w","pub_h"].every(k=>style[k]===auto[k as "pub_w"]);
  if(sized&&usual)delete next.size; // the automatic size, for example from a saved style: nothing to follow
  else if(sized)next.size={...Object.fromEntries(SIZE.filter(k=>style[k]!=null).map(k=>[k,style[k]])),panels};
  try{store.setItem(KEY,JSON.stringify(next));}catch{/* private window: not remembered */}
}
export const forgetStyle=(store:Store=localStorage)=>{try{store.removeItem(KEY);}catch{/* nothing kept */}};

const known:Record<string,[number,number]>={"ACS/RSC Single-Column (85 x 75 mm)":[8.5,7.5],"ACS/RSC Double-Column (170 x 140 mm)":[17,14]};
/** Style values for a new figure. The height belongs to the number of panels it was chosen for; otherwise only the width is used. */
export function styleFor(panels:number,memory:Remembered|null):Style {
  if(!memory)return {};
  const {size,look}=memory, clean=Object.fromEntries(Object.entries(look).filter(([k])=>LOOK.includes(k)));
  if(!size)return clean;
  const {panels:drawnFor,...page}=size;
  // "auto": it was chosen for an earlier figure, so it still follows the number of panels of this one.
  if(drawnFor===panels)return {...clean,...page,pub_size_mode:"auto"};
  const width=known[String(page.pub_preset)]?.[0]??Number(page.pub_w);
  return Number.isFinite(width)?{...clean,...autoSize(panels),pub_w:width,
    ...(page.pub_journal?{pub_journal:page.pub_journal,pub_journal_column:page.pub_journal_column}:{})}:clean;
}
/** Size after adding panels. A figure that still has the remembered size gets the remembered one for its new number of panels. */
export function grownFrom(style:Style,panels:number,next:number,memory:Remembered|null):Style {
  const size=(n:number)=>Object.fromEntries(Object.entries(styleFor(n,memory)).filter(([k])=>SIZE.includes(k)||k==="pub_size_mode"));
  const now=size(panels), kept=Boolean(memory?.size)&&style.pub_size_mode==="auto"&&Object.entries(now).every(([k,v])=>style[k]===v);
  return kept?size(next):grownSize(style,next);
}

// ------------------------------------------------------------------ unsaved drafts
/** An edited figure as it was left. Coordinates can be large, so drafts are kept in the browser database.
 * `saved` is the saved figure it changes, with the name of that figure. `window` is its key: a window, or a figure kept for later. */
export type Draft={window:string;at:number;name:string;design:unknown;saved?:string;savedName?:string};
const DB="vitrifit-figure-drafts", TABLE="drafts";
const result=<T>(r:IDBRequest<T>)=>new Promise<T>((ok,bad)=>{r.onsuccess=()=>ok(r.result);r.onerror=()=>bad(r.error);});
let opened:Promise<IDBDatabase>|undefined;
const database=()=>opened??=new Promise((ok,bad)=>{
  const r=indexedDB.open(DB,1);
  r.onupgradeneeded=()=>r.result.createObjectStore(TABLE,{keyPath:"window"});
  r.onsuccess=()=>ok(r.result);r.onerror=()=>{opened=undefined;bad(r.error);};
});
const table=async(mode:IDBTransactionMode)=>(await database()).transaction(TABLE,mode).objectStore(TABLE);
/** One name per browser window. It outlives a reload and ends with the window. */
export function windowId():string {
  const key="vitrifit-figure-window";
  try{
    const old=sessionStorage.getItem(key);
    if(old)return old;
    const id=Date.now().toString(36)+Math.random().toString(36).slice(2,8);
    sessionStorage.setItem(key,id);return id;
  }catch{return "window";}
}
/** A database write does not finish while a page closes, so the last edit is put aside at once and moved on the next start. */
const LEAVING="vitrifit-figure-leaving-";
export const keepLeaving=(d:Draft)=>{try{localStorage.setItem(LEAVING+d.window,JSON.stringify(d));}catch{/* too large: the draft of a moment ago stays */}};
export async function readDrafts():Promise<Draft[]> {
  let keys:string[]=[];
  try{keys=Object.keys(localStorage).filter(k=>k.startsWith(LEAVING));}catch{/* no storage */}
  for(const key of keys) {
    try{
      const last=JSON.parse(localStorage.getItem(key)!) as Draft, old=await result<Draft|undefined>((await table("readonly")).get(last.window));
      if(!old||old.at<=last.at)await keepDraft(last);
      localStorage.removeItem(key);
    }catch{/* it stays for the next start */}
  }
  return result<Draft[]>((await table("readonly")).getAll());
}
export const keepDraft=async(d:Draft)=>{await result((await table("readwrite")).put(d));};
export const dropDraft=async(window:string)=>{try{localStorage.removeItem(LEAVING+window);}catch{/* no storage */}await result((await table("readwrite")).delete(window));};
