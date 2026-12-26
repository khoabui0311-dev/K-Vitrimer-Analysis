/** Tables that an instrument writes below each other in one sheet, as Anton Paar RheoCompass exports them: a heading line whose first cell
 * ends with a colon and is followed by the column names, a line of units in brackets, then numbered points. The words may be in any language. */
export type Interval = {result: string; test: string; number: string; names: string[]; units: string[];
  /** Rows as a spreadsheet counts them. */ first_row: number; last_row: number; decimal_comma: boolean};

const RESULT = /^(résultat|result|ergebnis|resultado|risultato)\s*:$/i, TEST = /^(test|versuch|prueba|prova|essai)\s*:$/i, UNIT = /^\[.*\]$/;
export function intervals(cells: string[][]): Interval[] {
  const out: Interval[] = [];
  let result = "", test = "";
  for (let r = 0; r < cells.length; r++) {
    const head = cells[r][0]?.trim() ?? "", row = cells[r];
    if (RESULT.test(head)) result = row[1]?.trim() ?? "";
    else if (TEST.test(head)) { test = row[1]?.trim() ?? ""; result = ""; }
    if (!/:$/.test(head) || row.filter(c => c.trim()).length < 4) continue;
    const at = [1, 2, 3].find(k => (cells[r + k] ?? []).filter(c => UNIT.test(c.trim())).length >= 2);
    if (at === undefined) continue;
    let end = r + at + 1;
    while (end < cells.length && !cells[end][0]?.trim() && /^\d+$/.test(cells[end][1]?.trim() ?? "")) end++;
    if (end === r + at + 1) continue;
    const data = cells.slice(r + at + 1, end), number = cells[r - 1]?.[1]?.trim() ?? "";
    out.push({result, test, number: /^\d+$/.test(number) ? number : "", names: row.map((c, i) => i ? c.trim() : ""),
      units: cells[r + at].map(c => UNIT.test(c.trim()) ? c.trim().slice(1, -1).trim() : ""), first_row: r + at + 2, last_row: end,
      decimal_comma: data.some(d => d.some(c => /^\s*[+-]?\d+,\d+/.test(c)))});
    r = end - 1;
  }
  return out;
}
/** A number of an interval table, whose decimal mark is known. */
export const intervalNumber = (text: string | undefined, comma: boolean) => { const t = (text ?? "").trim(), n = Number(comma ? t.replace(",", ".") : t); return t && Number.isFinite(n) ? n : null; };
