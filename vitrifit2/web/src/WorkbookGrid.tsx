import {useRef, useState} from "react";
import {type Role, type WbDataset, QUANTITY_SUGGESTIONS, UNIT_SUGGESTIONS, appendRows, cellState, columnLetter, deleteColumn,
  deleteRow, insertColumn, insertRow, parseClipboard, pasteBlock, roleOf, setCell, setColumn, setRole} from "./workbookModel";

/** WB-01: the spreadsheet table of one dataset. Header rows hold each column's plot role, name, physical quantity
 * and unit; body cells keep the text as typed. Large tables render only the visible rows. */
const ROW_H = 27, VIEW_H = 460, OVERSCAN = 15, WINDOW_FROM = 300;

export default function WorkbookGrid({dataset: d, onChange, onPasteIntoEmpty}: {dataset: WbDataset; onChange: (d: WbDataset) => void;
  onPasteIntoEmpty: (grid: string[][]) => void}) {
  const [sel, setSel] = useState({r: 0, c: 0});
  const [top, setTop] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const windowed = d.cells.length > WINDOW_FROM;
  const first = windowed ? Math.max(0, Math.floor(top / ROW_H) - OVERSCAN) : 0;
  const last = windowed ? Math.min(d.cells.length, Math.ceil((top + VIEW_H) / ROW_H) + OVERSCAN) : d.cells.length;
  const isEmpty = d.cells.every(r => r.every(c => !c.trim())) && d.columns.every(c => !c.name.trim() && !c.unit.trim());
  const r = Math.min(sel.r, d.cells.length - 1), c = Math.min(sel.c, d.columns.length - 1);

  function focus(row: number, col: number) {
    if (box.current && windowed) {
      const y = row * ROW_H, el = box.current;
      if (y < el.scrollTop + 60 || y > el.scrollTop + VIEW_H - 2 * ROW_H) el.scrollTop = Math.max(0, y - VIEW_H / 2);
    }
    setSel({r: row, c: col});
    requestAnimationFrame(() => box.current?.querySelector<HTMLInputElement>(`[data-cell="${row}:${col}"]`)?.focus());
  }
  function keys(e: React.KeyboardEvent<HTMLInputElement>, row: number, col: number) {
    if (e.key === "Enter" || e.key === "ArrowDown") {
      e.preventDefault();
      if (row + 1 >= d.cells.length && e.key === "Enter") onChange(appendRows(d, 1));
      if (row + 1 < d.cells.length || e.key === "Enter") focus(row + 1, col);
    } else if (e.key === "ArrowUp" && row > 0) { e.preventDefault(); focus(row - 1, col); }
  }
  function paste(e: React.ClipboardEvent<HTMLInputElement>, row: number, col: number) {
    const text = e.clipboardData.getData("text/plain");
    if (!/[\t\n]/.test(text.replace(/\r?\n$/, ""))) return;          // one value: the normal input paste
    e.preventDefault();
    const block = parseClipboard(text);
    if (isEmpty) onPasteIntoEmpty(block);                              // a whole table: confirm its header rows first
    else onChange(pasteBlock(d, row, col, block));
  }
  const head = (label: string, render: (j: number) => React.ReactNode, cls = "") =>
    <tr className={"wb-meta-row " + cls}><th scope="row">{label}</th>{d.columns.map((col, j) => <th key={col.key} className={j === c ? "sel" : ""}>{render(j)}</th>)}</tr>;

  return <div className="wb-grid">
    <div className="wb-grid-tools" role="toolbar" aria-label="Table editing">
      <span className="hint">Row {r + 1}</span>
      <button className="subtle" onClick={() => { onChange(insertRow(d, r)); }}>Insert row</button>
      <button className="subtle" disabled={d.cells.length <= 1} onClick={() => onChange(deleteRow(d, r))}>Delete row</button>
      <button className="subtle" onClick={() => onChange(appendRows(d, 10))}>+10 rows</button>
      <span className="hint">Column {columnLetter(c)}</span>
      <button className="subtle" onClick={() => onChange(insertColumn(d, c + 1))}>Insert column</button>
      <button className="subtle" disabled={d.columns.length <= 2} onClick={() => onChange(deleteColumn(d, c))}>Delete column</button>
    </div>
    <datalist id="wb-quantities">{QUANTITY_SUGGESTIONS.map(q => <option key={q} value={q}/>)}</datalist>
    <datalist id="wb-units">{UNIT_SUGGESTIONS.map(u => <option key={u} value={u}/>)}</datalist>
    <div className="wb-grid-scroll" ref={box} style={{maxHeight: VIEW_H + 170}} onScroll={e => windowed && setTop(Math.max(0, e.currentTarget.scrollTop - 170))}>
      <table className="data-table wb-table" aria-label={`Data table ${d.title}`}>
        <thead>
          <tr className="wb-letters"><th></th>{d.columns.map((col, j) => <th key={col.key} className={j === c ? "sel" : ""}>{columnLetter(j)}</th>)}</tr>
          {head("Plot", j => { const key = d.columns[j].key, role = roleOf(d, key);
            return <select className={"wb-role role-" + (role || "none")} aria-label={`Plot role column ${columnLetter(j)}`} value={role}
              onChange={e => onChange(setRole(d, key, e.target.value as Role))}>
              <option value="">—</option><option value="x">X</option><option value="y">Y</option><option value="y2">Y right</option></select>; })}
          {head("Name", j => <input size={8} aria-label={`Name column ${columnLetter(j)}`} value={d.columns[j].name} placeholder={`Column ${columnLetter(j)}`}
            onFocus={() => setSel({r, c: j})} onChange={e => onChange(setColumn(d, j, {name: e.target.value}))}/>)}
          {head("Quantity", j => <input size={8} aria-label={`Quantity column ${columnLetter(j)}`} list="wb-quantities" value={d.columns[j].quantity} placeholder="not set"
            className={d.columns[j].quantity.trim() ? "" : "unset"} onFocus={() => setSel({r, c: j})} onChange={e => onChange(setColumn(d, j, {quantity: e.target.value}))}/>)}
          {head("Unit", j => <input size={8} aria-label={`Unit column ${columnLetter(j)}`} list="wb-units" value={d.columns[j].unit} placeholder="not set"
            className={d.columns[j].unit.trim() ? "" : "unset"} onFocus={() => setSel({r, c: j})} onChange={e => onChange(setColumn(d, j, {unit: e.target.value}))}/>, "wb-units-row")}
        </thead>
        <tbody>
          {first > 0 && <tr style={{height: first * ROW_H}} aria-hidden="true"><td colSpan={d.columns.length + 1}/></tr>}
          {d.cells.slice(first, last).map((row, k) => { const i = first + k;
            return <tr key={i} className={i === r ? "sel" : ""}><th scope="row">{i + 1}</th>{row.map((v, j) => {
              const state = cellState(v);
              return <td key={j} className={state === "invalid" ? "invalid" : ""}><input size={8} data-cell={`${i}:${j}`} aria-label={`Row ${i + 1} column ${columnLetter(j)}`}
                inputMode="decimal" value={v} title={state === "invalid" ? "Not a number: shown as a gap in the plot" : undefined}
                onFocus={() => setSel({r: i, c: j})} onKeyDown={e => keys(e, i, j)} onPaste={e => paste(e, i, j)}
                onChange={e => onChange(setCell(d, i, j, e.target.value))}/></td>; })}</tr>; })}
          {last < d.cells.length && <tr style={{height: (d.cells.length - last) * ROW_H}} aria-hidden="true"><td colSpan={d.columns.length + 1}/></tr>}
        </tbody>
      </table>
    </div>
    <p className="hint">Type or paste values (a block copied from Excel or Origin fills from the selected cell). Enter moves down. Red cells are not numbers and appear as gaps in the plot.</p>
  </div>;
}
