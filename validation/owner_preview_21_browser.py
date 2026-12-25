"""One owner session on the combined 2.1 preview: import, confirm, fit, DMA, tensile, cyclic tensile, three Y axes,
one five-panel figure, the project saved and reopened between them.

    OUT=shots python validation/owner_preview_21_browser.py [1366|1093|911]

1366 x 768 and the smaller windows that show the same screen at 125 and 150 %. Synthetic data in a temporary library.
"""
import json
import math
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.fs04_publication_browser import FORMATS, Mechanical  # noqa: E402
from validation.gp01_generic_plot_browser import drawn, film, pick  # noqa: E402
from validation.studio_parts import select_part  # noqa: E402
from validation.ux_workbook_browser import press, row, settled, write  # noqa: E402
from validation.ux_workbook_speed import EA, curve, temperatures, tool  # noqa: E402

HEAD = ["Time (s),Relaxation modulus (MPa)"]


def session(u, fixture, size):
    p = u.p
    p.set_viewport_size(dict(zip(("width", "height"), size)))

    def shot(name):
        p.mouse.move(1, 1)
        p.screenshot(path=fs02.OUT / f"{size[0]}-{name}.png")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "sideways scrolling: " + name

    def panels(n):
        u.ready()
        got = u.design()["design"]["panels"]
        assert len(got) == n, len(got)
        return got

    # Five files. The range in two names is asked, never read as 160 °C.
    p.goto(u.base)
    u.b("Workbook").first.click()
    u.f("Open data file").set_input_files([write(n, HEAD, curve(t)) for n, t in (("P_140C.csv", 140), ("P_160C.csv", 160), ("P_180C.csv", 180), ("Q_140 to 160C.csv", 150), ("R_140ºC-160C.csv", 150))])
    settled(u, 5)
    for name in ("Q_140 to 160C.csv", "R_140ºC-160C.csv"):
        assert " of a range" in row(u, name).inner_text() and u.f("Temperature of " + name).input_value() == "", (name, row(u, name).inner_text())
    shot("1-review")
    press(u, "Accept all without notes (3)")
    press(u, "Import accepted files (3)")
    u.f("Leave out Q_140 to 160C.csv").click()
    u.f("Leave out R_140ºC-160C.csv").click()
    press(u, "Close without the other files")
    tool(u, "Stress relaxation")
    assert temperatures(u) == ["140", "160", "180"], temperatures(u)
    if u.b("Continue to Fit & Overlay →").count() and not u.b("Fit selected (3)").count():
        u.b("Continue to Fit & Overlay →").click()
    u.b("Fit selected (3)").click()
    p.wait_for_function("()=>document.querySelector('.sr-chart .js-plotly-plot')?.data?.length===6")
    shot("2-fits")
    u.b("Use overlay in Kinetics →").click()
    with p.expect_response(lambda r: r.url.endswith("/relaxation/kinetics")) as reply:
        u.b("Calculate Arrhenius").click()
    assert math.isclose(reply.value.json()["report"]["samples"][0]["Ea_kj_mol"], EA, rel_tol=1e-5)
    p.get_by_role("region", name="Kinetic result").wait_for()
    shot("3-kinetics")
    u.b("Send to Figure Studio").click()
    first = panels(1)
    print("Workbook: three files fitted, the two unclear ones asked; Arrhenius plot sent", flush=True)

    # DMA, then tensile curves with one unticked directly before Send, then a cyclic test.
    m = Mechanical(u)
    u.b("Quick Analysis").first.click()
    u.b("DMA & Tensile").first.click()
    m.s.get_by_role("button", name="Load synthetic demo").click()
    m.s.locator("#topTag").wait_for()
    m.figure("DMA", "F1", only="all")
    m.send("Add as panel (b)")
    panels(2)
    m.back()
    m.figure("Tensile", "T1")
    m.s.locator(".drawer-section .checklist").first.locator("label", has_text="Film A-2").locator("input").evaluate("i => i.click()")
    assert m.s.get_by_role("button", name="Send to Figure Studio").is_disabled()
    m.send("Add as panel (c)")
    names = [t["label"] for t in panels(3)[2]["snapshot"]["traces"] if t["role"] == "signal"]
    assert names == ["Film A-1", "Film A-3", "Blend B-1", "Blend B-2", "Blend B-3"], names
    m.back()
    m.s.get_by_role("tab", name="Tensile methods", exact=True).click()
    m.s.locator('[data-ext="cyclic"]').click()
    m.s.get_by_role("button", name="Load synthetic cyclic demo").click()
    m.s.locator("#send-cyclic").click()
    u.b("Add as panel (d)").click()
    cyclic = panels(4)[3]["snapshot"]
    assert cyclic["traces"] and all(len(t["pin"]["raw_data_sha256"]) == 64 for t in cyclic["traces"]), cyclic["traces"][0]["pin"]
    # The project file holds the cyclic test under the name that 2.0 refuses, and reopens with the same ticks.
    u.b("← Back to source").click()
    with p.expect_download() as d:
        m.s.locator("#saveBtn").click()
    path = fs02.OUT / f"{size[0]}-session.vdma"
    d.value.save_as(path)
    project = json.loads(path.read_text("utf-8"))
    assert project["schema"] == "vitrifit-dma-project-2" and len(project["tensile"]["figure"]["samples"]) == 5
    with p.expect_response(lambda r: r.url.endswith("/mechanical-studio/api/project") and r.request.method == "POST") as opened:
        m.s.locator("#openFile").set_input_files(str(path))
    assert opened.value.ok and all(x["data_identical"] for x in opened.value.json()["report"])
    m.figure("Tensile", "T1")
    ticks = m.s.locator(".drawer-section .checklist").first.locator("label")
    assert [x.inner_text().strip() for x in ticks.all() if x.locator("input").is_checked()] == names
    print("Studio: DMA, exactly the ticked tensile curves and a cyclic test sent; the project reopens the same", flush=True)

    # Three Y axes from the Workbook.
    u.b("Quick Analysis").first.click()
    u.b("Workbook").first.click()
    if u.b("← Back to workbook").count() and u.b("← Back to workbook").is_visible():
        u.b("← Back to workbook").click()
    u.f("Open data file").set_input_files(film(fs02.OUT))
    u.b("Create dataset and plot").click()
    p.get_by_role("tab", name="Film series").wait_for()
    tool(u, "Plot columns")
    p.locator(".pb").wait_for()
    pick(u, "X column 1", "Time")
    pick(u, "Y column 1", "Modulus")
    for n, column, side in ((2, "Loss factor", "y2"), (3, "Temperature", "y3")):
        u.b("+ Add curve").click()
        pick(u, f"Y column {n}", column)
        u.f(f"Y axis {n}").select_option(side)
    drawn(u)
    u.b("Open in Figure Studio").click()
    u.b("Add as panel (e)").click()
    five = panels(5)
    assert five[0]["snapshot"] == first[0]["snapshot"] and [t["axis"] for t in five[4]["snapshot"]["traces"]] == ["y1", "y2", "y3"]
    shot("4-five-panels")
    box = p.locator(".fs-preview img").bounding_box()
    print(f"Five panels at {size[0]} x {size[1]}: figure {box['width']:.0f} x {box['height']:.0f} px", flush=True)

    # Undo and redo, an unsaved figure after a reload, then saved, reopened and exported.
    u.b("Undo").click()
    panels(4)
    u.b("Redo").click()
    assert u.draft()[1]["panels"] == five
    p.wait_for_timeout(600)
    p.reload()
    u.b("Figure Studio").first.click()
    assert [x["snapshot"] for x in panels(5)] == [x["snapshot"] for x in five]
    shot("5-recovered")
    record = u.save()
    assert len(record["provenance"]["panels"]) == 5
    p.reload()
    u.b("Figure Studio").first.click()
    if not u.f("Figure name").count():
        p.locator("select").filter(has_text="Choose saved composition").select_option(record["id"])
    assert [x["snapshot"] for x in panels(5)] == [x["snapshot"] for x in five]
    select_part(p, "Width (mm)")
    stated = u.size()
    for fmt in FORMATS:
        path = u.export(f"{size[0]}-five", fmt)
        # The files hold the width and height that the figure states.
        assert max(abs(a - b) for a, b in zip(fs02.physical(path), stated)) < .06, fmt
    print("Undo, redo, recovery, saving, reopening and four formats keep all five panels", flush=True)


SIZES = {"1366": (1366, 768), "1093": (1093, 614), "911": (911, 512)}
for part, size in SIZES.items():
    setattr(fs02, "owner_" + part, lambda u, fixture, size=size: session(u, fixture, size))
    fs02.PORTS["owner_" + part] = 8000

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run("owner_" + sys.argv[1])
    else:
        sys.exit(max(subprocess.call([sys.executable, __file__, part]) for part in SIZES))
