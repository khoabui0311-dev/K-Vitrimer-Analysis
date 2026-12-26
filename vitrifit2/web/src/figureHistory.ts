// Undo and redo for a figure draft. Entries share unchanged data, so frozen coordinates are not copied.
export type History<T>={past:T[];present:T;future:T[];path:string;at:number};
const LIMIT=100, TYPING_MS=1200;
export const start=<T>(present:T):History<T>=>({past:[],present,future:[],path:"",at:0});

/** Path of the single value that differs, or "" when several differ. Typing in one field makes one entry. */
export function changedPath(a:unknown,b:unknown,path=""):string {
  if(typeof a!=="object"||typeof b!=="object"||!a||!b||Array.isArray(a)!==Array.isArray(b))return path;
  const left=a as Record<string,unknown>, right=b as Record<string,unknown>;
  const keys=[...new Set([...Object.keys(left),...Object.keys(right)])].filter(k=>left[k]!==right[k]);
  return keys.length===1&&keys[0] in left&&keys[0] in right?changedPath(left[keys[0]],right[keys[0]],path+"/"+keys[0]):"";
}
export function record<T>(h:History<T>,next:T,now:number):History<T> {
  if(next===h.present)return h;
  const path=changedPath(h.present,next);
  const typing=path!==""&&path===h.path&&now-h.at<TYPING_MS&&h.past.length>0;
  return {past:typing?h.past:[...h.past,h.present].slice(-LIMIT),present:next,future:[],path,at:now};
}
export const undo=<T>(h:History<T>):History<T>=>h.past.length?
  {past:h.past.slice(0,-1),present:h.past[h.past.length-1],future:[h.present,...h.future],path:"",at:0}:h;
export const redo=<T>(h:History<T>):History<T>=>h.future.length?
  {past:[...h.past,h.present],present:h.future[0],future:h.future.slice(1),path:"",at:0}:h;
