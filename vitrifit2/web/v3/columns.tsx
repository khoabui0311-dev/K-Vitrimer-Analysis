/** Choosing columns, units and rows of a source file. Shared by the methods that read tables. */
import type {ReactNode} from "react";
import {columnLetter} from "../src/workbookModel.ts";
import {Field, NumberInput} from "./ui.tsx";

/** Header texts above the first data row, so a column can be recognised in the list. */
const columnName = (cells: string[][], i: number, first: number) => columnLetter(i) + (cells.slice(Math.max(0, first - 4), first - 1).map(r => r[i]?.trim()).filter(Boolean).map(t => " · " + t).join("")).slice(0, 40);

/** `what` is the quantity and `of` the data it belongs to. An empty unit is one the file does not state. */
export function ColumnPick({what, of, cells, firstRow, column, unit, units, onColumn, onUnit}: {what: string; of: string; cells: string[][]; firstRow: number;
  column: number; unit: string; units: string[]; onColumn: (v: number) => void; onUnit: (v: string) => void}) {
  return <div className="pair">
    <select aria-label={`${what} column of ${of}`} value={column} onChange={e => onColumn(Number(e.target.value))}>
      {Array.from({length: Math.max(cells[0]?.length ?? 0, column + 1)}, (_, i) => <option key={i} value={i}>{columnName(cells, i, firstRow)}</option>)}</select>
    <select aria-label={`${what} unit of ${of}`} className={unit ? "unit" : "unit empty"} value={unit} onChange={e => onUnit(e.target.value)}>
      <option value="" disabled>Unit?</option>{units.map(u => <option key={u}>{u}</option>)}</select></div>;
}

type Rows = {first_row: number; last_row: number; decimal_comma: boolean};
export function RowsPick({pick: p, cells, used, change, children}: {pick: Rows; cells: string[][]; used: number[]; change: (p: Partial<Rows>) => void; children?: ReactNode}) {
  const from = Math.max(1, p.first_row - 3), show = cells.slice(from - 1, p.first_row + 5);
  return <div className="rows">
    <Field label="First data row">{id => <NumberInput id={id} value={p.first_row} min={1} max={p.last_row} onChange={v => v && change({first_row: Math.round(v)})}/>}</Field>
    <Field label="Last data row">{id => <NumberInput id={id} value={p.last_row} min={p.first_row} max={cells.length} onChange={v => v && change({last_row: Math.round(v)})}/>}</Field>
    <label className="check"><input type="checkbox" checked={p.decimal_comma} onChange={e => change({decimal_comma: e.target.checked})}/>The file writes decimals with a comma</label>
    {children}
    <div className="scroll"><table className="preview"><tbody>{show.map((r, i) => <tr key={i} className={from + i < p.first_row ? "head" : ""}><th scope="row">{from + i}</th>
      {r.slice(0, 40).map((c, j) => <td key={j} className={used.includes(j) ? "used" : ""}>{c}</td>)}</tr>)}</tbody></table></div>
  </div>;
}
