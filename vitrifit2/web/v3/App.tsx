import {useCallback, useEffect, useRef, useState} from "react";
import {type Doc, type ReadFile, type Sheet, type Source} from "./common.ts";
import {CATALOG, nameOf} from "./catalog.ts";
import {LEGACY, METHODS, type Step} from "./method.ts";
import {base64, choosePlace, download, dropUnsaved, forgetFile, keepUnsaved, pickAnalysis, post, postJson, recentFiles, rememberFile, unsavedWork, writeTo, type Handle, type Recent, type Unsaved} from "./files.ts";

type Info = {version: string; suffix: string; fonts: string[]; methods: Record<string, any>};
type Converted = {doc: Doc; name: string; notes: string[]};
const FONTS = ["DejaVu Sans"], here = CATALOG.filter(m => METHODS[m.kind]), later = CATALOG.filter(m => !METHODS[m.kind]);
const summary = (d: Doc) => METHODS[d.kind]?.summary(d.analysis) ?? "", used = (d: Doc) => METHODS[d.kind].sources(d.analysis);
const text = (e: unknown) => e instanceof Error ? e.message : String(e);
const when = (iso: string) => new Date(iso).toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"});

export default function App() {
  const [info, setInfo] = useState<Info | null>(null), [doc, draw] = useState<Doc | null>(null), [saved, setSaved] = useState<Doc | null>(null), [name, setName] = useState(""), [tab, setTab] = useState("");
  const [grids, setGrids] = useState<Record<string, Sheet[]>>({}), [notes, setNotes] = useState<string[]>([]), [error, setError] = useState(""), [busy, setBusy] = useState(""), [over, setOver] = useState(false);
  const [unsaved, setUnsaved] = useState<Unsaved[]>([]), [recent, setRecent] = useState<Recent[]>([]), [pasting, setPasting] = useState<string | null>(null);
  // `chosen` is the method on screen while no analysis is open. `held` are files that were dropped before a method was chosen.
  const [chosen, setChosen] = useState(""), [held, setHeld] = useState<File[]>([]);
  // Analyses found in one older file, when there is more than one to choose from.
  const [found, setFound] = useState<Converted[]>([]), choice = useRef<HTMLDialogElement>(null);
  const handle = useRef<Handle | null>(null), dataInput = useRef<HTMLInputElement>(null), openInput = useRef<HTMLInputElement>(null), dialog = useRef<HTMLDialogElement>(null);
  // `live` is always the newest document, also between two paintings. `session` changes when another analysis is opened or this one is closed.
  const live = useRef<Doc | null>(null), session = useRef(0);
  const setDoc = useCallback((next: Doc | null | ((d: Doc | null) => Doc | null)) => { live.current = typeof next === "function" ? next(live.current) : next; draw(live.current); }, []);
  const suffix = info?.suffix ?? ".vitrifit", ending = (name: string, all: string[]) => all.some(s => name.toLowerCase().endsWith(s)), dirty = doc !== null && doc !== saved && used(doc).length > 0;
  const fail = useCallback((e: unknown) => setError(text(e)), []);
  const start = useCallback(() => { unsavedWork().then(setUnsaved, () => {}); recentFiles().then(setRecent, () => {}); }, []);
  useEffect(() => { fetch("/api/info").then(r => r.json()).then((i: Info) => { for (const [kind, m] of Object.entries(METHODS)) m.setup?.(i.methods[kind]); setInfo(i); }).catch(() => setError("VitriFit does not answer. Start it again.")); start(); }, []);
  useEffect(() => { if (pasting !== null) dialog.current?.showModal(); else dialog.current?.close(); }, [pasting !== null]);
  useEffect(() => { if (found.length) choice.current?.showModal(); else choice.current?.close(); }, [found]);
  useEffect(() => { document.title = doc ? `${dirty ? "• " : ""}${name} · VitriFit` : "VitriFit 3"; }, [doc, name, dirty]);
  // Unsaved work is copied into this browser, so a closed tab or a crash does not lose it.
  useEffect(() => { if (!dirty || !doc) return; const t = setTimeout(() => keepUnsaved(doc, name).catch(() => {}), 800); return () => clearTimeout(t); }, [doc, name, dirty]);
  useEffect(() => { const ask = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); }; window.addEventListener("beforeunload", ask); return () => window.removeEventListener("beforeunload", ask); }, [dirty]);

  const setAnalysis = useCallback((f: (a: any) => any) => setDoc(d => {
    if (!d) return d;
    const analysis = f(d.analysis);
    if (analysis === d.analysis) return d;
    const kept = new Set(METHODS[d.kind].sources(analysis));
    return {...d, analysis, sources: Object.fromEntries(Object.entries(d.sources).filter(([sha]) => kept.has(sha)))};
  }), []);
  const setFigure = useCallback((patch: any) => setDoc(d => d && {...d, figure: patch ? {...d.figure, ...patch} : d.figure.plot ? {plot: d.figure.plot} : {}}), []);

  const addFiles = async (files: File[], kind = live.current?.kind ?? chosen) => {
    if (!files.length) return;
    const analysisFile = files.find(f => ending(f.name, [suffix, ...LEGACY()]));
    if (analysisFile) { if (files.length > 1) setError("Open an analysis file on its own."); else await openFile(analysisFile, null); return; }
    setError("");
    if (!kind) { setHeld(files); return; }
    setBusy("Reading files…"); setHeld([]); setChosen(kind);
    const method = METHODS[kind], started = session.current, said: string[] = [], ready: {source: Source; r: ReadFile}[] = [];
    for (const file of files) try {
      const source = {name: file.name, base64: await base64(file)};
      ready.push({source, r: await postJson<ReadFile>(method.read ?? "read", source)});
    } catch (e) { said.push(`${file.name}: ${text(e)}`); }
    setBusy("");
    if (session.current !== started || live.current && live.current.kind !== kind) {
      const names = files.map(f => f.name).join(", "), late = `${names} ${files.length > 1 ? "were" : "was"} not added, because another analysis was opened or this one was closed while the data was read.`;
      if (live.current) setNotes(n => [...n, late]); else setError(late);
      return;
    }
    // Reading takes a while, so the data goes into the analysis as it is now, with everything that was typed meanwhile.
    const base: Doc = live.current ?? {kind, sources: {}, analysis: method.newAnalysis(), figure: {}}, sources: Record<string, Source> = {...base.sources}, read: Record<string, Sheet[]> = {};
    let analysis = base.analysis;
    for (const {source, r} of ready) try {
      if (sources[r.sha256]) { said.push(`${source.name} is already in this analysis${sources[r.sha256].name === source.name ? "" : ` as ${sources[r.sha256].name}`}. It was not added again.`); continue; }
      const added = method.add(r, analysis);
      said.push(...added.notes);
      if (added.analysis === analysis) continue;
      analysis = added.analysis; sources[r.sha256] = source; read[r.sha256] = r.sheets;
    } catch (e) { said.push(`${source.name}: ${text(e)}`); }
    setNotes(said);
    if (analysis === base.analysis) { if (!live.current) setError(said.join(" ") || `No ${nameOf(kind)} data was found.`); return; }
    if (!live.current) { setName(method.fileName(analysis).replace(/[\\/:*?"<>|\s]+/g, c => /^\s+$/.test(c) ? " " : "-") + suffix); setSaved(null); handle.current = null; }
    setGrids(g => ({...g, ...read})); setDoc({...base, sources, analysis}); setTab(method.steps[0].name);
  };
  const paste = async () => {
    const t = pasting ?? ""; setPasting(null);
    if (t.trim()) await addFiles([new File([t], `Pasted ${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.txt`)]);
  };
  const show = async (d: Doc, title: string, h: Handle | null, isSaved: boolean, extra: string[], before = live.current) => {
    const read: Record<string, Sheet[]> = {};
    for (const [sha, s] of Object.entries(d.sources)) read[sha] = (await postJson<ReadFile>(METHODS[d.kind].read ?? "read", s)).sheets;
    // What was typed while the file was read is not thrown away without a question.
    if (live.current && live.current !== before && !window.confirm("This analysis changed while the file was opened. Leave it without saving the changes?")) return false;
    session.current++; setGrids(read); setDoc(d); setSaved(isSaved ? d : null); setName(title); handle.current = h; setNotes(extra); setError("");
    setTab(METHODS[d.kind].openAt(d.analysis)); setChosen(""); setHeld([]);
    return true;
  };
  const mayLeave = () => !dirty || window.confirm("This analysis has unsaved changes. Leave it without saving?");
  const openFile = async (file: File, h: Handle | null) => {
    if (!mayLeave()) return;
    const before = live.current;
    setBusy("Opening…");
    try {
      if (ending(file.name, LEGACY())) {
        const all: Converted[] = [], said: string[] = [];
        for (const [kind, m] of Object.entries(METHODS)) if (ending(file.name, m.legacy ?? [])) {
          const r: {doc: Doc | null; notes: string[]} = await (await post(kind + "/legacy", file)).json();
          if (r.doc) all.push({doc: r.doc, notes: r.notes, name: file.name.replace(/\.[^.]+$/, "") + suffix}); else said.push(...r.notes);
        }
        if (!all.length) throw new Error(said.join(" ") || `${file.name} holds no analysis that this version can open.`);
        if (all.length > 1) setFound(all); else await show(all[0].doc, all[0].name, null, false, all[0].notes, before);
        return;
      }
      const {kind, sources, analysis, figure, notes: said} = await (await post("open", file)).json(), d: Doc = {kind, sources, analysis, figure};
      if (!await show(d, file.name, h, true, said, before)) return;
      if (h) await rememberFile({kind, name: file.name, result: summary(d), at: new Date().toISOString(), handle: h}).catch(() => {});
      if (dirty) await dropUnsaved().catch(() => {});
    } catch (e) { fail(e); } finally { setBusy(""); }
  };
  const open = async () => {
    try { const h = await pickAnalysis([suffix, ...LEGACY()]); if (h === undefined) openInput.current?.click(); else if (h) await openFile(await h.getFile(), h); } catch (e) { fail(e); }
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
        await rememberFile({kind: d.kind, name: place.name, result: summary(d), at: new Date().toISOString(), handle: place}).catch(() => {});
      }
      setSaved(d); if (live.current === d) await dropUnsaved().catch(() => {});
    } catch (e) { fail(new Error(`The analysis was not saved. ${text(e)}`)); } finally { setBusy(""); }
  };
  const close = () => {
    if (!live.current) { session.current++; setChosen(""); setHeld([]); setError(""); return; }
    if (!mayLeave()) return;
    session.current++;
    dropUnsaved().catch(() => {}).then(start);
    setDoc(null); setSaved(null); setNotes([]); setError(""); setChosen(""); setHeld([]); handle.current = null;
  };
  const keys = useRef(save); keys.current = save;
  useEffect(() => { const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); (document.activeElement as HTMLElement | null)?.blur(); setTimeout(() => keys.current(e.shiftKey)); } };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);

  const steps = doc ? METHODS[doc.kind].steps : [], first = tab === steps[0]?.name, View = steps.find(s => s.name === tab)?.view;
  // What was said while reading the data is settled once the first step is left.
  const go = (t: string) => { if (first && t !== tab) setNotes([]); setTab(t); };
  const step: Step | null = doc && {doc, name, fonts: info?.fonts ?? FONTS, setAnalysis, setFigure, go, fail, grids, notes, add: () => dataInput.current?.click(), paste: () => setPasting("")};
  return <div className={over ? "app over" : "app"} onDragOver={e => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }} onDragLeave={e => { if (!e.relatedTarget) setOver(false); }}
    onDrop={e => { e.preventDefault(); setOver(false); addFiles(Array.from(e.dataTransfer.files)); }}>
    <header className="bar"><button className="brand" onClick={close} disabled={!doc && !chosen} title={doc ? "Close this analysis and go to the start screen" : undefined}>VitriFit</button>
      {doc && <div className="file"><b>{name}</b><span role="status">{busy || (dirty ? (saved ? "Unsaved changes" : "Not saved yet") : "Saved")}</span></div>}
      {doc && <div className="actions"><button onClick={open}>Open</button>{handle.current && <button onClick={() => save(true)}>Save as</button>}<button className="light" onClick={() => save()}>Save analysis</button></div>}</header>
    {doc && <nav aria-label="Steps"><b>{nameOf(doc.kind)}</b>{steps.map(({name: t}) => <button key={t} aria-current={t === tab ? "step" : undefined} onClick={() => go(t)}>{t}</button>)}</nav>}
    {error && <div className="alert" role="alert"><span>{error}</span><button className="link" onClick={() => setError("")}>Close</button></div>}
    {!first && doc && notes.length > 0 && <div className="alert note" role="status"><span>{notes.join(" ")}</span><button className="link" onClick={() => setNotes([])}>Close</button></div>}
    {!step && chosen && <main className="start"><button className="link" onClick={close}>All methods</button><h1>{nameOf(chosen)}</h1><p>{METHODS[chosen].hint}</p>
      <div className="drop"><div><h2>Drop CSV, TXT or Excel files</h2><p>VitriFit reads the columns, you confirm them.</p></div>
        <div className="actions"><button className="primary" disabled={Boolean(busy)} onClick={() => dataInput.current?.click()}>{busy || "Choose data files"}</button><button onClick={() => setPasting("")}>Paste data</button></div></div></main>}
    {!step && !chosen && <main className="start"><h1>What do you want to analyse?</h1><p>Choose a method, then add your data.</p>
      {held.length > 0 && <p className="notes ask" role="status"><span>{held.length === 1 ? held[0].name : `${held.length} files`} will open in the method you choose.</span><button onClick={() => setHeld([])}>Cancel</button></p>}
      <ul className="methods">{here.map(m => <li key={m.kind}><button onClick={() => held.length ? addFiles(held, m.kind) : setChosen(m.kind)}>
        <svg viewBox="0 0 64 44" aria-hidden="true"><path d={m.sketch}/></svg><b>{m.name}</b><small>{m.gives}</small></button></li>)}</ul>
      {later.length > 0 && <p className="scope">Still in VitriFit 2.1 for now: {later.map(m => m.name).join(", ")}.</p>}
      {unsaved.length > 0 && <><h2>Unsaved work</h2><table><tbody>{unsaved.map(u => <tr key={u.id}><td><b>{u.name}</b></td><td>{nameOf(u.doc.kind)}, {summary(u.doc)}</td><td>{when(u.at)}</td><td className="actions">
        <button onClick={() => show(u.doc, u.name, null, false, []).then(shown => shown && dropUnsaved(u.id)).catch(fail)}>Restore</button><button className="link" onClick={() => dropUnsaved(u.id).then(start)}>Discard</button></td></tr>)}</tbody></table></>}
      <div className="title"><h2>Recent analyses</h2><button onClick={open}>Open analysis file</button></div>
      {recent.length ? <table><thead><tr><th>Analysis file</th><th>Method</th><th>Main result</th><th>Last used</th></tr></thead><tbody>{recent.map(r => <tr key={r.name}><td><button className="link" onClick={() => openRecent(r)}>{r.name}</button></td><td>{nameOf(r.kind ?? "stress_relaxation")}</td><td>{r.result}</td><td>{when(r.at)}</td></tr>)}</tbody></table>
        : <p>Files that you save or open appear here.</p>}
    </main>}
    {/* Another document gets a new view, so nothing on screen is left over from the one before. */}
    {step && View && <View key={session.current} {...step}/>}
    <input ref={dataInput} hidden type="file" multiple accept={METHODS[doc?.kind ?? chosen]?.accept ?? ".csv,.txt,.tsv,.xlsx,.xls"} aria-label="Data files" onChange={e => { const f = Array.from(e.target.files ?? []); e.target.value = ""; addFiles(f); }}/>
    <input ref={openInput} hidden type="file" accept={[suffix, ...LEGACY()].join()} aria-label="Analysis file" onChange={e => { const f = e.target.files?.[0]; e.target.value = ""; if (f) openFile(f, null); }}/>
    <dialog ref={dialog} aria-labelledby="paste-title" onClose={() => setPasting(null)}><h2 id="paste-title">Paste data</h2><p>Copy the cells with their column names from Excel or Origin and paste them here.</p>
      <textarea aria-label="Pasted data" rows={12} value={pasting ?? ""} onChange={e => setPasting(e.target.value)}/><div className="actions"><button onClick={() => setPasting(null)}>Cancel</button><button className="primary" disabled={!pasting?.trim()} onClick={paste}>Use this data</button></div></dialog>
    <dialog ref={choice} aria-labelledby="choice-title" onClose={() => setFound([])}><h2 id="choice-title">Which analysis do you want to open?</h2><p>This file holds {found.length} analyses. Each opens by itself and is saved in its own file. Open this file again for the other one.</p>
      <div className="actions"><button onClick={() => setFound([])}>Cancel</button>{found.map(o => <button key={o.doc.kind} className="primary" onClick={() => { setFound([]); show(o.doc, o.name, null, false, o.notes).catch(fail); }}>{nameOf(o.doc.kind)}</button>)}</div></dialog>
    <footer>VitriFit {info?.version ?? "3"} · calculations by the 2.1 engine. Not checked independently yet: blocking force, the reading of TA .tri files, and the analysis file format. DMA hold and tensile methods were reviewed with synthetic data only.</footer>
  </div>;
}
