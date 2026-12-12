import { useEffect, useState } from "react";
import BackupRestore from "./BackupRestore";
import NumericWorkspace, { type Item, type WorkspaceContext } from "./NumericWorkspace";
import { api, errorMessage } from "./api";

/** Structural Alpha M1 shell: the Studio's Quick Analysis and Research Workspace entrances, each opening
 * the same NumericWorkspace. Only the alpha-allowlisted server routes are called; unsupported methods
 * are not shown here and are not registered on the alpha server. */
type Mode = "Quick Analysis" | "Research Workspace";

export default function AlphaApp() {
  const [mode, setMode] = useState<Mode>("Quick Analysis");
  const [quickOpen, setQuickOpen] = useState(false);
  const [projects, setProjects] = useState<Item[]>([]);
  const [projectId, setProjectId] = useState("");
  const [samples, setSamples] = useState<Item[]>([]);
  const [sampleId, setSampleId] = useState("");
  const [researchOpen, setResearchOpen] = useState(false);
  const [error, setError] = useState("");
  const refresh = () => api<Item[]>("/projects").then(setProjects).catch(e => setError(errorMessage(e)));
  useEffect(() => { refresh(); }, [mode]);
  useEffect(() => {
    setSamples([]); setSampleId(""); setResearchOpen(false);
    if (projectId) api<Item[]>(`/projects/${projectId}/samples`).then(setSamples).catch(e => setError(errorMessage(e)));
  }, [projectId]);
  async function create(kind: "project" | "sample") {
    const name = window.prompt(kind === "project" ? "Project name" : "Sample name"); if (!name?.trim()) return;
    try {
      if (kind === "project") { const made = await api<{ id: string }>("/projects", "POST", { name }); await refresh(); setProjectId(made.id); }
      else { const made = await api<{ id: string }>(`/projects/${projectId}/samples`, "POST", { name });
        setSamples(await api<Item[]>(`/projects/${projectId}/samples`)); setSampleId(made.id); }
    } catch (e) { setError(errorMessage(e)); }
  }
  const sample = samples.find(s => s.id === sampleId);
  const researchContext: WorkspaceContext | null = sample ? { entry: "research", projectId, sampleId, sampleName: sample.name } : null;
  return <div className="app studio-app" id="vitrifit-studio" data-workspace={mode} data-profile="structural-alpha-m1">
    <header className="topbar studio-topbar">
      <div className="brand"><span className="brand-icon" aria-hidden="true">V</span>
        <div className="studio-brand-name"><small>VITRIFIT</small><strong>Studio</strong></div></div>
      <nav className="studio-modes" aria-label="Workspace">
        {(["Quick Analysis", "Research Workspace"] as const).map(m => <button key={m} className={mode === m ? "active" : ""}
          data-workspace-entry={m} aria-current={mode === m ? "page" : undefined} onClick={() => setMode(m)}>{m}</button>)}
      </nav>
      <div className="head-note"><span className="dot" /> Structural Alpha · disposable library</div>
    </header>
    <div className={"shell studio-shell " + (mode === "Research Workspace" ? "with-explorer" : "without-explorer")}>
      {mode === "Research Workspace" && <aside className="sidebar studio-explorer" id="data-explorer" aria-label="Data Explorer">
        <p className="section-label">PROJECT EXPLORER</p>
        <label className="field">Project<select aria-label="Project" value={projectId} onChange={e => setProjectId(e.target.value)}>
          <option value="">Choose project</option>{projects.map(p => <option value={p.id} key={p.id}>{p.name}</option>)}</select></label>
        <button className="subtle" onClick={() => create("project")}>+ Create project</button>
        <label className="field">Sample<select aria-label="Sample" value={sampleId} disabled={!projectId} onChange={e => { setSampleId(e.target.value); setResearchOpen(false); }}>
          <option value="">Choose sample</option>{samples.map(s => <option value={s.id} key={s.id}>{s.name}</option>)}</select></label>
        <button className="subtle" disabled={!projectId} onClick={() => create("sample")}>+ Create sample</button>
        <a className="studio-backup" href="/api/backup" download>Download library backup</a>
      </aside>}
      <main className="main studio-main">
        <p className="eyebrow">{mode.toUpperCase()}</p>
        <h1>{mode === "Quick Analysis" ? (quickOpen ? "Numeric data" : "Quick Analysis") : sample ? sample.name : "Research Workspace"}</h1>
        {error && <div className="error"><strong>Action failed:</strong> {error}<button onClick={() => setError("")}>×</button></div>}
        {mode === "Quick Analysis" && !quickOpen && <section className="card studio-entry">
          <div className="card-head"><h2>Choose a tool</h2></div>
          <p className="muted">Structural Alpha M1: generic numeric data only. Scientific analysis methods are not enabled in this build.</p>
          <div className="studio-techniques">
            <button className="studio-technique" aria-label="Numeric data" onClick={() => setQuickOpen(true)}>
              <strong>Numeric data</strong><span>Enter, plot and export an X/Y1/Y2 table without a project</span><small>Open tool →</small></button>
          </div>
        </section>}
        {mode === "Quick Analysis" && quickOpen && <NumericWorkspace context={{ entry: "quick" }} />}
        {mode === "Research Workspace" && !researchContext && <section className="card"><h2>Start here</h2>
          <p className="muted">Choose or create a project and sample in the explorer, then add or open numeric data.</p></section>}
        {mode === "Research Workspace" && researchContext && !researchOpen && <section className="card overview-sample">
          <div className="card-head"><h2>{sample!.name}</h2><button className="primary" onClick={() => setResearchOpen(true)}>Open numeric data</button></div>
          <p className="muted">Saved numeric datasets for this sample open in the same workspace used by Quick Analysis.</p>
        </section>}
        {mode === "Research Workspace" && researchContext && researchOpen && <NumericWorkspace key={sampleId} context={researchContext} />}
        {mode === "Research Workspace" && <section className="card"><h2>Backup</h2><BackupRestore /></section>}
      </main>
    </div>
  </div>;
}
