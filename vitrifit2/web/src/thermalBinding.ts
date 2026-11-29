// Pure helpers that bind a saved thermal analysis to the exact source the user confirmed on the plot.
// No React or DOM here so the rules can be tested with `node --test` (no extra dependencies).
export type SourceConfig={file_id:string;columns:Record<string,string>;reversal_threshold_c:number;
  modulus_unit:string;heat_flow_unit:string;scan_rate_c_min:number|null;
  temperature_unit:"C"|"K"|null;trailing_empty:"refuse"|"exclude"};
export type Rows={row_start:number;row_end:number};
export type Window={row_start:number;row_end:number;direction:"heating"|"cooling"};
export type Parent={id:string;file_id:string};

export const sourceKey=(c:SourceConfig):string=>JSON.stringify([c.file_id,Object.entries(c.columns).sort(),
  c.reversal_threshold_c,c.modulus_unit,c.heat_flow_unit,c.scan_rate_c_min,c.temperature_unit,c.trailing_empty]);

/** True unless the plotted (bound) source is exactly what the form currently describes. */
export const isStale=(bound:SourceConfig|null,current:SourceConfig):boolean=>
  bound===null||sourceKey(bound)!==sourceKey(current);

/** Rebuild the full source (file, mapping, units, rate, threshold) from a stored record. */
export function configFromRecord(rec:{file_id:string;config:Record<string,any>}):SourceConfig{
  const c=rec.config;
  if(c.temperature_unit!==undefined&&c.temperature_unit!=="C"&&c.temperature_unit!=="K")
    throw Error("Saved temperature unit is invalid.");
  if(c.trailing_empty!==undefined&&c.trailing_empty!=="refuse"&&c.trailing_empty!=="exclude")
    throw Error("Saved trailing-row policy is invalid.");
  return {file_id:rec.file_id,columns:{...c.columns},reversal_threshold_c:c.reversal_threshold_c,
    modulus_unit:c.modulus_unit??"Pa",heat_flow_unit:c.heat_flow_unit??"mW",scan_rate_c_min:c.scan_rate_c_min??null,
    temperature_unit:c.temperature_unit??null,trailing_empty:c.trailing_empty??"refuse"};
}

/** Omit rather than fabricate a declaration when reading legacy-unknown records. */
export function traceBody(cfg:SourceConfig){
  return {file_id:cfg.file_id,columns:cfg.columns,reversal_threshold_c:cfg.reversal_threshold_c,
    trailing_empty:cfg.trailing_empty,...(cfg.temperature_unit===null?{}:{temperature_unit:cfg.temperature_unit})};
}

export function traceSettingsMatch(cfg:SourceConfig,trace:{input_temperature_unit:"C"|"K"|null;
  temperature_conversion:string|null;trailing_empty:"refuse"|"exclude"}):boolean{
  const conversion=cfg.temperature_unit==="C"?"identity_C":cfg.temperature_unit==="K"?"K_to_C_subtract_273.15":null;
  return cfg.temperature_unit===trace.input_temperature_unit&&conversion===trace.temperature_conversion
    &&cfg.trailing_empty===trace.trailing_empty;
}

/** A parent revision only survives a reload of the very same raw file. */
export const keepParent=(parent:Parent|null,cfg:SourceConfig):Parent|null=>
  parent&&parent.file_id===cfg.file_id?parent:null;

/** Payload comes from the bound (plotted) source, never from live form fields. DMA sends onset windows
 *  (glassy/transition); DSC sends the same two picks as midpoint baselines (pre/post). */
export function saveBody(bound:SourceConfig,dma:boolean,window:Window,onset:{glassy:Rows;transition:Rows}|null,
    parent:Parent|null,label:string){
  return {...traceBody(bound),window,
    modulus_unit:bound.modulus_unit,heat_flow_unit:bound.heat_flow_unit,
    scan_rate_c_min:dma?null:bound.scan_rate_c_min,
    onset_windows:dma?onset:null,
    midpoint_windows:!dma&&onset?{pre:onset.glassy,post:onset.transition}:null,
    parent_id:parent?parent.id:null,label:label.trim()||null};
}

// --- pending file selection and verification verdicts -----------------------------------------
// A selection token is a counter bumped on EVERY picker change. File name/size/mtime are not an identity
// for the bytes (two different files can share all three), so they are never used to decide reuse.
export const isPendingSource=(loadedToken:number|null,selectedToken:number|null):boolean=>
  selectedToken!==null&&selectedToken!==loadedToken;

/** A stored upload may be reused only for the very selection that produced it. */
export const reusableUpload=(uploaded:{token:number;file_id:string}|null,token:number|null):string=>
  uploaded!==null&&token!==null&&uploaded.token===token?uploaded.file_id:"";

export type Verdict={analysis_id:string;text:string};
/** A verification answer belongs to the record it was requested for, never to whatever is open now. */
export const verdictFor=(verdict:Verdict|null,activeId:string|null):string=>
  verdict&&activeId!==null&&verdict.analysis_id===activeId?verdict.text:"";
