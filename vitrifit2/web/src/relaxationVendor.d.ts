declare module "*kpa_plot_geometry.mjs" {
  type Point = {x:number; y:number};
  type Axis = {min:number; max:number; scale:"linear"|"log"};
  export function dataToImagePoint(point:Point, box:number[], x:Axis, y:Axis):Point;
}
declare module "*kpa_curve_picking.mjs" {
  type Point = {x:number; y:number};
  export function nearestCurve(cursor:Point, series:{id:string; points:(Point & {rowId:number})[]}[],
    options:{mode:"point"; radius:number}):{rowId:number; index:number}|null;
}
