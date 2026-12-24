"""FS-06 browser check: the canvas-first workspace of Figure Studio.

    python -m validation.fs06_workspace_browser [select|panes|preview|drafts|axes|copy|calculated]

Synthetic data in temporary libraries. Needs a built vitrifit2/web/dist.
"""
import io
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.fs04_publication_browser import settle, watch  # noqa: E402
from validation.fs05_backlog_browser import seed_fits  # noqa: E402
from validation.fs05_studio_browser import lonely, middle, press, rest, studio, three_panels  # noqa: E402
from validation.gp01_generic_plot_browser import drawn, imported, panel, pick  # noqa: E402

SMALL, ZOOMED = {"width": 1366, "height": 768}, {"width": 911, "height": 512}  # the second is the first at 150 %
heading = lambda u: u.p.locator(".fs-right h3").first.inner_text()
selected = lambda u: u.p.locator(".fs-parts [data-selected]").get_attribute("aria-label") or u.p.locator(".fs-parts [data-selected]").inner_text()


def three_axes(u):
    """The synthetic series with one curve on each of three Y axes, as proposed from the units."""
    watch(u)
    imported(u)
    pick(u, "Y column 1", "Modulus")
    for n, column in ((2, "Loss factor"), (3, "Temperature")):
        u.b("+ Add curve").click()
        pick(u, f"Y column {n}", column)
    u.b("Use these axes").click()
    drawn(u)
    u.b("Open in Figure Studio").click()
    settle(u)


def outside(u, *spots):
    """Controls that are not completely inside the window without scrolling the page."""
    u.p.evaluate("scrollTo(0,0)")
    size, found = u.p.viewport_size, []
    for spot in spots:
        b = spot.bounding_box()
        if not b or b["x"] < 0 or b["y"] < 0 or b["x"] + b["width"] > size["width"] + .5 or b["y"] + b["height"] > size["height"] + .5:
            found.append((str(spot), b))
    return found


def reload(u):
    u.p.reload()
    u.open.clear()  # a drawing that was open ends with the page


def select(u, fixture):
    """Curves, axes, legend, panels and page are chosen on the figure, in the list and with the keyboard."""
    u.p.set_viewport_size(SMALL)
    three_panels(u)
    source, (a, b, c) = u.design()["design"], u.geometry
    # On the figure: the list, the settings and the dataset name follow.
    box = u.p.locator(".fs-canvas img").bounding_box()
    at = lambda p: (box["x"] + p[0] * box["width"], box["y"] + p[1] * box["height"])
    u.p.mouse.move(*at(lonely(b, 2)))
    u.p.locator(".fs-tip").wait_for()
    assert "Blend B-1" in u.p.locator(".fs-tip").inner_text(), u.p.locator(".fs-tip").inner_text()
    for g, spot, name, title in ((b, lonely(b, 2), "Edit curve 3", "Curve 3 (b)"), (b, middle(b["axes"]["x"]), "Edit X axis", "X axis (b)"),
                                 (a, middle(a["axes"]["y2"]), "Edit Right Y axis", "Right Y axis (a)"), (a, middle(a["legend"]), "Edit legend", "Legend (a)")):
        press(u, *spot)
        assert (selected(u), heading(u)) == (name, title), (selected(u), heading(u), title)
    press(u, .003, .997)
    assert heading(u) == "Page and style", heading(u)
    # Only the settings of the selected part are shown.
    u.part("Edit X axis")
    assert not u.p.get_by_label("Curve color").count() and not u.p.get_by_label("Legend position").count() and panel(u).get_by_label("X range").is_visible()
    # In the list with the keyboard. Enter leads to the settings, Escape back to the same row.
    row = u.b("Edit curve 1")
    row.focus()
    u.p.keyboard.press("Enter")
    assert heading(u).startswith("Curve 1")
    assert u.p.evaluate("!!document.activeElement.closest('.fs-right')")
    u.p.keyboard.press("Tab")
    assert u.p.evaluate("document.activeElement.getAttribute('aria-label')") == "Curve color"
    u.p.keyboard.press("Escape")
    assert u.p.evaluate("document.activeElement.getAttribute('aria-label')") == "Edit curve 1"
    assert u.design()["design"] == source, "choosing a part changed the figure"
    # An edit survives other selections. Undo and redo keep the selection and give exactly the same designs.
    u.f("Curve label").fill("Storage modulus E′")
    u.part("Edit Left Y axis")
    u.f("Left Y title").fill("Modulus")
    u.p.locator(".fs-tabs > div > button").nth(2).click()
    u.f("Panel title").fill("Strength")
    settle(u)
    edited = u.design()["design"]
    assert edited["panels"][0]["snapshot"]["traces"][0]["label"] == "Storage modulus E′" and edited["panels"][0]["snapshot"]["axes"]["y1"]["title"] == "Modulus"
    for _ in range(40):
        if u.b("Undo").is_disabled():
            break
        u.b("Undo").click()
    assert u.design()["design"]["panels"] and "Storage modulus E′" not in json.dumps(u.design()["design"], ensure_ascii=False)
    while u.b("Redo").is_enabled():
        u.b("Redo").click()
    assert u.design()["design"] == edited
    # A hidden curve keeps its data and its row.
    u.p.locator(".fs-tabs > div > button").first.click()
    u.p.get_by_role("checkbox", name="Show curve 1", exact=True).uncheck()
    settle(u)
    hidden = u.design()["design"]["panels"][0]["snapshot"]["traces"][0]
    assert hidden["visible"] is False and {**hidden, "visible": True} == {**edited["panels"][0]["snapshot"]["traces"][0], "visible": True}
    assert 0 not in [k["index"] for k in u.geometry[0]["curves"]]
    print("Selection: figure, list and keyboard agree; nothing changes until an edit; edits survive selection, undo and redo", flush=True)


def panes(u, fixture):
    """The figure is whole and every main action is inside the window. Side areas fold, resize and are remembered."""
    three_axes(u)
    report = {}
    for size, name in ((SMALL, "1366"), (ZOOMED, "911")):
        u.p.set_viewport_size(size)
        settle(u)
        lost = outside(u, u.p.locator(".fs-canvas"), *[u.b(n) for n in ("New figure", "Save new figure", "Undo", "Redo", "Copy figure", "Export figure")],
                       u.f("Reopen composition"), u.f("Export format"), u.p.locator(".fs-foot"), u.b("Page and style"))
        assert not lost, (name, lost)
        end = u.p.evaluate("()=>{const r=q=>document.querySelector(q).getBoundingClientRect();return r('.fs-artwork').bottom<=r('.fs-foot').top}")
        assert end and u.p.locator(".fs-artwork").evaluate("e=>getComputedStyle(e).overflowY==='auto'"), "warnings run into the status line"
        report[name] = round(u.p.locator(".fs-canvas img").bounding_box()["width"])
        u.p.screenshot(path=fs02.OUT / f"three-axes-{name}.png")
        # The last setting of the longest group is reached inside the settings, not by scrolling the page.
        u.part("Edit Left Y axis")
        u.p.locator(".fs-right .hint").last.scroll_into_view_if_needed()
        assert not outside(u, u.b("Export figure"), u.p.locator(".fs-canvas"))
    # In a narrow window the parts stand below each other, the figure first.
    u.p.set_viewport_size({"width": 640, "height": 820})
    settle(u)
    assert not outside(u, u.b("Export figure"), u.p.locator(".fs-canvas"))
    assert u.p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    u.p.screenshot(path=fs02.OUT / "three-axes-640.png")
    u.p.set_viewport_size(SMALL)
    width = lambda: u.p.locator(".fs-canvas img").bounding_box()["width"]
    start = u.p.locator(".fs-artwork").bounding_box()["width"]
    u.b("Hide part list").click()
    u.b("Hide settings").click()
    assert u.p.locator(".fs-artwork").bounding_box()["width"] > start + 400
    report["1366, both sides folded"] = round(width())
    u.p.screenshot(path=fs02.OUT / "three-axes-folded.png")
    u.b("Show settings").click()
    grip = u.p.get_by_role("separator", name="Width of the settings")
    before = float(grip.get_attribute("aria-valuenow"))
    grip.focus()
    u.p.keyboard.press("ArrowLeft")
    assert float(grip.get_attribute("aria-valuenow")) == before + 16
    b = grip.bounding_box()
    u.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + 60)
    u.p.mouse.down()
    u.p.mouse.move(b["x"] - 50, b["y"] + 60, steps=5)
    u.p.mouse.up()
    wide = float(grip.get_attribute("aria-valuenow"))
    assert wide > before + 50, wide
    u.b("Save new figure").click()
    u.p.locator(".fs-status").filter(has_text="Research Library").first.wait_for()
    reload(u)
    u.b("Figure Studio").first.click()
    u.f("Open a saved figure").select_option(u.saved()[0]["id"])
    settle(u)
    assert float(u.p.get_by_role("separator", name="Width of the settings").get_attribute("aria-valuenow")) == wide and u.b("Show part list").is_visible()
    print("Workspace:", json.dumps(report), "px wide figure; actions and figure inside both windows; sides fold, resize and are remembered", flush=True)


def preview(u, fixture):
    """While a drawing is slow, only one is open and the newest edit wins. A refused drawing keeps the edit."""
    three_axes(u)
    asked, held = [], []

    def slow(route):
        asked.append(json.loads(route.request.post_data)["panels"][0]["snapshot"]["traces"][0]["label"])
        held.append(route)
    u.p.route("**/studio-preview", slow)
    label, before = u.f("Curve label"), u.p.locator(".fs-canvas img").get_attribute("src")
    for i in range(12):
        label.fill(f"edit {i}")
        u.p.wait_for_timeout(500 if i % 4 == 3 else 60)  # typing in bursts, with pauses longer than the waiting time
    assert len(held) == 1 and asked == ["edit 3"], asked  # later edits wait behind the one open drawing
    assert u.b("Export figure").is_disabled() and u.p.locator(".fs-canvas img").get_attribute("src") == before
    held.pop(0).continue_()
    u.p.wait_for_timeout(1500)
    assert len(held) == 1 and asked[-1] == "edit 11" and len(asked) == 2, asked
    assert u.b("Export figure").is_disabled()  # the outdated picture is not taken for the current one
    held.pop(0).continue_()
    u.p.unroute("**/studio-preview")
    settle(u)
    assert u.design()["design"]["panels"][0]["snapshot"]["traces"][0]["label"] == "edit 11"
    assert "edit 11" in u.export("preview", "svg").read_text()
    # A state that cannot be drawn keeps the last picture and the draft.
    u.part("Edit Left Y axis")
    panel(u).get_by_label("Left Y range").select_option("manual")
    settle(u)
    low = panel(u).get_by_label("Left Y minimum (Pa)")
    good = low.input_value()
    low.fill("9e12")
    u.p.locator(".fs-preview [role=alert]").wait_for()
    assert u.p.locator(".fs-canvas img").count() and u.b("Export figure").is_disabled() and u.b("Copy figure").is_disabled() and low.input_value() == "9e12"
    low.fill(good)
    settle(u)
    assert u.b("Export figure").is_enabled()
    print(f"Preview: 12 edits asked for {len(asked)} drawings, the newest is shown and exported; an invalid limit keeps picture and draft", flush=True)


def drafts(u, fixture):
    """Navigation, reload and other windows never lose an unsaved figure. Ctrl+S saves."""
    three_axes(u)
    u.f("Figure name").fill("Unsaved work")
    u.f("Curve color").fill("#cc0000")
    settle(u)
    kept = u.draft()
    u.b("Quick Analysis").click()
    u.b("Figure Studio").first.click()
    assert u.draft() == kept
    u.accept = True
    u.p.wait_for_timeout(600)
    reload(u)
    u.b("Figure Studio").first.click()
    settle(u)
    assert u.draft() == kept, "the reload changed the draft"
    u.p.get_by_text("Your unsaved figure is open again").wait_for()
    # An edit right before the reload counts as well.
    u.f("Curve color").fill("#0000cc")
    reload(u)
    u.b("Figure Studio").first.click()
    settle(u)
    assert u.design()["design"]["panels"][0]["snapshot"]["traces"][0]["color"] == "#0000cc"
    # Ctrl+S from a field saves. A change after saving is recovered as a change of that figure.
    u.f("Curve label").focus()
    with u.p.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/api/figure-compositions")) as reply:
        u.p.keyboard.press("Control+s")
    record = reply.value.json()
    u.p.locator(".fs-status").filter(has_text=record["id"][:8]).wait_for()
    assert record["name"] == "Unsaved work" and record["design"] == u.design()["design"]
    u.f("Line width").fill("3")
    settle(u)
    changed = u.draft()
    u.p.wait_for_timeout(600)
    reload(u)
    u.b("Figure Studio").first.click()
    settle(u)
    assert u.draft() == changed and u.b("Save changes").is_enabled()
    with u.p.expect_response(lambda r: r.url.endswith("/versions") and r.request.method == "POST") as reply:
        u.p.keyboard.press("Control+s")
    second = reply.value.json()
    assert second["version"] == 2 and second["design"] == changed[1]
    first = json.loads(fs02.urlopen(u.base + "/api/figure-compositions/" + record["id"]).read())
    assert first["design"] == record["design"], "the first version changed"
    # Nothing unsaved is left, so a reload starts on the start page.
    u.p.wait_for_timeout(600)
    reload(u)
    u.b("Figure Studio").first.click()
    u.p.get_by_role("region", name="Start a figure").wait_for()
    # A figure left in another window is offered here and opened only when asked.
    u.f("Open a saved figure").select_option(second["id"])
    settle(u)
    u.f("Curve color").fill("#118811")
    u.p.wait_for_timeout(700)
    with u.p.context.expect_page() as opened:
        u.p.evaluate("open(location.origin,'_blank','noopener')")
    other = opened.value
    other.get_by_role("button", name="Figure Studio", exact=True).first.click()
    other.get_by_text("Unsaved figures from other windows").wait_for()
    other.locator(".fs-drafts").get_by_role("button", name="Open", exact=True).click()
    other.get_by_label("Curve color", exact=True).wait_for()
    assert other.get_by_label("Curve color", exact=True).input_value() == "#118811"
    other.close()
    print("Drafts: kept over navigation and reload, recovered with their saved record, offered to another window; Ctrl+S adds a version", flush=True)


def axes(u, fixture):
    """Axes are proposed from the units and used only when a person agrees. Size and type carry over, scales and limits do not."""
    watch(u)
    imported(u)
    pick(u, "Y column 1", "Modulus")
    sides = lambda n: [u.f(f"Y axis {i}").input_value() for i in range(1, n + 1)]
    u.b("+ Add curve").click()
    pick(u, "Y column 2", "Loss factor")
    group = u.p.get_by_role("group", name="Proposed axes")
    group.wait_for()
    assert "Left Y: Modulus (Pa)" in group.inner_text() and "Right Y: Loss factor (no unit, 1)" in group.inner_text(), group.inner_text()
    assert sides(2) == ["y1", "y1"] and u.b("Open in Figure Studio").is_disabled(), "different units were mixed or moved without a decision"
    u.p.screenshot(path=fs02.OUT / "axes-proposed.png")
    # The person's own choice instead of the proposal.
    u.f("Y axis 2").select_option("y3")
    assert not group.count()
    drawn(u)
    u.f("Y axis 2").select_option("y1")
    u.b("Use these axes").click()
    assert sides(2) == ["y1", "y2"]
    # The same unit shares an axis.
    u.b("+ Add curve").click()
    pick(u, "Y column 3", "SD")  # a new curve starts on the axis of the last one
    u.b("Use these axes").click()
    drawn(u)
    assert sides(3) == ["y1", "y2", "y1"] and not group.count()
    u.b("Open in Figure Studio").click()
    settle(u)
    plain = u.design()["design"]["style"]
    u.f("Width (mm)").fill("90")
    u.fold("Typography and reusable style")
    u.p.get_by_label("Axis labels (pt)", exact=True).fill("8")
    u.part("Edit Left Y axis")
    panel(u).get_by_label("Left Y scale").select_option("log")
    settle(u)
    styled = u.design()["design"]
    assert styled["panels"][0]["snapshot"]["axes"]["y1"]["scale"] == "log"
    u.back()
    u.b("Plot columns").click()
    u.b("Open in Figure Studio").click()
    u.b("Start new figure").click()
    u.ask().get_by_role("button", name="Discard changes").click()
    settle(u)
    again = u.design()["design"]
    assert again["style"]["pub_w"] == 9 and again["style"]["pub_rel_lbl_sz"] == 8
    assert again["panels"][0]["snapshot"]["axes"]["y1"]["scale"] == "linear", "a scientific setting was carried over"
    assert {k: v for k, v in again["style"].items() if k not in ("pub_w", "pub_rel_lbl_sz")} == {k: v for k, v in plain.items() if k not in ("pub_w", "pub_rel_lbl_sz")}
    u.part("Page and style")
    u.b("Use the standard look").click()
    settle(u)
    assert u.design()["design"]["style"] == plain
    print("Axes: proposed from units, never applied or mixed without a person; only size and type carry over", flush=True)


def copy(u, fixture):
    """The copied picture has the pixels of the PNG export. Warnings and a provenance record come with it."""
    u.p.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=u.base)
    three_axes(u)
    u.part("Edit Left Y axis")
    panel(u).get_by_label("Left Y range").select_option("manual")
    settle(u)
    panel(u).get_by_label("Left Y maximum (Pa)").fill("1e9")
    settle(u)
    assert any("outside" in n for n in u.notices()), u.notices()
    u.b("Copy figure").click()
    line = u.p.locator(".fs-status").filter(has_text="Copied as PNG")
    line.wait_for()
    assert "warning(s)" in line.inner_text() and "carries no source information" in line.inner_text(), line.inner_text()
    data = u.p.evaluate("""async()=>{const [i]=await navigator.clipboard.read(),b=await (await i.getType('image/png')).arrayBuffer();
        let s='';for(const v of new Uint8Array(b))s+=String.fromCharCode(v);return btoa(s)}""")
    import base64
    copied, file = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB"), Image.open(u.export("copy", "png")).convert("RGB")
    assert copied.size == file.size and ImageChops.difference(copied, file).getbbox() is None
    u.b("Copy figure").click()
    line.wait_for()
    with u.p.expect_download() as d:
        u.b("Download its provenance record").click()
    r = json.loads(Path(d.value.path()).read_text())
    assert r["artwork"]["format"] == "png" and any("outside" in w for w in r["warnings"]) and r["provenance"]["panels"][0]["sources"]
    # A refused clipboard is said, and the figure stays as it is.
    before = u.design()["design"]
    u.p.evaluate("()=>{navigator.clipboard.write=()=>Promise.reject(new DOMException('no','NotAllowedError'))}")
    u.b("Copy figure").click()
    u.p.get_by_role("alert").filter(has_text="Copying was refused").wait_for()
    assert u.design()["design"] == before
    print(f"Copy: {copied.size[0]} × {copied.size[1]} px equal to the PNG export, warnings and record available, refusal shown", flush=True)


def calculated(u, fixture):
    """A figure from saved analyses in the same workspace. An unsaved one is recovered as well."""
    u.p.set_viewport_size(SMALL)
    watch(u)
    studio(u)
    u.p.screenshot(path=fs02.OUT / "calculated-1-sources.png")
    for p in range(2):
        rows = u.p.locator(".composer-panel").nth(p).locator(".composer-source label").filter(has_text="Material A")
        for i in range(rows.count()):
            rows.nth(i).locator("input").check()
    u.b("Preview composition").click()
    rest(u)
    a = u.geometry[0]
    press(u, *lonely(a, 2))
    assert selected(u) == "Edit curve 3", selected(u)
    u.f("Curve color").fill("#aa0000")
    rest(u)
    assert not outside(u, u.p.locator(".fs-canvas"), u.b("Save new figure project"), u.b("Undo"), u.p.locator(".fs-foot"))
    u.p.screenshot(path=fs02.OUT / "calculated-2-figure.png")
    u.f("Figure project name").fill("Relaxation")
    u.accept = True
    u.p.wait_for_timeout(700)
    reload(u)
    u.b("Figure Studio").first.click()
    u.p.get_by_text("Your unsaved figure is open again").wait_for()
    rest(u)
    record = u.saving(u.b("Save new figure project"))
    assert record["name"] == "Relaxation" and record["design"]["panels"][0]["curve_styles"]["items"][0]["color"] == "#aa0000"
    u.view("Saved version")
    u.p.get_by_alt_text("Saved multi-panel figure").wait_for()
    # Opened again after a reload: the figure is drawn at once.
    u.p.wait_for_timeout(600)
    reload(u)
    u.b("Figure Studio").first.click()
    u.f("Open a saved figure").select_option(record["id"])
    u.p.get_by_alt_text("Rendered multi-panel figure preview").wait_for()
    rest(u)
    assert json.loads(fs02.urlopen(u.base + "/api/figure-compositions/" + record["id"]).read())["design"] == record["design"]
    print("Calculated figure: picked, edited, recovered after a reload, saved, reopened with its drawing", flush=True)


PARTS = {"select": (select, 5173), "panes": (panes, 8000), "preview": (preview, 5173), "drafts": (drafts, 8000), "axes": (axes, 5173),
         "copy": (copy, 8000), "calculated": (calculated, 5173)}
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        if sys.argv[1] == "calculated":
            fs02.seed = seed_fits
        fs02.run(sys.argv[1])
    else:
        for name in PARTS:  # each part has its own origin and process
            subprocess.run([sys.executable, __file__, name], check=True)
