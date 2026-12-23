import type {PlotMouseEvent} from "plotly.js";
import {dataToImagePoint} from "../../../vitrifit_dma/static/vendor/kpa_plot_geometry.mjs";
import {nearestCurve} from "../../../vitrifit_dma/static/vendor/kpa_curve_picking.mjs";

type LiveAxis = {range:number[]; type:string; _offset:number; _length:number};
type MeasuredTrace = {x:number[]; y:(number|null)[]; customdata:number[]};
type Point = {x:number; y:number};

function domain(axis:LiveAxis) {
  const scale = axis.type==="log" ? "log" : "linear";
  // Plotly gives log ranges in exponents. KPA consumes physical bounds.
  const [min,max] = axis.range.map(n=>scale==="log" ? 10**n : n);
  return {min,max,scale} as const;
}

// Only the measured trace identified by Plotly participates. The original
// one-based row ID survives filters, repeated times and axis reversal.
export function pickRow(cursor:Point, trace:MeasuredTrace, xa:LiveAxis, ya:LiveAxis) {
  const box = [xa._offset, ya._offset, xa._offset+xa._length, ya._offset+ya._length];
  const xAxis=domain(xa), yAxis=domain(ya);
  if(!box.every(Number.isFinite) || xa._length<=0 || ya._length<=0 ||
    [xAxis,yAxis].some(a=>!Number.isFinite(a.min)||!Number.isFinite(a.max)||a.min===a.max||
      (a.scale==="log" && Math.min(a.min,a.max)<=0))) return null;
  const points = [];
  for(let i=0;i<trace.x.length;i++) {
    const x=trace.x[i], y=trace.y[i], rowId=trace.customdata[i];
    if(y==null || !Number.isFinite(x) || !Number.isFinite(y) || !Number.isInteger(rowId) ||
      (xAxis.scale==="log" && x<=0) || (yAxis.scale==="log" && y<=0)) continue;
    const px=dataToImagePoint({x,y},box,xAxis,yAxis);
    if(px.x>=box[0] && px.x<=box[2] && px.y>=box[1] && px.y<=box[3]) points.push({...px,rowId});
  }
  return nearestCurve(cursor,[{id:"measured",points}],{mode:"point",radius:20})?.rowId ?? null;
}

export function clickedRow({points,event}:PlotMouseEvent) {
  const p=points?.[0];
  const rect=(event?.target as Element|null)?.closest?.(".js-plotly-plot")?.getBoundingClientRect();
  if(!p?.data?.customdata || !rect || !p.xaxis?.range || !p.yaxis?.range) return null;
  return pickRow({x:event.clientX-rect.left,y:event.clientY-rect.top},p.data as unknown as MeasuredTrace,
    p.xaxis as unknown as LiveAxis,p.yaxis as unknown as LiveAxis);
}
