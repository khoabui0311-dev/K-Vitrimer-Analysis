"""Count what a person does for a three-temperature relaxation series, and which typed temperatures survive.

    OUT=shots python validation/ux_workbook_speed.py            (once in each checkout, each with its own web build)
    python validation/ux_workbook_speed.py compare a b

The same script drives the version before and after the multi-file import. It counts clicks, typed or chosen entries, file dialogs
and confirmations from an empty workbook to a calculated Arrhenius result. Synthetic data in a temporary library.
"""
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402

TEMPS = (140, 160, 180)
HEADERS = {"names": ["Time (s),Relaxation modulus (MPa)"], "rows": ["Time,Relaxation modulus", "s,MPa"], "unclear": ["Elapsed,Modulus", "s,MPa"]}
EA = 62.0


def curve(t_c):
    tau = 45 * math.exp(EA * 1000 / 8.314462 * (1 / (t_c + 273.15) - 1 / 433.15))
    times = [0] + [round(.05 * (24000 ** (i / 59)), 6) for i in range(60)]
    return [f"{t:.10g},{2 * math.exp(-(t / tau) ** .78):.12g}" for t in times]


def files(style):
    folder = fs02.OUT / f"data-{os.getpid()}-{style}"   # the parts run side by side
    folder.mkdir(parents=True, exist_ok=True)
    paths = [folder / f"PolymerA_{t}C.csv" for t in TEMPS]
    for path, t in zip(paths, TEMPS):
        path.write_text("\n".join(HEADERS[style] + curve(t)) + "\n", encoding="utf-8")
    return paths


class Person:
    """Does one thing at a time and counts it."""
    def __init__(self, u):
        self.u, self.n, self.log = u, {"clicks": 0, "entries": 0, "file dialogs": 0, "confirmations": 0}, []

    def did(self, kind, what):
        self.n[kind] += 1
        self.log.append(kind + ": " + what)

    def click(self, name, where=None):
        (where or self.u.p).get_by_role("button", name=name, exact=True).first.click()
        self.did("clicks", name)

    def tick(self, locator, name):
        locator.click()
        self.did("clicks", name)

    def enter(self, name, value):
        self.u.f(name).fill(value)
        self.did("entries", name)

    def choose(self, name, value):
        self.u.f(name).select_option(value)
        self.did("entries", name)

    def open(self, paths):
        """The button, then the file dialog of the operating system."""
        with self.u.p.expect_file_chooser() as chooser:
            self.click("Open CSV / Excel…")
        chooser.value.set_files(paths)
        self.did("file dialogs", ", ".join(p.name for p in paths))

    def total(self): return sum(self.n.values())


def before(u, me, paths, style):
    """The route of the baseline: one file at a time, quantities on one sheet, copied, and every temperature typed."""
    for path in paths:
        me.open([path])
        if style == "names":
            me.tick(u.p.get_by_role("checkbox", name="Take units from names", exact=False), "Take units from names")
        me.click("Create dataset and plot")
        u.p.get_by_role("tab", name=path.stem).wait_for()
    me.enter("Quantity column A", "Time")
    me.enter("Quantity column B", "Relaxation modulus")
    me.click("Continue to Stress relaxation →")
    asked = len(u.dialogs)
    me.click("Apply quantities to matching blanks")
    assert len(u.dialogs) == asked + 1
    me.did("confirmations", "Declare quantities")
    for path, t in zip(paths, TEMPS):
        me.enter("Temperature " + path.stem, str(t))


def after(u, me, paths, style):
    """Several files at once. Everything proposed is shown and accepted by the person."""
    me.open(paths)
    queue = u.p.get_by_role("region", name="Review files")
    queue.wait_for()
    u.p.wait_for_function("n=>document.querySelectorAll('[data-file-state=\"review\"]').length===n", arg=len(paths))
    if style == "unclear":
        again = u.p.get_by_role("button", name="Use the settings you confirmed before", exact=False)
        if again.count():
            me.tick(again.first, "Use the settings you confirmed before")
        else:
            for column, quantity in (("A", "Time"), ("B", "Relaxation modulus")):
                me.enter("Quantity of column " + column, quantity)
            me.tick(u.p.get_by_role("button", name="Use these columns for", exact=False).first, "Use these columns for matching files")
    if style == "unclear" or os.environ.get("SHOT"):
        u.p.screenshot(path=fs02.OUT / f"review-{style}.png")
    me.tick(u.p.get_by_role("button", name="Accept all", exact=False), "Accept all")
    me.tick(u.p.get_by_role("button", name="Import accepted files", exact=False), "Import accepted files")
    me.click("Continue to Stress relaxation →")


KEYS = re.compile(r"\b[dk][0-9a-z]{9,}\b")


def recorder(u):
    """Each fit request and its result, with the random sheet and column keys numbered in order of appearance."""
    found = []

    def heard(r):
        if r.url.endswith("/relaxation/preview"):
            names, body = {}, r.json()
            # These two digests cover the random keys. The data and settings they stand for are compared as they are.
            for key in ("fit_digest", "revision_id", "dataset_sha256", "source_sha256"):
                body.pop(key, None)
            text = json.dumps([r.request.post_data_json, body], sort_keys=True)
            found.append(KEYS.sub(lambda m: names.setdefault(m[0], f"<key {len(names) + 1}>"), text))
    u.p.on("response", heard)
    return found


def analyse(u, me):
    if u.b("Continue to Fit & Overlay →").count() and not u.p.get_by_role("button", name="Fit selected (3)").count():
        me.click("Continue to Fit & Overlay →")
    me.click("Fit selected (3)")
    u.p.wait_for_function("()=>document.querySelector('.sr-chart .js-plotly-plot')?.data?.length===6")
    seen = visible(u)
    fs02_shot(u, "fit")
    me.click("Use overlay in Kinetics →")
    with u.p.expect_response(lambda r: r.url.endswith("/relaxation/kinetics")) as reply:
        me.click("Calculate Arrhenius")
    ea = reply.value.json()["report"]["samples"][0]["Ea_kj_mol"]
    assert math.isclose(ea, EA, rel_tol=1e-5), ea
    u.p.get_by_role("region", name="Kinetic result").wait_for()
    seen_k = visible(u)
    fs02_shot(u, "kinetics")
    return ea, seen, seen_k


def visible(u):
    """The part of the plot that is on the screen without scrolling, from 0 to 1."""
    u.p.wait_for_timeout(400)
    u.p.evaluate("window.scrollTo(0,0)")
    return round(u.p.locator(".sr-chart .js-plotly-plot").first.evaluate(
        "g=>{const r=g.getBoundingClientRect();return Math.max(0,Math.min(r.bottom,innerHeight)-Math.max(0,r.top))/r.height}"), 2)


PREFIX = [""]


def fs02_shot(u, name):
    u.p.mouse.move(1, 1)
    u.p.screenshot(path=fs02.OUT / f"{PREFIX[0]}{name}.png")


def begin(u):
    u.p.goto(u.base)
    me = Person(u)
    me.tick(u.p.locator('[data-technique="relaxation"] .studio-technique'), "Stress relaxation")
    u.b("Open CSV / Excel…").wait_for()
    return me


def temperatures(u):
    return [b.input_value() for b in u.p.locator("input.sr-temp").all()]


def tool(u, name):
    u.p.get_by_role("toolbar", name="Workbook actions").get_by_role("button", name=name, exact=True).click()


def lost(u):
    """Type three temperatures, do one ordinary thing, and look again."""
    found = {}

    def cell(): u.p.get_by_label("Row 60 column B", exact=True).fill("0.0001")
    def rename(): u.f("Dataset name").fill("Renamed")
    def unit(): u.f("Unit column B").fill("kPa")
    def name(): u.f("Name column A").fill("Elapsed time")

    def away():
        u.b("Figure Studio").first.click()
        u.b("Quick Analysis").first.click()
        u.b("Workbook").first.click()

    def reload():
        u.p.wait_for_timeout(500)
        u.p.reload()
        u.b("Workbook").first.click()
    for what, act in (("edit one cell", cell), ("rename a dataset", rename), ("change a unit", unit), ("rename a column", name),
                      ("other workspace and back", away), ("reload the page", reload)):
        u.p.goto(u.base)
        u.p.evaluate("addEventListener('pagehide', () => sessionStorage.clear())")
        me = begin(u)
        (after if batch(u) else before)(u, me, files("rows"), "rows")
        for box, t in zip(u.p.locator("input.sr-temp").all(), TEMPS):
            box.fill(str(t))
        typed = temperatures(u)
        assert typed == [str(t) for t in TEMPS], typed
        if what not in ("other workspace and back",):
            u.b("← Back to workbook").click()
        act()
        if u.b("← Back to workbook").count() == 0:
            tool(u, "Stress relaxation")
        u.p.locator("input.sr-temp").first.wait_for()
        found[what] = sum(a != b for a, b in zip(typed, temperatures(u)))
        u.p.evaluate("addEventListener('pagehide', () => sessionStorage.clear())")
    return found


def batch(u): return u.f("Open data file").evaluate("e=>e.multiple")


def routes(u, fixture):
    record = {"routes": {}, "steps": {}, "fits": {}}
    browser = u.p.context.browser
    # First use, then the same work again in the same browser: preferences are kept, the sheets are not.
    for style in ("names", "rows", "unclear"):
        context = browser.new_context(viewport={"width": 1366, "height": 768})
        for use in ("first", "repeat"):
            v = fs02.Studio(context.new_page(), u.base)
            PREFIX[0] = f"{style}-{use}-"
            me, fits = begin(v), recorder(v)
            (after if batch(v) else before)(v, me, files(style), style)
            fs02_shot(v, "prepare")
            ea, fit, kinetics = analyse(v, me)
            record["routes"][f"{style}, {use}"] = {**me.n, "total": me.total(), "Ea": ea, "fit plot in view": fit, "kinetic plot in view": kinetics}
            record["steps"][f"{style}, {use}"] = me.log
            record["fits"][f"{style}, {use}"] = fits
            assert not v.errors, v.errors
            v.p.close()
        context.close()
    write("routes", record)


def kept(u, fixture):
    # 150 % scaling of the same screen.
    context = u.p.context.browser.new_context(viewport={"width": 911, "height": 512}, device_scale_factor=1.5)
    v = fs02.Studio(context.new_page(), u.base)
    PREFIX[0] = "150-"
    me = begin(v)
    (after if batch(v) else before)(v, me, files("names"), "names")
    fs02_shot(v, "prepare")
    _, fit, kinetics = analyse(v, me)
    record = {"150 %": {"fit plot in view": fit, "kinetic plot in view": kinetics, "sideways": v.p.evaluate("document.documentElement.scrollWidth - innerWidth")}}
    context.close()
    record["temperatures lost of 3"] = lost(u)
    write("kept", record)


def write(name, record):
    (fs02.OUT / f"speed-{name}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in record.items() if k not in ("steps", "fits")}, ensure_ascii=False), flush=True)


def compare(a, b):
    a, b = ({k: v for part in PARTS for k, v in json.loads((Path(x) / f"speed-{part}.json").read_text("utf-8")).items()} for x in (a, b))
    for name, x in a["routes"].items():
        y = b["routes"][name]
        print(f"{name}: " + "; ".join(f"{k} {x[k]} -> {y[k]}" for k in x))
        assert math.isclose(x["Ea"], y["Ea"], rel_tol=1e-12) and y["total"] < x["total"], name
        assert len(a["fits"][name]) == 3 and a["fits"][name] == b["fits"][name], name + ": fit requests or results differ"
    print("The 18 fit requests, with all cells, names, units, headers and settings, and their results are identical")
    print("150 %:", a["150 %"], "->", b["150 %"])
    print("temperatures lost of 3:", a["temperatures lost of 3"], "->", b["temperatures lost of 3"])
    assert not any(b["temperatures lost of 3"].values())


PARTS = {"routes": (routes, 8000), "kept": (kept, 5173)}   # the app accepts these two ports, so the parts run side by side
for name, (work, port) in PARTS.items():
    setattr(fs02, "speed_" + name, work)
    fs02.PORTS["speed_" + name] = port
if os.environ.get("CHROMIUM_EXECUTABLE"):
    os.environ.setdefault("CHROMIUM_PATH", os.environ["CHROMIUM_EXECUTABLE"])
if __name__ == "__main__":
    if sys.argv[1:2] == ["compare"]:
        compare(*sys.argv[2:4])
    elif sys.argv[1:]:
        fs02.run("speed_" + sys.argv[1])
    else:
        jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in PARTS]
        sys.exit(max(job.wait() for job in jobs))
