import { useState } from "react";

// CL-56: restore a verified backup into a NEW library folder (API: POST /api/v2/backup/restore).
// The active library is never written: the server refuses it and any non-empty folder (409).
type Verified = { status: string; format: string; raw_blob_count: number; database_integrity: string; numeric_dataset_count?: number; studio_project_count?: number };
type Restored = Verified & { target_dir: string };

const files = (n: number) => `${n} original file${n === 1 ? "" : "s"}`;
const studio = (n?: number) => n ? `${n} saved DMA & Tensile project version${n === 1 ? "" : "s"}` : "";
const ABSOLUTE = /^(\/|[A-Za-z]:[\\/]|\\\\)/;

async function post<T>(url: string, body: FormData, action: "verify" | "restore"): Promise<T> {
  const response = await fetch("/api/v2" + url, { method: "POST", body });
  const data = await response.json().catch(() => null);
  if (response.ok) return data as T;
  const detail = typeof data?.detail === "string" ? data.detail : `HTTP ${response.status}`;
  if (action === "verify") throw new Error(`Verification failed: this archive cannot be restored. (${detail})`);
  const lead = response.status === 409 ? "Not restored: this folder is the active library or is not empty. Choose a new, empty folder."
    : response.status === 413 ? "Not restored: the archive exceeds the 512 MiB limit."
    : response.status === 422 ? "Not restored: the archive or destination failed validation."
    : "Request failed.";
  throw new Error(`${lead} (${detail})`);
}

export default function BackupRestore() {
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<Verified | null>(null);
  const [target, setTarget] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [restored, setRestored] = useState<Restored | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const path = target.trim();
  const pathProblem = path && !ABSOLUTE.test(path) ? "Enter a full folder path, for example C:\\Users\\you\\VitriFit-restored or /home/you/vitrifit-restored." : "";

  async function run(task: () => Promise<void>) {
    setBusy(true); setError("");
    try { await task(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  }
  function chooseFile(f: File | null) { setFile(f); setReport(null); setConfirmed(false); setRestored(null); setError(""); }
  function verify() {
    if (!file) return;
    return run(async () => {
      const body = new FormData(); body.append("file", file);
      setReport(null);
      setReport(await post<Verified>("/backup/verify", body, "verify"));
    });
  }
  function restore() {
    if (!file || !report || !confirmed || !path || pathProblem) return;
    return run(async () => {
      const body = new FormData(); body.append("file", file); body.append("target_dir", path);
      setRestored(await post<Restored>("/backup/restore", body, "restore"));
      setConfirmed(false);
    });
  }

  return <section className="card" aria-labelledby="restore-heading">
    <div className="card-head"><h2 id="restore-heading">Restore a backup into a new library</h2><span className="tag">Active library is never changed</span></div>
    <p className="muted">The backup is checked first. If it is complete, its database and original files are copied unchanged into a new, empty folder. The library you are using now is not modified.</p>

    <h3 className="small-heading">1. Select and verify the backup</h3>
    <div className="controls">
      <label className="field">Backup ZIP<input type="file" accept=".zip,application/zip" aria-label="Backup ZIP to restore"
        disabled={busy} onChange={e => chooseFile(e.target.files?.[0] || null)} /></label>
      <button className="subtle" disabled={!file || busy} onClick={verify}>Verify backup</button>
    </div>
    {report && <p className="ok-text" role="status" id="restore-verified">Verified: {report.format} · {files(report.raw_blob_count)}{report.numeric_dataset_count ? ` · ${report.numeric_dataset_count} saved numeric dataset(s)` : ""}{report.studio_project_count ? ` · ${studio(report.studio_project_count)}` : ""} · database integrity {report.database_integrity}. Nothing has been restored yet.</p>}

    <h3 className="small-heading">2. Choose a new destination folder</h3>
    <label className="field">Destination folder (full path; must not exist yet, or be empty)
      <input type="text" aria-label="Destination folder" value={target} disabled={busy || !report} spellCheck={false}
        placeholder="C:\Users\you\Documents\VitriFit-restored"
        onChange={e => { setTarget(e.target.value); setConfirmed(false); setRestored(null); setError(""); }} /></label>
    {pathProblem && <p className="warn-text">{pathProblem}</p>}

    <h3 className="small-heading">3. Confirm and restore</h3>
    <label className="figure-check" style={{ maxWidth: "none" }}><input type="checkbox" checked={confirmed} disabled={busy || !report || !path || !!pathProblem}
      onChange={e => setConfirmed(e.target.checked)} />
      <span>I understand a new library will be created at <code>{path || "(choose a folder)"}</code>, and that the active library is left unchanged.</span></label>
    <div className="controls">
      <button className="primary" disabled={busy || !report || !confirmed || !path || !!pathProblem} onClick={restore}>Restore into new library</button>
    </div>

    {error && <p className="error" role="alert">{error}</p>}
    {restored && <div role="status" id="restore-done">
      <p className="ok-text">Restored and verified: {files(restored.raw_blob_count)}{restored.numeric_dataset_count ? ` (${restored.numeric_dataset_count} saved numeric dataset(s))` : ""}{restored.studio_project_count ? `, ${studio(restored.studio_project_count)}` : ""} and the database were written to <code>{restored.target_dir}</code>. The library open now is unchanged.</p>
      <p><strong>To open the restored library</strong></p>
      <ol className="muted">
        <li>Close VitriFit.</li>
        <li>Desktop app: start <code>VitriFit2Desktop.exe --data-dir "{restored.target_dir}"</code> (for example by adding <code>--data-dir "…"</code> to a copy of the shortcut's Target). Starting VitriFit normally opens your usual library again.</li>
        <li>Running from source: start the server with <code>VITRIFIT2_DATA_DIR</code> set to <code>{restored.target_dir}</code>.</li>
      </ol>
    </div>}
  </section>;
}
