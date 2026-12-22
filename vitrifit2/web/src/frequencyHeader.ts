// Frequency units written in a column name. This is the web copy of vitrifit2/frequency_header.py.
// Keep both the same: each must pass tests/fixtures/rheology_frequency_headers.json.
// {L} is a letter, {N} anything else, {B} a word start and {E} a word end.
const CLASSES:Record<string,string>={"{L}":"\\p{L}","{N}":"[^\\p{L}]","{B}":"(?:^|[^\\p{L}])","{E}":"(?!\\p{L})"};
const pattern=(text:string)=>new RegExp(Object.entries(CLASSES).reduce((s,[k,v])=>s.replaceAll(k,v),text),"u");

const WORDS="quetta|ronna|yotta|zetta|exa|peta|tera|giga|mega|kilo|hecto|deca|deka|deci|centi|milli|micro|nano|pico|femto|atto|zepto|yocto|ronto|quecto";
const PREFIX="da|[qryzeptgmkhdcuμnfa]|" + WORDS;
const NAME="frequency|freq|omega|ω|ν|nu|w"; // a quantity written against its unit, as in freqHz
const MINUTE="mins?|minutes?|hrs?|hours?|days?|[mμunpk]s"; // reciprocal times other than 1/s
const TIME="s|secs?|seconds?|h|d|" + MINUTE;
const TURN="revs?|revolutions?|rotations?|cyc|cycles?|turns?|deg|degrees?|counts?|[kmg]?c|r";

const WORD=pattern("{B}({L}+)");
const HERTZ=pattern("^(.*?)(hz|hertz)$");
const RADIAN=pattern("^(.*?)rad(?:ian)?(s|sec|ps)?$");
const PLAIN=pattern("^(?:" + NAME + ")?$");
const SCALE=pattern("^(?:f|" + NAME + ")?(?:" + PREFIX + ")$");
const PER_SECOND=pattern(String.raw`^[\s_]*(?:/|per{E})[\s_]*(?:s|secs?|seconds?){E}(?!\s*(?:[0-9^/]|\(?-1))`);
const SECOND_INVERSE=pattern(String.raw`^(?:[\s·._*-]*(?:s|secs?|seconds?)[\s_]*\^?\s*\(?-1(?![0-9])|[\s·*]+1\s*/\s*(?:s|sec){E}|_s(?:ec)?{E})`);
const INVERSE=pattern(String.raw`^\s*\^?\s*\(?-1(?![0-9])`);
const ANGULAR=pattern(String.raw`ang(?:ular|\.)?[\s_-]*freq|{B}omega{E}|ω`);
const SPACED=pattern(String.raw`{B}(?:da|[QRYZEPTGMkKhdcmuμnazyrqp])(?:[\s_·*]+|-)(?:[Hh](?:[Zz]|ertz)|[Rr]ad){E}`); // k Hz; case matters: A Hz is no unit
const UNSUPPORTED=[
  String.raw`(?:[\[(]\s*f\s+|{B}f\s*[·*]\s*)(?:hz|hertz|rad){E}`,
  "{B}(?:" + WORDS + String.raw`)[\s_-]+(?:hz|hertz|rad)`,
  String.raw`(?:hz|hertz)(?:\s*(?:\^|\*\*|/)|\s+per{E}|\s*-1(?![0-9])|[23](?![0-9]))`,
  String.raw`(?:^|(?![0-9.]){N})[0-9]+(?:[.,][0-9]+)*(?:\s*e[+-]?[0-9]+|\s*\^\s*\(?[+-]?[0-9]+\)?)?\s*[×x*·/]?\s*(?:` + PREFIX + ")?(?:hz|hertz|rad)",
  String.raw`(?:^|[^0-9\s])\s*[×*·]\s*1(?:0|e)`,
  String.raw`(?:[^0-9\s_a-z]\s*|[a-z]\s+)x\s*1(?:0|e)`,
  String.raw`{B}(?:log|lg|ln)[\s_]*(?:10)?[\s_(\[]*(?:f|w|ω|omega|freq|frequency|angular|hz|rad){E}`,
  "{B}(?:f|" + NAME + String.raw`)?(?:r\.?p\.?[msh]|cpm|cps){E}`,
  "(?:{B}(?:" + TURN + String.raw`)|°)[\s_]*(?:/|per{E})[\s_]*(?:` + TIME + "){E}",
  "(?:{B}(?:" + TURN + String.raw`)|°)[\s·._*]*(?:` + TIME + String.raw`)\s*\^?\s*\(?-1(?![0-9])`,
  String.raw`1\s*/\s*(?:h|d|` + MINUTE + "){E}",
  "{B}(?:" + MINUTE + String.raw`)\s*\^?\s*\(?-1(?![0-9])`,
  String.raw`(?:{B}[hd]\s*\^|[\[(]\s*[hd])\s*\(?-1(?![0-9])`,
  "{B}per[\\s_]+(?:" + MINUTE + "){E}",
  String.raw`[\[(]\s*(?:` + TIME + String.raw`)\s*[\])]`,
].map(pattern);

type Declared={hz:boolean; radians:boolean; angular:boolean};

/** The supported units a name declares, or null when it declares an unsupported one. */
function units(name:string):Declared|null {
  let text=name.normalize("NFKC").replace(/[\u00ad\u200b-\u200d\u2060\ufeff]/g,"")
    .replace(/[⋅•∙]/g,"·").replace(/[⁄∕]/g,"/").replace(/[‐‑‒–—−]/g,"-");
  if (SPACED.test(text)) return null;
  text=text.toLowerCase().trim();
  if (UNSUPPORTED.some(p=>p.test(text))) return null;
  let hz=false, radians=false;
  for (const match of text.matchAll(new RegExp(WORD.source,"gu"))) {
    const word=match[1], rest=text.slice(match.index+match[0].length), hertz=HERTZ.exec(word), radian=RADIAN.exec(word);
    if (hertz) {
      if (PLAIN.test(hertz[1])) hz=true;
      else if (hertz[2]==="hz" || SCALE.test(hertz[1])) return null;
    } else if (radian) {
      const tail=radian[2];
      const second=tail==="ps" || (tail==="s" || tail==="sec") && INVERSE.test(rest) ||
        (!tail || tail==="s") && PER_SECOND.test(rest) || !tail && SECOND_INVERSE.test(rest);
      const plain=PLAIN.test(radian[1]);
      if (second && plain) radians=true;
      else if (second || plain || SCALE.test(radian[1])) return null; // any other word ending in rad is no unit
    }
  }
  return {hz,radians,angular:ANGULAR.test(text)};
}

// Units of other quantities, as in header_units.py and shear_header on the server.
const OTHER=["Pa","kPa","MPa","GPa","mPa","N","kN","mm","m","%","pct","fraction","-","mm/mm"];

/** Refuse a name that contradicts the chosen unit, Hz or rad/s. */
export function checkFrequencyHeader(name:string, unit:string) {
  const declared=units(name);
  if (!declared) throw Error("Unsupported source unit in "+name+". Convert the column to Hz or rad/s, then correct its name.");
  const {hz,radians,angular}=declared;
  if (hz && radians) throw Error(name+" declares both Hz and rad/s. Correct the column name.");
  if (hz && unit!=="Hz" || radians && unit!=="rad/s")
    throw Error(name+" declares "+(hz?"Hz":"rad/s")+". Choose the unit the file was exported in.");
  if (angular && unit==="Hz") throw Error(name+" is an angular frequency. Choose rad/s or correct the column name.");
  const text=name.trim(), bracket=/[(\[]\s*([^)\]]+?)\s*[)\]]$/.exec(text)?.[1];
  if ((bracket?OTHER.includes(bracket):OTHER.some(u=>text.endsWith("_"+u))) ||
      /(?:[[(]\s*|_)(?:psi|bar|mbar|dyn\/cm[2²])\s*[\])]?$/i.test(text))
    throw Error("The header of "+name+" conflicts with the declared source unit.");
}
