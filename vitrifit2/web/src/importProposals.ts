/** Proposals for an import, read from what the file and its name state. Pure functions, no React.
 *
 * A proposal always carries its evidence, and nothing is applied before the researcher accepts it. A name that fits more than one
 * quantity, two units that disagree or two temperatures give a question instead of a value. Units come only from text that states
 * a unit; a column without one stays "not set". Values, rows and header cells are never changed here. */
import {type HeaderLayout, type WbDataset, cellNumber, cellState, columnLetter, commaToPoint} from "./workbookModel.ts";

export type Question = {field: "quantity" | "unit"; text: string};
export type ColumnChoice = {name: string; quantity: string; unit: string; evidence: string[]; questions: Question[];
  /** What the file itself says, kept beside a correction. */ stated: string};
export type Reading = {value: string; unit: string};
/** An unclear temperature stays empty: `question` says why, and `readings` are the values that a person may choose for this file. */
export type TemperatureChoice = Reading & {evidence: string; question: string; readings: Reading[]};
export type SampleChoice = {value: string; evidence: string};

// ------------------------------------------------------------------ units
const UNITS = ["s", "min", "h", "°C", "K", "Pa", "kPa", "MPa", "GPa", "Pa·s", "%", "Hz", "rad/s", "N", "mm", "µm", "mg", "µg", "g", "mW", "W",
  "W/g", "mW/mg", "mW/g", "W/kg", "cm⁻¹", "m⁻¹", "AU", "a.u."];
/** Other spellings of the same unit. Case matters for symbols: mPa is not MPa, and S is not s. */
const SPELLINGS: Record<string, string> = {sec: "s", secs: "s", second: "s", seconds: "s", mins: "min", minute: "min", minutes: "min",
  hr: "h", hrs: "h", hour: "h", hours: "h", degC: "°C", "deg C": "°C", "℃": "°C", "ºC": "°C", "cm-1": "cm⁻¹", "cm^-1": "cm⁻¹", "1/cm": "cm⁻¹", um: "µm", "μm": "µm", "μg": "µg"};
const WORDS = new Set(["sec", "secs", "second", "seconds", "mins", "minute", "minutes", "hr", "hrs", "hour", "hours"]);
export function knownUnit(text: string): string | null {
  const t = text.trim().replace(/^[([]\s*(.*?)\s*[)\]]$/, "$1");
  if (UNITS.includes(t)) return t;
  if (Object.hasOwn(SPELLINGS, t)) return SPELLINGS[t];
  return WORDS.has(t.toLowerCase()) ? SPELLINGS[t.toLowerCase()] : null;
}
/** The unit written in a name: "Time (s)", "E [MPa]" or "time_s". Anything else in brackets stays part of the name. */
export function unitInName(header: string): {name: string; unit: string; text: string} | null {
  const m = /^(.+?)\s*(?:\(([^()]+)\)|\[([^[\]]+)\])$/.exec(header.trim()) ?? /^(.+)_([^_\s]+)$/.exec(header.trim());
  const text = m?.[2] ?? m?.[3], unit = text ? knownUnit(text) : null;
  return m && text && unit ? {name: m[1].trim(), unit, text: text.trim()} : null;
}

/** Units that the app does not use, or not in this spelling. They are recognized only to ask, never converted or proposed. */
const OTHER_UNITS = new Set(["ms", "us", "µs", "μs", "ns", "d", "day", "days", "psi", "ksi", "Psi", "PSI", "bar", "mbar", "atm", "mPa", "hPa", "Mpa", "mpa", "MPA", "kpa", "KPa", "KPA",
  "pa", "PA", "gpa", "Gpa", "GPA", "F", "°F", "degF", "deg F", "C", "deg", "S", "M", "H", "Min", "MIN", "msec", "millisecond", "milliseconds", "P", "cP", "kN", "mN", "cm", "m", "nm", "in", "kg", "dyn/cm2", "dyn/cm²", "dyne/cm2", "dyne/cm²"]);
/** What a name states where its unit stands, also when the app does not know it: "Time (ms)", "time_ms" or "Time / ms". */
export function unitTextInName(header: string): string {
  const h = header.trim();
  if (RULES.some(r => r.names.includes(plain(h)))) return "";      // "G(t)" and "tan(δ)" are names
  const bracket = /^.+?\s*(?:\(([^()]+)\)|\[([^[\]]+)\])$/.exec(h);
  if (bracket) return (bracket[1] ?? bracket[2]).trim();
  const other = /^(.+)_([^_\s]+)$/.exec(h) ?? /^(.+?)\s*\/\s*(\S+)$/.exec(h), text = other?.[2] ?? "";
  if (!text || (h.includes("/") && !RULES.some(r => r.names.includes(plain(other![1]))))) return "";   // "Heat flow W/g" is no "/ g"
  return knownUnit(text) || OTHER_UNITS.has(text) ? text : "";
}

// ------------------------------------------------------------------ quantities
const TIME = ["s", "min", "h"], STRESS = ["Pa", "kPa", "MPa", "GPa"], RATIO = ["1", "%"];
type Rule = {quantity: string; units: string[]; names: string[]; /** the name counts only together with one of the units */ needsUnit?: boolean};
/** Each name here means one quantity in this app. A general word belongs in UNCLEAR. */
const RULES: Rule[] = [
  {quantity: "Time", units: TIME, names: ["time", "elapsed time", "test time", "step time"]},
  {quantity: "Time", units: TIME, names: ["elapsed"], needsUnit: true},
  {quantity: "Temperature", units: ["°C", "K"], names: ["temperature", "sample temperature"]},
  {quantity: "Relaxation modulus", units: STRESS, names: ["relaxation modulus", "stress relaxation modulus", "g(t)", "e(t)"]},
  {quantity: "Normalized modulus", units: RATIO, names: ["normalized modulus", "normalised modulus"]},
  {quantity: "Storage modulus", units: STRESS, names: ["storage modulus"]},
  {quantity: "Loss modulus", units: STRESS, names: ["loss modulus"]},
  {quantity: "Shear modulus", units: STRESS, names: ["shear modulus"]},
  {quantity: "Tensile modulus", units: STRESS, names: ["tensile modulus"]},
  {quantity: "Loss factor (tan δ)", units: RATIO, names: ["loss factor", "tan δ", "tan delta", "tan(delta)", "tan(δ)"]},
  {quantity: "Angular frequency", units: ["rad/s"], names: ["angular frequency"]},
  {quantity: "Frequency", units: ["Hz"], names: ["frequency"]},
  {quantity: "Wavenumber", units: ["cm⁻¹", "m⁻¹"], names: ["wavenumber", "wavenumbers"]},
  {quantity: "Absorbance", units: ["AU", "a.u.", "1"], names: ["absorbance"]},
  {quantity: "Transmittance", units: ["%", "1"], names: ["transmittance"]},
];
const UNCLEAR: Record<string, string> = {
  modulus: "can be a relaxation, storage, shear or tensile modulus",
  "e": "can be a relaxation, storage or tensile modulus", "g": "can be a relaxation or shear modulus",
  t: "can be time or temperature", temp: "can be a sample, set or furnace temperature",
  stress: "is not a modulus. Relaxation fits need the relaxation modulus",
};
const plain = (name: string) => name.trim().replace(/\s+/g, " ").toLowerCase();
const row = (i: number) => `row ${i + 1}`;

/** One proposal per column, from the names row and the units row that are chosen in the layout. */
export function readColumns(grid: string[][], layout: HeaderLayout): ColumnChoice[] {
  const width = grid.reduce((w, r) => Math.max(w, r.length), 0);
  const cell = (r: number | null, i: number) => r === null ? "" : (grid[r]?.[i] ?? "").trim();
  const out = Array.from({length: width}, (_, i): ColumnChoice => {
    const header = cell(layout.namesRow, i), stated = cell(layout.unitsRow, i), inName = unitInName(header), text = unitTextInName(header);
    const c: ColumnChoice = {name: header, quantity: "", unit: "", evidence: [], questions: [], stated: ""};
    if (stated) {
      const known = knownUnit(stated);
      // A unit that the app does not know still disagrees. Only the same text, or C for °C, is the same unit.
      if (text && text !== stated && (knownUnit(text) ?? text) !== known && !(text === "C" && known === "°C"))
        c.questions.push({field: "unit", text: `The name states ${text}, ${row(layout.unitsRow!)} states ${stated}. Set the unit.`});
      else {
        c.unit = known ?? stated;
        c.evidence.push(`${row(layout.unitsRow!)} states “${stated}”` + (known === stated ? "" : known ? `, written ${known} here` : ", kept as written"));
      }
    } else if (inName) { c.unit = inName.unit; c.evidence.push(`the name states “${inName.text}”` + (inName.text === inName.unit ? "" : `, written ${inName.unit} here`)); }
    else if (OTHER_UNITS.has(text)) c.questions.push({field: "unit", text: `The name “${header}” states ${text}, which is not a unit that VitriFit converts. Set the unit.`});
    if (inName) c.name = inName.name;
    const word = plain(c.name), rule = RULES.find(r => r.names.includes(word) && (!r.needsUnit || r.units.includes(c.unit)));
    if (rule && c.unit && !rule.units.includes(c.unit))
      c.questions.push({field: "quantity", text: `“${c.name}” with the unit ${c.unit} is unclear. ${rule.quantity} uses ${rule.units.join(", ")}.`});
    else if (rule) { c.quantity = rule.quantity; c.evidence.unshift(`the name is “${c.name}”`); }
    else if (Object.hasOwn(UNCLEAR, word)) c.questions.push({field: "quantity", text: `“${c.name}” ${UNCLEAR[word]}. Choose the quantity.`});
    return c;
  });
  // Two columns for one quantity: the file does not say which one is meant.
  for (const quantity of new Set(out.map(c => c.quantity).filter(Boolean))) {
    const same = out.filter(c => c.quantity === quantity);
    if (same.length < 2) continue;
    const letters = same.map(c => columnLetter(out.indexOf(c))).join(" and ");
    for (const c of same) { c.quantity = ""; c.questions.push({field: "quantity", text: `Columns ${letters} could both be ${quantity}. Choose the quantities.`}); }
  }
  for (const c of out) c.stated = c.evidence.join("; ");
  return out;
}
/** A value set by a person or copied from another file, with what this file states still beside it. */
export const changed = (c: ColumnChoice, patch: Partial<ColumnChoice>, reason: string): ColumnChoice => ({...c, ...patch, evidence: [reason, ...(c.stated ? ["in the file: " + c.stated] : [])]});
export const openQuestions = (c: ColumnChoice) => c.questions.filter(q => !c[q.field].trim());

// ------------------------------------------------------------------ temperature and sample
// "160C", "160 °C" or "433K" as its own part of the filename. "5C-min" is a rate, and "A160C" may be a sample code.
const JOIN = "to|until|till|through|thru|and|or|vs|bis|und";
/** Text that touches the number and still makes it part of a range, a list or a difference: "140,160C", "(140)160C", "140to160C", "140C160C", "Tg40C". */
const TOUCHES = String.raw`(?<=\d[.,)\]]|\d(?:°?C|℃|degC|K)|(?:^|[^\p{L}])(?:[tT][gGmMvVcC]|RT|(?:from|${JOIN})))`;
const IN_NAME = new RegExp(String.raw`(?:(?<![\p{L}\d.,)\]])|${TOUCHES})(\d+(?:\.\d+)?)(?:\s?(°C|℃|degC)|(C|K))(?![\p{L}\d]|[\s_\-./]*(?:per[\s_-]*)?(?:min|s|sec|h)(?![\p{L}]))`, "gu");
/** The same units in other spellings. They are asked about only beside another number, so that "film_160celsius" stays unread. */
const OTHER_SPELLING = "[ºo˚]\\s?[CFK](?!\\p{L})|(?:deg(?:rees?)?[\\s_.]*)?(?:celsius|centigrade|fahrenheit|kelvin)(?!\\p{L})";
const SECOND_SPELLED = new RegExp(`\\d\\s?(?:${OTHER_SPELLING}|(?:°\\s?|deg\\s?)?[CFK](?!\\p{L}))`, "iu");
const TOUCHED = new RegExp(TOUCHES + "$", "u");
const DASH = "[-‐‑‒–—―−﹣－]", SIGN = new RegExp(`(\\s?)(${DASH})(\\s?)$`), RANGE = new RegExp(`(?:^|[^\\p{L}\\d.])\\d+(?:\\.\\d+)?\\s*${DASH}\\s*$`, "u");
/** Numbers and words beside a temperature that make it the end of a range, a second temperature or a difference from another one.
 * Whatever cannot be told apart is asked about, whichever word or specimen name stands before it. */
const WORD_END = String.raw`(?:^|[^\p{L}])`, NO_WORD = String.raw`(?![\p{L}])`;
const RANGE_BEFORE = new RegExp(`${WORD_END}(?:from|between|(?:${JOIN}))[\\s_]*$|[→⇒➝➔…]\\s*$`, "iu");
const RANGE_AFTER = new RegExp(`^[\\s_]*(?:[→⇒➝➔…]|[.]{2}|(?:${JOIN})[\\s_]*(?:\\d|RT${NO_WORD}|T[gmvc]${NO_WORD})|[\\s_]*${DASH}[\\s_]*[1-9]\\d{1,2}(?![\\d.]|[\\s_]*\\p{L})|[\\s_]+[1-9]\\d\\d(?![\\d.]|[\\s_]*[\\p{L}%]))`, "iu");
const DATE = /(?<!\d)(?:(?:19|20)\d\d([-_.])(?:0?[1-9]|1[0-2])\1(?:0?[1-9]|[12]\d|3[01])|(?:0?[1-9]|[12]\d|3[01])([-_.])(?:0?[1-9]|[12]\d|3[01])\2(?:19|20)\d\d)(?!\d)/g;
/** Words that do not make the number after them a sample code: "film140_160C" is read like "film 140_160C". */
const LABEL = new RegExp(`${WORD_END}(?:T|T[gmvc]|at|from|between|${JOIN}|run|rep|replicate|sample|specimen|film|test|batch|lot|series|no|nr|exp|scan|part)$`, "iu");
const UNIT_AFTER = /^[\s_]*(?:%|(?:s|sec|min|h|hr|d|days?|[kMG]?Pa|Hz|N|mm|cm|nm|[µμ]m|um|m?g|kg|wt|mol|vol|phr|rpm|eq)(?!\p{L}))/u;
/** Another number of the name that may be a temperature or a part of this one, anywhere in the name. These are none: a date, a number with a unit,
 * a code such as EP50, a number of four or more digits, one with a leading zero, and a single digit 1 to 9 unless a sign such as "," or "→" joins it
 * to the temperature or both can be one split number ("4 0C", "1_60C"). */
function otherNumber(stem: string, at: number, end: number, split: boolean): boolean {
  // Other temperatures of the name are compared with this one later.
  const known = [...stem.matchAll(DATE), ...stem.matchAll(IN_NAME)].map(d => [d.index, d.index + d[0].length]);
  return [...stem.matchAll(/\d+(?:\.\d+)?/g)].some(m => {
    const from = m.index, to = from + m[0].length, before = stem.slice(0, from), after = stem.slice(to), whole = m[0].split(".")[0];
    if (from < end && to > at || known.some(([a, b]) => from >= a && to <= b)) return false;
    if (/\p{L}$/u.test(before) && !LABEL.test(before)) return false;
    if (UNIT_AFTER.test(after) || /^\p{L}/u.test(after) && !new RegExp(`^(?:${JOIN}|deg|[CFK](?!\\p{L})|${OTHER_SPELLING})`, "iu").test(after)) return false;
    const between = to <= at ? stem.slice(to, at) : stem.slice(end, from);
    if (/^[^\p{L}\d]*[^\p{L}\d\s_.#()[\]\-‐-―−%][^\p{L}\d]*$/u.test(between)) return true;
    if (whole.length > 3 || /^0\d/.test(whole)) return false;
    return whole.length > 1 || m[0] === "0" || split && to <= at && /^[\s_]*$/.test(between);
  });
}
const RELATIVE_BEFORE = new RegExp(`${WORD_END}(?:plus|above|over|under|offset|delta|[dΔ∆]T|T[gmvc])[\\s_=]*$`, "iu");
const RELATIVE_AFTER = new RegExp(`^[\\s_-]*(?:above|below|over|under|plus|minus|from|past|higher|lower|hotter|colder|offset|delta|relative)${NO_WORD}`, "iu");
/** A reference temperature anywhere in the name: "20C_Tg", "Tg film 20C", "RT_160C". */
const REFERENCE = new RegExp(`${WORD_END}(?:(?:[dΔ∆]|delta[\\s_]*)?T(?:[gmvcαx]|ref)|RT|glass[\\s_-]*transition)${NO_WORD}`, "iu");
/** `doubt` says why this may mean something else; `readings` are then the possible values. `code`: it may not be a temperature at all. */
type Found = Reading & {text: string; at: number; end: number; doubt: string; readings: Reading[]; code: boolean};
const kelvin = (r: Reading) => cellNumber(r.value)! + (r.unit === "K" ? 0 : 273.15);
/** The reason that a typed or read temperature cannot be used, or "". */
export function temperatureProblem(value: string, unit: string): string {
  const t = value.trim();
  if (!t) return "";
  if (cellNumber(t) === null) return `The temperature “${t}” is not a number. Correct or clear it.`;
  return kelvin({value: t, unit}) <= 0 ? `The temperature ${t} ${unit} is not above absolute zero. Correct or clear it.` : "";
}
const show = (r: Reading) => `${r.value} ${r.unit}`;
export function temperaturesInName(stem: string): Found[] {
  return [...stem.matchAll(IN_NAME)].map(m => {
    const unit = m[3] === "K" ? "K" : "°C", before = stem.slice(0, m.index), sign = SIGN.exec(before), plus: Reading = {value: m[1], unit}, minus: Reading = {value: "-" + m[1], unit};
    const lead = sign ? before.slice(0, sign.index) : before, text = (sign ? sign[2] + sign[3] : /[+±~<>≤≥]\s?$/.exec(before)?.[0] ?? "") + m[0], quoted = `“${text}” in the filename`;
    const found = (value: Reading, doubt = "", readings: Reading[] = [], code = false): Found =>
      ({...value, text, at: m.index - (text.length - m[0].length), end: m.index + m[0].length, doubt, readings: readings.filter(r => kelvin(r) > 0), code});
    // The number before a comma or a bracket may be a part of this one ("22,5C"), so no value is offered.
    if (TOUCHED.test(before)) return found(plus, `${quoted} is joined to the text before it`, [], true);
    if (RANGE.test(before)) return found(plus, `${quoted} may be the end of a range or a temperature`, [plus], true);
    // The other temperature is written in a form that is not read ("140ºC-160C"), so neither value is offered.
    if (SECOND_SPELLED.test(before + "|" + stem.slice(m.index + m[0].length)) && !new RegExp(IN_NAME).test(before + "|" + stem.slice(m.index + m[0].length)))
      return found(plus, `${quoted} may be one end of a range or one of several temperatures`, [], true);
    // Only a sign that stands apart from the word before it is a minus sign, as in "film_-40C".
    if (sign && (!/^[-−]$/.test(sign[2]) || sign[3] || /[\p{L}\d.,)\]\-–—−]$/u.test(lead) && !sign[1])) return found(plus, `${quoted} can mean ${show(minus)}, or ${show(plus)} after a separator`, [minus, plus]);
    if (!sign && /[+±~<>≤≥]\s?$/.test(before)) return found(plus, `${quoted} may be relative to another temperature`, [plus], /\d\s*[+±~<>≤≥]\s?$/.test(before) || REFERENCE.test(stem));
    if (!sign && /(?:^|[^\p{L}])(?:minus|neg|negative|below|sub)[\s_]*$/iu.test(before)) return found(plus, `“${before.split(/[\s_]+/).filter(Boolean).pop()} ${m[0]}” in the filename may mean ${show(minus)}`, [minus, plus]);
    const after = stem.slice(m.index + m[0].length);
    if (RELATIVE_BEFORE.test(lead) || RELATIVE_AFTER.test(after) || (REFERENCE.test(stem) && !RANGE_BEFORE.test(lead) && !RANGE_AFTER.test(after))) return found(sign ? minus : plus, `${quoted} may be relative to another temperature`, [sign ? minus : plus], true);
    if (RANGE_BEFORE.test(lead) || RANGE_AFTER.test(after)) return found(sign ? minus : plus, `${quoted} may be one end of a range or one of several temperatures`, [sign ? minus : plus], true);
    if (otherNumber(stem, lead.length, m.index + m[0].length, !sign && Number(m[1]) < 100))
      return found(sign ? minus : plus, `${quoted} stands beside another number, which may belong to it or be a second temperature`, [sign ? minus : plus], true);
    const value = sign ? minus : plus;
    if (kelvin(value) <= 0) return found(value, `${quoted} is not above absolute zero`, [], true);
    if (/\.\d\d/.test(m[1])) return found(value, `${quoted} can be one number or two`, [value], true);
    if (m[3] === "K") return found(value, `${quoted} can be a temperature in kelvin or a molar mass`, [value], true);
    return found(value);
  });
}
/** Every filled row that is not imported as data, the names and units rows included. */
const outside = (grid: string[][], layout: HeaderLayout) => grid.map((cells, i) => ({i, cells: cells.map(c => c.trim())}))
  .filter(({i, cells}) => (i < layout.dataRow || i >= (layout.endRow ?? grid.length)) && cells.some(Boolean));
const KEYWORD = /(?<!\p{L})temp(?:erature)?s?(?!\p{L})|°\s?C|℃|degC/iu;
const STATED = /^(?:test |set |isothermal |measurement )?temp(?:erature|\.)?\s*(?:[([]\s*(.+?)\s*[)\]])?\s*[:=]?\s*(.*)$/i;
/** The temperature that one line states, or a doubt when the line speaks of a temperature with a number that cannot be read safely. */
function temperatureInRow(i: number, cells: string[]): {value?: Reading; doubt?: string; evidence: string} | null {
  const filled = cells.filter(Boolean), line = filled.join(" "), quoted = `${row(i)} states “${line.slice(0, 60)}${line.length > 60 ? "…" : ""}”`;
  if (!(KEYWORD.test(line) || /\d\s?C(?![\p{L}\d])/u.test(line)) || !/\d/.test(line)) return null;
  const key = STATED.exec(filled[0]), parts = key ? [key[2], ...filled.slice(1)].filter(Boolean) : [];
  const m = /^([+\-−]?\d+(?:[.,]\d+)?)\s*(\D*)$/.exec(parts[0] ?? ""), units = [m?.[2], key?.[1], ...parts.slice(1)].map(u => u?.trim()).filter((u): u is string => !!u);
  const named = units.map(u => u === "C" ? "°C" : knownUnit(u));
  if (m && units.length === 1 && (named[0] === "°C" || named[0] === "K")) {
    const value = {value: commaToPoint(m[1]).replace("−", "-").replace(/^\+/, ""), unit: named[0]};
    return kelvin(value) > 0 ? {value, evidence: `${row(i)} states ${show(value)}`} : {doubt: `${quoted}, which is not above absolute zero`, evidence: ""};
  }
  return {doubt: `${quoted}, which may be another temperature`, evidence: ""};
}

/** The temperature that the filename or a line outside the table states. A file with a temperature column has no single one.
 * One doubtful or different statement is enough to leave the value empty. */
export function readTemperature(stem: string, grid: string[][], layout: HeaderLayout, columns: ColumnChoice[]): TemperatureChoice {
  const none: TemperatureChoice = {value: "", unit: "°C", evidence: "", question: "", readings: []};
  // A names row that holds numbers may be a line about the test, such as "Temperature, 150, C".
  if (columns.some(c => c.quantity === "Temperature" || /^temp/i.test(c.name)) && !columns.some(c => /^[+\-−]?\d/.test(c.name))) return none;
  const names = temperaturesInName(stem), rows = outside(grid, layout).flatMap(({i, cells}) => temperatureInRow(i, cells) ?? []);
  const found = [...names.map(f => ({value: f.value, unit: f.unit, evidence: `“${f.text}” in the filename`})), ...rows.flatMap(r => r.value ? [{...r.value, evidence: r.evidence}] : [])];
  const doubts = [...names, ...rows].flatMap(f => f.doubt ? [f.doubt] : []);
  const readings = [...names.flatMap(f => f.doubt ? f.readings : [{value: f.value, unit: f.unit}]), ...rows.flatMap(r => r.value ? [r.value] : [])]
    .filter((r, i, all) => all.findIndex(x => Number(x.value) === Number(r.value) && x.unit === r.unit) === i);
  const several = new Set(found.map(f => Number(f.value) + f.unit)).size > 1 ? [`Several temperatures are stated: ${found.map(f => f.evidence).join("; ")}`] : [];
  const reasons = [...doubts, ...several];
  if (reasons.length) return {...none, readings, question: reasons.map(r => r[0].toUpperCase() + r.slice(1) + ".").join(" ") + " Enter the test temperature."};
  return found.length ? {value: found[0].value, unit: found[0].unit, evidence: found.map(f => f.evidence).join("; "), question: "", readings: []} : none;
}
const above = (grid: string[][], layout: HeaderLayout) => outside(grid, layout).filter(({i}) => i < Math.min(layout.namesRow ?? layout.dataRow, layout.unitsRow ?? layout.dataRow, layout.dataRow));
/** The sample a line above the table names, or the filename without its temperature when nothing else has to be left out. */
export function readSample(stem: string, grid: string[][], layout: HeaderLayout): SampleChoice {
  for (const {i, cells} of above(grid, layout))
    if (/^(?:sample|specimen)(?: name| id)?\s*:?$/i.test(cells[0] ?? "") && cells[1] && cells.slice(2).every(c => !c)) return {value: cells[1], evidence: `${row(i)} names it`};
  const found = temperaturesInName(stem);
  if (found.length !== 1 || found[0].code || SECOND_SPELLED.test(stem.slice(0, found[0].at) + "|" + stem.slice(found[0].end))) return {value: "", evidence: ""};
  const trim = (s: string) => s.replace(/^[\s_\-‐-―−.,+]+|[\s_\-‐-―−.,+]+$/g, ""), before = trim(stem.slice(0, found[0].at)), after = trim(stem.slice(found[0].end));
  const value = before && after ? "" : before || after;
  return /\p{L}/u.test(value) ? {value, evidence: "the filename without its temperature"} : {value: "", evidence: ""};
}

// ------------------------------------------------------------------ what an import keeps and leaves out
export type Facts = {rows: number; data: number; header: number; blank: number; notes: string[]; stop: string};
const cache = new WeakMap<HeaderLayout, {grid: string[][]; facts: Facts}>();
/** Accounts for every row of the file. `notes` need a look at this file; `stop` prevents the import. */
export function importFacts(grid: string[][], layout: HeaderLayout): Facts {
  const old = cache.get(layout);
  if (old?.grid === grid) return old.facts;
  const end = Math.min(layout.endRow ?? grid.length, grid.length), filled = (r: string[]) => r.some(c => c.trim());
  const width = grid.reduce((w, r) => Math.max(w, r.length), 0), point = (c: string) => layout.decimalComma ? commaToPoint(c) : c;
  const skipped: number[] = [], tail: number[] = [];
  let data = 0, header = 0, blank = 0, text = 0, first = "";
  grid.forEach((cells, i) => {
    if (!filled(cells)) blank++;
    else if (i === layout.namesRow || i === layout.unitsRow) header++;
    else if (i < layout.dataRow) skipped.push(i + 1);
    else if (i >= end) tail.push(i + 1);
    else {
      data++;
      cells.forEach((c, j) => { if (cellState(point(c)) === "invalid") { text++; first ||= `row ${i + 1}, column ${columnLetter(j)}: “${c.trim().slice(0, 30)}”`; } });
    }
  });
  const list = (rows: number[]) => (rows.length > 1 ? "Rows " : "Row ") + (rows.length > 4 ? `${rows[0]}–${rows[rows.length - 1]} (${rows.length} rows)` : rows.join(", "));
  const notes: string[] = [];
  if (skipped.length) notes.push(`${list(skipped)} above the data ${skipped.length > 1 ? "are" : "is"} not imported as values. Check that ${skipped.length > 1 ? "they hold" : "it holds"} no measurement.`);
  if (tail.length) notes.push(`${list(tail)} after the table ${tail.length > 1 ? "are" : "is"} not imported.`);
  if (text) notes.push(`${text} cell${text > 1 ? "s are" : " is"} not a number (${first}). Kept as written and shown as a gap.`);
  const at = [layout.namesRow, layout.unitsRow].filter((r): r is number => r !== null);
  const stop = !grid.some(filled) ? "This sheet is empty. Choose another sheet or file." :
    at.length === 2 && at[0] === at[1] ? "Choose different rows for names and units." :
    at.some(r => r >= layout.dataRow) ? "The first data row must follow the names and units rows." :
    !data ? "No data rows were found. Check “Data starts at” and the decimal mark, or export the file again." :
    width < 2 ? "Only one column was found. A dataset needs at least two. Check the column separator of the export." :
    width > 32 ? `The file has ${width} columns. A dataset can be saved with up to 32. Export fewer columns.` : "";
  const facts = {rows: grid.length, data, header, blank, notes, stop};
  cache.set(layout, {grid, facts});
  return facts;
}

/** Applies accepted names, quantities and units. Cells and imported headers stay as they are. */
export const withChoices = (d: WbDataset, columns: ColumnChoice[]): WbDataset => ({...d, columns: d.columns.map((c, i) => columns[i]
  ? {...c, name: columns[i].name.trim(), quantity: columns[i].quantity.trim(), unit: columns[i].unit.trim()} : c)});

// ------------------------------------------------------------------ settings confirmed earlier
/** Settings that a researcher confirmed for exactly these header cells. They are offered again and never applied on their own.
 * Temperatures and sample names belong to one file and are not remembered. */
export type Remembered = {columns: {quantity: string; unit: string}[]; at: string};
type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const KEY = "vitrifit-import-columns", LIMIT = 40;
export const headerKey = (grid: string[][], layout: HeaderLayout) =>
  JSON.stringify([layout.namesRow, layout.unitsRow].map(r => r === null ? null : (grid[r] ?? []).map(c => c.trim())));
const readAll = (store: Store): Record<string, Remembered> => {
  try { const v = JSON.parse(store.getItem(KEY) ?? "{}"); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch { return {}; }
};
const widthOf = (grid: string[][]) => grid.reduce((w, r) => Math.max(w, r.length), 0);
/** Every column has a name. Only then can settings be offered for another file. */
const named = (grid: string[][], layout: HeaderLayout) => layout.namesRow !== null && Array.from({length: widthOf(grid)}, (_, i) => grid[layout.namesRow!]?.[i]?.trim()).every(Boolean);
/** The same named headers and as many columns, so that column B of one file is column B of the other. */
export const sameHeaders = (a: {grid: string[][]; layout: HeaderLayout}, b: {grid: string[][]; layout: HeaderLayout}) =>
  named(a.grid, a.layout) && named(b.grid, b.layout) && widthOf(a.grid) === widthOf(b.grid) && headerKey(a.grid, a.layout) === headerKey(b.grid, b.layout);
export function remember(store: Store, grid: string[][], layout: HeaderLayout, columns: ColumnChoice[], at: string) {
  if (!named(grid, layout) || !columns.some(c => c.quantity.trim())) return;
  const key = headerKey(grid, layout), {[key]: _, ...others} = readAll(store);
  const entries = [...Object.entries(others), [key, {at, columns: columns.map(c => ({quantity: c.quantity.trim(), unit: c.unit.trim()}))}]].slice(-LIMIT);
  try { store.setItem(KEY, JSON.stringify(Object.fromEntries(entries))); } catch { /* private window or full: not remembered */ }
}
/** Only when it differs from what the file already states, so there is something to choose. */
export function recall(store: Store, grid: string[][], layout: HeaderLayout, columns: ColumnChoice[]): Remembered | null {
  if (!named(grid, layout)) return null;
  const all = readAll(store), key = headerKey(grid, layout), found = Object.hasOwn(all, key) ? all[key] : null;
  if (!Array.isArray(found?.columns) || found.columns.length !== columns.length ||
    !found.columns.every(c => typeof c?.quantity === "string" && typeof c?.unit === "string")) return null;
  return found.columns.some((c, i) => c.quantity !== columns[i].quantity || c.unit !== columns[i].unit) ? found : null;
}
export function forget(store: Store) { try { store.removeItem(KEY); } catch { /* storage disabled */ } }
