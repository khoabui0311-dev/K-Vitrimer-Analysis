"""CP5: check exported files with independent readers (PyMuPDF, Pillow, fontTools-free text/line inspection)."""
import copy, io, json, re, sys
from pathlib import Path
import numpy as np, fitz
from PIL import Image
import logging; logging.disable(logging.WARNING)
sys.path.insert(0, str(Path(__file__).parent))
from svgread import axes_groups, frame
from vitrifit2 import figure_composer as fc
from vitrifit2.publication_export import _style_axes
OUT, FG = Path(sys.argv[1]), Path(sys.argv[2]); R = []


def rec(fmt, prop, exp, act, ok, note=""):
    R.append(dict(format=fmt, property=prop, declared=str(exp), measured=str(act), verdict=ok if isinstance(ok, str) else "PASS" if ok else "FAIL", note=note)); print(R[-1]["verdict"], fmt, "|", prop, "|", exp, "|", act, "|", note)


mm = lambda pt: float(pt)*25.4/72
D = json.loads((OUT/"four_panel_design.json").read_text()); f = lambda e: FG/("simulated_four_panel."+e)
render = lambda d, fmt, dpi=300, **k: fc.render_composition(None, d, fmt, dpi, **k)[0]
# SVG
svg = f("svg").read_bytes(); root, ax = axes_groups(svg)
dim = [mm(root.get(k)[:-2]) for k in ("width", "height")]; rec("SVG", "size mm", "170 × 140", "%.3f × %.3f" % tuple(dim), np.allclose(dim, [170, 140], atol=.05))
s = svg.decode(); rec("SVG", "live text / embedded raster", "text kept, 0 images", f"{s.count('<text')} text, {s.count('<image')} images", s.count("<text") > 30 and "<image" not in s)
rec("SVG", "font", "embedded or generic fallback", sorted(set(re.findall(r"font(?:-family)?:[^;\"]*?('[^\";]+)", s)))[:2], "NOTE", "font named, not embedded: appearance depends on the reader's machine")
w = sorted({float(x) for x in re.findall(r"stroke-width: ([\d.]+)", s)}); rec("SVG", "stroke widths pt", "≥ 0.5; 1.6 set on panel (c)", w, min(w) >= .5 and 1.6 in w)
fr = [frame(a) for a in ax if any(re.match("patch_", g.get("id", "")) for g in a)][:]
main = [b for i, b in enumerate(fr) if not any(np.allclose(b, c) for c in fr[:i])][:4]
rec("SVG", "panel alignment (mm spread)", "< 0.05", "col %.3f, row %.3f, width %.3f" % (mm(abs(main[0][0]-main[2][0])), mm(abs(main[0][2]-main[1][2])), mm(np.ptp([b[1]-b[0] for b in main]))), max(abs(main[0][0]-main[2][0]), abs(main[0][2]-main[1][2])) < .1)
# PDF
doc = fitz.open(f("pdf")); pg = doc[0]; r = pg.rect
rec("PDF", "size mm", "170 × 140", f"{mm(r.width):.3f} × {mm(r.height):.3f}", np.allclose([mm(r.width), mm(r.height)], [170, 140], atol=.05))
fonts = [(x[2], x[3], x[1]) for x in pg.get_fonts()]; rec("PDF", "fonts embedded, no Type 3", "TrueType, embedded", fonts, all(x[0] != "Type3" and x[2] != "n/a" for x in fonts))
rec("PDF", "vector content", "0 images", f"{len(pg.get_images())} images, {len(pg.get_drawings())} drawings", not pg.get_images())
sp = [q for b in pg.get_text("dict")["blocks"] for l in b.get("lines", []) for q in l["spans"] if q["text"].strip()]
sizes = sorted({round(q["size"], 1) for q in sp}); rec("PDF", "text sizes pt", "labels 9, ticks 8, legend 7", sizes, {7., 8., 9.} <= set(sizes), "smaller = exponents of log ticks")
out = [q["text"] for q in sp if not r.contains(fitz.Rect(q["bbox"])+(.5, .5, -.5, -.5))]; rec("PDF", "text outside page", "none", out or "none", not out)
bb = [fitz.Rect(q["bbox"])+(.8, 1.5, -.8, -1.5) for q in sp]; ov = [(sp[i]["text"], sp[j]["text"]) for i in range(len(bb)) for j in range(i) if bb[i].intersects(bb[j]) and not bb[i].is_empty and not bb[j].is_empty]
rec("PDF", "overlapping text", "none", ov or "none", not ov)
# raster
for e in ("png", "tiff"):
    im = Image.open(f(e)); ex = (round(170/25.4*300), round(140/25.4*300)); rec(e.upper(), "pixels @300", ex, im.size, im.size == ex); rec(e.upper(), "DPI tag / mode / compression", 300, (tuple(round(float(v), 2) for v in im.info["dpi"]), im.mode, im.info.get("compression")), abs(float(im.info["dpi"][0])-300) < .1)
for dpi, want in ((600, None), (1200, "refused")):
    try:
        im = Image.open(io.BytesIO(render(D, "tiff", dpi))); a = (im.size, float(im.info["dpi"][0])); ok = want is None and im.size == (round(170/25.4*dpi), round(140/25.4*dpi))
    except ValueError as x: a, ok = str(x), want == "refused"
    rec("TIFF", f"170×140 mm at {dpi} dpi", want or (4016, 3307), a, ok, "UI disables export and explains" if want else "")
S1 = copy.deepcopy(D); S1.update(columns=1, panels=D["panels"][:1]); S1["style"]["pub_preset"] = "ACS/RSC Single-Column (85 x 75 mm)"
im = Image.open(io.BytesIO(render(S1, "tiff", 1200))); rec("TIFF", "85×75 mm at 1200 dpi", (4016, 3543), im.size, im.size == (4016, 3543))
# fidelity: PDF rasterised by an independent engine, and the screen preview, against PNG
png = np.asarray(Image.open(f("png")).convert("L"), float)
pm = pg.get_pixmap(dpi=300, colorspace=fitz.csGRAY); pd = np.asarray(Image.frombytes("L", (pm.width, pm.height), pm.samples).resize(png.shape[::-1]), float)
small = lambda a: np.asarray(Image.fromarray(a.astype("uint8")).resize((736, 606), Image.LANCZOS), float)
c = np.corrcoef(small(png).ravel(), small(pd).ravel())[0, 1]; rec("PDF vs PNG", "image correlation", "> 0.97", round(c, 4), c > .97)
pv = Image.open(io.BytesIO(render(D, "png", preview=True))).convert("L")
def spines(a, d):
    """Panel frame edges (mm): columns/rows that are dark over a long run."""
    k = a < 110; pick = lambda v, n: [x for i, x in enumerate(np.flatnonzero(v > .3*n)) if i == 0 or x-np.flatnonzero(v > .3*n)[i-1] > 3]
    return np.array(pick(k.sum(0), k.shape[0]))/d*25.4, np.array(pick(k.sum(1), k.shape[1]))/d*25.4
a, b = spines(png, 300), spines(np.asarray(pv, float), 110)
same = all(len(p) == len(q) and len(p) for p, q in zip(a, b)); worst = max(np.max(np.abs(p-q)) for p, q in zip(a, b)) if same else "edges differ"
rec("Preview vs PNG", "panel frame position (mm)", "< 0.4 (≈1.5 preview px)", worst if isinstance(worst, str) else round(float(worst), 3), same and worst < .4, f"preview is {pv.size[0]}×{pv.size[1]} px (110 dpi), so it looks soft when enlarged")
# unavailable font: transferred versus computed panels
F = copy.deepcopy(D); F["style"]["pub_relfont_family"] = "Arial"
try: render(F, "pdf"); a = "rendered"
except ValueError as x: a = "refused: "+str(x)
rec("Path A", "Arial requested, not installed here", "refuse or disclose", a, a.startswith("refused"), "UI list offers DejaVu only")
import tempfile
from vitrifit2.persistence import VitriFitStore; from vitrifit2.science import fit_saved_curve
with tempfile.TemporaryDirectory() as t:
    st = VitriFitStore(t); q = st.create_sample(st.create_project("P"), "S"); x = np.geomspace(.1, 1000, 40)
    cid = st.import_experiment(q, "a.csv", b"a", [dict(source_curve_id="1", temperature_c=150, time_s=x.tolist(), modulus_mpa=(4*np.exp(-x/50)).tolist())])["curve_ids"][0]
    B = dict(columns=1, panels=[dict(kind="relaxation", run_ids=[fit_saved_curve(st, cid, "Maxwell")["run_id"]])], style=dict(pub_preset="Custom", pub_w=17, pub_h=9, pub_relfont_family="Arial"))
    b, _, _, man = fc.render_composition(st, B, "pdf", 300); names = [z[3] for z in fitz.open(stream=b)[0].get_fonts()]
    rec("Path B", "Arial requested, not installed here", "refuse or disclose", f"embedded {names}; no message", all("Arial" in n for n in names), "silent substitution")
    B["style"].update(pub_colorspace="CMYK", pub_relfont_family="DejaVu Sans"); z = fitz.open(stream=fc.render_composition(st, B, "pdf", 300)[0])[0]
    rec("Path B", "CMYK PDF content", "raster (documented)", f"{len(z.get_images())} image, text chars {len(z.get_text())}", len(z.get_images()) == 1)
# journal limits: ACS Macromolecules single ≤ 240 pt, double 300-504 pt (publisher excerpt, page dated 2026-10-15)
for n, v in (("single-column preset", 85.), ("double-column preset", 170.)):
    pt = v/25.4*72; rec("Preset", f"{n} vs Macromolecules width", "≤ 240 pt" if v < 100 else "300-504 pt", f"{pt:.1f} pt ({v:g} mm)", pt <= 240 if v < 100 else 300 <= pt <= 504, "limit is 84.67 mm" if v < 100 else "")
# mixed sources
M = copy.deepcopy(D); M["panels"][2] = dict(kind="tensile_engineering", measurement_analysis_ids=["x"])
try: render(M, "png"); a = "accepted"
except ValueError as x: a = "refused: "+str(x)
rec("Composer", "saved tensile analysis beside transferred plots", "one figure", a, a == "accepted")
# very small type is accepted without a warning
T = copy.deepcopy(D); T["style"].update(pub_rellegfont=4, pub_rel_num_sz=4); render(T, "svg"); rec("Path A", "4 pt text and 0.1 pt lines", "warning below journal minimum", "accepted, no warning", False, "preflight exists only in DMA & Tensile Studio")
(OUT/"cp5_export_matrix.json").write_text(json.dumps(R, indent=1, ensure_ascii=False))
