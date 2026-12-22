"""FS-04 browser checks: mechanical transfer, annotations, typography, layout and editing. Synthetic, isolated library.

    OUT=shots python validation/fs04_publication_browser.py            # all parts
    OUT=shots python validation/fs04_publication_browser.py transfer   # one part
"""
import json
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402

FORMATS = ("svg", "pdf", "png", "tiff")


class Mechanical:
    """The embedded DMA & Tensile Studio, driven as a person would."""
    def __init__(self, u):
        self.u, self.p = u, u.p
        self.s = u.p.frame_locator('iframe[title="DMA and Tensile Studio"]')

    def open(self):
        self.p.goto(self.u.base)
        self.u.b("DMA & Tensile").first.click()
        self.s.get_by_role("button", name="Load synthetic demo").click()
        self.s.locator("#topTag").wait_for()
        for tab in ("DMA ramp", "Tensile"):
            self.s.get_by_role("tab", name=tab, exact=True).click()
            self.s.get_by_label("Calculate mean ± SD").check()

    def figure(self, kind, template, only=None, **selects):
        self.s.get_by_role("tab", name={"DMA": "DMA ramp"}.get(kind, kind), exact=True).click()
        self.s.get_by_role("tab", name="Figure", exact=True).click()
        self.s.locator(f"select:has(option[value='{template}'])").select_option(template)
        for value in selects.values():
            self.s.locator(f"select:has(option[value='{value}'])").select_option(value)
        if only:
            boxes = self.s.locator(".drawer-section .checklist").first.locator("label")
            for i, name in enumerate(boxes.all_inner_texts()):
                box = boxes.nth(i).locator("input")
                if box.is_checked() != (name.strip() in only):
                    with self.p.expect_response(lambda r: r.url.endswith("/figure/preview")):
                        box.click()
                    self.p.wait_for_timeout(150)  # the panel is rebuilt after the preview arrives
        self.s.get_by_alt_text("Figure preview").wait_for()

    def send(self, choice=None):
        self.p.wait_for_timeout(400)  # the studio redraws 250 ms after its last change
        self.s.get_by_alt_text("Figure preview").wait_for()
        with self.p.expect_response(lambda r: r.url.endswith("/figure/transfer")) as reply:
            self.s.get_by_role("button", name="Send to Figure Studio").click()
        self.u.f("Figure name").or_(self.u.b("Start new figure")).first.wait_for()
        if choice:
            self.u.b(choice).click()
        self.u.ready()
        return reply.value.json()

    def back(self):
        self.u.b("← Back to source").click()
        self.s.get_by_alt_text("Figure preview").wait_for()

    def trace(self, kind, sid):
        prefix = "tensile/" if kind == "Tensile" else ""
        return json.loads(urlopen(f"{self.u.base}/api/mechanical-studio/api/{prefix}trace/{sid.replace(' ', '%20')}").read())


def numbers(traces):
    return [[t[k] for k in ("x", "y", "rows", "xUnit", "yUnit")] + [t.get("stats")] for t in traces]


def transfer(u, fixture):
    m = Mechanical(u)
    m.open()
    m.figure("Tensile", "T1", only=["Film A-1", "Film A-2"])
    m.send()
    u.shot("cp1-1-curves")
    curves = [t for t in u.design()["design"]["panels"][0]["snapshot"]["traces"] if t["role"] == "signal"]
    assert [t["label"] for t in curves] == ["Film A-1", "Film A-2"], [t["label"] for t in curves]
    for t in curves:
        source = m.trace("Tensile", t["label"])
        n = len(t["x"])
        assert t["x"] == source["strain"][:n] and t["y"] == source["stress_pa"][:n]
        assert t["rows"] == [int(r.split("-")[1]) for r in source["row_ids"][:n]]
    m.back()
    m.figure("Tensile", "T1", only=["Blend B-1"])
    m.send("Overlay on (a)")
    traces = u.design()["design"]["panels"][0]["snapshot"]["traces"]
    lines = [t for t in traces if t["role"] == "signal"]
    assert ["Film A-1", "Film A-2", "Blend B-1"] == [t["label"] for t in lines] and len({t["color"] for t in lines}) == 3
    print("Tensile curves: selected specimens only, stored values and rows, overlay keeps identity", flush=True)

    m.back()
    m.figure("Tensile", "T4", property="tensile_strength")
    m.send("Add as panel (b)")
    u.p.get_by_text("(n = 3)", exact=False).wait_for()
    m.back()
    m.figure("DMA", "F4")
    m.send("Add as panels (c) to (d)")
    u.shot("cp1-2-four-panels")
    draft = u.design()
    assert len(draft["design"]["panels"]) == 4
    stats = draft["design"]["panels"][1]["snapshot"]["traces"]
    state = json.loads(urlopen(u.base + "/api/mechanical-studio/api/state").read())["tensile"]["group_summaries"]
    for t in stats:
        g = next(g for g in state if g["group"] == t["label"] and g["quantity"] == "tensile_strength")
        assert t["stats"] == {k: g[k] for k in ("n", "mean", "sd")}, (t["stats"], g)
    saved = u.save()
    assert [numbers(p["snapshot"]["traces"]) for p in saved["design"]["panels"]] == [
        numbers(p["snapshot"]["traces"]) for p in draft["design"]["panels"]]
    before = u.export("cp1-before", "svg").read_bytes()
    m.back()
    m.figure("DMA", "F3", only=["Film A-1"])
    m.send("Start new figure")
    u.reopen(saved)
    u.p.locator(".fs-status").filter(has_text=saved["id"][:8]).wait_for()
    paths = {f: u.export("cp1-reopened", f) for f in FORMATS}
    strip = lambda b: b[b.index(b"<defs>"):]
    assert strip(before).replace(b"\r", b"").count(b"<path") == strip(paths["svg"].read_bytes()).count(b"<path")
    for path in paths.values():
        assert max(abs(a - b) for a, b in zip(fs02.physical(path), u.size())) < .06, path
    print("Statistics, two-panel summary, save, reopen and four exports", flush=True)


PARTS = {"transfer": (transfer, 8000)}
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        names = list(PARTS)
        for pair in (names[i:i + 2] for i in range(0, len(names), 2)):
            jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in pair]
            if any([job.wait() for job in jobs]):
                sys.exit(1)
