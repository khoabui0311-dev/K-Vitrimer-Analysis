"""Scientific text for transferred figures: _{sub}, ^{super} and <i>italic</i>, with a glyph check.

Active only when a design records pub_text_mode "scientific". Older figures keep literal text.
"""
from __future__ import annotations

import re
from functools import lru_cache

from matplotlib import font_manager
from matplotlib.ft2font import FT2Font

FALLBACK, MATH_FALLBACK = "DejaVu Sans", "STIXGeneral"
# Only fonts shipped with Matplotlib (free licences) or already installed are offered. None is copied into VitriFit.
BUNDLED = ("DejaVu Sans", "DejaVu Serif", "DejaVu Sans Mono", "STIXGeneral")
SYSTEM = ("Arial", "Helvetica", "Liberation Sans", "Times New Roman", "Liberation Serif", "Courier New")
FAMILIES = BUNDLED + SYSTEM
MARK = re.compile(r"_\{([^{}]*)\}|\^\{([^{}]*)\}|<i>([^<>]*)</i>")


def plain(text):
    """The label without markup, for captions and lists."""
    return MARK.sub(lambda m: next(g for g in m.groups() if g is not None), text)


def has_markup(text):
    return bool(MARK.search(text))


def _math(text):
    if "\\" in text:
        raise ValueError("Use _{ }, ^{ } or <i> </i> without a backslash")
    text = re.sub(r"([#$%_^~])", r"\\\1", text.replace("-", "\u2212").replace("'", "\u2032"))
    return text.replace(" ", r"\ ").replace(r"\^", r"\hat{\ }").replace(r"\~", r"\sim ")


def mathtext(text):
    """Matplotlib text of a label with markup. Everything outside the markup stays literal."""
    out, end, math = [], 0, ""
    for m in MARK.finditer(text):
        if m.start() > end and math:
            out.append(f"${math}$")
            math = ""
        out.append(text[end:m.start()].replace("$", r"\$"))
        sub, sup, italic = m.groups()
        math += "_{%s}" % _math(sub) if sub else "^{%s}" % _math(sup) if sup else r"\mathit{%s}" % _math(italic) if italic else ""
        end = m.end()
    if math:
        out.append(f"${math}$")
    return "".join(out) + text[end:].replace("$", r"\$")


def write(artist, text, scientific):
    """Set user text on a Matplotlib artist without giving literal characters a meaning."""
    marked = scientific and has_markup(text)
    artist.set_text(mathtext(text) if marked else text)
    artist.set_parse_math(marked)


def installed(family):
    try:
        font_manager.findfont(font_manager.FontProperties(family=family), fallback_to_default=False)
        return True
    except ValueError:
        return False


def fonts():
    return [{"family": f, "source": "bundled" if f in BUNDLED else "system"} for f in FAMILIES if installed(f)]


@lru_cache(maxsize=32)
def _characters(family, style="normal", weight="normal"):
    path = font_manager.findfont(font_manager.FontProperties(family=family, style=style, weight=weight),
                                 fallback_to_default=False)
    return frozenset(FT2Font(path).get_charmap())


def settings(family, scientific):
    """Matplotlib settings of a figure. Older figures get exactly the settings they had."""
    if not scientific:
        return {"font.family": family, "axes.unicode_minus": False}
    return {"font.family": [family] + [FALLBACK] * (family != FALLBACK), "axes.unicode_minus": True,
            "mathtext.fontset": "custom", "mathtext.rm": family, "mathtext.it": family + ":italic",
            "mathtext.bf": family + ":bold", "mathtext.cal": family, "mathtext.sf": family, "mathtext.tt": family,
            "mathtext.default": "regular", "mathtext.fallback": "stix"}


def check_glyphs(texts, family, scientific):
    """(characters drawn with another font, characters no font can draw)."""
    replaced, missing = set(), set()
    for text in texts:
        marked = scientific and has_markup(text)
        text = plain(text) if marked else text
        absent = {c for c in text.replace("-", "\u2212") if scientific and not c.isspace()} if marked else {
            c for c in text if not c.isspace()}
        absent = {c for c in absent if ord(c) not in _characters(family)}
        second = _characters(MATH_FALLBACK if marked else FALLBACK) if scientific else frozenset()
        for c in absent:
            (replaced if ord(c) in second else missing).add(c)
    return sorted(replaced), sorted(missing)
