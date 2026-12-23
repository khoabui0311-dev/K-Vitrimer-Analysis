// Read a frequency column name with one closed grammar. This is the web copy of vitrifit2/frequency_header.py.
// Keep both the same: each must pass tests/fixtures/rheology_frequency_headers.json.
// {L} is a letter, {E} a word end and {N} a one or two digit index such as f1 or Frequency_2, never a factor.
const CLASSES:[string,string][]=[["{N}",String.raw`(?:[\s_]*[0-9]{1,2}(?!\s*[0-9.,/^*×·]))`],["{E}","(?!{L})"],["{L}",String.raw`\p{L}`]];
const pattern=(text:string)=>new RegExp(CLASSES.reduce((s,[k,v])=>s.replaceAll(k,v),text),"uy");
const INVERSE=String.raw`\s*\^?\s*(?:-1|\(-1\))`;
const FREQUENCY="frequency|frequence|fréquence|frecuencia|frequenz|freq|f|ν|nu|w";
const ANGULAR=String.raw`ang(?:ular|\.)?[\s_\-]*(?:frequency|freq)|kreisfrequenz|omega|ω`;
const LABEL=String.raw`(?:log|logarithmic|linear)\s+sweep|sweep|run|test|trial|sample|specimen|replicate|repeat|copy|column|col|`+
  "channel|ch|series|set|data|dataset|raw|measured|nominal|actual|applied|axis|variable|values|value|lab|"+
  "oscillation|oscillatory|oscillating|shear|rheology|rheometer|up|down|forward|reverse|heating|cooling";

// The letter names the token: H, R and I are Hz, rad/s and 1/s. Lower case marks a name that ends in an index.
const TOKENS=([
  ["R",String.raw`rad(?:s|ians?)?(?:[\s_]*(?:/|per{E})[\s_]*(?:s|sec|seconds?)|[\s.·*_\-]*(?:s|sec)`+INVERSE+
    String.raw`|_s(?:ec)?(?:_1)?|ps){E}(?![0-9^])`],
  ["I",String.raw`(?:1\s*/\s*(?:s|sec){E}|(?:s|sec)`+INVERSE+")(?![0-9^])"],
  ["H","(?:hz|hertz){E}(?![0-9^])"],
  ["a","(?:"+ANGULAR+"){E}{N}"],["A","(?:"+ANGULAR+"){E}"],
  ["q","(?:"+FREQUENCY+"){E}{N}"],["Q","(?:"+FREQUENCY+"){E}|(?:frequency|freq)(?=(?:hz|hertz){E})"],
  ["m","(?:"+LABEL+String.raw`){E}[#\-]?{N}`],["L","(?:"+LABEL+"){E}"],
  ["T",String.raw`(?:at\s+)?[0-9]{1,3}\s*°c{E}`],
  ["X","x{E}"],
  ["/","/"],["(",String.raw`[\[(\{]`],[")",String.raw`[\])\}](?:\.[1-9](?![0-9]))?`], // pandas repeats a name as f (Hz).1
  ["",String.raw`[\s_,;:]|[.\-](?![0-9])`],
] as [string,string][]).map(([kind,text])=>[kind,pattern(text)] as const);
// A unit stands in its own bracket, or directly after a name. An index is never read as part of a unit.
const NAME=/^X?(?:[QqAaLmT]|\([LmT]+\)|\([QA]\)|\([HRI][LmT]*\)|(?<=[QA])\/[HRI]|(?<![qamX/(])[HRI])*$/;
const BARE_UNIT=/(?<!\()[HRI]/;
const UNKNOWN=pattern(String.raw`{L}+|[\s\S]`);

const refuse=(name:string,part:string)=>Error("Unsupported source unit in "+name+". '"+part+"' is not a recognised frequency name or unit. "+
  "In the original file, convert the values to Hz or rad/s if needed and name the column, for example, Frequency (Hz). Then import it again.");

/** The supported units a name states, and whether it names an angular frequency. */
export function readFrequencyHeader(name:string) {
  const text=name.replace(/[⁺⁻⁰¹²³⁴-⁹]+/g,m=>"^"+m).replace(/[\x1c-\x1f\x85]/g," ").normalize("NFKC").replace(/[\u00ad\u200b-\u200d\u2060\ufeff]/g,"")
    .replace(/[⋅•∙]/g,"·").replace(/[⁄∕]/g,"/").replace(/[‐‑‒–—−]/g,"-").toLowerCase().trim();
  let kinds="", at=0;
  const next=(p:RegExp)=>{p.lastIndex=at;return p.exec(text)?.[0];};
  while (at<text.length) {
    let part:string|undefined;
    for (const [kind,p] of TOKENS) if ((part=next(p))!==undefined) {kinds+=kind;break;}
    if (part===undefined) throw refuse(name,next(UNKNOWN)??text);
    at+=part.length;
  }
  if (!NAME.test(kinds) || (kinds.match(/[QqAa]/g)??[]).length>1 && BARE_UNIT.test(kinds)) throw refuse(name,text);
  return {hz:kinds.includes("H"),radians:kinds.includes("R"),angular:/[Aa]/.test(kinds)};
}

/** Refuse a name that contradicts the chosen unit, Hz or rad/s. */
export function checkFrequencyHeader(name:string, unit:string) {
  const {hz,radians,angular}=readFrequencyHeader(name);
  if (hz && radians) throw Error(name+" declares both Hz and rad/s. Correct the column name.");
  if (hz && unit!=="Hz" || radians && unit!=="rad/s")
    throw Error(name+" declares "+(hz?"Hz":"rad/s")+". Choose the unit the file was exported in.");
  if (angular && unit==="Hz") throw Error(name+" is an angular frequency. Choose rad/s or correct the column name.");
}
