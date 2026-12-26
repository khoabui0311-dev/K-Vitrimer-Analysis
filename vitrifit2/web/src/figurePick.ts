import type {PanelGeometry,Point} from "./figureAnnotations";
import type {AxisSide} from "./figureTransfer";

// What a person picked on the figure. The preview reports where the drawn parts lie.
export type Pick={panel:number;kind:"annotation"|"legend"|"panel"|"page"}&{id?:string}|{panel:number;kind:"curve";index:number}|{panel:number;kind:"axis";side:AxisSide};
export const REACH=6; // screen pixels around a curve that still count as the curve

type Box=[number,number,number,number];
const inside=(b:Box|undefined,p:Point,x=0,y=0)=>Boolean(b&&p.x>=b[0]-x&&p.x<=b[2]+x&&p.y>=b[1]-y&&p.y<=b[3]+y);

function toSegment(p:Point,a:[number,number],b:[number,number],w:number,h:number) {
  const ax=(a[0]-p.x)*w, ay=(a[1]-p.y)*h, dx=(b[0]-a[0])*w, dy=(b[1]-a[1])*h, long=dx*dx+dy*dy;
  const t=long?Math.min(1,Math.max(0,-(ax*dx+ay*dy)/long)):0;
  return Math.hypot(ax+t*dx,ay+t*dy);
}
/** Curve whose drawing lies nearest to the pointer, within reach. Gaps in the data are never bridged. */
export function curveAt(g:PanelGeometry,p:Point,w:number,h:number):number|null {
  let best=REACH, found:number|null=null;
  for(const c of g.curves??[]) {
    if(c.box){if(inside(c.box,p))return c.index;continue;}
    const list=c.points??[];
    list.forEach((q,i)=>{
      if(!q)return;
      const next=c.line?list[i+1]:null, d=next?toSegment(p,q,next,w,h):Math.hypot((q[0]-p.x)*w,(q[1]-p.y)*h);
      if(d<=best){best=d;found=c.index;}
    });
  }
  return found;
}
/** The part of the figure under the pointer: legend, curve, then axis. Null means the empty page or plot area. */
export function pickAt(geometry:PanelGeometry[],p:Point,w:number,h:number):Pick|null {
  for(let panel=0;panel<geometry.length;panel++) {
    const g=geometry[panel];
    if(inside(g.shared_legend,p)||inside(g.legend,p))return {panel,kind:"legend"};
    if(inside(g.box,p,2/w,2/h)) {
      const index=curveAt(g,p,w,h);
      if(index!=null)return {panel,kind:"curve",index};
    }
  }
  for(let panel=0;panel<geometry.length;panel++) {
    const g=geometry[panel];
    for(const side of ["x","y1","y2","y3"] as const)
      if(!inside(g.box,p)&&inside(g.axes?.[side],p,3/w,3/h))return {panel,kind:"axis",side};
  }
  return null;
}
/** What a click selects. An empty plot area selects its panel, and the paper around the panels selects the page. */
export function selectAt(geometry:PanelGeometry[],p:Point,w:number,h:number,active:number):Pick {
  const part=pickAt(geometry,p,w,h), panel=geometry.findIndex(g=>inside(g.box,p));
  return part??(panel>=0?{panel,kind:"panel"}:{panel:active,kind:"page"});
}
export const samePick=(a:Pick|null,b:Pick|null)=>a===b||JSON.stringify(a)===JSON.stringify(b);
/** Legend corner in fractions of the plot area, from its place on the page. */
export function legendCorner(g:PanelGeometry,left:number,top:number):[number,number] {
  const [l,t,r,b]=g.box, round=(v:number)=>Math.round(Math.min(2,Math.max(-1,v))*1e4)/1e4;
  return [round((left-l)/(r-l)),round((b-top)/(b-t))];
}
