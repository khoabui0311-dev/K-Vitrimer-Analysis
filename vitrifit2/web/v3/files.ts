/** Requests to the local service, files on disk, and the copy that protects unsaved work. */
import type {Doc} from "./common.ts";

export async function post(path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  const r = await fetch("/api/" + path, {method: "POST", signal, ...(body instanceof Blob ? {body}
    : {body: JSON.stringify(body), headers: {"Content-Type": "application/json"}})}).catch(e => {
    if (e?.name === "AbortError") throw e;
    throw new Error("VitriFit does not answer. Check that its window is still open, then try again. Your work stays in this page.");
  });
  if (r.ok) return r;
  const detail = (await r.json().catch(() => null))?.detail;
  throw new Error(typeof detail === "string" ? detail : `The request was refused (${r.status}). ${detail ? JSON.stringify(detail).slice(0, 300) : ""}`);
}
export const postJson = async <T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> => (await post(path, body, signal)).json();
/** The analysis without the contents of its source files, which a regression or a figure does not need. */
export const light = (doc: Doc) => ({analysis: doc.analysis, source_names: Object.fromEntries(Object.entries(doc.sources).map(([k, s]) => [k, s.name]))});

export async function base64(file: Blob): Promise<string> {
  const url = await new Promise<string>((done, fail) => { const r = new FileReader(); r.onload = () => done(String(r.result)); r.onerror = () => fail(r.error); r.readAsDataURL(file); });
  return url.slice(url.indexOf(",") + 1);
}

// ------------------------------------------------------------------ save and open
export type Handle = {name: string; getFile(): Promise<File>; createWritable(): Promise<{write(b: Blob): Promise<void>; close(): Promise<void>}>;
  requestPermission?(o: {mode: string}): Promise<string>};
type Pickers = {showSaveFilePicker?(o: object): Promise<Handle>; showOpenFilePicker?(o: object): Promise<Handle[]>};
const pickers = window as unknown as Pickers;
const cancelled = (e: unknown) => (e as {name?: string})?.name === "AbortError";
const TYPES = (suffixes: string[]) => [{description: "VitriFit analysis", accept: {"application/x-vitrifit": suffixes}}];

export function download(blob: Blob, name: string) {
  const a = document.createElement("a"), url = URL.createObjectURL(blob);
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
/** Asks for a place first, while the click still counts as the person's own. Null when they cancel; "download" without a picker. */
export async function choosePlace(name: string, suffix: string): Promise<Handle | "download" | null> {
  if (!pickers.showSaveFilePicker) return "download";
  try { return await pickers.showSaveFilePicker({suggestedName: name, types: TYPES([suffix])}); }
  catch (e) { if (cancelled(e)) return null; throw e; }
}
export async function writeTo(handle: Handle, blob: Blob) { const w = await handle.createWritable(); await w.write(blob); await w.close(); }
/** Undefined without a picker, null when the person cancels. */
export async function pickAnalysis(suffixes: string[]): Promise<Handle | null | undefined> {
  if (!pickers.showOpenFilePicker) return undefined;
  try { return (await pickers.showOpenFilePicker({types: TYPES(suffixes)}))[0]; }
  catch (e) { if (cancelled(e)) return null; throw e; }
}

// ------------------------------------------------------------------ browser storage: unsaved work and recent files
export type Unsaved = {id: string; name: string; at: string; doc: Doc};
export type Recent = {kind?: string; name: string; result: string; at: string; handle: Handle};
type Store = "unsaved" | "recent";
let database: Promise<IDBDatabase> | null = null;
const db = () => database ??= new Promise((done, fail) => {
  const r = indexedDB.open("vitrifit3", 1);
  r.onupgradeneeded = () => { r.result.createObjectStore("unsaved", {keyPath: "id"}); r.result.createObjectStore("recent", {keyPath: "name"}); };
  r.onsuccess = () => done(r.result); r.onerror = () => fail(r.error);
});
async function run<T>(store: Store, mode: IDBTransactionMode, act: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const t = (await db()).transaction(store, mode), r = act(t.objectStore(store));
  return new Promise((done, fail) => { t.oncomplete = () => done(r.result); t.onerror = t.onabort = () => fail(t.error); });
}
/** One copy per browser tab. A lock tells whether the tab that wrote it is still open. */
const tab = (() => { let id = sessionStorage.getItem("vitrifit3-tab"); if (!id) sessionStorage.setItem("vitrifit3-tab", id = Math.random().toString(36).slice(2)); return id; })();
navigator.locks?.request("vitrifit3-" + tab, () => new Promise(() => {}));
export const keepUnsaved = (doc: Doc, name: string) => run("unsaved", "readwrite", s => s.put({id: tab, name, at: new Date().toISOString(), doc}));
export const dropUnsaved = (id = tab) => run("unsaved", "readwrite", s => s.delete(id));
export async function unsavedWork(): Promise<Unsaved[]> {
  const all = await run<Unsaved[]>("unsaved", "readonly", s => s.getAll()), held = (await navigator.locks?.query())?.held?.map(l => l.name) ?? [];
  return all.filter(u => u.id === tab || !held.includes("vitrifit3-" + u.id));
}
export const recentFiles = async () => (await run<Recent[]>("recent", "readonly", s => s.getAll())).sort((a, b) => b.at.localeCompare(a.at)).slice(0, 8);
export const rememberFile = (r: Recent) => run("recent", "readwrite", s => s.put(r));
export const forgetFile = (name: string) => run("recent", "readwrite", s => s.delete(name));
