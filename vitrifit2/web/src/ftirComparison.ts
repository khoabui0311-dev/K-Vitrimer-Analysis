export type SpectrumPreview={source_token:string;raw_sha256:string;point_count:number;axis_orientation:string;
  axis:number[];signal:number[];physical_lines:number[];import_warnings:string[]};
export type SpectrumLayout={footer_rows:number;column_count:number;axis_column:number;signal_column:number};
export type SpectrumSettings={encoding:string;delimiter:string;decimal_mark:string;header_rows:string;axis_unit:string;signal_type:string;layout?:SpectrumLayout};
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
const csvCell=(v:string|number)=>Object.is(v,-0)?"-0":String(v);
export function overlayCsv(pins:PinnedSpectrum[]):string{
  const lines=["trace_id,source_sha256,source_token,axis_unit,signal_type,data_row,physical_line,axis_display,signal_display"];
  for(const p of pins) for(let i=0;i<p.preview.point_count;i++)
    lines.push([p.id,p.preview.raw_sha256,p.preview.source_token,p.settings.axis_unit,p.settings.signal_type,i,p.preview.physical_lines[i],p.preview.axis[i],p.preview.signal[i]].map(csvCell).join(","));
  return lines.join("\r\n")+"\r\n";
}
export function safePlotLabel(label:string):string{
  return label.replace(/[<>&\x00-\x1f\x7f]/g,"_").slice(0,100)||"Spectrum";
}

// Publication-only transforms; source arrays, settings and tokens are never mutated.
export function moveSpectrum<T extends PinnedSpectrum>(pins:T[],id:string,direction:-1|1):T[]{
  const i=pins.findIndex(p=>p.id===id),j=i+direction;
  if(i<0||j<0||j>=pins.length)return pins;
  const result=[...pins];[result[i],result[j]]=[result[j],result[i]];return result;
}
export type OverlayView={pin:PinnedSpectrum;offset:number;signal:number[]};
export function overlayView(pins:PinnedSpectrum[],step:number):OverlayView[]{
  if(!Number.isFinite(step))throw Error("Enter a finite vertical offset step.");
  return pins.map((pin,i)=>{
    const offset=i===0||step===0?0:i*step;
    if(!Number.isFinite(offset))throw Error("Vertical offset exceeds numeric range.");
    // Preserve original binary64 at zero offset, including signed zero.
    const signal=offset===0?[...pin.preview.signal]:pin.preview.signal.map(v=>v+offset);
    if(signal.some(v=>!Number.isFinite(v)))throw Error("Displayed signal exceeds numeric range.");
    return {pin,offset,signal};
  });
}
export function offsetOverlayCsv(view:OverlayView[]):string{
  const lines=["trace_id,source_sha256,source_token,axis_unit,signal_type,data_row,physical_line,axis_display,signal_unshifted,vertical_offset,signal_shifted"];
  for(const {pin:p,offset,signal} of view)for(let i=0;i<p.preview.point_count;i++)
    lines.push([p.id,p.preview.raw_sha256,p.preview.source_token,p.settings.axis_unit,p.settings.signal_type,i,p.preview.physical_lines[i],p.preview.axis[i],p.preview.signal[i],offset,signal[i]].map(csvCell).join(","));
  return lines.join("\r\n")+"\r\n";
}
