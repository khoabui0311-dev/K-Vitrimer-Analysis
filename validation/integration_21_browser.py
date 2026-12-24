"""DMA protocols, tensile extension and Figure Studio in one session of the built app. Synthetic, isolated library.

    OUT=shots python validation/integration_21_browser.py

Protocols run in the embedded studio. Its Figure tab, Tensile methods and the Workbook each send a plot to one figure,
which is saved, reopened after a new page load and exported. The project file keeps all parts and old files still open.
"""
import json
import sys
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.fs04_publication_browser import FORMATS, Mechanical  # noqa: E402
from validation.gp01_generic_plot_browser import drawn, film, pick, saved  # noqa: E402

OLD = Path(__file__).resolve().parents[1] / "tests/fixtures/tensile_v45_demo.vdma"


def state(u, path="state"):
    return json.loads(urlopen(f"{u.base}/api/mechanical-studio/api/{path}").read())


def panels(u):
    u.ready()
    return u.design()["design"]["panels"]


def combined(u, fixture):
    m = Mechanical(u)
    m.open()
    tab = lambda name: m.s.get_by_role("tab", name=name, exact=True).click()

    # Protocols in the embedded studio.
    tab("Protocols")
    m.s.locator("#protoDemo").click()
    m.s.get_by_text("Protocol datasets (2)").wait_for()
    m.s.locator("#holdDataset").select_option("Hold 150 _C")
    m.s.locator("#holdSignal").select_option("storage")
    m.s.locator("#holdMethod").select_option("linear_consecutive")
    for field, value in (("#holdStart", 0), ("#holdDuration", 3600), ("#holdRef", 0), ("#holdStep", 130), ("#holdEval", "600, 1800")):
        m.s.locator(field).fill(str(value))
    m.s.locator("#holdPreview").click()
    m.s.get_by_text("retention 98.8 %").first.wait_for()
    m.s.locator("#holdSave").click()
    u.p.wait_for_timeout(500)
    holds = state(u, "protocols/state")["analyses"]
    assert [(a["kind"], a["stale_reason"], a["withheld_reason"]) for a in holds] == [("hold", None, None)], holds
    print("Protocols: hold calculated and saved in the embedded studio", flush=True)

    # Tensile methods: a correction, which leaves the protocol result current.
    tab("Tensile methods")
    m.s.locator('[data-ext="methods"]').click()
    m.s.locator("#corrStrainZero").fill("0.1")
    m.s.locator("label.ext-check", has_text="Zero strain").locator("input").check()
    m.s.locator("#mApply").click()
    for _ in range(40):
        if state(u)["tensile"]["samples"][0]["mechanics"]["corrections"]["strain_zero"]:
            break
        u.p.wait_for_timeout(100)
    assert state(u, "protocols/state")["analyses"][0]["stale_reason"] is None
    u.p.screenshot(path=fs02.OUT / "1-tensile-methods.png")

    # One frame, two senders. Each click gives one transfer.
    m.figure("DMA", "F2", only="all")
    m.send()
    assert [p["snapshot"]["kind"] for p in panels(u)] == ["Mechanical"] * 2
    m.back()
    tab("Tensile methods")
    m.s.locator('[data-ext="methods"]').click()
    m.s.locator("select:has(option[value='corrected'])").last.select_option("corrected")
    for box in m.s.locator(".send-monotonic").all()[1:]:
        box.uncheck()
    m.s.locator("#send-monotonic").click()
    u.b("Add as panel (c)").click()
    got = panels(u)
    assert [p["snapshot"]["kind"] for p in got] == ["Mechanical", "Mechanical", "workbook"], [p["snapshot"]["kind"] for p in got]
    pin = got[2]["snapshot"]["traces"][0]["pin"]
    source = state(u)["tensile"]["samples"][0]
    assert (pin["basis"], pin["corrections"], pin["raw_data_sha256"]) == ("corrected", ["strain_zero"], source["data_sha256"])
    assert pin["inputs_sha256"] == source["mechanics_result"]["inputs_sha256"]
    print("Figure tab and Tensile methods: each plot arrives once, with its sources", flush=True)

    # The project file keeps all parts, then a 2.0 file opens and gains nothing.
    u.b("← Back to source").click()
    m.s.locator("#saveBtn").wait_for()
    with u.p.expect_download() as d:
        m.s.locator("#saveBtn").click()
    path = fs02.OUT / "all-parts.vdma"
    d.value.save_as(path)
    before, protocols = state(u), state(u, "protocols/state")
    m.s.locator("#openFile").set_input_files(str(OLD))
    m.s.locator("#status").filter(has_text="Opened").wait_for()
    old = json.loads(OLD.read_text("utf-8"))
    now = state(u)
    assert [s["data_sha256"] for s in now["tensile"]["samples"]] == [s["data_sha256"] for s in old["tensile"]["samples"]]
    assert not state(u, "protocols/state")["analyses"] and not now["tensile"]["cyclic"]["samples"]
    m.s.locator("#openFile").set_input_files(str(path))
    m.s.locator("#status").filter(has_text="Opened all-parts.vdma").wait_for()
    assert len(state(u, "protocols/state")["analyses"]) == 1
    again = state(u)
    for key in ("samples", "tensile", "groups"):
        assert again[key] == before[key], key
    assert state(u, "protocols/state")["analyses"] == protocols["analyses"]
    print("Project: protocols, corrections and curves reopen the same; a 2.0 file opens between them", flush=True)

    # A workbook plot with three Y axes joins the open figure.
    u.b("Workbook").first.click()
    u.f("Open data file").set_input_files(film(fs02.OUT))
    u.b("Create dataset and plot").click()
    u.p.get_by_role("tab", name="Film series").wait_for()
    u.b("Library").click()
    u.f("Library project").select_option(fixture[0])
    u.f("Library sample").select_option(fixture[1])
    saved(u)
    u.b("Library").click()
    u.b("Plot columns").click()
    u.p.locator(".pb").wait_for()
    pick(u, "X column 1", "Time")
    pick(u, "Y column 1", "Modulus")
    for n, column, side in ((2, "Loss factor", "y2"), (3, "Temperature", "y3")):
        u.b("+ Add curve").click()
        pick(u, f"Y column {n}", column)
        u.f(f"Y axis {n}").select_option(side)
    drawn(u)
    u.b("Open in Figure Studio").click()
    u.b("Add as panel (d)").click()
    got = panels(u)
    assert [p["snapshot"]["kind"] for p in got] == ["Mechanical", "Mechanical", "workbook", "plot"]
    assert [t["axis"] for t in got[3]["snapshot"]["traces"]] == ["y1", "y2", "y3"]
    u.shot("2-one-figure")
    record = u.save()
    u.p.goto(u.base)
    u.b("Figure Studio").first.click()
    u.b("Multi-panel Studio").click()
    u.p.locator("select").filter(has_text="Choose saved composition").select_option(record["id"])
    assert [p["snapshot"] for p in panels(u)] == [p["snapshot"] for p in got]
    checks = [{s["verification"] for s in p["sources"]} for p in record["provenance"]["panels"]]
    assert checks == [{"not_saved"}] * 3 + [{"matches_library"}], checks
    for fmt in FORMATS:
        path = u.export("one-figure", fmt)
        assert max(abs(a - b) for a, b in zip(fs02.physical(path), u.size())) < .06, fmt
    u.shot("3-reopened")
    print("One figure: DMA, corrected tensile and three-axis plot saved, reopened and exported to four formats", flush=True)


fs02.combined = combined
fs02.PORTS = {"combined": 8000}
if __name__ == "__main__":
    fs02.run("combined")
