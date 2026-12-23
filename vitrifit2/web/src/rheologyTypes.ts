export type RheologyMethod = "amplitude_sweep" | "frequency_sweep";
export type RheologyConditions = {
  temperature_c:number|null; frequency_hz:number|null; strain_percent:number|null;
  specimen_id:string; geometry_id:string; material_state_id:string;
};
export type RheologyConfig = {
  method:RheologyMethod; x:string; storage:string; loss:string;
  x_unit:"%"|"fraction"|"Pa"|"kPa"|"MPa"|"Hz"|"rad/s"; modulus_unit:"Pa"|"kPa"|"MPa";
  first_row:number; last_row:number; excluded_rows:number[];
  plateau_start_row?:number|null; plateau_end_row?:number|null;
  reference_trend?:boolean; departure_fraction:number; max_plateau_cv:number; quality_flags:string[];
  conditions:RheologyConditions;
};
export type RheologyResults = {
  source_rows:number[]; x:number[]; x_unit:"%"|"Pa"|"rad/s";
  storage_modulus_pa:number[]; loss_modulus_pa:number[]; tan_delta:number[]; complex_modulus_pa:number[];
  complex_viscosity_pa_s?:number[]; frequency_hz?:number[];
  crossover_frequency_hz?:number[]; crossover_angular_frequency_rad_s?:number[];
  crossovers?:{kind:"observed"|"interpolated";source_rows:number[];frequency_hz:number;angular_frequency_rad_s:number}[];
  masked_brackets?:number[][]; status?:string;
  plateau_modulus_pa?:number|null; plateau_cv?:number|null; plateau_source_rows?:number[];
  first_departure_amplitude?:number|null; highest_measured_in_range_amplitude?:number|null;
  reference_trend?:{parameters:{slope:number;slope_se:number};slope_unit:string;warnings:string[]};
  warning:string;
};
/** What supports the source unit. "contradictory" and "unmatched" cannot support a new verification. */
export type UnitEvidence = {status:"stated"|"declared"|"header_missing"|"unmatched"|"contradictory";
  unit:string|null; original_header:string|null; message:string};
export const unitProblem = (e?:UnitEvidence|null) => e?.status==="contradictory" || e?.status==="unmatched";
export type RheologyRun = {
  unit_evidence?:UnitEvidence;
  engine:Record<string,string>; selection_sha256:string;
  id:string|null; dataset_id:string|null; dataset_sha256:string|null; source_sha256:string|null;
  sample_id:string|null; sample_name:string; title:string; workbook_id:string;
  config:RheologyConfig; results:RheologyResults; digest:string; created_at?:string;
};
export type RheologySummary = {
  id:string; dataset_id:string; sample_id:string; sample_name:string; title:string;
  method:RheologyMethod; temperature_c:number|null; created_at:string;
};
export type RheologyCompatibility = {
  rows:{source_row:number;frequency_hz:number;status:string;reason:string}[];
  whole_frequency_sweep_verified:boolean; step_strain_verified:boolean; warning:string;
  unit_evidence:Record<"frequency"|"amplitude",UnitEvidence>;
};
