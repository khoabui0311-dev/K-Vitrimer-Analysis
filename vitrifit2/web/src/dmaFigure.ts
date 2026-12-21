// Display only: saved SI values and observed peak calculations remain unchanged.
export const DMA_UNITS={Pa:1,kPa:1e3,MPa:1e6,GPa:1e9} as const;
export type DmaUnit=keyof typeof DMA_UNITS;
export type DmaScale="log"|"linear";
export function modulusDisplay(values:readonly number[],unit:DmaUnit,scale:DmaScale){
  let hidden=0;
  const y=values.map(v=>{
    const converted=v/DMA_UNITS[unit];
    if(!Number.isFinite(converted)||(v!==0&&converted===0)||(scale==="log"&&converted<=0)){
      hidden++;return null;
    }
    return converted;
  });
  return {y,hidden};
}
