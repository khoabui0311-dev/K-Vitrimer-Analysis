import {pinSpectrum,safePlotLabel,MAX_OVERLAY_TRACES} from "./ftirComparison";
import type {PinnedSpectrum,SpectrumSettings,SpectrumPreview} from "./ftirComparison";

export type StoredPin=PinnedSpectrum & {file:File};
export const MAX_SESSION_RAW=32*1024*1024;
export const MAX_SESSION_FILE=45*1024*1024;
const MAX_RAW=16*1024*1024;
const schema="vitrifit-ftir-session-v1";
const settingValues={encoding:["utf-8","utf-8-sig","ascii","windows-1252","utf-16"],delimiter:[",",";","\t"],decimal_mark:[".",","],axis_unit:["cm-1","um"],signal_type:["absorbance","transmittance_fraction","transmittance_percent"]};
function obj(v:unknown,keys:string[]):Record<string,unknown>{
  if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).length!==keys.length||keys.some(k=>!Object.hasOwn(v,k)))throw Error("Invalid FTIR session structure.");
  return v as Record<string,unknown>;
}
function settings(v:unknown):SpectrumSettings{
  const hasLayout=!!v&&typeof v==="object"&&Object.hasOwn(v,"layout");
  const s=obj(v,[...Object.keys(settingValues),"header_rows",...(hasLayout?["layout"]:[])]);
  if(hasLayout){
    const l=obj(s.layout,["footer_rows","column_count","axis_column","signal_column"]);
    const valid=(x:unknown,min:number,max:number)=>typeof x==="number"&&Number.isInteger(x)&&x>=min&&x<=max;
    if(!valid(l.footer_rows,0,1000)||!valid(l.column_count,2,64)||
      !valid(l.axis_column,1,Number(l.column_count))||!valid(l.signal_column,1,Number(l.column_count))||l.axis_column===l.signal_column)
      throw Error("Invalid session column layout.");
  }
  for(const [k,values] of Object.entries(settingValues))if(typeof s[k]!=="string"||!values.includes(s[k] as string))throw Error("Invalid session import settings.");
  if(typeof s.header_rows!=="string"||!/^\d+$/.test(s.header_rows)||Number(s.header_rows)>1000)throw Error("Invalid session header rows.");
  return {...s} as SpectrumSettings;
}
function digest(v:unknown):string{
  if(typeof v!=="string"||!/^[0-9a-f]{64}$/.test(v))throw Error("Invalid session source digest.");
  return v;
}
function encode(bytes:Uint8Array):string{
  let binary="";
  for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(binary);
}
export async function saveSession(pins:StoredPin[]):Promise<string>{
  if(!pins.length||pins.length>MAX_OVERLAY_TRACES||pins.some(p=>p.file.size===0||p.file.size>MAX_RAW)||pins.reduce((n,p)=>n+p.file.size,0)>MAX_SESSION_RAW)
    throw Error("Session requires 1–8 spectra, at most 32 MiB total raw data and 16 MiB per spectrum.");
  const traces=[];
  for(const p of pins)traces.push({label:safePlotLabel(p.label),settings:p.settings,raw_sha256:p.preview.raw_sha256,source_token:p.preview.source_token,raw_base64:encode(new Uint8Array(await p.file.arrayBuffer()))});
  return JSON.stringify({schema,traces});
}
export async function openSession(file:File,reparse:(file:File,cfg:SpectrumSettings)=>Promise<SpectrumPreview>):Promise<StoredPin[]>{
  if(file.size>MAX_SESSION_FILE)throw Error("FTIR session file exceeds 45 MiB.");
  const top=obj(JSON.parse(await file.text()),["schema","traces"]);
  if(top.schema!==schema||!Array.isArray(top.traces)||!top.traces.length||top.traces.length>MAX_OVERLAY_TRACES)throw Error("Unsupported FTIR session schema or trace count.");
  let pins:StoredPin[]=[],total=0;
  for(const value of top.traces){
    const t=obj(value,["label","settings","raw_sha256","source_token","raw_base64"]);
    const cfg=settings(t.settings),sha=digest(t.raw_sha256),token=digest(t.source_token);
    if(typeof t.label!=="string"||t.label!==safePlotLabel(t.label))throw Error("Invalid session label.");
    const b=t.raw_base64;
    if(typeof b!=="string"||!b.length||b.length>Math.ceil(MAX_RAW/3)*4||b.length%4!==0)throw Error("Invalid session raw data length.");
    const size=b.length/4*3-(b.endsWith("==")?2:b.endsWith("=")?1:0);
    total+=size;
    if(size<=0||size>MAX_RAW||total>MAX_SESSION_RAW)throw Error("Session raw data limit exceeded.");
    const binary=atob(b);
    if(binary.length!==size||btoa(binary)!==b)throw Error("Invalid session base64.");
    const raw=new File([Uint8Array.from(binary,c=>c.charCodeAt(0))],"restored-spectrum.txt");
    const preview=await reparse(raw,cfg);
    if(preview.raw_sha256!==sha||preview.source_token!==token)throw Error("Session source or settings do not match their recorded digests.");
    pins=pinSpectrum(pins,{id:"trace_"+(pins.length+1),label:t.label,settings:cfg,preview,file:raw});
  }
  return pins;
}
