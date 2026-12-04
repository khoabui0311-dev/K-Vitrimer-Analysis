import { useEffect, useMemo, useState } from "react";
import { api, errorMessage } from "./api";
import type { BatchRef } from "./FormulationEditor";
import { BatchCorrection, MaterialCorrection } from "./MetadataCorrection";

// CL-59: Project › Material › Synthesis batch › Sample tree in the Data Explorer (CL-57 API).
// Samples are only ever assigned by an explicit action; each change appends a link revision.
type SampleRef = { sample_id: string; name: string };
type Batch = { batch_id: string; label: string; synthesis_date: string | null; notes: string; samples: SampleRef[]; revision?: number };
type Material = { material_id: string; name: string; description: string; batches: Batch[]; revision?: number };
type Hierarchy = { materials: Material[]; unassigned_samples: { label: string; samples: SampleRef[] } };
type Link = { assigned: boolean; current: { batch_id: string; revision: number } | null; history: unknown[] };
export type ResearchContext = { material?: string; batch?: string; unassigned?: boolean } | null;

const UNASSIGNED = "__unassigned__";

export default function MaterialExplorer({ projectId, sampleId, samplesVersion, onSelectSample, onContext, onOpenBatch, openBatchId, onNewSample }: {
  projectId: string; sampleId: string; samplesVersion: unknown; onNewSample?: () => void;
  onSelectSample: (id: string) => void; onContext: (ctx: ResearchContext) => void;
  onOpenBatch?: (batch: BatchRef) => void; openBatchId?: string;
}) {
  const [tree, setTree] = useState<Hierarchy | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [form, setForm] = useState<string>("");            // "" | "material" | material_id (batch form)
  const [name, setName] = useState(""); const [description, setDescription] = useState("");
  const [label, setLabel] = useState(""); const [date, setDate] = useState(""); const [notes, setNotes] = useState("");
  const [link, setLink] = useState<Link | null>(null);
  const [target, setTarget] = useState(""); const [linkNote, setLinkNote] = useState("");
  const [busy, setBusy] = useState(false); const [error, setError] = useState(""); const [notice, setNotice] = useState("");

  async function reload() {
    if (!projectId) { setTree(null); return; }
    setTree(await api<Hierarchy>(`/v2/projects/${projectId}/hierarchy`));
  }
  useEffect(() => { setForm(""); setError(""); setNotice(""); reload().catch(e => setError(errorMessage(e))); }, [projectId, samplesVersion]);
  useEffect(() => {
    setLink(null); setTarget(""); setLinkNote("");
    if (sampleId) api<Link>(`/v2/samples/${sampleId}/batch-link`).then(l => { setLink(l); setTarget(l.current?.batch_id ?? UNASSIGNED); })
      .catch(e => setError(errorMessage(e)));
  }, [sampleId]);

  // Where the selected sample sits; expand its path so it is visible.
  const place = useMemo(() => {
    for (const m of tree?.materials ?? []) for (const b of m.batches)
      if (b.samples.some(s => s.sample_id === sampleId)) return { m, b };
    return null;
  }, [tree, sampleId]);
  useEffect(() => {
    if (!sampleId || !tree) { onContext(null); return; }
    if (place) { onContext({ material: place.m.name, batch: place.b.label }); setOpen(o => new Set([...o, place.m.material_id, place.b.batch_id])); }
    else { onContext({ unassigned: true }); setOpen(o => new Set([...o, UNASSIGNED])); }
  }, [place, sampleId, tree]);

  const toggle = (id: string, isOpen: boolean) => setOpen(o => { const n = new Set(o); if (isOpen) n.add(id); else n.delete(id); return n; });
  async function run(task: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await task(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }
  const createMaterial = () => run(async () => {
    const made = await api<{ id: string }>(`/v2/projects/${projectId}/materials`, "POST", { name, description });
    setName(""); setDescription(""); setForm(""); await reload();
    setOpen(o => new Set([...o, made.id])); setNotice("Material created.");
  });
  const createBatch = (materialId: string) => run(async () => {
    const made = await api<{ id: string }>(`/v2/materials/${materialId}/batches`, "POST",
      { label, synthesis_date: date || null, notes });
    setLabel(""); setDate(""); setNotes(""); setForm(""); await reload();
    setOpen(o => new Set([...o, materialId, made.id])); setNotice("Synthesis batch created.");
  });
  const assign = () => run(async () => {
    const l = await api<Link>(`/v2/samples/${sampleId}/batch-link`, "POST",
      { batch_id: target === UNASSIGNED ? null : target, note: linkNote });
    setLink(l); setLinkNote(""); await reload();
    setNotice(l.assigned ? `Sample assigned (revision ${l.current!.revision}).` : "Sample marked unassigned.");
  });

  // After a correction, reload the tree and refresh an open formulation header for the same batch.
  async function corrected(message: string) {
    const fresh = await api<Hierarchy>(`/v2/projects/${projectId}/hierarchy`);
    setTree(fresh); setError(""); setNotice(message);
    for (const m of fresh.materials) for (const b of m.batches)
      if (b.batch_id === openBatchId && onOpenBatch)
        onOpenBatch({ batch_id: b.batch_id, label: b.label, material: m.name, synthesis_date: b.synthesis_date });
  }
  if (!projectId) return null;
  const sampleButton = (s: SampleRef) => <li key={s.sample_id}>
    <button className={"mb-sample" + (s.sample_id === sampleId ? " active" : "")} aria-current={s.sample_id === sampleId ? "true" : undefined}
      data-sample-id={s.sample_id} title={s.name} onClick={() => onSelectSample(s.sample_id)}>{s.name}</button></li>;
  const currentTarget = link?.current?.batch_id ?? UNASSIGNED;
  const allBatches = (tree?.materials ?? []).flatMap(m => m.batches.map(b => ({ id: b.batch_id, text: `${m.name} › ${b.label}` })));

  return <nav className="mb-explorer" aria-label="Materials and synthesis batches">
    <p className="section-label">MATERIALS AND BATCHES</p>
    {tree && tree.materials.length === 0 && <p className="sidebar-hint">No materials yet. Existing samples stay listed under “{tree.unassigned_samples.label}”.</p>}
    <ul className="mb-tree">
      {tree?.materials.map(m => <li key={m.material_id}>
        <details open={open.has(m.material_id)} onToggle={e => toggle(m.material_id, (e.target as HTMLDetailsElement).open)}>
          <summary title={m.description || m.name}><span className="mb-name">{m.name}</span><span className="mb-count">{m.batches.length} batch{m.batches.length === 1 ? "" : "es"}</span></summary>
          {m.description && <p className="mb-meta">{m.description}</p>}
          <details className="mb-more"><summary>Details and history</summary><MaterialCorrection m={m} onCorrected={corrected} /></details>
          <ul>
            {m.batches.map(b => <li key={b.batch_id}>
              <details open={open.has(b.batch_id)} onToggle={e => toggle(b.batch_id, (e.target as HTMLDetailsElement).open)}>
                <summary title={b.notes || b.label}><span className="mb-name">{b.label}</span><span className="mb-count">{b.samples.length}</span></summary>
                <p className="mb-meta">Synthesised {b.synthesis_date ?? "date not recorded"}{b.notes && <><br />{b.notes}</>}</p>
                {b.samples.length ? <ul>{b.samples.map(sampleButton)}</ul> : <p className="mb-meta">No samples assigned.</p>}
                <details className="mb-more" open={openBatchId === b.batch_id || undefined}><summary>Formulation, details and history</summary>
                <BatchCorrection b={b} onCorrected={corrected} />
                {onOpenBatch && <button className={"subtle mb-add" + (openBatchId === b.batch_id ? " active" : "")} aria-current={openBatchId === b.batch_id ? "true" : undefined}
                  aria-label={`Open formulation for ${m.name} ${b.label}`}
                  onClick={() => onOpenBatch({ batch_id: b.batch_id, label: b.label, material: m.name, synthesis_date: b.synthesis_date })}>Open formulation</button>}
                </details>
              </details></li>)}
            <li>{form === m.material_id ? <div className="mb-form">
              <label className="field">Batch label<input value={label} maxLength={200} onChange={e => setLabel(e.target.value)} /></label>
              <label className="field">Synthesis date<input type="date" value={date} onChange={e => setDate(e.target.value)} /></label>
              <label className="field">Batch notes<textarea rows={2} value={notes} maxLength={20000} onChange={e => setNotes(e.target.value)} /></label>
              <div className="mb-actions"><button className="primary" disabled={busy || !label.trim()} onClick={() => createBatch(m.material_id)}>Create batch</button>
                <button className="subtle" disabled={busy} onClick={() => setForm("")}>Cancel</button></div>
            </div> : <button className="subtle mb-add" disabled={busy} onClick={() => { setForm(m.material_id); setLabel(""); setDate(""); setNotes(""); }}>+ Add batch to {m.name}</button>}</li>
          </ul>
        </details></li>)}
      {tree && <li><details open={open.has(UNASSIGNED)} onToggle={e => toggle(UNASSIGNED, (e.target as HTMLDetailsElement).open)}>
        <summary><span className="mb-name">{tree.unassigned_samples.label}</span><span className="mb-count">{tree.unassigned_samples.samples.length}</span></summary>
        {tree.unassigned_samples.samples.length ? <ul>{tree.unassigned_samples.samples.map(sampleButton)}</ul> : <p className="mb-meta">Every sample is assigned.</p>}
      </details></li>}
      {onNewSample !== undefined && <li><button className="subtle mb-add" onClick={onNewSample} title="Creates an unassigned sample; assign it to a batch explicitly afterwards">+ New sample</button></li>}
    </ul>
    {form === "material" ? <div className="mb-form">
      <label className="field">Material name<input value={name} maxLength={200} onChange={e => setName(e.target.value)} /></label>
      <label className="field">Description<input value={description} maxLength={4000} onChange={e => setDescription(e.target.value)} /></label>
      <div className="mb-actions"><button className="primary" disabled={busy || !name.trim()} onClick={createMaterial}>Create material</button>
        <button className="subtle" disabled={busy} onClick={() => setForm("")}>Cancel</button></div>
    </div> : <button className="subtle" disabled={busy} onClick={() => { setForm("material"); setName(""); setDescription(""); }}>+ Add material</button>}

    {sampleId && link && <details className="mb-assign-panel"><summary>Batch assignment and history</summary><div className="mb-form mb-assign" aria-label="Batch assignment">
      <p className="mb-meta"><strong>Selected sample batch:</strong> {place ? `${place.m.name} › ${place.b.label}` : "Unassigned"}
        {link.history.length > 0 && ` · ${link.history.length} recorded change${link.history.length === 1 ? "" : "s"}`}</p>
      <label className="field">Assign to batch<select value={target} disabled={busy} onChange={e => setTarget(e.target.value)}>
        <option value={UNASSIGNED}>Unassigned</option>
        {allBatches.map(b => <option key={b.id} value={b.id}>{b.text}</option>)}
      </select></label>
      <label className="field">Reason (optional)<input value={linkNote} maxLength={4000} onChange={e => setLinkNote(e.target.value)} /></label>
      <button className="subtle" disabled={busy || target === currentTarget} onClick={assign}>
        {link.assigned ? "Reassign sample" : "Assign sample"}</button>
    </div></details>}
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="ok-text" role="status">{notice}</p>}
  </nav>;
}
