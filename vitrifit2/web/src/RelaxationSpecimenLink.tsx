import { useEffect, useState } from "react";
import { api, errorMessage } from "./api";

// CL-63 (CL-51 G6, WG-3): explicit links from relaxation curves to physical specimens of the
// same sample. Nothing is pre-selected from file names or temperatures; a specimen holding more
// than one relaxation curve needs an explicit confirmation. Links are append-only revisions.
type Link = { revision: number; specimen_id: string | null; specimen_label: string | null;
  multi_curve_confirmed: boolean; note: string; created_at: string };
type CurveLinks = { curve_id: string; source_curve_id: string; temperature_c: number; revision: number;
  current: Link | null; status: string; history: Link[] };
type Links = { experiment_id: string; curves: CurveLinks[]; specimens: { specimen_id: string; label: string }[] };
type Context = { specimen: { specimen_id: string; label: string } | null; specimen_status: string;
  sample: { name: string }; batch: { label: string } | null; material: { name: string } | null };

const curveName = (c: CurveLinks) => `${c.temperature_c} °C · ${c.source_curve_id}`;

export default function RelaxationSpecimenLink({ experimentId, curveId }: { experimentId: string; curveId: string }) {
  const [links, setLinks] = useState<Links | null>(null);
  const [context, setContext] = useState<Context | null>(null);
  const [specimen, setSpecimen] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const [heldElsewhere, setHeldElsewhere] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  const load = async () => {
    setLinks(await api<Links>(`/v2/experiments/${experimentId}/specimen-links`));
    setContext(curveId ? await api<Context>(`/v2/curves/${curveId}/context`) : null);
  };
  useEffect(() => { setLinks(null); setStatus(""); setError("");
    load().catch(e => setError(errorMessage(e))); }, [experimentId, curveId]);
  useEffect(() => { setChosen(curveId ? [curveId] : []); setSpecimen(""); setConfirm(false); setNote(""); },
    [experimentId, curveId]);
  // Curves already linked to the chosen specimen (from any run) count towards "more than one curve".
  useEffect(() => {
    setConfirm(false);
    if (!specimen || specimen === "none") { setHeldElsewhere([]); return; }
    api<{ curves: { curve_id: string }[] }>(`/v2/specimens/${specimen}/relaxation`)
      .then(r => setHeldElsewhere(r.curves.map(c => c.curve_id))).catch(e => setError(errorMessage(e)));
  }, [specimen]);

  const target = specimen === "none" ? null : specimen;
  const total = new Set([...heldElsewhere, ...chosen]).size;
  const needsConfirm = !!target && total > 1;
  const specimenLabel = links?.specimens.find(s => s.specimen_id === target)?.label ?? "";
  const unchanged = chosen.some(id => (links?.curves.find(c => c.curve_id === id)?.current?.specimen_id ?? null) === target);

  async function save() {
    if (!links) return;
    setBusy(true); setError(""); setStatus("");
    try {
      const expected = Object.fromEntries(chosen.map(id => [id, links.curves.find(c => c.curve_id === id)!.revision]));
      await api(`/v2/experiments/${experimentId}/specimen-links`, "POST", { curve_ids: chosen, specimen_id: target,
        expected_revisions: expected, confirm_multiple_curves: needsConfirm && confirm, note });
      setStatus(target ? `${chosen.length} curve${chosen.length === 1 ? "" : "s"} linked to specimen ${specimenLabel}.`
        : `${chosen.length} curve${chosen.length === 1 ? "" : "s"} marked unassigned.`);
      setSpecimen(""); setConfirm(false); setNote("");
      await load();
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }

  const ctx = context && <p className="relaxation-context" aria-label="Relaxation context">
    <span><strong>Specimen:</strong> {context.specimen ? context.specimen.label : context.specimen_status}</span>
    <span><strong>Sample:</strong> {context.sample.name}</span>
    <span><strong>Batch:</strong> {context.batch && context.material ? `${context.material.name} › ${context.batch.label}` : "Unassigned"}</span>
  </p>;

  return <div className="relaxation-specimen">
    {ctx}
    {links && <details className="relaxation-link-panel">
      <summary>Link curves to a specimen</summary>
      {links.specimens.length === 0 ? <p className="hint">This sample has no specimens yet. Create one in Sample Profile (“+ New specimen”), then link curves here.</p> : <>
        <p className="hint">Choose the physical specimen these curves were measured on. Nothing is matched automatically from file names or temperatures.</p>
        <label className="field">Specimen<select aria-label="Link to specimen" value={specimen} disabled={busy} onChange={e => setSpecimen(e.target.value)}>
          <option value="">Choose specimen</option>
          {links.specimens.map(s => <option key={s.specimen_id} value={s.specimen_id}>{s.label}</option>)}
          <option value="none">Unassigned (remove link)</option></select></label>
        <fieldset className="relaxation-curves"><legend>Curves in this run</legend>
          {links.curves.map(c => <label key={c.curve_id} className="relaxation-curve">
            <input type="checkbox" checked={chosen.includes(c.curve_id)} disabled={busy}
              onChange={e => setChosen(ids => e.target.checked ? [...ids, c.curve_id] : ids.filter(id => id !== c.curve_id))} />
            {curveName(c)} <small>· {c.current ? `specimen ${c.current.specimen_label} (revision ${c.revision})` : c.status}</small>
          </label>)}
        </fieldset>
        {needsConfirm && <label className="unit-confirmation"><input type="checkbox" checked={confirm} disabled={busy}
          onChange={e => setConfirm(e.target.checked)} />
          I confirm these {total} relaxation curves were all measured on the one specimen {specimenLabel}.</label>}
        <label className="field">Note (optional)<input value={note} maxLength={2000} disabled={busy} onChange={e => setNote(e.target.value)} /></label>
        <button className="primary" disabled={busy || !specimen || !chosen.length || unchanged || (needsConfirm && !confirm)}
          onClick={save}>{specimen === "none" ? "Save unassignment" : "Save specimen link"}</button>
        {unchanged && <p className="hint">A selected curve already has this link.</p>}
      </>}
      {links.curves.some(c => c.history.length > 0) && <details className="relaxation-link-history"><summary>Link history</summary>
        <ul aria-label="Specimen link history">{links.curves.flatMap(c => c.history.map(h =>
          <li key={c.curve_id + h.revision}>{curveName(c)} · revision {h.revision} · {h.specimen_label ?? "unassigned"}
            {h.multi_curve_confirmed ? " · multiple curves confirmed" : ""}{h.note ? ` · ${h.note}` : ""} · {new Date(h.created_at).toLocaleString()}</li>))}</ul>
      </details>}
    </details>}
    {status && <p className="ok-text" role="status">{status}</p>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
