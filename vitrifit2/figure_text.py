"""Scientific text for transferred figures: _{sub}, ^{super} and <i>italic</i>, with a glyph check.

Active only when a design records pub_text_mode "scientific". Older figures keep literal text.
"""
from __future__ import annotations

import re
from functools import lru_cache

from matplotlib import cbook, font_manager, rc_context
from matplotlib.ft2font import FT2Font
from matplotlib.mathtext import MathTextParser

FALLBACK = "DejaVu Sans"
# The regular STIXGeneral face holds these two glyphs swapped. Mathtext corrects the picture when STIX is its second
# font, but by exchanging the characters, so that SVG and copied PDF text then hold the opposite symbol.
SWAPPED = {("STIXGeneral", "Regular"): frozenset({0x22d2, 0x22d3})}
DUMMY = "\u00a4"  # what mathtext draws instead of a missing glyph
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
    text = re.sub(r"([#$%_^~])", r"\\\1", text.replace("-", "\u2212").replace("'", "\u2032"))
    return text.replace(" ", r"\ ").replace(r"\^", r"\hat{\ }").replace(r"\~", r"\sim ")


def mathtext(text):
    """Matplotlib text of a label with markup. Everything outside the markup stays literal."""
    if "\\" in text:
        raise ValueError("Use _{ }, ^{ } or <i> </i> without a backslash")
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
    artist.typed_text = text


def installed(family):
    try:
        font_manager.findfont(font_manager.FontProperties(family=family), fallback_to_default=False)
        return True
    except ValueError:
        return False


def fonts():
    return [{"family": f, "source": "bundled" if f in BUNDLED else "system"} for f in FAMILIES if installed(f)]


@lru_cache(maxsize=32)
def _characters(family, weight="normal"):
    """(characters of the face that is drawn, those of them with the wrong glyph)"""
    face = FT2Font(font_manager.findfont(font_manager.FontProperties(family=family, weight=weight)))
    return frozenset(face.get_charmap()), SWAPPED.get((face.family_name, face.style_name), frozenset())


def settings(family, scientific):
    """Matplotlib settings of a figure. Older figures get exactly the settings they had."""
    if not scientific:
        return {"font.family": family, "axes.unicode_minus": False}
    return {"font.family": [family] + [FALLBACK] * (family != FALLBACK), "axes.unicode_minus": True,
            "mathtext.fontset": "custom", "mathtext.rm": family, "mathtext.it": family + ":italic",
            "mathtext.bf": family + ":bold", "mathtext.cal": family, "mathtext.sf": family, "mathtext.tt": family,
            "mathtext.default": "regular", "mathtext.fallback": "stix"}


@lru_cache(maxsize=4096)
def _drawn(c, role, family, bold):
    """"own", "replaced" or "missing" for one character, answered by the parser that draws it.

    The second font of mathtext serves _{ }, ^{ } and <i> only. Plain characters beside markup use the chosen font alone.
    """
    source = {"plain": c, "script": "_{%s}" % c, "italic": "<i>%s</i>" % c}[role]
    text = mathtext(source)
    weight = "bold" if bold else "normal"
    with rc_context(settings(family, True)):
        prop = font_manager.FontProperties(family=[family, FALLBACK], weight=weight)
        glyphs = MathTextParser("path").parse(text if "$" in text else text + "$\\ $", 72, prop).glyphs
    if _wrong(c, glyphs):
        return "missing"
    return "own" if all(g[0].family_name == family for g in glyphs) else "replaced"


def _wrong(c, glyphs):
    """Whether a typed character became the placeholder, another character or a glyph of another shape."""
    if c != DUMMY and any(g[2] == ord(DUMMY) for g in glyphs):
        return True
    return not c.isascii() and (ord(c) not in {g[2] for g in glyphs} or any(
        g[2] in SWAPPED.get((g[0].family_name, g[0].style_name), ()) for g in glyphs))


@lru_cache(maxsize=4096)
def _wrong_in_formula(c, inside, family, bold, scientific):
    """The same for Matplotlib's own $ $ text, which calculated panels and logarithmic ticks use.

    Both text modes draw it, with different fonts, so the mode belongs to the remembered answer.
    """
    with rc_context(settings(family, scientific)):
        prop = font_manager.FontProperties(family=[family, FALLBACK] if scientific else family, weight="bold" if bold else "normal")
        return _wrong(c, MathTextParser("path").parse(f"${c}$" if inside else c + "$\\ $", 72, prop).glyphs)


def _spans(text):
    """(character, role) of a label with markup."""
    end = 0
    for m in MARK.finditer(text):
        yield from ((c, "plain") for c in text[end:m.start()])
        sub, sup, italic = m.groups()
        yield from ((c, "script") for c in (sub or "") + (sup or ""))
        yield from ((c, "italic") for c in italic or "")
        end = m.end()
    yield from ((c, "plain") for c in text[end:])


def check_glyphs(texts, family, scientific):
    """(characters drawn with another font, characters that cannot be drawn correctly).

    Each text is (text, bold), or (text, bold, True) for Matplotlib's own $ $ text.
    """
    replaced, missing = set(), set()
    for text, bold, *formula in texts:
        weight = "bold" if bold else "normal"
        if any(formula):
            for i, part in enumerate(re.split(r"(?<!\\)\$", text)):
                missing |= {c for c in part if not c.isascii() and not c.isspace() and _wrong_in_formula(c, i % 2 == 1, family, bold, scientific)}
            continue
        if scientific and has_markup(text):
            for c, role in _spans(text):
                state = "own" if c.isspace() else _drawn(c, role, family, bold)
                {"own": set(), "replaced": replaced, "missing": missing}[state].add(c)
            continue
        own, swapped = _characters(family, weight)
        second = _characters(FALLBACK, weight)[0] if scientific else frozenset()
        for c in {c for c in text if not c.isspace()}:
            if ord(c) in swapped:  # The glyph is there, so the second font is never asked for it.
                missing.add(c)
            elif ord(c) not in own:
                (replaced if ord(c) in second else missing).add(c)
    return sorted(replaced), sorted(missing)


def refuse_dummies(artists):
    """Last guard on the finished figure: no label may contain the placeholder that mathtext puts for a missing glyph."""
    for artist in artists:
        text = artist.get_text()
        if artist.get_parse_math() and cbook.is_math_text(text):
            glyphs = MathTextParser("path").parse(text, 72, artist.get_fontproperties()).glyphs
            if sum(g[2] == ord(DUMMY) for g in glyphs) > text.count(DUMMY):
                raise ValueError(f"A character of “{text.replace('$', '')}” is in no available font. Choose another font or character.")
