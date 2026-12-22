declare module "*kpa_plot_geometry.mjs" {
  export function axisFractionAtValue(value:number, axis:{min:number;max:number;scale:"linear"|"log"}):number;
  export function axisValueAtFraction(fraction:number, axis:{min:number;max:number;scale:"linear"|"log"}):number;
}
