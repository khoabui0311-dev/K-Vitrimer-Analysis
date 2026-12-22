/** Workbook form and raw trace only. All calculations, including the plateau
 * candidate and condition matching, are performed by the same server tools. */
import {cellNumber, type WbDataset, type ContractDataset} from "./workbookModel.ts";
import type {RheologyConfig} from "./rheologyTypes";
import type {RheologyView} from "./RheologyPlot";

export const methods = {
  strain:"Strain amplitude · LVR", stress:"Stress amplitude · LVR", frequency:"Frequency sweep"
};
export type Mode = keyof typeof methods;
export type Signal = {label:string; quantities:string[]; units:string[]};
const modulus = ["Pa","kPa","MPa"];
export const signals:Record<Mode|"storage"|"loss",Signal> = {
  strain:{label:"Shear strain amplitude", quantities:["Strain"], units:["%","fraction","1"]},
  stress:{label:"Shear stress amplitude", quantities:["Stress"], units:modulus},
  frequency:{label:"Frequency", quantities:["Frequency","Angular frequency"], units:["Hz","rad/s"]},
  storage:{label:"Storage modulus G′", quantities:["Storage modulus"], units:modulus},
  loss:{label:"Loss modulus G″", quantities:["Loss modulus"], units:modulus}
};
export function matches(signal:Signal, quantity:string) {
  return signal.quantities.some(q=>quantity.trim().toLowerCase()===q.toLowerCase());
}
export function modeOf(c:RheologyConfig):Mode {
  if(c.method==="frequency_sweep") return "frequency";
  return c.x_unit==="%" || c.x_unit==="fraction" ? "strain" : "stress";
}

export function draft(d:WbDataset, mode:Mode, c?:RheologyConfig) {
  function one(signal:Signal) {
    const cols = d.columns.filter(col=>matches(signal,col.quantity));
    return cols.length===1 ? cols[0].key : "";
  }
  return {
    x:c?.x ?? one(signals[mode]), storage:c?.storage ?? one(signals.storage), loss:c?.loss ?? one(signals.loss),
    first:String(c?.first_row ?? 1), last:String(c?.last_row ?? ""), excluded:c?.excluded_rows.join(", ") ?? "",
    start:String(c?.plateau_start_row ?? ""), end:String(c?.plateau_end_row ?? ""),
    departure:String(c?.departure_fraction ?? .05), cv:String(c?.max_plateau_cv ?? .03),
    trend:c?.reference_trend ?? false, flags:c?.quality_flags ?? [], temperature:String(c?.conditions.temperature_c ?? ""),
    frequency:String(c?.conditions.frequency_hz ?? ""), strain:String(c?.conditions.strain_percent ?? ""),
    specimen:c?.conditions.specimen_id ?? "", geometry:c?.conditions.geometry_id ?? "", state:c?.conditions.material_state_id ?? ""
  };
}
export type Draft = ReturnType<typeof draft>;

function numeric(text:string, label:string) {
  const value = cellNumber(text);
  if (value === null) throw Error("Enter a finite " + label + ".");
  return value;
}

export function selection(p:Draft, n:number) {
  const first = numeric(p.first,"first row"), last = p.last.trim() ? numeric(p.last,"last row") : n;
  const excluded = p.excluded.trim()?p.excluded.trim().split(/[,\s]+/).map(x=>numeric(x,"excluded row")):[];
  if (!Number.isInteger(first)||!Number.isInteger(last)||first<1||last>n||first>last)
    throw Error("Set the first and last rows within this workbook dataset.");
  if (new Set(excluded).size!==excluded.length || excluded.some(r=>!Number.isInteger(r)||r<first||r>last))
    throw Error("Each excluded row must be unique and within the analysis region.");
  const start = p.start.trim() ? numeric(p.start,"first plateau row") : null;
  const end = p.end.trim() ? numeric(p.end,"last plateau row") : null;
  if ((start!=null || end!=null) && (start==null || end==null || !Number.isInteger(start) ||
      !Number.isInteger(end) || start<first || end>last || start>end))
    throw Error("Select the reference rows within the analysis region or clear both plateau bounds.");
  return {first_row:first,last_row:last,excluded_rows:excluded,plateau_start_row:start,plateau_end_row:end};
}

// Same rules as shear_header on the server. An explicit header can only veto.
const RAD_S=/^rad(?:ians?)?(?:\/s(?:ec)?|s(?:ec)?\^?[-−⁻][1¹])$/i;
// Every SI prefix, case-sensitive. NFKC has already merged both micro signs into μ.
const OTHER_FREQUENCY=/^(?:(?:da|[QRYZEPTGMkhdcmuμnpfazyrq])(?:Hz|rad(?:\/s(?:ec)?|s(?:ec)?\^?[-−⁻][1¹]))|(?:deg|°)(?:\/s|s[-−⁻][1¹])|rev\/s|r\/s|[Rr][Pp][MmSs]|Hz\/s|(?:1|rad|rev|r|cycles)\/min|min\^?[-−⁻][1¹])$/;
const DECLARED=/(?:[[(]\s*([^)\]]+?)\s*[)\]]|_([^\s_]+)|(?:^|[\s/,;:])([^\s_/,;:()[\]]*Hz))\s*$/;
function checkFrequency(name:string, unit:string) {
  const text=name.normalize("NFKC").trim();
  const match=text==="fHz"?null:DECLARED.exec(text); // a bare fHz reads as f in Hz
  const declared=(match?.[1]??match?.[2]??match?.[3]??"").replace(/[\s·⋅.*]/g,"");
  if (OTHER_FREQUENCY.test(declared)) throw Error("Unsupported source unit in "+name+". Convert the column to Hz or rad/s first.");
  if (unit==="rad/s" && declared==="Hz") throw Error("The header of "+name+" declares Hz. Choose the unit the file was exported in.");
  const angular=RAD_S.test(declared) ||
    (declared!=="Hz" || !!match?.[3]) && /angular[\s_-]*freq|(?:^|[^a-z])omega(?:[^a-z]|$)|[ωΩ]/i.test(name);
  if (unit==="Hz" && angular) throw Error(name+" is an angular frequency. Choose rad/s or correct the column name.");
}

// A name can veto a conflicting declaration but cannot supply a missing one.
function checkHeader(name:string, unit:string, signal:Signal) {
  const title=name.replace(/[′’]/g,"'").replace(/[″”"]/g,"''");
  if (/(?:^|[^a-z])e\s*'|tensile|extensional|epsilon|ε/i.test(title))
    throw Error("Tensile measurements cannot be used as oscillatory shear signals.");
  const prime=/(?:^|[^a-z])g\s*('+)/i.exec(title)?.[1];
  if ((signal===signals.storage && (prime==="''" || /\bloss\b/i.test(title))) ||
      (signal===signals.loss && (prime==="'" || /\bstorage\b/i.test(title))))
    throw Error("Check the G′ and G″ assignments against the column labels.");
  if (signal===signals.frequency) checkFrequency(name,unit);
  const declared=/(?:[[(]\s*|_)(mPa|Pa|kPa|MPa|GPa|kHz|Hz|rad_s|rad\/s|%|fraction|pct|1)\s*[)\]]?$/.exec(name)?.[1];
  const canonical=(u:string)=>u==="1"?"fraction":u==="pct"?"%":u==="rad_s"?"rad/s":u;
  if (declared && canonical(declared)!==canonical(unit))
    throw Error("The header of "+name+" conflicts with the declared source unit.");
}

export function trace(ds:ContractDataset, mode:Mode, x:string, storage:string, loss:string):RheologyView {
  if (new Set([x,storage,loss]).size!==3) throw Error("Choose three distinct workbook columns.");
  function read(key:string, signal:Signal) {
    const i = ds.columns.findIndex(c=>c.id===key), col=ds.columns[i];
    if (!col || !matches(signal,col.quantity??"")) throw Error("Check the workbook quantity for "+signal.label+".");
    if (!signal.units.includes(col.unit)) throw Error("Choose the source unit for "+signal.label+".");
    if (col.unit==="Hz" && col.quantity?.trim().toLowerCase()==="angular frequency")
      throw Error("Angular frequency is measured in rad/s. Use the quantity Frequency for data in Hz.");
    checkHeader(col.name,col.unit,signal);
    const values = ds.rows.map(row=>{
      const value=row[i];
      return typeof value==="number" && Number.isFinite(value) ? value : null;
    });
    return {unit:col.unit,values};
  }
  const axis=read(x,signals[mode]), gp=read(storage,signals.storage), gpp=read(loss,signals.loss);
  if(gp.unit!==gpp.unit) throw Error("G′ and G″ must use the same source unit. Check the original data.");
  return {kind:mode==="frequency"?"frequency":"amplitude", rows:ds.rows.map((_,i)=>i+1),
    x:axis.values, gp:gp.values, gpp:gpp.values, xUnit:axis.unit==="1"?"fraction":axis.unit, modulusUnit:gp.unit};
}

export function config(p:Draft, view:RheologyView):RheologyConfig {
  const frequency=view.kind==="frequency";
  return {
    method:frequency?"frequency_sweep":"amplitude_sweep", x:p.x, storage:p.storage, loss:p.loss,
    x_unit:view.xUnit as RheologyConfig["x_unit"], modulus_unit:view.modulusUnit as RheologyConfig["modulus_unit"],
    ...selection(p,view.rows.length), departure_fraction:numeric(p.departure,"departure fraction"),
    reference_trend:!frequency && p.trend, max_plateau_cv:numeric(p.cv,"maximum coefficient of variation"), quality_flags:p.flags,
    conditions:{
      temperature_c:p.temperature.trim()?numeric(p.temperature,"temperature"):null,
      frequency_hz:!frequency && p.frequency.trim()?numeric(p.frequency,"frequency"):null,
      strain_percent:frequency && p.strain.trim()?numeric(p.strain,"shear strain"):null,
      specimen_id:p.specimen.trim(),geometry_id:p.geometry.trim(),material_state_id:p.state.trim()
    }
  };
}
