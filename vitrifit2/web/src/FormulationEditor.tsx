import { useEffect, useMemo, useState } from "react";
import { api, errorMessage } from "./api";

// CL-60: theoretical and actual synthesis formulations for one batch (CL-58 API).
// Saved revisions are immutable; a correction is a new revision whose parent is the current one.
// Actual quantities are always typed in: nothing is copied from the theoretical formulation.
export type BatchRef = { batch_id: string; label: string; material: string; synthesis_date: string | null };
type Kind = "theoretical" | "actual";
type Component = { name: string; role: string; amount: number; unit: string; basis: string | null };
type Revision = { formulation_id: string; revision: number; parent_id: string | null; components: Component[]; note: string; created_at: string };
type Chain = { current: Revision | null; history: Revision[] };
type Formulations = { batch_id: string; theoretical: Chain; actual: Chain };
type Row = { name: string; role: string; amount: string; unit: string; basis: string };
type Draft = { kind: Kind; parentId: string | null; rows: Row[]; note: string };

const ROLES = ["monomer", "crosslinker", "hardener", "catalyst", "initiator", "solvent", "filler", "additive", "other"];
const ABSOLUTE = ["g", "mg", "mol", "mmol"];
const RELATIVE = ["eq", "wt%", "mol%", "phr"];
const KIND_LABEL: Record<Kind, string> = { theoretical: "Theoretical formulation", actual: "Actual formulation" };
const blankRow = (): Row => ({ name: "", role: "", amount: "", unit: "", basis: "" });

export function validateRows(rows: Row[]): string[] {
  const problems: string[] = [];
  if (!rows.length) problems.push("Add at least one component.");
  const seen = new Set<string>();
  const totals = new Map<string, number>();
  rows.forEach((r, i) => {
    const at = `Row ${i + 1}${r.name.trim() ? ` (${r.name.trim()})` : ""}`;
    const key = r.name.trim().toLowerCase();
    if (!key) problems.push(`${at}: enter the chemical name.`);
    else if (seen.has(key)) problems.push(`${at}: this component is listed twice.`);
    seen.add(key);
    if (!r.role) problems.push(`${at}: choose a role.`);
    if (!r.unit) problems.push(`${at}: choose a unit.`);
    const text = r.amount.trim();
    const value = Number(text);
    if (!text) problems.push(`${at}: enter the quantity.`);
    else if (!Number.isFinite(value)) problems.push(`${at}: quantity must be a number.`);
    else if (value <= 0) problems.push(`${at}: quantity must be positive (remove components that were not added).`);
    else if ((r.unit === "wt%" || r.unit === "mol%") && value > 100) problems.push(`${at}: ${r.unit} cannot exceed 100.`);
    if (RELATIVE.includes(r.unit) && !r.basis.trim()) problems.push(`${at}: ${r.unit} needs a calculation basis, e.g. “relative to epoxide groups”.`);
    if ((r.unit === "wt%" || r.unit === "mol%") && Number.isFinite(value) && value > 0) {
      const k = `${r.unit} on basis “${r.basis.trim()}”`;
      totals.set(k, (totals.get(k) ?? 0) + value);
    }
  });
  totals.forEach((total, k) => { if (total > 100 + 1e-9) problems.push(`${k} sums to ${total}, above 100.`); });
  return problems;
}

const toRows = (components: Component[]): Row[] =>
  components.map(c => ({ name: c.name, role: c.role, amount: String(c.amount), unit: c.unit, basis: c.basis ?? "" }));
const toComponents = (rows: Row[]) => rows.map(r => {
  const c: Record<string, unknown> = { name: r.name.trim(), role: r.role, amount: Number(r.amount.trim()), unit: r.unit };
  if (RELATIVE.includes(r.unit)) c.basis = r.basis.trim();
  return c;
});

export default function FormulationEditor({ batch, onDirtyChange }: { batch: BatchRef; onDirtyChange: (dirty: boolean) => void }) {
  const [data, setData] = useState<Formulations | null>(null);
  const [kind, setKind] = useState<Kind>("theoretical");
  const [viewing, setViewing] = useState<string>("");          // formulation_id shown read-only; "" = current
  const [draft, setDraft] = useState<Draft | null>(null);
  const [baseline, setBaseline] = useState("");
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = async () => setData(await api<Formulations>(`/v2/batches/${batch.batch_id}/formulations`));
  useEffect(() => { setDraft(null); setViewing(""); setError(""); setNotice(""); load().catch(e => setError(errorMessage(e))); }, [batch.batch_id]);

  const dirty = !!draft && JSON.stringify([draft.rows, draft.note]) !== baseline;
  useEffect(() => { onDirtyChange(dirty); }, [dirty]);
  useEffect(() => () => onDirtyChange(false), []);
  useEffect(() => {
    if (!dirty) return;
    const stay = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", stay);
    return () => window.removeEventListener("beforeunload", stay);
  }, [dirty]);

  const discardOk = () => !dirty || window.confirm("Discard unsaved formulation changes?");
  const chain = data?.[kind];
  const shown = viewing ? chain?.history.find(r => r.formulation_id === viewing) ?? null : chain?.current ?? null;
  const problems = useMemo(() => draft ? validateRows(draft.rows) : [], [draft]);

  function switchKind(next: Kind) {
    if (next === kind || !discardOk()) return;
    setKind(next); setDraft(null); setViewing(""); setAttempted(false); setError(""); setNotice("");
  }
  function startDraft() {
    if (!chain) return;
    const current = chain.current;
    // A correction starts from this kind's own current revision; a first entry starts empty.
    const rows = current ? toRows(current.components) : [blankRow()];
    setDraft({ kind, parentId: current?.formulation_id ?? null, rows, note: "" });
    setBaseline(JSON.stringify([rows, ""])); setAttempted(false); setViewing(""); setError(""); setNotice("");
  }
  function cancel() { if (discardOk()) { setDraft(null); setAttempted(false); setError(""); } }
  const setRow = (i: number, patch: Partial<Row>) => setDraft(d => d && { ...d, rows: d.rows.map((r, j) => j === i ? { ...r, ...patch } : r) });
  async function save() {
    if (!draft) return;
    setAttempted(true); setError(""); setNotice("");
    if (problems.length) return;
    setBusy(true);
    try {
      const saved = await api<Revision>(`/v2/batches/${batch.batch_id}/formulations`, "POST",
        { kind: draft.kind, components: toComponents(draft.rows), parent_id: draft.parentId, note: draft.note.trim() });
      setDraft(null); setAttempted(false); await load();
      setNotice(`Saved ${draft.kind} revision ${saved.revision}.`);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }

  const count = (k: Kind) => data?.[k].history.length ?? 0;
  return <section className="card formulation" aria-labelledby="formulation-heading">
    <div className="card-head"><h2 id="formulation-heading">{batch.material} › {batch.label}</h2>
      <span className="tag">Saved revisions are immutable</span></div>
    <p className="muted">Synthesised {batch.synthesis_date ?? "date not recorded"}. Theoretical (planned) and actual (as weighed or dispensed) formulations are recorded separately. Amounts are stored exactly as entered; nothing is converted or copied between them.</p>
    <div className="formulation-tabs" role="tablist" aria-label="Formulation kind">
      {(["theoretical", "actual"] as Kind[]).map(k => <button key={k} role="tab" id={`tab-${k}`} aria-controls="formulation-panel"
        aria-selected={kind === k} className={"studio-tool" + (kind === k ? " active" : "")} onClick={() => switchKind(k)}>
        {KIND_LABEL[k]} <span className="mb-count">{count(k)}</span></button>)}
    </div>
    <div role="tabpanel" id="formulation-panel" aria-labelledby={`tab-${kind}`}>
      {!data ? <p className="muted">Loading…</p> : draft ? <div className="formulation-editor">
        <h3 className="small-heading">{draft.parentId ? `Correction: new ${kind} revision ${(chain?.current?.revision ?? 0) + 1}` : `First ${kind} revision`}</h3>
        {kind === "actual" && <p className="hint">Enter the quantities actually used. Theoretical values are never copied into this table.</p>}
        <div className="formulation-scroll"><table className="formulation-table">
          <thead><tr><th>Chemical name</th><th>Role</th><th>Quantity</th><th>Unit</th><th>Calculation basis</th><th><span className="sr-only">Remove</span></th></tr></thead>
          <tbody>{draft.rows.map((r, i) => <tr key={i}>
            <td><input aria-label={`Row ${i + 1} chemical name`} value={r.name} maxLength={200} onChange={e => setRow(i, { name: e.target.value })} /></td>
            <td><select aria-label={`Row ${i + 1} role`} value={r.role} onChange={e => setRow(i, { role: e.target.value })}>
              <option value="">Choose role</option>{ROLES.map(x => <option key={x}>{x}</option>)}</select></td>
            <td><input aria-label={`Row ${i + 1} quantity`} inputMode="decimal" value={r.amount} onChange={e => setRow(i, { amount: e.target.value })} /></td>
            <td><select aria-label={`Row ${i + 1} unit`} value={r.unit} onChange={e => setRow(i, { unit: e.target.value, basis: RELATIVE.includes(e.target.value) ? r.basis : "" })}>
              <option value="">Choose unit</option>
              <optgroup label="Absolute">{ABSOLUTE.map(x => <option key={x}>{x}</option>)}</optgroup>
              <optgroup label="Relative (basis required)">{RELATIVE.map(x => <option key={x}>{x}</option>)}</optgroup></select></td>
            <td><input aria-label={`Row ${i + 1} calculation basis`} value={r.basis} maxLength={300} disabled={!RELATIVE.includes(r.unit)}
              placeholder={RELATIVE.includes(r.unit) ? "e.g. relative to epoxide groups" : "not applicable"} onChange={e => setRow(i, { basis: e.target.value })} /></td>
            <td><button className="subtle" aria-label={`Remove row ${i + 1}`} disabled={busy}
              onClick={() => setDraft(d => d && { ...d, rows: d.rows.filter((_, j) => j !== i) })}>Remove</button></td>
          </tr>)}</tbody></table></div>
        <button className="subtle" disabled={busy || draft.rows.length >= 50} onClick={() => setDraft(d => d && { ...d, rows: [...d.rows, blankRow()] })}>+ Add component</button>
        <label className="field">{draft.parentId ? "Reason for correction" : "Revision note"} (optional)
          <input value={draft.note} maxLength={4000} onChange={e => setDraft(d => d && { ...d, note: e.target.value })} /></label>
        {attempted && problems.length > 0 && <div className="error" role="alert"><strong>Not saved. Fix the following:</strong>
          <ul>{problems.map(p => <li key={p}>{p}</li>)}</ul></div>}
        <div className="controls">
          <button className="primary" disabled={busy} onClick={save}>Save {kind} revision {(chain?.current?.revision ?? 0) + 1}</button>
          <button className="subtle" disabled={busy} onClick={cancel}>Cancel</button>
          {dirty && <span className="warn-text" role="status">Unsaved changes</span>}
        </div>
      </div> : <>
        {shown ? <>
          <p className="hint">{viewing && viewing !== chain?.current?.formulation_id ? "Earlier revision (read-only)" : "Current revision"} {shown.revision} · saved {new Date(shown.created_at).toLocaleString()}{shown.note && <> · “{shown.note}”</>}</p>
          <div className="formulation-scroll"><table className="formulation-table saved" aria-label={`${KIND_LABEL[kind]} revision ${shown.revision}`}>
            <thead><tr><th>Chemical name</th><th>Role</th><th>Quantity</th><th>Unit</th><th>Calculation basis</th></tr></thead>
            <tbody>{shown.components.map(c => <tr key={c.name}><td>{c.name}</td><td>{c.role}</td><td className="num">{c.amount}</td><td>{c.unit}</td><td>{c.basis ?? "—"}</td></tr>)}</tbody>
          </table></div>
        </> : <p className="muted">{kind === "actual"
          ? "No actual formulation recorded. Enter the quantities actually used; theoretical values are not copied."
          : "No theoretical formulation recorded yet."}</p>}
        <div className="controls">
          <button className="primary" onClick={startDraft}>{chain?.current ? "Correct as new revision" : `Enter ${kind} formulation`}</button>
          {viewing && <button className="subtle" onClick={() => setViewing("")}>Show current revision</button>}
        </div>
        {chain && chain.history.length > 0 && <details className="formulation-history" open>
          <summary>Revision history ({chain.history.length})</summary>
          <ol reversed>{[...chain.history].reverse().map(r => <li key={r.formulation_id}>
            <button className={"mb-sample" + (shown?.formulation_id === r.formulation_id ? " active" : "")}
              aria-current={shown?.formulation_id === r.formulation_id ? "true" : undefined}
              onClick={() => setViewing(r.formulation_id === chain.current?.formulation_id ? "" : r.formulation_id)}>
              Revision {r.revision} · {new Date(r.created_at).toLocaleString()} · {r.components.length} component{r.components.length === 1 ? "" : "s"}{r.note ? ` · ${r.note}` : ""}</button></li>)}</ol>
        </details>}
      </>}
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="ok-text" role="status">{notice}</p>}
    </div>
  </section>;
}
