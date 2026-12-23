"""Read a frequency column name with one closed grammar. The web copy is web/src/frequencyHeader.ts.

Only the names, labels and units below are understood, and the whole name must be made of them. Anything else,
such as another unit, a scale factor or an unknown word, is refused, so new unit spellings need no new rule.
Nothing is inferred or converted. A name without a unit, or with only 1/s, leaves the choice to the researcher.
Both copies must pass tests/fixtures/rheology_frequency_headers.json.
"""
import re
import unicodedata

# {L} is a letter, {E} a word end and {N} a one or two digit index such as f1 or Frequency_2, never a factor.
_CLASSES = {"{N}": r"(?:[\s_]*[0-9]{1,2}(?!\s*[0-9.,/^*×·]))", "{E}": "(?!{L})", "{L}": r"[^\W\d_]"}
_INVERSE = r"\s*\^?\s*(?:-1|\(-1\))"
_FREQUENCY = "frequency|frequence|fréquence|frecuencia|frequenz|freq|f|ν|nu|w"
_ANGULAR = r"ang(?:ular|\.)?[\s_-]*(?:frequency|freq)|kreisfrequenz|omega|ω"
_LABEL = (r"(?:log|logarithmic|linear)\s+sweep|sweep|run|test|trial|sample|specimen|replicate|repeat|copy|column|col|"
          "channel|ch|series|set|data|dataset|raw|measured|nominal|actual|applied|axis|variable|values|value|lab|"
          "oscillation|oscillatory|oscillating|shear|rheology|rheometer|up|down|forward|reverse|heating|cooling")

# The letter names the token: H, R and I are Hz, rad/s and 1/s. Lower case marks a name that ends in an index.
_TOKENS = [
    ("R", r"rad(?:s|ians?)?(?:[\s_]*(?:/|per{E})[\s_]*(?:s|sec|seconds?)|[\s.·*_-]*(?:s|sec)" + _INVERSE
          + r"|_s(?:ec)?(?:_1)?|ps){E}(?![0-9^])"),
    ("I", r"(?:1\s*/\s*(?:s|sec){E}|(?:s|sec)" + _INVERSE + r")(?![0-9^])"),
    ("H", "(?:hz|hertz){E}(?![0-9^])"),
    ("a", "(?:" + _ANGULAR + "){E}{N}"), ("A", "(?:" + _ANGULAR + "){E}"),
    ("q", "(?:" + _FREQUENCY + "){E}{N}"), ("Q", "(?:" + _FREQUENCY + "){E}|(?:frequency|freq)(?=(?:hz|hertz){E})"),
    ("m", "(?:" + _LABEL + r"){E}[#-]?{N}"), ("L", "(?:" + _LABEL + "){E}"),
    ("T", r"(?:at\s+)?[0-9]{1,3}\s*°c{E}"),
    ("X", "x{E}"),
    ("/", "/"), ("(", r"[\[({]"), (")", r"[\])}](?:\.[1-9](?![0-9]))?"),    # pandas repeats a name as f (Hz).1
    ("", r"[\s_,;:]|[.-](?![0-9])"),
]
# A unit stands in its own bracket, or directly after a name. An index is never read as part of a unit.
_NAME = r"^X?(?:[QqAaLmT]|\([LmT]+\)|\([QA]\)|\([HRI][LmT]*\)|(?<=[QA])/[HRI]|(?<![qamX/(])[HRI])*$"
_BARE_UNIT = r"(?<!\()[HRI]"
_SUPERSCRIPT = re.compile("[⁺⁻⁰¹²³⁴-⁹]+")


def _pattern(text):
    for key, value in _CLASSES.items():
        text = text.replace(key, value)
    return re.compile(text)


_COMPILED = [(kind, _pattern(text)) for kind, text in _TOKENS]
_UNKNOWN = _pattern(r"{L}+|[\s\S]")


def _refuse(name, part):
    return ValueError(
        f"Unsupported source unit in {name}. '{part}' is not a recognised frequency name or unit. In the original file, "
        "convert the values to Hz or rad/s if needed and name the column, for example, Frequency (Hz). Then import it again.")


def read_frequency_header(name):
    """Return (units, angular): the units a name states, and whether it names an angular frequency."""
    text = _SUPERSCRIPT.sub(lambda m: "^" + m[0], name)
    text = re.sub("[\x1c-\x1f\x85]", " ", text)
    text = re.sub("[\u00ad\u200b-\u200d\u2060\ufeff]", "", unicodedata.normalize("NFKC", text))
    text = re.sub("[‐‑‒–—−]", "-", re.sub("[⁄∕]", "/", re.sub("[⋅•∙]", "·", text))).lower().strip()
    kinds, at = "", 0
    while at < len(text):
        for kind, pattern in _COMPILED:
            match = pattern.match(text, at)
            if match:
                break
        else:
            raise _refuse(name, _UNKNOWN.match(text, at)[0])
        kinds, at = kinds + kind, match.end()
    names = re.findall("[QqAa]", kinds)
    if not re.search(_NAME, kinds) or len(names) > 1 and re.search(_BARE_UNIT, kinds):
        raise _refuse(name, text)
    return {unit for letter, unit in (("H", "Hz"), ("R", "rad/s")) if letter in kinds}, bool(re.search("[Aa]", kinds))


def check_frequency_header(name, unit):
    """Refuse a name that contradicts the chosen unit, Hz or rad/s. Return whether the name states that unit."""
    found, angular = read_frequency_header(name)
    if len(found) > 1:
        raise ValueError(f"Column '{name}' declares both Hz and rad/s. Correct the column name.")
    if found and unit not in found:
        raise ValueError(f"Column '{name}' declares {found.pop()} but the chosen frequency unit is {unit}; "
                         "choose the unit the file was exported in.")
    if angular and unit == "Hz":
        raise ValueError(f"Column '{name}' is an angular frequency but the chosen unit is Hz; "
                         "choose rad/s or correct the column name.")
    return bool(found)
