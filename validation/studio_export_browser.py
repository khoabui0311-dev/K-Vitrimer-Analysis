"""Exports and saving from the Figure tab of the DMA & Tensile Studio: they hold the ticks and settings on the screen, or nothing.

    OUT=shots python validation/studio_export_browser.py [quick|late|empty|reset|save|kinds|project|recover|order|unsaved|gone|late_project|store|two_pages]

Synthetic data in a temporary library. Replies are held and released by the test. Without an argument all parts run.
"""
import csv
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.studio_transfer_browser import ALL, Figure, Held  # noqa: E402

KINDS = ["SVG", "PDF", "TIFF", "PNG", "Data CSV"]
CHANGE = "(i, v) => { i.value = v; i.dispatchEvent(new Event('change')); }"


class Export(Figure):
    def __init__(self, u, *where):
        super().__init__(u, *where)
        self.files, self.exports = [], Held(self.p, "figure/export")
        self.p.on("download", lambda d: self.files.append(d))

    def button(self, kind): return self.s.locator(".export-row").get_by_role("button", name=kind, exact=True)
    def press(self, kind): self.button(kind).evaluate("b => b.click()")  # reaches the page also when a person's click would not
    def height(self, value): self.s.get_by_label("Height (mm)").evaluate(CHANGE, value)
    def load(self, path):
        """Open a project. The next preview can replace the message "Opened" at once, so the reply is awaited."""
        with self.p.expect_response(lambda r: r.url.endswith("/mechanical-studio/api/project") and r.request.method == "POST") as reply:
            self.s.locator("#openFile").set_input_files(path)
        assert reply.value.ok and all(x["data_identical"] for x in reply.value.json()["report"])
        self.p.wait_for_timeout(300)

    def say(self, text): self.s.locator("#status").filter(has_text=text).wait_for()

    def release(self):
        self.preview.on = False
        while self.preview.waiting:
            self.preview.release()
        self.settle()

    def file(self, kind):
        with self.p.expect_download() as d:
            self.button(kind).click()
        return Path(d.value.path())

    def specimens(self):
        """The specimens in the exported numbers."""
        text = self.file("Data CSV").read_text("utf-8-sig")
        return [n for n in ALL if any(n in cell for line in csv.reader(text.splitlines()) for cell in line)]

    def project(self):
        with self.p.expect_download() as d:
            self.s.locator("#saveBtn").click()
        path = fs02.OUT / "export-project.vdma"
        d.value.save_as(path)
        return path, json.loads(path.read_text("utf-8"))


def quick(u, fixture):
    """Every format waits for the preview of the current ticks, and then holds exactly these."""
    f = Export(u)
    assert f.specimens() == ALL
    f.preview.on, f.exports.seen = True, []
    f.tick("Blend B-1")
    for kind in KINDS:
        f.press(kind)
    f.p.wait_for_timeout(500)
    assert not f.exports.seen, ("exported before its preview", [len(r["samples"]) for r in f.exports.seen])
    assert all(f.button(k).is_disabled() for k in KINDS)
    f.s.get_by_text("Waiting for the preview of this selection").wait_for()
    f.p.screenshot(path=fs02.OUT / "export-waits.png")
    f.release()
    left = [n for n in ALL if n != "Blend B-1"]
    assert f.specimens() == left
    for kind in KINDS:
        assert f.file(kind).stat().st_size > 1000
    assert {len(r["samples"]) for r in f.exports.seen} == {5}
    print("Quick: five formats wait for the current ticks", flush=True)


def late(u, fixture):
    """The ticks change while a file is made: the old file is refused aloud."""
    f = Export(u)
    f.exports.on = True
    f.button("PNG").click()
    f.hold(f.exports, 1)
    f.tick("Film A-1")
    f.exports.on = False
    f.exports.release()
    f.settle()
    f.s.locator("#sendNote").filter(has_text="changed while it was being exported. No file was saved").wait_for()
    assert "No file was saved" in f.s.locator("#status").inner_text(), "the reason is out of sight"
    f.p.screenshot(path=fs02.OUT / "export-refused.png")
    assert not f.files
    assert f.specimens() == ALL[1:]
    print("Late: a file of earlier ticks is never saved", flush=True)


def empty(u, fixture):
    """Nothing ticked: the preview shows all specimens, which nobody selected."""
    f = Export(u)
    f.tick(*ALL)
    f.settle()
    f.press("PNG")
    f.p.wait_for_timeout(400)
    assert not f.exports.seen and f.button("PNG").is_disabled(), "exported without a selection"
    f.s.get_by_text("Tick at least one to send or export").wait_for()
    f.tick("Blend B-2")
    f.settle()
    assert f.specimens() == ["Blend B-2"]
    print("Empty: no selection cannot be exported", flush=True)


def reset(u, fixture):
    """Settings follow the same rule as ticks."""
    f = Export(u)
    f.height("80")
    f.settle()
    f.s.locator("#advanced summary").click()
    f.preview.on = True
    f.s.get_by_role("button", name="Reset to defaults").evaluate("b => b.click()")
    f.press("SVG")
    f.p.wait_for_timeout(400)
    assert not f.exports.seen, ("exported with old settings", f.exports.seen[0]["format"]["height_mm"])
    f.release()
    f.file("SVG")
    assert f.exports.seen[-1]["format"]["height_mm"] == 62
    print("Reset: the file has the settings on the screen", flush=True)


def save(u, fixture):
    """A project saved right after a change holds it, and opens with it."""
    f = Export(u)
    f.height("80")
    f.tick("Film A-1")
    path, saved = f.project()
    figure = saved["tensile"]["figure"]
    assert len(figure["samples"]) == 5 and figure["format"]["height_mm"] == 80, (figure["samples"], figure["format"]["height_mm"])
    f.tick("Film A-2")
    f.settle()
    f.load(str(path))
    f.settle()
    assert f.ticked() == ALL[1:] and f.specimens() == ALL[1:]
    print("Save: the newest ticks and settings are in the file", flush=True)


def kinds(u, fixture):
    """The other kind of data is opened at once after a tick. Saving still keeps the tick."""
    f = Export(u)
    f.tick("Film A-3")
    f.s.get_by_role("group", name="Data kind").get_by_role("button").first.evaluate("b => b.click()")
    saved = f.project()[1]
    assert len(saved["tensile"]["figure"]["samples"]) == 5, saved["tensile"]["figure"]["samples"]
    f.open("Tensile", "T1")
    assert f.specimens() == [n for n in ALL if n != "Film A-3"]
    print("Kinds: a tick made just before the other kind is opened is saved", flush=True)


def project(u, fixture):
    """While another project is being opened, the page still shows the old one: nothing may leave."""
    f = Export(u)
    f.tick("Film A-1", "Film A-2")
    f.settle()
    path, other = f.project()
    path.write_text(json.dumps({**other, "name": "Other project"}), "utf-8")
    f.p.wait_for_timeout(300)
    f.files.clear()
    f.exports.seen, held = [], []
    f.p.route("**/mechanical-studio/api/project", lambda r: held.append((r, r.fetch())) if r.request.method == "POST" else r.continue_())
    f.s.locator("#openFile").set_input_files(str(path))
    for _ in range(100):
        if held:
            break
        f.p.wait_for_timeout(50)
    f.send.evaluate("b => b.click()")
    f.press("PNG")
    f.p.wait_for_timeout(600)
    assert not f.transfer.seen and not f.exports.seen and not f.arrived(), "left while the project was being replaced"
    f.s.get_by_text("Waiting for the changed project").wait_for()
    held[0][0].fulfill(response=held[0][1])
    f.p.wait_for_timeout(600)                 # "Opened" can be replaced by the next preview at once
    f.settle()
    assert f.ticked() == ALL[2:] and f.specimens() == ALL[2:]
    f.send.click()
    f.check_figure(ALL[2:])
    print("Project: nothing leaves between two projects", flush=True)


def recover(u, fixture):
    """A failed preview or a refused change does not close Send and Export for good."""
    f = Export(u)
    f.p.unroute("**/mechanical-studio/api/figure/preview")
    f.p.route("**/mechanical-studio/api/figure/preview", lambda r: r.fulfill(status=400, json={"error": "Synthetic failure"}), times=1)
    f.tick("Film A-1")
    f.say("Synthetic failure")
    assert f.send.is_disabled() and f.button("PNG").is_disabled()
    f.height("80")
    f.settle()
    f.p.route("**/mechanical-studio/api/tensile/groups", lambda r: r.fulfill(status=400, json={"error": "Refused change"}), times=1)
    f.s.get_by_label("Calculate mean ± SD").evaluate("i => i.click()")
    f.say("Refused change")
    assert f.specimens() == ALL[1:]
    f.send.click()
    f.check_figure(ALL[1:])
    print("Recover: both work again after a failure", flush=True)


def unsaved(u, fixture):
    """The server refuses the previews of the last change. The file is saved, and the message says what it does not hold."""
    f = Export(u)
    f.p.unroute("**/mechanical-studio/api/figure/preview")
    refuse = lambda r: r.fulfill(status=503, json={"error": "Synthetic failure"})  # noqa: E731
    f.p.route("**/mechanical-studio/api/figure/preview", refuse)
    f.tick("Film A-1")
    f.say("Synthetic failure")
    samples = f.project()[1]["tensile"]["figure"]["samples"]
    f.say("WITHOUT your last figure change")
    said = f.s.locator("#status")
    assert samples is None or len(samples) == 6
    assert "earlier ticks." in said.inner_text() and "Project saved" not in said.inner_text() and "error" in said.get_attribute("class")
    f.p.screenshot(path=fs02.OUT / "save-without-change.png")
    f.height("80")
    f.say("Synthetic failure")
    with f.p.expect_download() as d:
        f.s.locator("button", has_text="Save format…").evaluate("b => b.click()")
    assert json.loads(Path(d.value.path()).read_text("utf-8"))["format"]["height_mm"] != 80
    f.say("earlier settings.")
    f.p.unroute("**/mechanical-studio/api/figure/preview", refuse)
    # The server works again: saving stores the ticks, the refused height is no longer on the screen and is still named.
    assert len(f.project()[1]["tensile"]["figure"]["samples"]) == 5
    f.say("earlier settings.")
    f.height("80")
    f.settle()
    figure = f.project()[1]["tensile"]["figure"]
    assert len(figure["samples"]) == 5 and figure["format"]["height_mm"] == 80
    f.say("Project saved as")
    assert "error" not in (said.get_attribute("class") or "")
    print("Unsaved: a file without the last change is never called saved without saying so", flush=True)


def order(u, fixture):
    """The server gets the newest ticks first and older ones last. Saving, and a change of the data, keep the newest."""
    f = Export(u)
    f.preview.on = True
    f.tick("Film A-1")
    f.hold(f.preview, 1)
    f.tick("Film A-2")
    f.hold(f.preview, 2)
    f.preview.release(1)
    f.p.wait_for_timeout(700)
    f.preview.on = False
    f.preview.release()
    f.settle()
    assert f.ticked() == ALL[2:]
    saved = f.project()[1]["tensile"]["figure"]["samples"]
    assert len(saved) == 4, ("older ticks were saved", saved)
    f.exports.on = f.preview.on = True  # a slow file of earlier ticks reaches the server last
    f.press("PNG")
    f.hold(f.exports, 1)
    f.tick("Blend B-1")
    f.hold(f.preview, 1)
    f.preview.on = f.exports.on = False
    f.preview.release()
    f.settle()
    f.s.locator("#saveBtn").evaluate("b => b.click()")
    f.p.wait_for_timeout(500)
    assert not [d for d in f.files if d.suggested_filename.endswith(".vdma")][1:], "saved before the earlier request had ended"
    with f.p.expect_download() as d:
        f.exports.release()
    saved = json.loads(Path(d.value.path()).read_text("utf-8"))["tensile"]["figure"]["samples"]
    assert len(saved) == 3, ("older ticks were saved", saved)
    f.s.get_by_label("Calculate mean ± SD").evaluate("i => i.click()")
    f.settle()
    assert f.ticked() == ["Film A-3", "Blend B-2", "Blend B-3"], f.ticked()
    print("Order: requests that arrive late never bring older ticks back", flush=True)


def gone(u, fixture):
    """A ticked specimen is removed after overlapping requests, and ticks change while the project is being saved."""
    f = Export(u)
    f.preview.on = True
    f.tick("Film A-2")
    f.hold(f.preview, 1)
    f.tick("Film A-3")
    f.hold(f.preview, 2)
    f.preview.release(1)
    f.p.wait_for_timeout(700)
    f.preview.on = False
    f.preview.release()
    f.settle()
    f.s.get_by_role("tab", name="Data table", exact=True).click()
    f.s.get_by_role("button", name="Remove specimen").click()
    f.s.get_by_role("button", name="Remove", exact=True).click()
    f.say("Sample removed")
    f.open("Tensile", "T1")
    assert f.ticked() == ALL[3:], f.ticked()
    assert len(f.project()[1]["tensile"]["figure"]["samples"]) == 3
    f.say("Project saved as")
    held = []
    f.p.route("**/mechanical-studio/api/project", lambda r: held.append((r, r.fetch())))  # the server has answered, the page waits
    f.s.locator("#saveBtn").evaluate("b => b.click()")
    for _ in range(100):
        if held:
            break
        f.p.wait_for_timeout(50)
    f.tick("Blend B-1")
    with f.p.expect_download() as d:
        held[0][0].fulfill(response=held[0][1])
    assert len(json.loads(Path(d.value.path()).read_text("utf-8"))["tensile"]["figure"]["samples"]) == 3
    f.say("WITHOUT your last figure change")
    f.p.unroute("**/mechanical-studio/api/project")
    f.tick("Blend B-2", "Blend B-3")
    f.p.wait_for_timeout(900)
    path, saved = f.project()
    assert saved["tensile"]["figure"]["samples"] == []
    f.load(str(path))
    f.p.wait_for_timeout(900)
    assert f.ticked() == [] and f.button("PNG").is_disabled(), f.ticked()
    # A stored hash that does not fit is told until it is closed, not only in the status line.
    other = json.loads(path.read_text("utf-8"))
    other["tensile"]["samples"][0]["data_sha256"] = "0" * 64
    (fs02.OUT / "differs.vdma").write_text(json.dumps(other), "utf-8")
    f.s.locator("#openFile").set_input_files(str(fs02.OUT / "differs.vdma"))
    f.p.wait_for_timeout(1500)
    f.s.get_by_role("dialog").filter(has_text=other["tensile"]["samples"][0]["sample_id"]).filter(has_text="Data differ from the saved project").wait_for()
    print("Gone: removed specimens, late ticks and no ticks are never saved or opened as something else", flush=True)


def late_project(u, fixture):
    """Preview, export and format requests of project 1 reach the server after project 2 was opened. They are refused."""
    f = Export(u)
    f.tick("Film A-1", "Film A-2")
    f.settle()
    path, wanted = f.project()
    assert len(wanted["tensile"]["figure"]["samples"]) == 4
    f.tick("Film A-1")
    f.settle()
    f.exports.on = True
    f.press("PNG")
    f.hold(f.exports, 1)
    f.preview.on = True
    f.tick("Blend B-1")
    f.hold(f.preview, 1)
    f.preview.on = f.exports.on = False
    f.s.get_by_role("tab", name="DMA ramp", exact=True).click()
    f.p.wait_for_timeout(300)
    f.load(str(path))
    f.p.wait_for_timeout(900)
    refused = []
    f.p.on("response", lambda r: refused.append(r.status) if r.status == 409 else None)
    count = len(f.files)
    f.preview.release()
    f.exports.release()
    f.p.wait_for_timeout(1200)
    assert refused == [409, 409], refused
    assert len(f.files) == count, "an export of the closed project was saved"
    saved = f.project()[1]
    assert saved["tensile"]["figure"] == wanted["tensile"]["figure"], saved["tensile"]["figure"]["samples"]
    f.open("Tensile", "T1")
    assert f.ticked() == ALL[2:], f.ticked()
    print("Late project: requests of a closed project never reach the open one", flush=True)


def store(u, fixture):
    """Overlapping previews, and the second store that Save makes for them fails too: Save says so."""
    f = Export(u)
    f.preview.on = True
    f.tick("Film A-1")
    f.hold(f.preview, 1)
    f.tick("Film A-2")
    f.hold(f.preview, 2)
    f.preview.release(1)
    f.p.wait_for_timeout(700)
    f.preview.on = False
    f.preview.release()                       # the older ticks reach the server last
    f.p.unroute("**/mechanical-studio/api/figure/preview")
    f.p.route("**/mechanical-studio/api/figure/preview", lambda r: r.fulfill(status=503, json={"error": "busy"}))
    f.p.wait_for_timeout(300)
    saved = f.project()[1]["tensile"]["figure"]["samples"]
    if len(saved) == 4:
        raise AssertionError("the forced order did not happen")
    f.say("WITHOUT your last figure change")
    f.p.screenshot(path=fs02.OUT / "second-store-failed.png")
    f.p.unroute("**/mechanical-studio/api/figure/preview")
    f.p.wait_for_timeout(300)
    assert f.ticked() == ALL[2:]
    assert f.project()[1]["tensile"]["figure"]["samples"] == saved[-4:]
    f.say("Project saved as")
    print("Store: a failed second store is told, and the next Save is complete", flush=True)


def two_pages(u, fixture):
    """A second window opens another project. The first one can neither change nor save it."""
    f = Export(u)
    other = f.p.context.browser.new_context().new_page()
    other.goto(u.base + "/api/mechanical-studio/index.html")
    other.locator("#newBtn").click()
    other.get_by_role("button", name="New project").click()
    other.locator("#status").filter(has_text="project").first.wait_for()
    other.wait_for_timeout(500)
    count = len(f.files)
    f.s.locator("#saveBtn").click()
    f.say("belongs to another project")
    f.tick("Film A-1")
    f.p.wait_for_timeout(900)
    assert len(f.files) == count
    state = f.p.request.get(u.base + "/api/mechanical-studio/api/state").json()
    assert state["tensile"]["samples"] == [] and state["tensile"]["figure_samples"] is None
    f.p.screenshot(path=fs02.OUT / "other-project.png")
    print("Two pages: a page of a closed project is refused with the reason", flush=True)


PARTS = {"quick": quick, "late": late, "empty": empty, "reset": reset, "save": save, "kinds": kinds, "project": project, "recover": recover, "order": order, "unsaved": unsaved, "gone": gone, "late_project": late_project, "store": store,
         "two_pages": two_pages}
for part, work in PARTS.items():
    setattr(fs02, "export_" + part, work)
    fs02.PORTS["export_" + part] = 8000

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run("export_" + sys.argv[1])
    else:
        sys.exit(max(subprocess.call([sys.executable, __file__, part]) for part in PARTS))
