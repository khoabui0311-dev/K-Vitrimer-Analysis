import {useEffect, useRef, useState} from "react";
import {LayoutReview, type ImportSource} from "./WorkbookImport";
import {type HeaderLayout, columnLetter, suggestLayout} from "./workbookModel";
import {ColumnFields, type Proposal, SampleField, TemperatureField, columnText, propose} from "./ProposalFields";
import {changed, forget, importFacts, openQuestions, recall, sameHeaders, temperatureProblem} from "./importProposals";

/** Several files at once. Each file has its own preview, mapping, reasons and decision; one file never decides for another.
 * A changed setting takes back the acceptance of that file. */
export type QueueItem = {id: string; file: File; source: ImportSource | null; error: string; layout: HeaderLayout | null; title: string;
  proposal: Proposal | null; decision: "" | "accepted" | "left out"};
let count = 0;
export const queueItem = (file: File): QueueItem => ({id: "f" + ++count, file, source: null, error: "", layout: null, title: "", proposal: null, decision: ""});
export function readItem(item: QueueItem, source: ImportSource): QueueItem {
  const layout = source.layout ?? suggestLayout(source.grid);
  return {...item, source, error: "", layout, title: source.title, proposal: propose(source, layout), decision: ""};
}

export type Open = {title: string; sha256?: string; sheet?: string | null};
/** stop: it cannot be imported yet. notes: a person has to look at this file. missing: may stay empty at import. */
export function reviewItem(item: QueueItem, all: QueueItem[], open: Open[]) {
  if (item.error) return {stop: item.error, notes: [], missing: []};
  if (!item.source || !item.layout || !item.proposal) return {stop: "Reading…", notes: [], missing: []};
  const {source, layout, proposal: p} = item, facts = importFacts(source.grid, layout), notes = [...facts.notes], others = all.slice(0, all.indexOf(item)).filter(x => x.source && x.decision !== "left out");
  const t = p.temperature.value.trim();
  const copy = others.find(x => x.source!.sha256 === source.sha256 && x.source!.sheet === source.sheet)?.file.name ??
    open.find(o => o.sha256 === source.sha256 && (o.sheet ?? null) === source.sheet)?.title;
  if (copy) notes.push(`Same content as “${copy}”. Import it only if you need it twice.`);
  else if (open.some(o => o.title === item.title.trim()) || others.some(x => x.title.trim() === item.title.trim())) notes.push(`Another dataset is also named “${item.title.trim()}”. Change the dataset name to tell them apart.`);
  if (source.sheets.length > 1 && !source.appended) notes.push(`Only the sheet “${source.sheet}” of ${source.sheets.length} is imported.`);
  notes.push(...source.notes.filter(n => n.startsWith("Opened ")));
  p.columns.forEach(c => openQuestions(c).forEach(q => { if (!notes.includes(q.text)) notes.push(q.text); }));
  if (!t && p.temperature.question) notes.push(p.temperature.question);
  const stop = facts.stop || temperatureProblem(t, p.temperature.unit);
  const missing = p.columns.flatMap((c, i) => [...(!c.quantity.trim() ? [`quantity of column ${columnLetter(i)}`] : []), ...(!c.unit.trim() ? [`unit of column ${columnLetter(i)}`] : [])]);
  if (!t && !p.columns.some(c => c.quantity === "Temperature")) missing.push("temperature");
  return {stop, notes, missing};
}

export default function WorkbookBatchImport({items, setItems, open, busy, imported, onRead, onAppend, onAdd, onImport, onClose}: {items: QueueItem[]; setItems: (change: (items: QueueItem[]) => QueueItem[]) => void;
  open: Open[]; busy: boolean; imported: number; onRead: (id: string, sheet?: string) => void; onAppend: (id: string, layout: HeaderLayout, title: string) => void; onAdd: () => void; onImport: () => void; onClose: () => void}) {
  const [picked, setPicked] = useState("");
  const [stored, setStored] = useState(0);
  const rows = items.map(item => ({item, ...reviewItem(item, items, open)}));
  const active = items.find(i => i.id === picked) ?? items[0];
  const change = (id: string, patch: Partial<QueueItem>) => setItems(all => all.map(i => i.id === id ? {...i, decision: "", ...patch} : i));
  const accepted = items.filter(i => i.decision === "accepted").length;
  const clear = rows.filter(r => !r.stop && !r.notes.length && !r.item.decision);
  const plural = (n: number) => n + (n === 1 ? " file" : " files");
  const same = active?.source && active.layout ? items.filter(i => i !== active && i.decision !== "left out" && i.source && i.layout &&
    sameHeaders({grid: i.source.grid, layout: i.layout}, {grid: active.source!.grid, layout: active.layout!})) : [];
  const old = active?.source && active.layout && active.proposal ? recall(localStorageOrNone(), active.source.grid, active.layout, active.proposal.columns) : null;
  // Column settings only. The temperature and the sample of each file stay its own.
  const applyColumns = (ids: string[], from: {quantity: string; unit: string}[], reason: string) => setItems(all => all.map(i => ids.includes(i.id) && i.proposal?.columns.length === from.length ? {...i, decision: "",
    proposal: {...i.proposal, columns: i.proposal.columns.map((c, j) => changed(c, {quantity: from[j].quantity, unit: from[j].unit}, reason))}} : i));
  // A pressed button that disappears hands the keyboard focus to the control that follows from it.
  const box = useRef<HTMLDivElement>(null), next = useRef("");
  useEffect(() => { if (next.current) { box.current?.querySelector<HTMLElement>(`[data-focus="${next.current}"]:not(:disabled)`)?.focus(); next.current = ""; } });
  useEffect(() => { if (imported) box.current?.querySelector<HTMLElement>('[data-focus="top"]')?.focus(); }, [imported]);
  const decide = (id: string, decision: QueueItem["decision"]) => { next.current = (decision ? "undo-" : reviewItem(items.find(i => i.id === id)!, items, open).stop ? "name-" : "accept-") + id; change(id, {decision}); };
  return <div className="import-preview wb-import wb-queue" role="region" aria-label="Review files" ref={box}>
    <div className="sr-line"><h3 tabIndex={-1} data-focus="top">Review {plural(items.length)}</h3>
      <span className="hint">{imported > 0 && `${plural(imported)} imported. `}Values below are read from headers and filenames. They are used only after you accept a file.</span></div>
    <div className="preview-table wb-files"><table className="results" aria-label="Files to import">
      <thead><tr><th>File</th><th>Columns</th><th>Temperature</th><th>Sample name</th><th>Check</th><th>Decision</th></tr></thead>
      <tbody>{rows.map(({item, stop, notes, missing}) => { const p = item.proposal, reading = !item.source && !item.error, name = " of " + item.file.name;
        const facts = item.source && item.layout ? importFacts(item.source.grid, item.layout) : null, out = item.decision === "left out";
        return <tr key={item.id} className={item === active ? "sr-active" : ""} data-file-state={reading ? "reading" : out ? "left-out" : item.decision === "accepted" ? "accepted" : stop ? "refused" : "review"}>
          <td><button className="link-button" data-focus={"name-" + item.id} aria-pressed={item === active} onClick={() => setPicked(item.id)}>{item.file.name}</button>
            {facts && <small>{facts.rows} {facts.rows === 1 ? "row" : "rows"}: {facts.data} data, {facts.header} header{facts.rows - facts.data - facts.header - facts.blank > 0 && `, ${facts.rows - facts.data - facts.header - facts.blank} left out`}{facts.blank > 0 && `, ${facts.blank} blank`}</small>}</td>
          <td>{p?.columns.slice(0, 6).map((c, i) => <div key={i} className={c.quantity && c.unit ? "" : "warn-text"} title={c.evidence.join("; ")}>{columnText(c, i)}{!c.quantity && " · no quantity"}{!c.unit && " · no unit"}</div>)}
            {p && p.columns.length > 6 && <small>and {p.columns.length - 6} more</small>}</td>
          <td>{p && <TemperatureField name={name} value={p.temperature} disabled={out} onChange={temperature => change(item.id, {proposal: {...p, temperature}})}/>}</td>
          <td>{p && <SampleField name={name} value={p.sample} disabled={out} onChange={sample => change(item.id, {proposal: {...p, sample}})}/>}</td>
          <td className="wb-check">{reading ? "Reading…" : stop ? <div role="alert" className="warn-text">Cannot be imported. {stop}</div> : notes.map(n => <div className="warn-text" key={n}>{n}</div>)}
            {!stop && missing.length > 0 && <div className="hint">Not set: {missing.join(", ")}.</div>}
            {!stop && !notes.length && !missing.length && <div className="hint">Nothing missing.</div>}
            {item.error && <button className="link-button" disabled={busy} onClick={() => onRead(item.id)}>Try again</button>}</td>
          <td className="wb-decide">{item.decision ? <><strong>{item.decision === "accepted" ? "Accepted" : "Left out"}</strong><button className="link-button" data-focus={"undo-" + item.id} disabled={busy} aria-label={"Undo " + item.file.name} onClick={() => decide(item.id, "")}>Undo</button></> :
            <><button className="subtle" data-focus={"accept-" + item.id} disabled={busy || !!stop} aria-label={"Accept " + item.file.name} onClick={() => decide(item.id, "accepted")}>Accept</button>
              <button className="link-button" disabled={busy || reading} aria-label={"Leave out " + item.file.name} onClick={() => decide(item.id, "left out")}>Leave out</button></>}</td>
        </tr>; })}</tbody></table></div>
    <div className="row compact wb-confirm">
      <button className={accepted && !clear.length ? "subtle" : "primary"} disabled={busy || !clear.length} title="Files with a note in the Check column are accepted one by one"
        onClick={() => { const ids = clear.map(r => r.item.id); next.current = "import"; setItems(all => all.map(i => ids.includes(i.id) ? {...i, decision: "accepted"} : i)); }}>Accept all without notes ({clear.length})</button>
      <button className={accepted && !clear.length ? "primary" : "subtle"} data-focus="import" disabled={busy || !accepted} onClick={onImport}>Import accepted files ({accepted})</button>
      <button className="subtle" disabled={busy} onClick={onAdd}>+ Add files</button>
      <button className="subtle" onClick={onClose}>{imported ? "Close without the other files" : "Cancel"}</button>
    </div>
    {active?.source && active.layout && active.proposal && <section aria-label="File preview">
      <div className="sr-line"><h3 tabIndex={-1} data-focus="file">{active.file.name}</h3>
        {old && <span><button className="link-button" onClick={() => { next.current = "file"; applyColumns([active.id, ...same.map(i => i.id)], old.columns, "confirmed by you before for the same headers"); }}>
          Use the settings you confirmed before: {old.columns.map((c, i) => `${columnLetter(i)} ${c.quantity || "not set"}${c.unit ? ` (${c.unit})` : ""}`).join(" · ")}{same.length > 0 && ` for ${plural(same.length + 1)} with these headers`}</button>{" "}
          <button className="link-button" onClick={() => { next.current = "file"; forget(localStorageOrNone()); setStored(stored + 1); }}>Forget</button></span>}
        {same.length > 0 && <button className="link-button" onClick={() => applyColumns(same.map(i => i.id), active.proposal!.columns, `copied from ${active.file.name}, same headers`)}>
          Use these columns for {same.length === 1 ? "1 other file" : same.length + " other files"} with the same headers</button>}</div>
      <ColumnFields columns={active.proposal.columns} setColumns={columns => change(active.id, {proposal: {...active.proposal!, columns}})}/>
      <LayoutReview source={active.source} grid={active.source.grid} layout={active.layout} title={active.title} busy={busy}
        setTitle={title => change(active.id, {title})} onSheet={sheet => onRead(active.id, sheet)} onAppend={(l, t) => onAppend(active.id, l, t)}
        setLayout={layout => change(active.id, {layout, ...(layout.namesRow !== active.layout!.namesRow || layout.unitsRow !== active.layout!.unitsRow ? {proposal: propose(active.source!, layout)} : {})})}/>
    </section>}
  </div>;
}
/** Browser storage, or an empty one where it is switched off. */
export function localStorageOrNone(): Pick<Storage, "getItem" | "setItem" | "removeItem"> {
  try { return window.localStorage; } catch { return {getItem: () => null, setItem: () => {}, removeItem: () => {}}; }
}
