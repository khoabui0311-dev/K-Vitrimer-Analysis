import { useEffect, useState } from "react";
import { api, errorMessage } from "./api";

// CL-67: one readable list of a sample's saved measurements, built only from existing read APIs.
// Run numbers count measurements of the same technique and method on the same specimen in the
// order they were created in this library; they are display labels, not stored values.
type Measurement = { measurement_id: string; specimen_id: string; technique: string; method: string; conditions:Record<string,unknown>;
  files: { file_id: string; filename: string }[] };
type Profile = { sample_id: string; name: string; specimens: { specimen_id: string; label: string; measurements: Measurement[] }[] };
type Links = { curves: { current: { specimen_label: string | null } | null }[] };
export type Row = { key: string; kind: "measurement" | "relaxation"; name: string; specimen: string; specimenId?: string;
  run: number; files: string; status: string; state: "empty" | "imported" | "analysed" | "unknown"; measurementId?: string; experimentId?: string };

export const methodLabel: Record<string, string> = { temperature_ramp: "temperature ramp", calorimetry: "calorimetry",
  amplitude_sweep: "amplitude sweep", frequency_sweep: "frequency sweep", stress_relaxation: "stress relaxation", tensile_test: "tensile test" };
const adapters = (technique: string) => technique === "Tensile" ? ["tensile/analyses"] :
  technique === "DMA" || technique === "DSC" ? ["thermal/workspace/analyses", "thermal/analyses"] : ["rheology/analyses"];

async function analysisCount(m: Measurement) {
  const lists = await Promise.all(adapters(m.technique).map(a => api<unknown[]>(`/v2/measurements/${m.measurement_id}/${a}`)));
  return lists.reduce((n, l) => n + l.length, 0);
}

export async function sampleRows(sampleId: string, experiments: { id: string; original_filename: string }[]): Promise<Row[]> {
  const profile = await api<Profile>(`/v2/samples/${sampleId}/profile`);
  const workbookCounts = new Map<string,number>();
  const fromWorkbook = (m:Measurement) => !!m.conditions?.workbook_dataset || ["TGA","FTIR"].includes(m.technique);
  if(profile.specimens.some(s=>s.measurements.some(fromWorkbook))){
    const records=await api<{measurement_id:string}[]>(`/v2/numeric/samples/${sampleId}/thermal`);
    for(const {measurement_id:id} of records)workbookCounts.set(id,(workbookCounts.get(id)??0)+1);
  }
  const rows: Row[] = [];
  for (const s of profile.specimens) {
    const seen: Record<string, number> = {};
    for (const m of s.measurements) {
      const k = m.technique + "/" + m.method; seen[k] = (seen[k] ?? 0) + 1;
      let n: number | null = null;
      try { n = fromWorkbook(m) ? workbookCounts.get(m.measurement_id)??0 : await analysisCount(m); } catch { n = null; }
      const state = n === null ? "unknown" : n > 0 ? "analysed" : m.files.length ? "imported" : "empty";
      rows.push({ key: m.measurement_id, kind: "measurement", name: `${m.technique} ${methodLabel[m.method] ?? m.method}`,
        specimen: s.label, specimenId: s.specimen_id, run: seen[k], files: m.files.map(f => f.filename).join(", "),
        state, status: state === "analysed" ? `Analysed · ${n} saved` : state === "imported" ? "File imported · not analysed" :
          state === "empty" ? "Awaiting file" : "Status unavailable", measurementId: m.measurement_id });
    }
  }
  let run = 0;
  for (const e of experiments) {
    run++;
    let specimen = "Unassigned (sample-level)", curves = 0;
    try {
      const l = await api<Links>(`/v2/experiments/${e.id}/specimen-links`);
      curves = l.curves.length;
      const labels = l.curves.map(c => c.current?.specimen_label ?? null);
      const named = [...new Set(labels.filter((x): x is string => !!x))];
      const open = labels.filter(x => !x).length;
      if (named.length) specimen = named.join(", ") + (open ? ` · ${open} curve${open === 1 ? "" : "s"} unassigned` : "");
    } catch { /* keep the sample-level label */ }
    rows.push({ key: e.id, kind: "relaxation", name: "Stress relaxation", specimen, run, files: e.original_filename,
      state: "imported", status: `Imported · ${curves} curve${curves === 1 ? "" : "s"}`, experimentId: e.id });
  }
  return rows;
}

export default function MeasurementList({ sampleId, experiments, refresh, onOpenMeasurement, onOpenRelaxation }: {
  sampleId: string; experiments: { id: string; original_filename: string }[]; refresh: number;
  onOpenMeasurement: (specimenId: string, measurementId: string) => void; onOpenRelaxation: (experimentId: string) => void;
}) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true; setRows(null); setError("");
    sampleRows(sampleId, experiments).then(r => { if (live) setRows(r); }).catch(e => { if (live) setError(errorMessage(e)); });
    return () => { live = false; };
  }, [sampleId, experiments, refresh]);
  if (error) return <p className="error" role="alert">{error}</p>;
  if (!rows) return <p className="muted">Loading saved measurements…</p>;
  if (!rows.length) return <p className="muted">No measurements saved for this sample yet. Use <strong>New measurement</strong> to add the first one.</p>;
  return <div className="measurement-table-wrap"><table className="measurement-table" aria-label="Saved measurements">
    <thead><tr><th>Measurement</th><th>Specimen</th><th>Run</th><th>Original file</th><th>Status</th><th><span className="sr-only">Open</span></th></tr></thead>
    <tbody>{rows.map(r => <tr key={r.key}>
      <td data-label="Measurement"><strong>{r.name}</strong></td>
      <td data-label="Specimen">{r.specimen}</td>
      <td data-label="Run">Run {r.run}</td>
      <td data-label="Original file" className="measurement-file">{r.files || "—"}</td>
      <td data-label="Status"><span className={"measurement-status " + r.state}>{r.status}</span></td>
      <td><button className="subtle" aria-label={`Open ${r.name} · ${r.specimen} · run ${r.run}`}
        onClick={() => r.kind === "relaxation" ? onOpenRelaxation(r.experimentId!) : onOpenMeasurement(r.specimenId!, r.measurementId!)}>Open</button></td>
    </tr>)}</tbody></table></div>;
}
