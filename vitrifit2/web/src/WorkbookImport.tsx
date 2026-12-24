import {useEffect, useState} from "react";
import ProposalFields, {type Proposal, hasProposal, proposalText, propose} from "./ProposalFields";
import {temperatureProblem} from "./importProposals";
import {type HeaderLayout, cellState, commaToPoint, columnLetter, hasUnitsInNames, parseClipboard, splitNameUnit, suggestLayout} from "./workbookModel";

/** WB-01: one confirmation step between pasted or opened cells and a workbook dataset. The researcher sees which
 * rows become names, units and data; every choice is prefilled from the layout only and can be changed. */
export type ImportSource = {grid: string[][]; title: string; source: string; file?: File; sha256?: string; sheets: string[]; sheet: string | null;
  notes: string[]; replace?: string; appended?: string; layout?: HeaderLayout;
  /** One of several files: units in names are offered as proposals, not by a separate option. */ batch?: boolean};

// The first ten rows, and the rows around the table when a long metadata block precedes it.
const rowOptions = (n: number, near: number) => Array.from({length: n}, (_, i) => i).filter(i => i < 10 || Math.abs(i - near) < 4);
const declared = (grid: string[][]) => ["XUNITS", "YUNITS"].flatMap(k => {
  const row = grid.find(r => r[0]?.trim().toUpperCase() === k);
  return row?.[1]?.trim() ? [`${k} ${row[1].trim()}`] : [];
});

/** The layout choices and the table preview of one file. Used for a single import and for each file of several. */
export function LayoutReview({source, grid, layout, setLayout, title, setTitle, busy, onSheet, onAppend}: {source: ImportSource; grid: string[][]; layout: HeaderLayout;
  setLayout: (l: HeaderLayout) => void; title: string; setTitle: (t: string) => void; busy: boolean; onSheet: (sheet: string) => void; onAppend?: (layout: HeaderLayout, title: string) => void}) {
  const width = grid.reduce((w, row) => Math.max(w, row.length), 0);
  const end = Math.min(layout.endRow ?? grid.length, grid.length);
  const dataRows = Math.max(0, end - layout.dataRow);
  const point = (c: string) => layout.decimalComma ? commaToPoint(c) : c;
  const bad = grid.slice(layout.dataRow, end).reduce((n, r) => n + r.filter(c => cellState(point(c)) === "invalid").length, 0);
  const top = layout.dataRow > 7 ? layout.dataRow - 4 : 0, options = rowOptions(grid.length, layout.dataRow);
  const stated = declared(grid.slice(0, layout.dataRow));
  const roleOf = (i: number) => i === layout.namesRow ? "Names" : i === layout.unitsRow ? "Units" : i >= layout.dataRow && i < end ? "Data" : "Skipped";
  const set = (patch: Partial<HeaderLayout>) => {
    const next = {...layout, ...patch};
    if (next.unitsRow !== null || !hasUnitsInNames(grid, next)) next.splitUnits = false;
    setLayout(next);
  };
  const showSplit = !source.batch && layout.unitsRow === null && hasUnitsInNames(grid, layout);
  const conflict = layoutConflict(layout);
  return <>
    {source.sheets.length > 1 && <label className="field">Sheet<select aria-label="Sheet" disabled={busy} value={source.sheet ?? ""} onChange={e => onSheet(e.target.value)}>
      {source.sheets.map(s => <option key={s}>{s}</option>)}</select></label>}
    {!!grid.length && <>
      {source.notes.map(n => <p className="hint" key={n}>{n}</p>)}
      <div className="controls wb-layout">
        <label className="field">Column names in<select aria-label="Names row" value={layout.namesRow ?? ""} onChange={e => set({namesRow: e.target.value === "" ? null : +e.target.value})}>
          <option value="">No names row</option>{options.map(i => <option key={i} value={i}>Row {i + 1}</option>)}</select></label>
        <label className="field">Units in<select aria-label="Units row" value={layout.unitsRow ?? ""} onChange={e => set({unitsRow: e.target.value === "" ? null : +e.target.value})}>
          <option value="">No units row</option>{options.map(i => <option key={i} value={i}>Row {i + 1}</option>)}</select></label>
        <label className="field">Data starts at<select aria-label="First data row" value={layout.dataRow} onChange={e => set({dataRow: +e.target.value})}>
          {options.map(i => <option key={i} value={i}>Row {i + 1}</option>)}</select></label>
        <label className="field">Last data row<input type="number" aria-label="Last data row" min={layout.dataRow + 1} max={grid.length} value={end}
          onChange={e => set({endRow: Math.max(layout.dataRow + 1, Math.min(grid.length, Math.round(+e.target.value) || grid.length))})}/></label>
        <label className="field">Decimal mark<select aria-label="Decimal mark" value={layout.decimalComma ? "," : "."} onChange={e => set({decimalComma: e.target.value === ","})}>
          <option value=".">Point · 1.5</option><option value=",">Comma · 1,5</option></select></label>
        <label className="field wb-title">Dataset name<input aria-label="Imported dataset name" value={title} maxLength={200} onChange={e => setTitle(e.target.value)}/></label>
      </div>
      {showSplit && <label className="axis-trace"><input type="checkbox" checked={layout.splitUnits} onChange={e => set({splitUnits: e.target.checked})}/>
        Take units from names written like “Time (s)” → name “Time”, unit “s”</label>}
      <div className="preview-table"><table className="results wb-preview"><thead><tr><th></th>{Array.from({length: width}, (_, j) => <th key={j}>{columnLetter(j)}</th>)}</tr></thead>
        <tbody>{top > 0 && <tr><td colSpan={width + 1} className="hint">Rows 1–{top} are not shown</td></tr>}
          {grid.slice(top, top + 8).map((r, k) => ({r, i: top + k})).map(({r, i}) => <tr key={i} className={"wb-role-" + roleOf(i).toLowerCase()}><th>{i + 1} · {roleOf(i)}</th>
          {r.map((c, j) => <td key={j}>{i === layout.namesRow && layout.splitUnits && splitNameUnit(c) ? <>{splitNameUnit(c)!.name} <small>[{splitNameUnit(c)!.unit}]</small></> : c}</td>)}</tr>)}
          {grid.length > top + 8 && <tr><td colSpan={width + 1} className="hint">… {grid.length - top - 8} more rows</td></tr>}</tbody></table></div>
      {onAppend && source.sheets.length > 1 && !source.appended && !conflict && !!dataRows && end === grid.length && <p className="hint"><button className="link-button" disabled={busy}
        onClick={() => onAppend(layout, title)}>Append later sheets with the same columns</button> Use this to keep heating and cooling ramps of one run together.</p>}
      {end < grid.length && <p className="warning">Rows {end + 1}–{grid.length} after the table are not imported. The original file is kept with the saved dataset.</p>}
      {!!stated.length && <p className="hint">The file header states {stated.join(" · ")}. Declare the quantities and units yourself.</p>}
      {source.appended && <p className="hint">Rows from each sheet: {source.appended}</p>}
      {conflict ? <p className="warning" role="alert">{conflict}</p> :
        <p className="hint">{dataRows} data rows × {width} columns. {bad > 0 && `${bad} nonnumeric cells will appear as gaps. `}
          {!source.batch && <>Set {layout.unitsRow === null && !layout.splitUnits ? "units and " : ""}physical quantities in the table.</>}</p>}
    </>}
  </>;
}
const layoutConflict = (layout: HeaderLayout) => layout.namesRow !== null && layout.namesRow === layout.unitsRow
  ? "Choose different rows for names and units."
  : Math.max(layout.namesRow ?? -1, layout.unitsRow ?? -1) >= layout.dataRow
    ? "The first data row must follow the names and units rows." : "";

export default function WorkbookImport({source, busy, onCancel, onSheet, onAppend, onCreate}: {source: ImportSource; busy: boolean; onCancel: () => void;
  onSheet: (sheet: string) => void; onAppend: (layout: HeaderLayout, title: string) => void;
  onCreate: (grid: string[][], layout: HeaderLayout, title: string, accepted: Proposal | null) => void}) {
  const [grid, setGrid] = useState(source.grid);
  const [layout, setLayout] = useState<HeaderLayout>(() => source.layout ?? suggestLayout(source.grid));
  const [title, setTitle] = useState(source.title);
  const [use, setUse] = useState(false);
  const [proposal, setProposal] = useState(() => propose(source, layout));
  const restart = (next: ImportSource) => {
    const l = next.layout ?? suggestLayout(next.grid);
    setGrid(next.grid); setLayout(l); setProposal(propose(next, l)); setUse(false);
  };
  useEffect(() => { restart(source); setTitle(source.title); }, [source]);
  const take = (text: string) => restart({...source, grid: parseClipboard(text), layout: undefined});
  const change = (next: HeaderLayout) => {
    if (next.namesRow !== layout.namesRow || next.unitsRow !== layout.unitsRow) { setProposal(propose({...source, grid}, next)); setUse(false); }
    setLayout(next);
  };
  const width = grid.reduce((w, row) => Math.max(w, row.length), 0);
  const dataRows = Math.min(layout.endRow ?? grid.length, grid.length) - layout.dataRow;
  const problem = use ? temperatureProblem(proposal.temperature.value, proposal.temperature.unit) : "";
  return <div className="import-preview wb-import" role="dialog" aria-label="Import data">
    <h3>{grid.length ? `Import · ${source.source}` : "Paste data"}</h3>
    {!grid.length && !source.file ? <>
      <p className="hint">Copy a block of cells in Excel or Origin (headers included, if any), click the box and press Ctrl+V (⌘V on Mac).</p>
      <textarea aria-label="Paste area" className="wb-paste" rows={6} autoFocus placeholder="Paste here"
        onPaste={e => { const t = e.clipboardData.getData("text/plain"); if (t) { e.preventDefault(); take(t); } }}
        onChange={e => e.target.value.trim() && take(e.target.value)}/>
    </> : <>
      <LayoutReview source={source} grid={grid} layout={layout} setLayout={change} title={title} setTitle={setTitle} busy={busy} onSheet={onSheet} onAppend={onAppend}/>
      {!grid.length && <p className="hint">This sheet is empty. Choose another sheet.</p>}
      {hasProposal(proposal) && <div className="wb-proposal">
        <label className="axis-trace"><input type="checkbox" checked={use} onChange={e => setUse(e.target.checked)}/>
          Use what the headers{source.file ? " and the filename" : ""} state: {proposalText(proposal)}</label>
        {use && <ProposalFields proposal={proposal} setProposal={setProposal}/>}
        {problem && <p className="warning" role="alert">{problem}</p>}
      </div>}
    </>}
    <div className="row compact">
      <button className="primary" disabled={busy || !!problem || !!layoutConflict(layout) || !grid.length || dataRows < 1 || width < 1}
        onClick={() => onCreate(grid, layout, title.trim() || source.title, use ? proposal : null)}>Create dataset and plot</button>
      <button className="subtle" onClick={onCancel}>Cancel</button>
    </div>
  </div>;
}
