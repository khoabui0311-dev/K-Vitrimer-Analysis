declare module "*kpa_plot_geometry.mjs" {
  export function dataToImagePoint(point:{x:number;y:number}, box:number[],
    x:{min:number;max:number;scale:"linear"|"log"},
    y:{min:number;max:number;scale:"linear"|"log"}):{x:number;y:number};
}
declare module "*kpa_curve_picking.mjs" {
  export function nearestCurve(cursor:{x:number;y:number},
    series:{id:string;points:{x:number;y:number;rowId:number}[]}[],
    options:{mode:"point";radius:number}):{rowId:number}|null;
}
