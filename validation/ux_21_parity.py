"""Record every calculation, source hash and export of one fixed session. Run it on two versions and compare the records.

    OUT=a python validation/ux_21_parity.py            (once in each checkout, each with its own web build)
    python validation/ux_21_parity.py compare a b

The session imports a DMA scan and two relaxation curves in the Workbook, analyzes them, saves a figure of each and exports
it, then does the same with the synthetic DMA and tensile project. The random numbers and the clock of the browser are fixed.
Server identifiers, server times and the random names of drawing marks in SVG files are replaced by their order of appearance.
Numbers, units, settings and SHA-256 values are compared as they are.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation import fs03_figure_records_browser as fs03  # noqa: E402
from validation.fs01_figure_browser import EX  # noqa: E402

SEED = """(() => { let n = 0; const next = () => (n = (n * 1103515245 + 12345) % 2147483648);
  crypto.randomUUID = () => { const h = [0,1,2,3].map(() => next().toString(16).padStart(8, '0')).join('');
    return h.slice(0,8)+'-'+h.slice(8,12)+'-4'+h.slice(13,16)+'-8'+h.slice(17,20)+'-'+h.slice(20,32); };
  Math.random = () => next() / 2147483648; Date.now = () => 1767225600000; })()"""
CLOCK = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(\+00:00|Z)?")
SERVER_ID = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")


MARKER = re.compile(r"(?<=[\"#])[mpC][0-9a-f]{10}(?=[\")])|(?<=[\"#])C\d+_\d+_[0-9a-f]{10}(?=[\")])")  # drawing marks that Matplotlib names at random


def plain(text):
    names = {}
    text = MARKER.sub(lambda m: names.setdefault(m[0], f"<marker {len(names) + 1}>"), text) if text.startswith("<?xml") else text
    text = SERVER_ID.sub(lambda m: names.setdefault(m[0], f"<id {len(names) + 1}>"), CLOCK.sub("<time>", text))
    return text


def session(u, fixture):
    calls, files = [], {}

    def heard(r):
        # Figure previews are drawn again after a delay that varies. Analyses, transfers and saved records are not.
        if r.request.method == "POST" and "json" in r.headers.get("content-type", "") and not ("figure" in r.url and "preview" in r.url):
            calls.append([r.url.replace(u.base, ""), json.loads(r.request.post_data or "null"), r.json()])
    u.p.add_init_script(SEED)
    u.p.on("response", heard)

    def keep(name, path): files[name] = Path(path).read_bytes().decode("utf-8")

    def figure(name):
        u.ready()
        keep(name + ".json", _data(u))
        keep(name + ".svg", u.export(name, "svg"))
        u.save()
    u.p.goto(u.base)
    u.b("Workbook").first.click()
    u.dma("DMA-A")
    u.send()
    figure("dma")
    # An empty workbook for the relaxation curves.
    u.p.evaluate("addEventListener('pagehide', () => sessionStorage.clear())")
    fs03.relaxation_sheets(u, [fs03.relaxation("2", 1.4, 900), fs03.relaxation("1", 2, 300)])
    fs03.fitted(u, [0, 1])
    u.send("Start new figure") if u.b("Start new figure").count() else u.send()
    figure("relaxation")
    from validation.fs04_publication_browser import Mechanical
    m = Mechanical(u)
    m.open()
    for name, url in (("results.csv", "results.csv"), ("tensile.csv", "tensile/results.csv"), ("results.json", "results.json"), ("project.vdma", "project")):
        files[name] = u.p.request.get(f"{u.base}/api/mechanical-studio/api/{url}").body().decode("utf-8-sig")
    for kind, template in (("DMA", "F2"), ("Tensile", "T1")):
        m.figure(kind, template, only="all")
        m.send("Start new figure" if kind == "Tensile" else None)
        figure(kind + "-studio")
        m.back()
    record = {"calls": [[url, plain(json.dumps([sent, got], sort_keys=True))] for url, sent, got in calls], "files": {k: plain(v) for k, v in files.items()}}
    (fs02.OUT / "record.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    print(len(calls), "calculation and save requests,", len(files), "files", flush=True)


def _data(u):
    with u.p.expect_download() as d:
        u.b("Data JSON").click()
    return d.value.path()


def compare(a, b):
    a, b = (json.loads((Path(x) / "record.json").read_text("utf-8")) for x in (a, b))
    digest = lambda t: hashlib.sha256(t.encode()).hexdigest()[:16]
    bad = 0
    assert [c[0] for c in a["calls"]] == [c[0] for c in b["calls"]], ([c[0] for c in a["calls"]], [c[0] for c in b["calls"]])
    for kind, pairs in (("request", zip(a["calls"], b["calls"], strict=True)), ("file", [((k, a["files"][k]), (k, b["files"][k])) for k in a["files"]])):
        for (name, x), (_, y) in pairs:
            same = x == y
            bad += not same
            print("same     " if same else "DIFFERENT", kind, digest(x), digest(y), name, len(x))
            if not same:
                i = next(i for i, (p, q) in enumerate(zip(x, y)) if p != q)
                print("   ", x[max(0, i - 80):i + 80], "\n   ", y[max(0, i - 80):i + 80])
    raise SystemExit(bool(bad))


fs02.parity = session
fs02.PORTS["parity"] = 8000
if os.environ.get("CHROMIUM_EXECUTABLE"):
    os.environ.setdefault("CHROMIUM_PATH", os.environ["CHROMIUM_EXECUTABLE"])
if __name__ == "__main__":
    compare(*sys.argv[2:4]) if sys.argv[1:2] == ["compare"] else fs02.run("parity")
