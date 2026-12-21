import {unitFactor} from "./axisControls.ts";

export type TimeUnit = "s" | "min" | "h";

// Apply only at the plotting boundary. Row selection, fitting and storage use seconds.
export function timeDisplay(unit:TimeUnit) {
  const divisor=unitFactor(unit,"s");
  const display=(seconds:number)=>seconds/divisor;
  const values=(seconds:readonly number[])=>seconds.map(display);
  function seconds(value:number, source:readonly number[]=[]){
    // Preserve inclusive endpoints even when (t / 60) * 60 rounds past t.
    const measured=source.find(t=>display(t)===value);
    return measured ?? value*divisor;
  }
  const label=(title:string)=>title+" ("+unit+")";
  return {unit,display,values,seconds,label};
}
