import type {Snapshot,SourceView} from "./figureTransfer";

type Drawn={autorange?:unknown;range?:[number,number];type?:string};
/** Limits a person zoomed to on the source plot. Null when nothing was zoomed or the graph shows other data.
 * Plotly states the range of a log axis as powers of ten. */
export function sourceView(graph:{data?:{x?:ArrayLike<unknown>}[];layout?:Record<string,Drawn>;_fullLayout?:Record<string,Drawn>}|null,plot:Snapshot):SourceView|null {
  if(!graph?._fullLayout||!graph.data?.some(d=>d.x?.length===plot.traces[0]?.x.length))return null;
  const view:SourceView={};
  for(const [side,name] of [["x","xaxis"],["y1","yaxis"],["y2","yaxis2"]] as const) {
    const a=plot.axes[side], drawn=graph._fullLayout[name];
    if(!a||a.rangeMode==="manual"||!drawn?.range||drawn.autorange!==false||(drawn.type==="log")!==(a.scale==="log"))continue;
    const ends=drawn.range.map(v=>drawn.type==="log"?10**Number(v):Number(v)).sort((p,q)=>p-q) as [number,number];
    if(ends.every(Number.isFinite)&&ends[0]<ends[1])view[side]=ends;
  }
  return Object.keys(view).length?view:null;
}
const short=(v:number)=>String(Number(v.toPrecision(4)));
export const viewText=(view:SourceView,plot:Snapshot)=>(["x","y1","y2","y3"] as const).filter(s=>view[s]&&plot.axes[s]).map(s=>
  ({x:"X",y1:"left Y",y2:"right Y",y3:"third Y"}[s])+" "+short(view[s]![0])+" to "+short(view[s]![1])+(["","1","unit not set"].includes(plot.axes[s]!.unit)?"":" "+plot.axes[s]!.unit)).join(", ");
/** The zoomed part as manual limits. Points outside stay in the figure and are counted in a warning. */
export function withView(plot:Snapshot,view:SourceView):Snapshot {
  const axes={...plot.axes};
  for(const side of ["x","y1","y2"] as const) {
    const a=axes[side], range=view[side];
    if(a&&range)axes[side]={...a,rangeMode:"manual",min:String(Number(range[0].toPrecision(6))),max:String(Number(range[1].toPrecision(6)))};
  }
  return {...plot,axes};
}
