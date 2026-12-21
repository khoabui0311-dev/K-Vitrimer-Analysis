import { useState } from "react";
import { api, errorMessage } from "./api";

// CL-62A (owner decision D-7): audited corrections of material and batch metadata.
// Each save appends a revision with a required reason; IDs, original metadata, links and
// scientific records are never changed. The history shows what changed, when and why.
type Change = { field: string; from: string | null; to: string | null };
type Correction = { revision: number; reason: string; created_at: string; changes: Change[] };
type History = { original: Record<string, string | null>; corrections: Correction[] };
type Field = { key: string; label: string; kind?: "date" | "textarea"; nullable?: boolean; required?: boolean };

const FIELD_LABEL: Record<string, string> = { name: "name", description: "description", label: "label",
  synthesis_date: "synthesis date", notes: "notes" };
const show = (v: string | null) => v === null || v === "" ? "(empty)" : v;

function Correctable({ kind, id, title, revision, current, fields, onCorrected }: {
  kind: "materials" | "batches"; id: string; title: string; revision: number;
  current: Record<string, string | null>; fields: Field[]; onCorrected: (message: string) => Promise<void> | void;
}) {
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [history, setHistory] = useState<History | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const start = () => {
    setValues(Object.fromEntries(fields.map(f => [f.key, current[f.key] ?? ""])));
    setReason(""); setError(""); setEditing(true);
  };
  const changed = fields.filter(f => (values[f.key] ?? "") !== (current[f.key] ?? ""));
  const missing = fields.filter(f => f.required && !(values[f.key] ?? "").trim());
  async function save() {
    setBusy(true); setError("");
    try {
      const body: Record<string, unknown> = { expected_revision: revision, reason: reason.trim() };
      for (const f of changed) body[f.key] = f.nullable && !values[f.key] ? null : values[f.key];
      const out = await api<History & { current: { revision: number } }>(`/v2/${kind}/${id}/corrections`, "POST", body);
      setEditing(false); setHistory(out);
      await onCorrected(`${title} corrected (revision ${out.current.revision}).`);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }
  const loadHistory = (open: boolean) => {
    if (open) api<History>(`/v2/${kind}/${id}/history`).then(setHistory).catch(e => setError(errorMessage(e)));
  };

  return <div className="mb-correct">
    {revision > 0 && <details className="mb-history" onToggle={e => loadHistory((e.target as HTMLDetailsElement).open)}>
      <summary>Corrected · {revision} revision{revision === 1 ? "" : "s"}</summary>
      {history && <ol aria-label={`${title} correction history`}>
        {history.corrections.map(r => <li key={r.revision}>
          <span className="mb-meta">Revision {r.revision} · {new Date(r.created_at).toLocaleString()}</span>
          {r.changes.map(ch => <span className="mb-meta" key={ch.field}>{FIELD_LABEL[ch.field] ?? ch.field}: {show(ch.from)} → {show(ch.to)}</span>)}
          <span className="mb-meta">Reason: {r.reason}</span></li>)}
        <li><span className="mb-meta">Original ({new Date(String(history.original.created_at)).toLocaleString()}): {
          fields.map(f => `${FIELD_LABEL[f.key]} ${show(history.original[f.key])}`).join(" · ")}</span></li>
      </ol>}
    </details>}
    {editing ? <div className="mb-form" role="group" aria-label={`Correct ${title}`}>
      {fields.map(f => <label className="field" key={f.key}>{f.label}
        {f.kind === "textarea" ? <textarea rows={2} value={values[f.key]} onChange={e => setValues(v => ({ ...v, [f.key]: e.target.value }))} />
          : <input type={f.kind === "date" ? "date" : "text"} value={values[f.key]} onChange={e => setValues(v => ({ ...v, [f.key]: e.target.value }))} />}
      </label>)}
      <label className="field">Reason for correction (required)
        <input value={reason} maxLength={4000} onChange={e => setReason(e.target.value)} /></label>
      <p className="mb-meta">The original values and every earlier revision stay in the history. IDs, sample links and results are unchanged.</p>
      {missing.map(f => <p className="warn-text" key={f.key}>{f.label} cannot be empty.</p>)}
      <div className="mb-actions">
        <button className="primary" disabled={busy || !reason.trim() || !changed.length || missing.length > 0} onClick={save}>Save correction</button>
        <button className="subtle" disabled={busy} onClick={() => { setEditing(false); setError(""); }}>Cancel</button>
      </div>
      {!changed.length && <p className="mb-meta">Change at least one field.</p>}
    </div> : <button className="subtle mb-add" onClick={start} aria-label={`Correct details of ${title}`}>Correct details</button>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}

export function MaterialCorrection({ m, onCorrected }: {
  m: { material_id: string; name: string; description: string; revision?: number };
  onCorrected: (message: string) => Promise<void> | void;
}) {
  return <Correctable kind="materials" id={m.material_id} title={m.name} revision={m.revision ?? 0}
    current={{ name: m.name, description: m.description }} onCorrected={onCorrected}
    fields={[{ key: "name", label: "Material name", required: true }, { key: "description", label: "Description" }]} />;
}

export function BatchCorrection({ b, onCorrected }: {
  b: { batch_id: string; label: string; synthesis_date: string | null; notes: string; revision?: number };
  onCorrected: (message: string) => Promise<void> | void;
}) {
  return <Correctable kind="batches" id={b.batch_id} title={b.label} revision={b.revision ?? 0}
    current={{ label: b.label, synthesis_date: b.synthesis_date, notes: b.notes }} onCorrected={onCorrected}
    fields={[{ key: "label", label: "Batch label", required: true },
             { key: "synthesis_date", label: "Synthesis date (empty = not recorded)", kind: "date", nullable: true },
             { key: "notes", label: "Batch notes", kind: "textarea" }]} />;
}
