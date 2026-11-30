// CL-35: explicit FTIR import layout opt-ins (CL-33 F1–F5). Every opt-in is OFF
// by default; only switched-on values are stored in settings, sent to the API
// and saved in sessions, so legacy six-key settings stay byte-identical.

export const LAYOUT_KEYS=["trailing_delimiter","footer_rows","quote","column_count","axis_column","signal_column"] as const;
export type LayoutKey=typeof LAYOUT_KEYS[number];
export type Layout={trailing_delimiter:string;footer_rows:string;quote:string;map_columns:boolean;column_count:string;axis_column:string;signal_column:string};
export const DEFAULT_LAYOUT:Layout={trailing_delimiter:"refuse",footer_rows:"0",quote:"none",map_columns:false,column_count:"",axis_column:"",signal_column:""};
const TRAILING=["refuse","ignore_one_empty"],QUOTES=["none","double"];
const int=(v:string,lo:number,hi:number)=>/^\d+$/.test(v)&&Number(v)>=lo&&Number(v)<=hi;

/** Only the switched-on opt-ins, as strings (the form the UI and sessions store). */
export function declaredLayout(l:Layout,delimiter:string):Partial<Record<LayoutKey,string>>{
  const out:Partial<Record<LayoutKey,string>>={};
  if(l.trailing_delimiter!=="refuse"){
    if(!TRAILING.includes(l.trailing_delimiter))throw Error("Invalid trailing-delimiter option.");
    if(delimiter==="whitespace")throw Error("A trailing delimiter cannot be ignored for whitespace-separated files.");
    out.trailing_delimiter=l.trailing_delimiter;
  }
  if(l.footer_rows!=="0"&&l.footer_rows!==""){
    if(!int(l.footer_rows,1,1000))throw Error("Footer lines must be a whole number 0–1000.");
    out.footer_rows=String(Number(l.footer_rows));
  }
  if(l.quote!=="none"){
    if(!QUOTES.includes(l.quote))throw Error("Invalid quote option.");
    out.quote=l.quote;
  }
  if(l.map_columns){
    if(!int(l.column_count,2,64)||!int(l.axis_column,1,64)||!int(l.signal_column,1,64))
      throw Error("Column mapping needs a file width 2–64 and 1-based axis and signal columns.");
    const w=Number(l.column_count),a=Number(l.axis_column),s=Number(l.signal_column);
    if(a>w||s>w||a===s)throw Error("Axis and signal columns must be different and within the declared width.");
    out.column_count=String(w);out.axis_column=String(a);out.signal_column=String(s);
  }
  return out;
}

/** Back from stored settings (session or pinned trace) to UI layout state. */
export function layoutFrom(settings:Record<string,unknown>):Layout{
  const g=(k:LayoutKey)=>typeof settings[k]==="string"?settings[k] as string:undefined;
  return {trailing_delimiter:g("trailing_delimiter")??"refuse",footer_rows:g("footer_rows")??"0",quote:g("quote")??"none",
    map_columns:g("column_count")!==undefined,column_count:g("column_count")??"",axis_column:g("axis_column")??"",signal_column:g("signal_column")??""};
}

/** Validate optional layout keys of stored settings; throws on anything unexpected. */
export function checkStoredLayout(settings:Record<string,unknown>,delimiter:string):void{
  const present=LAYOUT_KEYS.filter(k=>Object.hasOwn(settings,k));
  if(present.some(k=>typeof settings[k]!=="string"))throw Error("Invalid session layout settings.");
  const cols=["column_count","axis_column","signal_column"].filter(k=>present.includes(k as LayoutKey));
  if(cols.length!==0&&cols.length!==3)throw Error("Invalid session column mapping.");
  const layout=layoutFrom(settings);
  const again=declaredLayout(layout,delimiter);                 // re-validates every value
  if(present.length!==Object.keys(again).length||present.some(k=>again[k]!==settings[k]))
    throw Error("Session layout settings are not in canonical form.");
}

/** JSON body for the API: six required keys plus switched-on opt-ins (numbers where the API expects them). */
export function apiSettings(settings:Record<string,string>):Record<string,unknown>{
  const out:Record<string,unknown>={encoding:settings.encoding,delimiter:settings.delimiter,decimal_mark:settings.decimal_mark,
    header_rows:Number(settings.header_rows),axis_unit:settings.axis_unit,signal_type:settings.signal_type};
  if(settings.trailing_delimiter!==undefined)out.trailing_delimiter=settings.trailing_delimiter;
  if(settings.footer_rows!==undefined)out.footer_rows=Number(settings.footer_rows);
  if(settings.quote!==undefined)out.quote=settings.quote;
  if(settings.column_count!==undefined)out.columns={column_count:Number(settings.column_count),axis:Number(settings.axis_column),signal:Number(settings.signal_column)};
  return out;
}
