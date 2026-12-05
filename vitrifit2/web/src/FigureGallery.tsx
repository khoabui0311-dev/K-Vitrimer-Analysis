import { useState } from "react";

// CL-69: saved-figure gallery. Context (project, samples) is read from the saved figure's pinned source
// analyses; thumbnails are the existing inline SVG export of the saved figure. Nothing here writes data.
export type SavedFigure = { id: string; name: string; run_ids?: string[]; created_at?: string; plot_type?: string };
type Run = { id: string; project_name: string; sample_name: string };
export const PLOT_LABEL: Record<string, string> = { curves: "Relaxation curves", relaxation: "Relaxation curves",
  kinetics: "Arrhenius / VFT kinetics", eyring: "Eyring kinetics", van_t_hoff: "Empirical Van 't Hoff", fixed_temperature: "τ at measured temperature" };

export function figureContext(runIds: string[], runs: Run[]) {
  const found = runs.filter(r => runIds.includes(r.id));
  return { projects: [...new Set(found.map(r => r.project_name))], samples: [...new Set(found.map(r => r.sample_name))],
    missing: runIds.length - found.length, analyses: runIds.length };
}
export const savedAt = (iso?: string) => iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "time not recorded";

export default function FigureGallery({ figures, runs, activeId, onOpen, onNew }: {
  figures: SavedFigure[]; runs: Run[]; activeId: string; onOpen: (id: string) => void; onNew: () => void;
}) {
  const [project, setProject] = useState("");
  const [broken, setBroken] = useState<string[]>([]);
  const withContext = figures.map(f => ({ ...f, ctx: figureContext(f.run_ids ?? [], runs) })).reverse();   // newest first
  const projects = [...new Set(withContext.flatMap(f => f.ctx.projects))].sort();
  const shown = withContext.filter(f => !project || f.ctx.projects.includes(project));
  return <aside className="figure-gallery" aria-label="Saved figures">
    <div className="figure-gallery-head"><h2>Saved figures <span className="muted">({figures.length})</span></h2>
      <button className="subtle" onClick={onNew}>+ New figure</button></div>
    {projects.length > 1 && <label className="field">Project<select aria-label="Filter saved figures by project" value={project} onChange={e => setProject(e.target.value)}>
      <option value="">All projects</option>{projects.map(p => <option key={p}>{p}</option>)}</select></label>}
    {!figures.length && <p className="muted">No saved figures yet. Use “Send to Figure Studio” on a relaxation plot, or choose data below the preview, then “Save figure”.</p>}
    <ul className="figure-cards">{shown.map(f => <li key={f.id}>
      <button className={"figure-card" + (f.id === activeId ? " active" : "")} aria-current={f.id === activeId ? "true" : undefined}
        aria-label={`Open figure ${f.name}`} onClick={() => onOpen(f.id)}>
        <span className="figure-thumb">{broken.includes(f.id) ? <span className="muted">No thumbnail available</span> :
          <img alt="" loading="lazy" src={`/api/figures/${f.id}/export?fmt=svg&dpi=300&inline=true`}
            onError={() => setBroken(b => [...b, f.id])} />}</span>
        <span className="figure-card-text"><strong>{f.name}</strong>
          <small>{PLOT_LABEL[f.plot_type ?? "curves"] ?? f.plot_type} · {f.ctx.analyses} analys{f.ctx.analyses === 1 ? "is" : "es"}</small>
          <small>{f.ctx.projects.join(", ") || "Project unknown"}{f.ctx.samples.length ? " · " + f.ctx.samples.join(", ") : ""}</small>
          <small>Saved {savedAt(f.created_at)}</small>
          {f.ctx.missing > 0 && <small className="warning-text">{f.ctx.missing} source analys{f.ctx.missing === 1 ? "is" : "es"} not found</small>}</span>
      </button></li>)}</ul>
  </aside>;
}
