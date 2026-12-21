// Exports saved observations, never the transformed figure arrays or live form.
type ThermalRecord={analysis_id:string;source_sha256:string;results:Record<string,unknown>};
const numberCell=(v:unknown):string=>{
  if(typeof v!=="number"||!Number.isFinite(v))throw Error("Saved thermal record contains a nonfinite or missing numeric value.");
  return Object.is(v,-0)?"-0":String(v);
};
export function thermalSavedCsv(record:ThermalRecord):string{
  const {analysis_id,source_sha256,results:r}=record;
  if(!/^[a-f0-9]{32}$/.test(analysis_id)||!/^[a-f0-9]{64}$/.test(source_sha256))throw Error("Saved thermal provenance is invalid.");
  const dma=r.schema==="thermal-dma-window-1";
  if(!dma&&r.schema!=="thermal-dsc-window-1"&&r.schema!=="thermal-dsc-window-2")throw Error("Unsupported saved thermal record.");
  const w=r.window as {direction?:unknown;n_points?:unknown}|undefined;
  const direction=w?.direction,n=w?.n_points;
  if((direction!=="heating"&&direction!=="cooling")||typeof n!=="number"||!Number.isSafeInteger(n)||n<2||n>50000)throw Error("Invalid saved thermal window.");
  const keys=["row_index","csv_line","temperature_c",...(dma?["storage_modulus_pa","loss_modulus_pa","tan_delta"]:["heat_flow"])];
  const arrays=keys.map(k=>{
    const v=r[k];if(!Array.isArray(v)||v.length!==n)throw Error("Saved thermal point arrays are inconsistent.");
    return v;
  });
  const unit=r.heat_flow_unit;
  if(!dma&&(typeof unit!=="string"||!["mW","W","W/g","mW/mg"].includes(unit)))throw Error("Invalid saved DSC unit.");
  const lines=["analysis_id,source_sha256,window_direction,observation_index_0based,source_physical_row_1based,temperature_c,"+(dma?"storage_modulus_pa,loss_modulus_pa,tan_delta":"heat_flow,heat_flow_unit")];
  for(let i=0;i<n;i++){
    const [row,physical]=arrays.map(v=>v[i]);
    if(!Number.isSafeInteger(row)||row<0||!Number.isSafeInteger(physical)||physical<1)throw Error("Invalid saved thermal row provenance.");
    const cells=[analysis_id,source_sha256,direction,...arrays.map(v=>numberCell(v[i]))];
    if(!dma)cells.push(unit as string);
    lines.push(cells.join(","));
  }
  return lines.join("\r\n")+"\r\n";
}
