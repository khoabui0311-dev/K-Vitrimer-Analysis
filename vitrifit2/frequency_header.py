"""Frequency units written in a column name. The web copy is web/src/frequencyHeader.ts.

The whole name is read, in any letter case. Only Hz and rad/s are supported. Any other frequency unit, a scaled
or logarithmic one, or two different units is refused. Nothing is inferred or converted. A name without a unit,
or with only 1/s, leaves the choice to the researcher. Both copies must pass tests/fixtures/rheology_frequency_headers.json.
"""
import re
import unicodedata

# {L} is a letter, {N} anything else, {B} a word start and {E} a word end.
_CLASSES = {"{L}": r"[^\W\d_]", "{N}": r"[\W\d_]", "{B}": r"(?:^|[\W\d_])", "{E}": r"(?![^\W\d_])"}


def _pattern(text):
    for key, value in _CLASSES.items():
        text = text.replace(key, value)
    return re.compile(text)


_WORDS = "quetta|ronna|yotta|zetta|exa|peta|tera|giga|mega|kilo|hecto|deca|deka|deci|centi|milli|micro|nano|pico|femto|atto|zepto|yocto|ronto|quecto"
_PREFIX = "da|[qryzeptgmkhdcuμnfa]|" + _WORDS
_NAME = "frequency|freq|omega|ω|ν|nu|w"              # a quantity written against its unit, as in freqHz
_MINUTE = "mins?|minutes?|hrs?|hours?|days?|[mμunpk]s"    # reciprocal times other than 1/s
_TIME = "s|secs?|seconds?|h|d|" + _MINUTE
_TURN = "revs?|revolutions?|rotations?|cyc|cycles?|turns?|deg|degrees?|counts?|[kmg]?c|r"

_WORD = _pattern("{B}({L}+)")
_HERTZ = _pattern("^(.*?)(hz|hertz)$")
_RADIAN = _pattern("^(.*?)rad(?:ian)?(s|sec|ps)?$")
_PLAIN = _pattern("^(?:" + _NAME + ")?$")
_SCALE = _pattern("^(?:f|" + _NAME + ")?(?:" + _PREFIX + ")$")
_PER_SECOND = _pattern(r"^[\s_]*(?:/|per{E})[\s_]*(?:s|secs?|seconds?){E}(?!\s*(?:[0-9^/]|\(?-1))")
_SECOND_INVERSE = _pattern(r"^(?:[\s·._*-]*(?:s|secs?|seconds?)[\s_]*\^?\s*\(?-1(?![0-9])|[\s·*]+1\s*/\s*(?:s|sec){E}|_s(?:ec)?{E})")
_INVERSE = _pattern(r"^\s*\^?\s*\(?-1(?![0-9])")
_ANGULAR = _pattern(r"ang(?:ular|\.)?[\s_-]*freq|{B}omega{E}|ω")
_SPACED = _pattern(r"{B}(?:da|[QRYZEPTGMkKhdcmuμnazyrqp])(?:[\s_·*]+|-)(?:[Hh](?:[Zz]|ertz)|[Rr]ad){E}")    # k Hz; case matters: A Hz is no unit
_UNSUPPORTED = [_pattern(p) for p in (
    r"(?:[\[(]\s*f\s+|{B}f\s*[·*]\s*)(?:hz|hertz|rad){E}",
    "{B}(?:" + _WORDS + r")[\s_-]+(?:hz|hertz|rad)",
    r"(?:hz|hertz)(?:\s*(?:\^|\*\*|/)|\s+per{E}|\s*-1(?![0-9])|[23](?![0-9]))",
    r"(?:^|(?![0-9.]){N})[0-9]+(?:[.,][0-9]+)*(?:\s*e[+-]?[0-9]+|\s*\^\s*\(?[+-]?[0-9]+\)?)?\s*[×x*·/]?\s*(?:" + _PREFIX + ")?(?:hz|hertz|rad)",
    r"(?:^|[^0-9\s])\s*[×*·]\s*1(?:0|e)",
    r"(?:[^0-9\s_a-z]\s*|[a-z]\s+)x\s*1(?:0|e)",
    r"{B}(?:log|lg|ln)[\s_]*(?:10)?[\s_(\[]*(?:f|w|ω|omega|freq|frequency|angular|hz|rad){E}",
    "{B}(?:f|" + _NAME + r")?(?:r\.?p\.?[msh]|cpm|cps){E}",
    "(?:{B}(?:" + _TURN + r")|°)[\s_]*(?:/|per{E})[\s_]*(?:" + _TIME + "){E}",
    "(?:{B}(?:" + _TURN + r")|°)[\s·._*]*(?:" + _TIME + r")\s*\^?\s*\(?-1(?![0-9])",
    r"1\s*/\s*(?:h|d|" + _MINUTE + "){E}",
    "{B}(?:" + _MINUTE + r")\s*\^?\s*\(?-1(?![0-9])",
    r"(?:{B}[hd]\s*\^|[\[(]\s*[hd])\s*\(?-1(?![0-9])",
    "{B}per[\\s_]+(?:" + _MINUTE + "){E}",
    r"[\[(]\s*(?:" + _TIME + r")\s*[\])]",
)]


def _units(name):
    """Return the supported units a name declares, or None when it declares an unsupported one."""
    text = re.sub("[\u00ad\u200b-\u200d\u2060\ufeff]", "", unicodedata.normalize("NFKC", name))
    text = re.sub("[‐‑‒–—−]", "-", re.sub("[⁄∕]", "/", re.sub("[⋅•∙]", "·", text)))
    if _SPACED.search(text):
        return None
    text = text.lower().strip()
    if any(p.search(text) for p in _UNSUPPORTED):
        return None
    found = set()
    for word in _WORD.finditer(text):
        rest, hertz, radian = text[word.end():], _HERTZ.search(word[1]), _RADIAN.search(word[1])
        if hertz:
            if _PLAIN.search(hertz[1]):
                found.add("Hz")
            elif hertz[2] == "hz" or _SCALE.search(hertz[1]):
                return None
        elif radian:
            tail = radian[2]
            second = (tail == "ps" or tail in ("s", "sec") and _INVERSE.search(rest)
                      or tail in (None, "s") and _PER_SECOND.search(rest) or tail is None and _SECOND_INVERSE.search(rest))
            plain = _PLAIN.search(radian[1])
            if second and plain:
                found.add("rad/s")
            elif second or plain or _SCALE.search(radian[1]):
                return None    # any other word ending in rad is no unit
    return found, bool(_ANGULAR.search(text))


def check_frequency_header(name, unit):
    """Refuse a name that contradicts the chosen unit, Hz or rad/s."""
    declared = _units(name)
    if declared is None:
        raise ValueError(f"Unsupported source unit in {name}. Convert the column to Hz or rad/s, then correct its name.")
    found, angular = declared
    if len(found) > 1:
        raise ValueError(f"Column '{name}' declares both Hz and rad/s. Correct the column name.")
    if found and unit not in found:
        raise ValueError(f"Column '{name}' declares {found.pop()} but the chosen frequency unit is {unit}; "
                         "choose the unit the file was exported in.")
    if angular and unit == "Hz":
        raise ValueError(f"Column '{name}' is an angular frequency but the chosen unit is Hz; "
                         "choose rad/s or correct the column name.")
