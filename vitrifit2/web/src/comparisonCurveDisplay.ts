// Presentation only: use the exact dimensional arrays provided by the backend.
// Never reconstruct absolute values from a normalized trace in the browser.
export type CurveDisplay = "normalized" | "absolute_mpa";
export function curveDisplayFromSettings(value: unknown): CurveDisplay {
  return value === "absolute_mpa" ? "absolute_mpa" : "normalized";
}

export function curveDisplayData(row: {
  normalized_modulus:number[]; modulus_mpa:number[];
  excluded_normalized_modulus:(number|null)[]; excluded_modulus_mpa?:(number|null)[];
  fit_normalized_prediction?:number[]; fit_absolute_prediction_mpa?:number[];
  fit_absolute_status?:string;
}, display: CurveDisplay) {
  const absolute = display === "absolute_mpa";
  return {
    retained: absolute ? row.modulus_mpa : row.normalized_modulus,
    excluded: absolute ? row.excluded_modulus_mpa ?? [] : row.excluded_normalized_modulus,
    fit: absolute ? (row.fit_absolute_status === "available" ? row.fit_absolute_prediction_mpa ?? [] : [])
       : row.fit_normalized_prediction ?? [],
    // Missing dimensional predictions never fall back to normalized values.
    absoluteFitUnavailable: absolute && Boolean(row.fit_normalized_prediction?.length)
      && (row.fit_absolute_status !== "available" || !row.fit_absolute_prediction_mpa?.length),
    yLabel: absolute ? "Modulus (MPa)" : "G/G(ref)",
  };
}
