export type SpectrumPreview={source_token:string;raw_sha256:string;point_count:number;axis_orientation:string;
  axis:number[];signal:number[];physical_lines:number[];import_warnings:string[]};
export type SpectrumSettings={encoding:string;delimiter:string;decimal_mark:string;header_rows:string;axis_unit:string;signal_type:string;
  // CL-35 opt-ins: present only when switched on (see ftirLayout.ts)
  trailing_delimiter?:string;footer_rows?:string;quote?:string;column_count?:string;axis_column?:string;signal_column?:string};
export type PinnedSpectrum={id:string;label:string;settings:SpectrumSettings;preview:SpectrumPreview};
export const MAX_OVERLAY_TRACES=8;
export const MAX_OVERLAY_POINTS=80000;
export function pinSpectrum<T extends PinnedSpectrum>(pins:T[],item:T):T[]{
  if(pins.some(p=>p.preview.source_token===item.preview.source_token))throw Error("This source and settings are already pinned.");
  if(pins.length>=MAX_OVERLAY_TRACES)throw Error("Overlay is limited to eight spectra.");
  if(pins.some(p=>p.settings.axis_unit!==item.settings.axis_unit||p.settings.signal_type!==item.settings.signal_type))
    throw Error("Overlay requires identical declared axis and signal units. No conversion is performed.");
  if(pins.reduce((n,p)=>n+p.preview.point_count,0)+item.preview.point_count>MAX_OVERLAY_POINTS)
    throw Error("Overlay exceeds 80,000 display points. No automatic downsampling is performed.");
  return [...pins,item];
}
export function overlayCsv(pins:PinnedSpectrum[]):string{
  const lines=["trace_id,source_sha256,source_token,axis_unit,signal_type,data_row,physical_line,axis_display,signal_display"];
  for(const p of pins) for(let i=0;i<p.preview.point_count;i++)
    lines.push([p.id,p.preview.raw_sha256,p.preview.source_token,p.settings.axis_unit,p.settings.signal_type,i,p.preview.physical_lines[i],p.preview.axis[i],p.preview.signal[i]].join(","));
  return lines.join("\r\n")+"\r\n";
}
export function safePlotLabel(label:string):string{
  return label.replace(/[<>&\x00-\x1f\x7f]/g,"_").slice(0,100)||"Spectrum";
}
