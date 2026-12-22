import type {PlotMouseEvent} from "plotly.js";
import {dataToImagePoint} from "../../../vitrifit_dma/static/vendor/kpa_plot_geometry.mjs";
import {nearestCurve} from "../../../vitrifit_dma/static/vendor/kpa_curve_picking.mjs";

// Plotly includes a point per displayed signal. Return the original workbook
// identities in acquisition order, once per observation (also on log axes).
export function draggedRows(points:readonly {customdata?:unknown}[], rows:readonly number[]) {
  const picked = new Set(points.map(p=>p.customdata));
  return rows.filter(row=>picked.has(row));
}

type LiveAxis = {range:number[];type:string;_offset:number;_length:number};
type Candidate = {x:unknown;y:unknown;customdata?:unknown;xaxis:LiveAxis;yaxis:LiveAxis};
function domain(axis:LiveAxis) {
  const scale=axis.type==="log"?"log":"linear";
  const [min,max]=axis.range.map(n=>scale==="log"?10**n:n);
  if(![min,max].every(Number.isFinite)||min===max||(scale==="log"&&Math.min(min,max)<=0))return null;
  return {min,max,scale} as const;
}

// A Plotly hover candidate may be considerably farther away than the marker.
// Check the actual click radius, using the point's own Y axis for dual-axis plots.
// Never accept an interpolated position on the line as a workbook row.
export function pickedRow(cursor:{x:number;y:number}, candidates:Candidate[]) {
  if(!Number.isFinite(cursor.x)||!Number.isFinite(cursor.y))return null;
  const points=[];
  for(const {x,y,customdata:rowId,xaxis:xa,yaxis:ya} of candidates) {
    if(typeof rowId!=="number"||!Number.isSafeInteger(rowId)||rowId<1||
      typeof x!=="number"||typeof y!=="number"||!Number.isFinite(x)||!Number.isFinite(y)||
      !xa?.range||!ya?.range)continue;
    const box=[xa._offset,ya._offset,xa._offset+xa._length,ya._offset+ya._length];
    const xd=domain(xa),yd=domain(ya);
    if(!box.every(Number.isFinite)||xa._length<=0||ya._length<=0||!xd||!yd||
      (xd.scale==="log"&&x<=0)||(yd.scale==="log"&&y<=0))continue;
    const p=dataToImagePoint({x,y},box,xd,yd);
    if(p.x>=box[0]&&p.x<=box[2]&&p.y>=box[1]&&p.y<=box[3])points.push({...p,rowId});
  }
  return nearestCurve(cursor,[{id:"workbook",points}],{mode:"point",radius:12})?.rowId??null;
}

export function clickedRow({event,points}:PlotMouseEvent) {
  const rect=(event?.target as Element|null)?.closest?.(".js-plotly-plot")?.getBoundingClientRect();
  if(!rect||!points?.length)return null;
  return pickedRow({x:event.clientX-rect.left,y:event.clientY-rect.top},points as unknown as Candidate[]);
}
