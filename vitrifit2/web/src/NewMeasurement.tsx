import { useEffect, useState } from "react";
import { api, errorMessage } from "./api";
import RelaxationImport from "./RelaxationImport";
import type {OlderViewer} from "./techniques";

// CL-67: guided New measurement — technique and method → specimen → file import.
// It only calls the existing create endpoints after an explicit click; nothing is preselected,
// and no specimen, batch or material is inferred from names or files.
type Specimen = { specimen_id: string; label: string; measurements: { technique: string; method: string }[] };
type Choice = { key: string; label: string; detail: string; group: "specimen" | "sample" | "workbook" | "tool";
  technique?: string; method?: string; workbook?: OlderViewer; tab?: "LCE Actuation" };

export const CHOICES: Choice[] = [
  { key: "dma", label: "DMA · temperature ramp", detail: "E′, E″ and tan δ against temperature", group: "specimen", technique: "DMA", method: "temperature_ramp" },
  { key: "dsc", label: "DSC · calorimetry", detail: "Heat flow against temperature", group: "specimen", technique: "DSC", method: "calorimetry" },
  { key: "rheo-amp", label: "Rheology · amplitude sweep", detail: "Linear viscoelastic region", group: "specimen", technique: "Rheology", method: "amplitude_sweep" },
  { key: "rheo-freq", label: "Rheology · frequency sweep", detail: "G′ and G″ against frequency", group: "specimen", technique: "Rheology", method: "frequency_sweep" },
  { key: "tensile", label: "Tensile · tensile test", detail: "Force against displacement", group: "specimen", technique: "Tensile", method: "tensile_test" },
  { key: "relaxation", label: "Stress relaxation runs", detail: "Imported for the sample; link curves to specimens afterwards", group: "sample" },
  { key: "lce", label: "LCE actuation", detail: "Needs a specimen with a DMA / other measurement first", group: "tool", tab: "LCE Actuation" },
  { key: "ftir", label: "FTIR", detail: "Spectra, bands, areas and overlays", group: "workbook", workbook: "FTIR" },
  { key: "tga", label: "TGA", detail: "Mass loss, onset and DTG peaks", group: "workbook", workbook: "TGA" },
];

export default function NewMeasurement({ sample, context, samples, onOpenMeasurement, onRelaxationSaved, onOpenTool, onOpenWorkbook }: {
  sample: { id: string; name: string } | null; context: string; samples: { id: string; name: string }[];
  onOpenMeasurement: (specimenId: string, measurementId: string) => void;
  onRelaxationSaved: () => void; onOpenTool: (tab: "LCE Actuation") => void; onOpenWorkbook: (tool: OlderViewer) => void;
}) {
  const [choice, setChoice] = useState("");
  const [specimens, setSpecimens] = useState<Specimen[] | null>(null);
  const [specimen, setSpecimen] = useState("");          // "" | specimen_id | "new"
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const picked = CHOICES.find(c => c.key === choice);

  useEffect(() => {
    setSpecimens(null); setSpecimen(""); setLabel(""); setError("");
    if (sample) api<{ specimens: Specimen[] }>(`/v2/samples/${sample.id}/profile`).then(p => setSpecimens(p.specimens))
      .catch(e => setError(errorMessage(e)));
  }, [sample?.id]);

  const chosen = specimens?.find(s => s.specimen_id === specimen);
  const nextRun = picked?.technique ? (chosen?.measurements.filter(m => m.technique === picked.technique && m.method === picked.method).length ?? 0) + 1 : 1;
  const labelTaken = specimen === "new" && !!specimens?.some(s => s.label.trim().toLowerCase() === label.trim().toLowerCase());
  const ready = !!sample && !!picked?.technique && (specimen === "new" ? !!label.trim() && !labelTaken : !!chosen);

  async function create() {
    if (!sample || !picked?.technique || !ready) return;
    setBusy(true); setError("");
    try {
      let id = specimen;
      if (specimen === "new") id = (await api<{ id: string }>(`/v2/samples/${sample.id}/specimens`, "POST", { label: label.trim() })).id;
      const m = await api<{ id: string }>(`/v2/specimens/${id}/measurements`, "POST", { technique: picked.technique, method: picked.method, conditions: {} });
      onOpenMeasurement(id, m.id);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }

  return <section className="card new-measurement" aria-label="New measurement">
    <ol className="wizard-steps" aria-label="Steps">
      <li className={picked ? "done" : "current"}>Technique and method</li>
      <li className={picked?.group === "specimen" ? (ready ? "done" : picked ? "current" : "") : ""}>Specimen</li>
      <li className={ready || picked?.group === "sample" || picked?.group === "workbook" ? "current" : ""}>Import file</li>
    </ol>
    <p className="hint" aria-label="Measurement context">Sample: <strong>{sample ? sample.name : "none selected"}</strong>{sample ? ` · ${context}` : ""}</p>

    <fieldset className="wizard-choices"><legend>1 · What did you measure?</legend>
      <div role="radiogroup" aria-label="Technique and method">{CHOICES.map(c =>
        <label key={c.key} className={"wizard-choice" + (choice === c.key ? " active" : "")}>
          <input type="radio" name="new-measurement-technique" checked={choice === c.key} disabled={busy}
            onChange={() => { setChoice(c.key); setError(""); }} />
          <span><strong>{c.label}</strong><small>{c.detail}</small></span></label>)}</div>
    </fieldset>

    {picked && picked.group !== "tool" && !sample && <p className="warning" role="note">
      Choose a sample in the explorer first (or create one with “+ New sample”). Measurements are always saved to a sample you choose.</p>}

    {picked?.group === "specimen" && sample && <fieldset className="wizard-specimen"><legend>2 · Which physical specimen?</legend>
      <p className="hint">Each measurement belongs to one physical piece of {sample.name}. Nothing is chosen for you.</p>
      {specimens === null ? <p className="muted">Loading specimens…</p> : <div role="radiogroup" aria-label="Specimen">
        {specimens.map(s => <label key={s.specimen_id} className={"wizard-choice compact" + (specimen === s.specimen_id ? " active" : "")}>
          <input type="radio" name="new-measurement-specimen" checked={specimen === s.specimen_id} disabled={busy} onChange={() => setSpecimen(s.specimen_id)} />
          <span><strong>{s.label}</strong><small>{s.measurements.length} measurement{s.measurements.length === 1 ? "" : "s"} saved</small></span></label>)}
        <label className={"wizard-choice compact" + (specimen === "new" ? " active" : "")}>
          <input type="radio" name="new-measurement-specimen" checked={specimen === "new"} disabled={busy} onChange={() => setSpecimen("new")} />
          <span><strong>New specimen</strong><small>Create a new physical specimen in {sample.name}</small></span></label>
      </div>}
      {specimen === "new" && <label className="field">New specimen label<input value={label} maxLength={200} disabled={busy}
        placeholder="e.g. bar-3" onChange={e => setLabel(e.target.value)} /></label>}
      {labelTaken && <p className="warning">A specimen with this label already exists in {sample.name}. Choose it above instead.</p>}
    </fieldset>}

    {picked?.group === "specimen" && sample && <div className="wizard-import"><h3>3 · Import the original file</h3>
      {ready ? <p>This creates <strong>{picked.label}</strong>, run {nextRun} on specimen <strong>{specimen === "new" ? label.trim() : chosen!.label}</strong>
        {specimen === "new" ? " (new specimen)" : ""} in {sample.name}, then opens its file import. Measurement conditions can be added there under Advanced.</p>
        : <p className="muted">Choose a specimen to continue.</p>}
      <button className="primary" disabled={busy || !ready} onClick={create}>Create measurement and import file</button>
    </div>}

    {picked?.group === "sample" && sample && <div className="wizard-import"><h3>2 · Import relaxation files</h3>
      <p className="hint">Relaxation runs are saved for the sample. Each curve stays “Unassigned (sample-level)” until you link it to a specimen in Stress relaxation → Prepare Data.</p>
      <RelaxationImport key={sample.id} samples={samples} defaultSampleId={sample.id} onSaved={onRelaxationSaved} />
    </div>}

    {picked?.group === "workbook" && sample && <div className="wizard-import"><h3>2 · Import and analyze in the Workbook</h3>
      <p>This opens the Workbook of <strong>{sample.name}</strong>. Open your file there and check its columns and units. Nothing is saved until you save the result. You choose the specimen then.</p>
      <button className="primary" onClick={() => onOpenWorkbook(picked.workbook!)}>Open {picked.label} in Workbook</button>
    </div>}

    {picked?.group === "tool" && <div className="wizard-import">
      <p className="hint">LCE actuation is project-linked: it reads a specimen with a DMA / other measurement.</p>
      <button className="primary" onClick={() => onOpenTool(picked.tab!)}>Open {picked.label}</button>
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
  </section>;
}
