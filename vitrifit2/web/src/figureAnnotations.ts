import {axisFractionAtValue,axisValueAtFraction} from "../../../vitrifit_dma/static/vendor/kpa_plot_geometry.mjs";
import {unitFactor} from "./axisControls.ts";

// Presentation objects of a panel. They sit beside the frozen plot and never change its values.
export type AnnotationType="text"|"arrow"|"hline"|"vline";
export type Annotation={id:string;type:AnnotationType;space:"data"|"axes";axis:"y1"|"y2";x?:number;y?:number;x2?:number;y2?:number;
  xUnit?:string;yUnit?:string;text:string;size:number;color:string;bold:boolean;width:number;dash:string;align:"left"|"center"|"right"};
export type Span={min:number;max:number;scale:"linear"|"log";unit:string};
/** Drawn plot area of one panel: box in fractions of the page, Y down, and the value at each edge. */
export type PanelGeometry={box:[number,number,number,number];x:Span;y1:Span;y2?:Span};
export type Point={x:number;y:number}; // fractions of the plot area, 0 0 = lower left
export const typeNames:Record<AnnotationType,string>={text:"Text",arrow:"Arrow",hline:"Horizontal line",vline:"Vertical line"};

const clamp=(v:number)=>Math.min(1,Math.max(0,v));
export const hasX=(t:AnnotationType)=>t!=="hline", hasY=(t:AnnotationType)=>t!=="vline";

/** A value rounded to a thousandth of the axis, so that a dragged position reads as a number a person would type. */
export function valueAt(f:number,span:Span):number {
  const v=axisValueAtFraction(clamp(f),span);
  if(span.scale==="log")return Number(v.toPrecision(4));
  const step=10**Math.floor(Math.log10(Math.abs(span.max-span.min)/1000));
  return Number((Math.round(v/step)*step).toPrecision(12));
}
export function panelAt(geometry:PanelGeometry[],page:Point) {
  return geometry.findIndex(({box:[l,t,r,b]})=>page.x>=l&&page.x<=r&&page.y>=t&&page.y<=b);
}
export const toPanel=({box:[l,t,r,b]}:PanelGeometry,page:Point):Point=>({x:clamp((page.x-l)/(r-l)),y:clamp((b-page.y)/(b-t))});
export const toPage=({box:[l,t,r,b]}:PanelGeometry,p:Point):Point=>({x:l+p.x*(r-l),y:b-p.y*(b-t)});

/** Position fields of an annotation for points on the plot area, in the annotation's own coordinate system. */
export function placed(a:Pick<Annotation,"type"|"space"|"axis">,g:PanelGeometry,at:Point,end?:Point):Partial<Annotation> {
  const y=g[a.axis]??g.y1, data=a.space==="data";
  const fx=(f:number)=>data?valueAt(f,g.x):Number(clamp(f).toFixed(4)), fy=(f:number)=>data?valueAt(f,y):Number(clamp(f).toFixed(4));
  return {...(hasX(a.type)?{x:fx(at.x)}:{}),...(hasY(a.type)?{y:fy(at.y)}:{}),
    ...(a.type==="arrow"&&end?{x2:fx(end.x),y2:fy(end.y)}:{}),...(data?{xUnit:g.x.unit,yUnit:y.unit}:{xUnit:undefined,yUnit:undefined})};
}
/** Where the annotation is on the plot area, or null when it cannot be shown at the current limits and scales. */
export function points(a:Annotation,g:PanelGeometry):Point[]|null {
  const y=g[a.axis]??g.y1;
  try {
    const fx=(v:number)=>a.space==="axes"?v:axisFractionAtValue(v*unitFactor(a.xUnit??g.x.unit,g.x.unit),g.x);
    const fy=(v:number)=>a.space==="axes"?v:axisFractionAtValue(v*unitFactor(a.yUnit??y.unit,y.unit),y);
    const list=[{x:a.x==null?.5:fx(a.x),y:a.y==null?.5:fy(a.y)}];
    if(a.type==="arrow")list.push({x:fx(a.x2!),y:fy(a.y2!)});
    return list.every(p=>p.x>=-1e-6&&p.x<=1.000001&&p.y>=-1e-6&&p.y<=1.000001)?list:null;
  } catch {return null;}
}
export function create(type:AnnotationType,g:PanelGeometry,at:Point,end:Point|undefined,taken:string[]):Annotation {
  let n=1;
  while(taken.includes(type+"-"+n))n++;
  const base={id:type+"-"+n,type,space:"data" as const,axis:"y1" as const,text:type==="text"?"Text":"",size:8,color:"#222222",bold:false,
    width:1,dash:type==="hline"||type==="vline"?"dash":"solid",align:"left" as const};
  const head=end??{x:clamp(at.x+(at.x>.8?-.15:.15)),y:clamp(at.y+(at.y>.8?-.1:.1))};
  return {...base,...placed(base,g,at,head)};
}
/** The same place written in another coordinate system or on another axis. */
export function convert(a:Annotation,change:Partial<Pick<Annotation,"space"|"axis">>,g:PanelGeometry):Annotation {
  const at=points(a,g), next={...a,...change};
  if(!at)return a;
  return {...next,...placed(next,g,at[0],at[1])};
}
export function moved(a:Annotation,g:PanelGeometry,point:number,to:Point):Annotation {
  const at=points(a,g);
  if(!at)return a;
  at[point]=to;
  return {...a,...placed(a,g,at[0],at[1])};
}
/** Label without markup, for lists and the overlay. */
export const plain=(text:string)=>text.replace(/_\{([^{}]*)\}|\^\{([^{}]*)\}|<i>([^<>]*)<\/i>/g,(_,a,b,c)=>a??b??c??"");
