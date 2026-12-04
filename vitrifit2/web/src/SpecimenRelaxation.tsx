import { useEffect, useState } from "react";
import { api, errorMessage } from "./api";

// CL-63 (G6): stress-relaxation curves explicitly linked to this specimen, beside its other
// measurements. Read-only here; links are made in Relaxation source (Preparation / Analysis).
type Curve = { curve_id: string; original_filename: string; source_curve_id: string; temperature_c: number;
  link_revision: number; multi_curve_confirmed: boolean; run_ids: string[] };

export function SpecimenRelaxation({ specimenId }: { specimenId: string }) {
  const [curves, setCurves] = useState<Curve[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setCurves(null); setError("");
    api<{ curves: Curve[] }>(`/v2/specimens/${specimenId}/relaxation`).then(r => setCurves(r.curves))
      .catch(e => setError(errorMessage(e)));
  }, [specimenId]);
  return <div className="specimen-relaxation" aria-label="Stress relaxation for this specimen">
    <strong>Stress relaxation ({curves?.length ?? "…"})</strong>
    {error && <p className="error">{error}</p>}
    {curves?.length === 0 && <p className="hint">No relaxation curves are linked to this specimen. Link them in Preparation or Analysis › Relaxation source.</p>}
    {!!curves?.length && <ul>{curves.map(c => <li key={c.curve_id}>{c.original_filename} · {c.temperature_c} °C · {c.source_curve_id}
      <small> · link revision {c.link_revision} · {c.run_ids.length} saved fit{c.run_ids.length === 1 ? "" : "s"}</small></li>)}</ul>}
  </div>;
}
