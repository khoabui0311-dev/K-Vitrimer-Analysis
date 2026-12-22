import {useEffect, useState} from "react";
import {type HeaderLayout, cellState, columnLetter, hasUnitsInNames, parseClipboard, splitNameUnit, suggestLayout} from "./workbookModel";

/** WB-01: one confirmation step between pasted or opened cells and a workbook dataset. The researcher sees which
 * rows become names, units and data; every choice is prefilled from the layout only and can be changed. */
export type ImportSource = {grid: string[][]; title: string; source: string; file?: File; sha256?: string; sheets: string[]; sheet: string | null;
  notes: string[]; replace?: string; appended?: string; layout?: HeaderLayout};

const rowOptions = (n: number) => Array.from({length: Math.min(n, 10)}, (_, i) => i);

export default function WorkbookImport({source, busy, onCancel, onSheet, onAppend, onCreate}: {source: ImportSource; busy: boolean; onCancel: () => void;
  onSheet: (sheet: string) => void; onAppend: (layout: HeaderLayout, title: string) => void; onCreate: (grid: string[][], layout: HeaderLayout, title: string) => void}) {
  const [grid, setGrid] = useState(source.grid);
  const [layout, setLayout] = useState<HeaderLayout>(() => source.layout ?? suggestLayout(source.grid));
  const [title, setTitle] = useState(source.title);
  useEffect(() => { setGrid(source.grid); setLayout(source.layout ?? suggestLayout(source.grid)); setTitle(source.title); }, [source]);
  const take = (text: string) => { const g = parseClipboard(text); setGrid(g); setLayout(suggestLayout(g)); };
  const width = grid.reduce((w, row) => Math.max(w, row.length), 0);
  const dataRows = Math.max(0, grid.length - layout.dataRow);
  const bad = grid.slice(layout.dataRow).reduce((n, r) => n + r.filter(c => cellState(c) === "invalid").length, 0);
  const roleOf = (i: number) => i === layout.namesRow ? "Names" : i === layout.unitsRow ? "Units" : i >= layout.dataRow ? "Data" : "Skipped";
  const set = (patch: Partial<HeaderLayout>) => setLayout(l => {
    const next = {...l, ...patch};
    if (next.unitsRow !== null || !hasUnitsInNames(grid, next)) next.splitUnits = false;
    return next;
  });
  const showSplit = layout.unitsRow === null && hasUnitsInNames(grid, layout);
  const conflict = layout.namesRow !== null && layout.namesRow === layout.unitsRow
    ? "Choose different rows for names and units."
    : Math.max(layout.namesRow ?? -1, layout.unitsRow ?? -1) >= layout.dataRow
      ? "The first data row must follow the names and units rows." : "";

  return <div className="import-preview wb-import" role="dialog" aria-label="Import data">
    <h3>{grid.length ? `Import · ${source.source}` : "Paste data"}</h3>
    {source.sheets.length > 1 && <label className="field">Sheet<select aria-label="Sheet" disabled={busy} value={source.sheet ?? ""} onChange={e => onSheet(e.target.value)}>
      {source.sheets.map(s => <option key={s}>{s}</option>)}</select></label>}
    {!grid.length && source.file ? <p className="hint">This sheet is empty. Choose another sheet.</p> : !grid.length ? <>
      <p className="hint">Copy a block of cells in Excel or Origin (headers included, if any), click the box and press Ctrl+V (⌘V on Mac).</p>
      <textarea aria-label="Paste area" className="wb-paste" rows={6} autoFocus placeholder="Paste here"
        onPaste={e => { const t = e.clipboardData.getData("text/plain"); if (t) { e.preventDefault(); take(t); } }}
        onChange={e => e.target.value.trim() && take(e.target.value)}/>
    </> : <>
      {source.notes.map(n => <p className="hint" key={n}>{n}</p>)}
      <div className="controls wb-layout">
        <label className="field">Column names in<select aria-label="Names row" value={layout.namesRow ?? ""} onChange={e => set({namesRow: e.target.value === "" ? null : +e.target.value})}>
          <option value="">No names row</option>{rowOptions(grid.length).map(i => <option key={i} value={i}>Row {i + 1}</option>)}</select></label>
        <label className="field">Units in<select aria-label="Units row" value={layout.unitsRow ?? ""} onChange={e => set({unitsRow: e.target.value === "" ? null : +e.target.value})}>
          <option value="">No units row</option>{rowOptions(grid.length).map(i => <option key={i} value={i}>Row {i + 1}</option>)}</select></label>
        <label className="field">Data starts at<select aria-label="First data row" value={layout.dataRow} onChange={e => set({dataRow: +e.target.value})}>
          {rowOptions(grid.length).map(i => <option key={i} value={i}>Row {i + 1}</option>)}</select></label>
        <label className="field wb-title">Dataset name<input aria-label="Imported dataset name" value={title} maxLength={200} onChange={e => setTitle(e.target.value)}/></label>
      </div>
      {showSplit && <label className="axis-trace"><input type="checkbox" checked={layout.splitUnits} onChange={e => set({splitUnits: e.target.checked})}/>
        Take units from names written like “Time (s)” → name “Time”, unit “s”</label>}
      <div className="preview-table"><table className="results wb-preview"><thead><tr><th></th>{Array.from({length: width}, (_, j) => <th key={j}>{columnLetter(j)}</th>)}</tr></thead>
        <tbody>{grid.slice(0, 8).map((r, i) => <tr key={i} className={"wb-role-" + roleOf(i).toLowerCase()}><th>{i + 1} · {roleOf(i)}</th>
          {r.map((c, j) => <td key={j}>{i === layout.namesRow && layout.splitUnits && splitNameUnit(c) ? <>{splitNameUnit(c)!.name} <small>[{splitNameUnit(c)!.unit}]</small></> : c}</td>)}</tr>)}
          {grid.length > 8 && <tr><td colSpan={width + 1} className="hint">… {grid.length - 8} more rows</td></tr>}</tbody></table></div>
      {source.sheets.length > 1 && !source.appended && !conflict && !!dataRows && <p className="hint"><button className="link-button" disabled={busy}
        onClick={() => onAppend(layout, title)}>Append later sheets with the same columns</button> Use this to keep heating and cooling ramps of one run together.</p>}
      {source.appended && <p className="hint">Rows from each sheet: {source.appended}</p>}
      {conflict ? <p className="warning" role="alert">{conflict}</p> :
        <p className="hint">{dataRows} data rows × {width} columns. {bad > 0 && `${bad} nonnumeric cells will appear as gaps. `}
          Set {layout.unitsRow === null && !layout.splitUnits ? "units and " : ""}physical quantities in the table.</p>}
    </>}
    <div className="row compact">
      <button className="primary" disabled={busy || !!conflict || !grid.length || !dataRows || width < 1} onClick={() => onCreate(grid, layout, title.trim() || source.title)}>Create dataset and plot</button>
      <button className="subtle" onClick={onCancel}>Cancel</button>
    </div>
  </div>;
}
