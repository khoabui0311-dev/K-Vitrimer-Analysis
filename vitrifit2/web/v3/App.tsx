import {useCallback, useEffect, useRef, useState} from "react";
import {propose} from "./propose.ts";
import {kineticsCurrent, newDoc, setReasons, summary, type Analysis, type Doc, type FigureSettings, type Sheet} from "./model.ts";
import {base64, choosePlace, download, dropUnsaved, forgetFile, keepUnsaved, pickAnalysis, post, postJson, recentFiles, rememberFile, unsavedWork, writeTo, type Handle, type Recent, type Unsaved} from "./files.ts";
import DataStep from "./DataStep.tsx";
import FitStep from "./FitStep.tsx";
import KineticsStep from "./KineticsStep.tsx";
import FigureStep from "./FigureStep.tsx";

const TABS = ["Data", "Fit", "Kinetics", "Figure"] as const;
type Tab = typeof TABS[number];
export type Step = {doc: Doc; setAnalysis: (f: (a: Analysis) => Analysis) => void; setFigure: (patch: Partial<FigureSettings> | null) => void; go: (t: Tab) => void; fail: (e: unknown) => void};
type Info = {version: string; suffix: string; fonts: string[]; limits: {curves: number}; reasons: Record<string, string>};
const text = (e: unknown) => e instanceof Error ? e.message : String(e);
const when = (iso: string) => new Date(iso).toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"});

export default function App() {
  const [info, setInfo] = useState<Info | null>(null), [doc, setDoc] = useState<Doc | null>(null), [saved, setSaved] = useState<Doc | null>(null), [name, setName] = useState(""), [tab, setTab] = useState<Tab>("Data");
  const [grids, setGrids] = useState<Record<string, Sheet[]>>({}), [notes, setNotes] = useState<string[]>([]), [error, setError] = useState(""), [busy, setBusy] = useState(""), [over, setOver] = useState(false);
  const [unsaved, setUnsaved] = useState<Unsaved[]>([]), [recent, setRecent] = useState<Recent[]>([]), [pasting, setPasting] = useState<string | null>(null);
  const handle = useRef<Handle | null>(null), dataInput = useRef<HTMLInputElement>(null), openInput = useRef<HTMLInputElement>(null), dialog = useRef<HTMLDialogElement>(null), live = useRef(doc);
  live.current = doc;
  const suffix = info?.suffix ?? ".vitrifit", dirty = doc !== null && doc !== saved && doc.analysis.curves.length > 0;
  const fail = useCallback((e: unknown) => setError(text(e)), []);
  const start = useCallback(() => { unsavedWork().then(setUnsaved, () => {}); recentFiles().then(setRecent, () => {}); }, []);
  useEffect(() => { fetch("/api/info").then(r => r.json()).then((i: Info) => { setReasons(i.reasons); setInfo(i); }).catch(() => setError("VitriFit does not answer. Start it again.")); start(); }, []);
  useEffect(() => { if (pasting !== null) dialog.current?.showModal(); else dialog.current?.close(); }, [pasting !== null]);
  useEffect(() => { document.title = doc ? `${dirty ? "• " : ""}${name} · VitriFit` : "VitriFit 3"; }, [doc, name, dirty]);
  // Unsaved work is copied into this browser, so a closed tab or a crash does not lose it.
  useEffect(() => { if (!dirty || !doc) return; const t = setTimeout(() => keepUnsaved(doc, name).catch(() => {}), 800); return () => clearTimeout(t); }, [doc, name, dirty]);
  useEffect(() => { const ask = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); }; window.addEventListener("beforeunload", ask); return () => window.removeEventListener("beforeunload", ask); }, [dirty]);

  const setAnalysis = useCallback((f: (a: Analysis) => Analysis) => setDoc(d => {
    if (!d) return d;
    const analysis = f(d.analysis);
    if (analysis === d.analysis) return d;
    const used = new Set([...analysis.curves.map(c => c.pick.source)]);
    return {...d, analysis, sources: Object.fromEntries(Object.entries(d.sources).filter(([sha]) => used.has(sha)))};
  }), []);
  const setFigure = useCallback((patch: Partial<FigureSettings> | null) => setDoc(d => d && {...d, figure: patch ? {...d.figure, ...patch} : {plot: d.figure.plot}}), []);

  const addFiles = async (files: File[]) => {
    if (!files.length) return;
    const analysisFile = files.find(f => f.name.toLowerCase().endsWith(suffix));
    if (analysisFile) { if (files.length > 1) setError("Open an analysis file on its own."); else await openFile(analysisFile, null); return; }
    setError(""); setBusy("Reading files…");
    const found: string[] = [], base = live.current ?? newDoc(), curves = [...base.analysis.curves], sources = {...base.sources}, read: Record<string, Sheet[]> = {};
    for (const file of files) try {
      const source = {name: file.name, base64: await base64(file)}, r = await postJson<{name: string; sha256: string; sheets: Sheet[]}>("read", source);
      if (sources[r.sha256]) { found.push(`${file.name} is already in this analysis${sources[r.sha256].name === file.name ? "" : ` as ${sources[r.sha256].name}`}. It was not added again.`); continue; }
      const p = propose(r, "Series 1");
      found.push(...p.notes);
      if (!p.curves.length) continue;
      if (curves.length + p.curves.length > (info?.limits.curves ?? 80)) { found.push(`${file.name} was not added: an analysis holds up to ${info?.limits.curves ?? 80} curves.`); continue; }
      sources[r.sha256] = source; read[r.sha256] = r.sheets; curves.push(...p.curves);
    } catch (e) { found.push(`${file.name}: ${text(e)}`); }
    setBusy(""); setNotes(found);
    if (curves.length === base.analysis.curves.length) { if (!live.current) setError(found.join(" ") || "No relaxation curve was found."); return; }
    if (!live.current) { setName(`${curves[0].series.trim() || "Untitled"} relaxation${suffix}`); setSaved(null); handle.current = null; }
    setGrids(g => ({...g, ...read})); setDoc({...base, sources, analysis: {...base.analysis, curves}}); setTab("Data");
  };
  const paste = async () => {
    const t = pasting ?? ""; setPasting(null);
    if (t.trim()) await addFiles([new File([t], `Pasted ${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.txt`)]);
  };
  const show = async (d: Doc, title: string, h: Handle | null, isSaved: boolean, extra: string[]) => {
    const read: Record<string, Sheet[]> = {};
    for (const [sha, s] of Object.entries(d.sources)) read[sha] = (await postJson<{sheets: Sheet[]}>("read", s)).sheets;
    setGrids(read); setDoc(d); setSaved(isSaved ? d : null); setName(title); handle.current = h; setNotes(extra); setError("");
    setTab(d.analysis.curves.some(c => !c.confirmed) ? "Data" : kineticsCurrent(d.analysis) ? "Kinetics" : "Fit");
  };
  const mayLeave = () => !dirty || window.confirm("This analysis has unsaved changes. Leave it without saving?");
  const openFile = async (file: File, h: Handle | null) => {
    if (!mayLeave()) return;
    setBusy("Opening…");
    try {
      const {kind, sources, analysis, figure, notes: said} = await (await post("open", file)).json(), d: Doc = {kind, sources, analysis, figure};
      await show(d, file.name, h, true, said);
      if (h) await rememberFile({name: file.name, result: summary(analysis), at: new Date().toISOString(), handle: h}).catch(() => {});
      if (dirty) await dropUnsaved().catch(() => {});
    } catch (e) { fail(e); } finally { setBusy(""); }
  };
  const open = async () => {
    try { const h = await pickAnalysis(suffix); if (h === undefined) openInput.current?.click(); else if (h) await openFile(await h.getFile(), h); } catch (e) { fail(e); }
  };
  const openRecent = async (r: Recent) => {
    try {
      if (r.handle.requestPermission && await r.handle.requestPermission({mode: "readwrite"}) !== "granted") return;
      await openFile(await r.handle.getFile(), r.handle);
    } catch { setError(`${r.name} is no longer at its place. Use Open analysis file.`); await forgetFile(r.name).catch(() => {}); start(); }
  };
  const save = async (elsewhere = false) => {
    const d = live.current;
    if (!d || busy) return;
    setError("");
    try {
      const place = !elsewhere && handle.current ? handle.current : await choosePlace(name, suffix);
      if (!place) return;
      setBusy("Saving…");
      const blob = await (await post("save", d)).blob();
      if (place === "download") download(blob, name);
      else {
        await writeTo(place, blob); handle.current = place; setName(place.name);
        await rememberFile({name: place.name, result: summary(d.analysis), at: new Date().toISOString(), handle: place}).catch(() => {});
      }
      setSaved(d); if (live.current === d) await dropUnsaved().catch(() => {});
    } catch (e) { fail(new Error(`The analysis was not saved. ${text(e)}`)); } finally { setBusy(""); }
  };
  const close = () => {
    if (!mayLeave()) return;
    dropUnsaved().catch(() => {}).then(start);
    setDoc(null); setSaved(null); setNotes([]); setError(""); handle.current = null;
  };
  const keys = useRef(save); keys.current = save;
  useEffect(() => { const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); (document.activeElement as HTMLElement | null)?.blur(); setTimeout(() => keys.current(e.shiftKey)); } };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);

  const step: Step | null = doc && {doc, setAnalysis, setFigure, go: setTab, fail};
  return <div className={over ? "app over" : "app"} onDragOver={e => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }} onDragLeave={e => { if (!e.relatedTarget) setOver(false); }}
    onDrop={e => { e.preventDefault(); setOver(false); addFiles(Array.from(e.dataTransfer.files)); }}>
    <header className="bar"><button className="brand" onClick={close} disabled={!doc} title={doc ? "Close this analysis and go to the start screen" : undefined}>VitriFit</button>
      {doc && <div className="file"><b>{name}</b><span role="status">{busy || (dirty ? (saved ? "Unsaved changes" : "Not saved yet") : "Saved")}</span></div>}
      {doc && <div className="actions"><button onClick={open}>Open</button>{handle.current && <button onClick={() => save(true)}>Save as</button>}<button className="light" onClick={() => save()}>Save analysis</button></div>}</header>
    {doc && <nav aria-label="Steps">{TABS.map(t => <button key={t} aria-current={t === tab ? "step" : undefined} onClick={() => setTab(t)}>{t}</button>)}</nav>}
    {error && <div className="alert" role="alert"><span>{error}</span><button className="link" onClick={() => setError("")}>Close</button></div>}
    {tab !== "Data" && doc && notes.length > 0 && <div className="alert note" role="status"><span>{notes.join(" ")}</span><button className="link" onClick={() => setNotes([])}>Close</button></div>}
    {!step && <main className="start"><h1>Start an analysis</h1><p>Drop your data here, or open an analysis you saved before.</p>
      <div className="drop"><div><h2>Drop CSV, TXT or Excel files</h2><p>One file or a whole temperature series. VitriFit reads the columns, you confirm them.</p></div>
        <div className="actions"><button className="primary" disabled={Boolean(busy)} onClick={() => dataInput.current?.click()}>{busy || "Choose data files"}</button><button onClick={() => setPasting("")}>Paste data</button></div></div>
      <p className="scope">This version analyses stress relaxation. DSC, TGA, FTIR, rheology, DMA and tensile stay in VitriFit 2.1 until they arrive here.</p>
      {unsaved.length > 0 && <><h2>Unsaved work</h2><table><tbody>{unsaved.map(u => <tr key={u.id}><td><b>{u.name}</b></td><td>{summary(u.doc.analysis)}</td><td>{when(u.at)}</td><td className="actions">
        <button onClick={() => show(u.doc, u.name, null, false, []).then(() => dropUnsaved(u.id)).catch(fail)}>Restore</button><button className="link" onClick={() => dropUnsaved(u.id).then(start)}>Discard</button></td></tr>)}</tbody></table></>}
      <div className="title"><h2>Recent analyses</h2><button onClick={open}>Open analysis file</button></div>
      {recent.length ? <table><thead><tr><th>Analysis file</th><th>Main result</th><th>Last used</th></tr></thead><tbody>{recent.map(r => <tr key={r.name}><td><button className="link" onClick={() => openRecent(r)}>{r.name}</button></td><td>{r.result}</td><td>{when(r.at)}</td></tr>)}</tbody></table>
        : <p>Files that you save or open appear here.</p>}
    </main>}
    {step && tab === "Data" && <DataStep {...step} grids={grids} notes={notes} add={() => dataInput.current?.click()} paste={() => setPasting("")}/>}
    {step && tab === "Fit" && <FitStep {...step}/>}
    {step && tab === "Kinetics" && <KineticsStep {...step}/>}
    {step && tab === "Figure" && <FigureStep {...step} fonts={info?.fonts ?? ["DejaVu Sans"]} name={name}/>}
    <input ref={dataInput} hidden type="file" multiple accept=".csv,.txt,.tsv,.xlsx,.xls" aria-label="Data files" onChange={e => { const f = Array.from(e.target.files ?? []); e.target.value = ""; addFiles(f); }}/>
    <input ref={openInput} hidden type="file" accept={suffix} aria-label="Analysis file" onChange={e => { const f = e.target.files?.[0]; e.target.value = ""; if (f) openFile(f, null); }}/>
    <dialog ref={dialog} aria-labelledby="paste-title" onClose={() => setPasting(null)}><h2 id="paste-title">Paste data</h2><p>Copy the cells with their column names from Excel or Origin and paste them here.</p>
      <textarea aria-label="Pasted data" rows={12} value={pasting ?? ""} onChange={e => setPasting(e.target.value)}/><div className="actions"><button onClick={() => setPasting(null)}>Cancel</button><button className="primary" disabled={!pasting?.trim()} onClick={paste}>Use this data</button></div></dialog>
    <footer>VitriFit {info?.version ?? "3"} · alpha, calculations by the 2.1 engine</footer>
  </div>;
}
