"""FS-04: ⋒ and ⋓ in every font, form and format are drawn and stored as typed, or refused. Synthetic data.

Measures the drawn shape in PNG, TIFF, the PDF page and SVG in Chromium, and reads the text copied from PDF and SVG.
Chromium runs with the fonts of this computer, and again with Matplotlib's own font files, as on a computer with STIX.

    python validation/fs04_glyph_shapes.py        # needs playwright and PyMuPDF
"""
import base64
import copy
import io
import os
import sys
from pathlib import Path

import pymupdf
from matplotlib import font_manager
from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_fs04_mechanical_transfer import sent  # noqa: E402
from vitrifit2.figure_composer import render_composition  # noqa: E402
from vitrifit2.figure_text import fonts  # noqa: E402
from vitrifit_dma.workspace import Workspace  # noqa: E402

FORMS, SIZE = ("%s", "%s x_{2}", "x_{%s}", "x^{%s}", "<i>%s</i>"), (900, 800)


def design(family, bold, text, scientific=True):
    p = copy.deepcopy(PANEL)
    p["annotations"] = [{"id": "g", "type": "text", "space": "axes", "x": .5, "y": .3, "size": 30, "bold": bold, "text": text}] if text else []
    style = {"pub_preset": "Custom", "pub_w": 9., "pub_h": 8., "pub_relfont_family": family}
    return {"columns": 1, "style": {**style, **({"pub_text_mode": "scientific"} if scientific else {})}, "panels": [p]}


def runs(values):
    """(start, end) of each stretch of ink."""
    out = []
    for i, v in enumerate(values):
        if v and (not out or out[-1][1] != i):
            out.append((i, i))
        if v:
            out[-1] = (out[-1][0], i + 1)
    return out


def is_arch(image, empty, right):
    """⋒ stands on its open legs, ⋓ has them at the top. The symbol is the first or the last thing in the text."""
    ink = ImageChops.difference(image, empty).convert("L").point(lambda v: 255 * (v > 90))
    w, h = ink.size
    x0, x1 = runs([ink.crop((x, 0, x + 1, h)).getbbox() for x in range(w)])[-1 if right else 0]
    _, y0, _, y1 = ink.crop((x0, 0, x1, h)).getbbox()
    top, bottom = (len(runs([ink.getpixel((x, y)) for x in range(x0, x1)])) for y in (y0 + (y1 - y0) // 12, y1 - 1 - (y1 - y0) // 12))
    assert {top, bottom} == {1, 4}, (top, bottom)
    return bottom == 4


def pixels(content, fmt, page):
    if fmt == "pdf":
        return Image.open(io.BytesIO(pymupdf.open(stream=content)[0].get_pixmap(dpi=300).tobytes("png"))).convert("RGB")
    if fmt == "svg":
        page.evaluate("s=>{document.getElementById('f').innerHTML=s}", content.decode().split("?>", 1)[1])
        page.evaluate("document.fonts.ready")
        return Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    return Image.open(io.BytesIO(content)).convert("RGB")


def own_fonts():
    rules = []
    for family in ("DejaVu Sans", "DejaVu Serif", "DejaVu Sans Mono", "STIXGeneral"):
        for weight in ("normal", "bold"):
            for style in ("normal", "italic"):
                prop = font_manager.FontProperties(family=family, weight=weight, style=style)
                data = base64.b64encode(Path(font_manager.findfont(prop)).read_bytes()).decode()
                rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:{style};src:url(data:font/ttf;base64,{data})}}")
    return "".join(rules)


if __name__ == "__main__":
    studio = Workspace()
    studio.load_demo()
    studio.averaging = studio.tensile.averaging = True
    PANEL = {"kind": "snapshot", "snapshot": sent(studio, "T1")[0]["panels"][0], "legend": False}
    drawn = refused = 0
    wanted = sys.argv[1:] or [f["family"] for f in fonts()]
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        views = {}
        for name, css in (("fonts of this computer", ""), ("Matplotlib fonts", own_fonts())):
            views[name] = browser.new_page(viewport=dict(zip(("width", "height"), SIZE)), device_scale_factor=3)
            views[name].set_content(f"<style>{css} body{{margin:0}} svg{{display:block}}</style><div id=f></div>")
        for family in wanted:
            empty = {}
            for fmt, scientific in [(f, s) for f in ("svg", "pdf", "png", "tiff") for s in (True, False)]:
                content = render_composition(None, design(family, False, None, scientific), fmt)[0]
                for name, page in views.items() if fmt == "svg" else [("", None)]:
                    empty[fmt, name, scientific] = pixels(content, fmt, page)
            for form, bold, symbol, scientific in [(f, b, s, True) for f in FORMS for b in (False, True) for s in "⋒⋓"] + [
                    ("%s", b, s, False) for b in (False, True) for s in "⋒⋓"]:
                case, answers = (family, form % symbol, "bold" if bold else "regular", scientific), set()
                for fmt in ("svg", "pdf", "png", "tiff"):
                    try:
                        content = render_composition(None, design(family, bold, form % symbol, scientific), fmt)[0]
                    except ValueError as error:
                        assert f"cannot draw {symbol} correctly" in str(error) and "DejaVu Sans" in str(error).split("Choose")[1], error
                        answers.add("refused")
                        continue
                    answers.add("drawn")
                    if fmt == "pdf":
                        text = pymupdf.open(stream=content)[0].get_text()
                        assert [c for c in text if c in "⋒⋓"] == [symbol], (case, "copied PDF text")
                    for name, page in views.items() if fmt == "svg" else [("", None)]:
                        image = pixels(content, fmt, page)
                        if fmt == "svg":
                            text = page.locator("#f svg text").all_text_contents()
                            assert [c for c in "".join(text) if c in "⋒⋓"] == [symbol], (case, "SVG text")
                        assert is_arch(image, empty[fmt, name, scientific], form.startswith("x")) == (symbol == "⋒"), (case, fmt, name)
                assert len(answers) == 1, (case, answers)
                drawn, refused = drawn + (answers == {"drawn"}), refused + (answers == {"refused"})
    print(f"{', '.join(wanted)}: {drawn} cases drawn and stored as typed in four formats, {refused} refused in all four", flush=True)
