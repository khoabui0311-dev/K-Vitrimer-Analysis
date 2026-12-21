import type {Shape} from "plotly.js";

// CL68 handles shared by the library editor and workbook. Time stays relative to loading.
export function trimRegion(start: number, end: number, timeLog = false, trimMode = "keep") {
  const trimShapes: (Partial<Shape> & {editable: boolean})[] = [];
  const trimHandles: ("start"|"end"|null)[] = [];
  const showBoundary = (time: number)=>Number.isFinite(time)&&(!timeLog||time>0);
  if (start<end && showBoundary(start) && showBoundary(end)) {
    trimShapes.push({type:"rect",xref:"x",yref:"paper",x0:start,x1:end,y0:0,y1:1,
      fillcolor:trimMode==="keep"?"rgba(37,99,235,.09)":"rgba(218,113,63,.13)",
      line:{width:0},layer:"below",editable:false});
    trimHandles.push(null);
  }
  for (const [boundary, time] of [["start",start],["end",end]] as const) {
    if (showBoundary(time)) {
      trimShapes.push({type:"line",xref:"x",yref:"paper",x0:time,x1:time,y0:0,y1:1,
        line:{color:boundary==="start"?"#2563eb":"#b45309",width:3,dash:"dash"},editable:true});
      trimHandles.push(boundary);
    }
  }
  return {trimShapes, trimHandles};
}
