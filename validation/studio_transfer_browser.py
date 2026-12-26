"""Send to Figure Studio from the Figure tab of the DMA & Tensile Studio: exactly the ticked specimens arrive.

    OUT=shots python validation/studio_transfer_browser.py [quick|toggles|settings|reply|repeat|empty|switch|refresh|leave|dma|protocol]

Synthetic data in a temporary library. Previews and transfers are held and released by the test, so that every
order of events is the same in each run. Without an argument the parts run one after the other.
"""
import json
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402

ALL = ["Film A-1", "Film A-2", "Film A-3", "Blend B-1", "Blend B-2", "Blend B-3"]


class Held:
    """Requests of one kind wait here while holding is on. Release them in any order."""
    def __init__(self, page, path):
        self.on, self.waiting, self.seen = False, [], []
        page.route("**/mechanical-studio/api/" + path, self.take)

    def take(self, route):
        self.seen.append(json.loads(route.request.post_data))
        if self.on:
            self.waiting.append(route)
        else:
            route.continue_()

    def release(self, index=0):
        self.waiting.pop(index).continue_()


class Figure:
    def __init__(self, u, kind="Tensile", template="T1"):
        self.u, self.p = u, u.p
        self.s = u.p.frame_locator('iframe[title="DMA and Tensile Studio"]')
        self.p.goto(u.base)
        u.b("DMA & Tensile").first.click()
        self.s.get_by_role("button", name="Load synthetic demo").click()
        self.s.locator("#topTag").wait_for()
        self.preview, self.transfer = Held(self.p, "figure/preview"), Held(self.p, "figure/transfer")
        self.open(kind, template)

    def open(self, kind, template):
        self.s.get_by_role("tab", name=kind, exact=True).click()
        self.s.get_by_role("tab", name="Figure", exact=True).click()
        self.s.locator(f"select:has(option[value='{template}'])").select_option(template)
        self.settle()

    def settle(self):
        """The preview of the last change is drawn."""
        self.p.wait_for_timeout(400)  # a change is drawn 250 ms later
        self.s.get_by_alt_text("Figure preview").wait_for()
        self.p.wait_for_timeout(700)

    @property
    def list(self): return self.s.locator(".drawer-section .checklist").first.locator("label")
    @property
    def send(self): return self.s.get_by_role("button", name="Send to Figure Studio")

    def ticked(self):
        return self.list.evaluate_all("l => l.filter(x => x.querySelector('input').checked).map(x => x.innerText.trim())")

    def tick(self, *names):
        """Clicks all named boxes in one task of the page: faster than any person."""
        self.list.evaluate_all("(l, names) => names.forEach(n => l.find(x => x.innerText.trim() === n).querySelector('input').click())", list(names))

    def hold(self, held, count):
        for _ in range(100):
            if len(held.waiting) >= count:
                return
            self.p.wait_for_timeout(50)
        raise AssertionError(f"{len(held.waiting)} of {count} requests arrived")

    def arrived(self):
        return bool(self.p.get_by_role("heading", level=1, name="Figure Composer").or_(self.u.f("Figure name")).count() and self.u.f("Figure name").is_visible())

    def check_figure(self, names, kind="Tensile"):
        """Labels, specimen ids, source hashes and every coordinate in Figure Studio are those of the ticked specimens."""
        self.u.f("Figure name").wait_for()
        self.u.ready()
        prefix = "tensile/" if kind == "Tensile" else ""
        state = json.loads(urlopen(self.u.base + "/api/mechanical-studio/api/state").read())
        state = state["tensile"] if prefix else state
        ids = {s["label"]: s["sample_id"] for s in state["samples"]}
        hashes = {s["label"]: s["data_sha256"] for s in state["samples"]}
        for panel in self.u.design()["design"]["panels"]:
            curves = [t for t in panel["snapshot"]["traces"] if t["role"] == "signal"]
            assert [t["label"] for t in curves] == names, ([t["label"] for t in curves], names)
            for t in curves:
                assert t["pin"]["specimen"] == ids[t["label"]] and t["pin"]["title"] == t["label"]
                trace = json.loads(urlopen(f"{self.u.base}/api/mechanical-studio/api/{prefix}trace/{ids[t['label']].replace(' ', '%20')}").read())
                x, y = ("strain", "stress_pa") if prefix else ("temperature_c", t["pin"]["column"])
                rows = [int(r.split("-")[-1]) for r in trace["row_ids"]]
                at = rows.index(t["rows"][0])
                assert t["x"] == trace[x][at:at + len(t["x"])] and t["y"] == trace[y][at:at + len(t["y"])], t["label"]
                assert t["pin"]["dataset_sha256"] == hashes[t["label"]]

    def back(self):
        self.u.b("← Back to source").click()
        self.s.get_by_alt_text("Figure preview").wait_for()


def quick(u, fixture):
    """Send pressed right after a box is unticked, while the new preview is late."""
    f = Figure(u)
    f.preview.on = True
    f.tick("Blend B-1")
    names = [n for n in ALL if n != "Blend B-1"]
    assert f.ticked() == names
    f.send.evaluate("b => b.click()")  # reaches the page also when a person's click would not
    f.p.wait_for_timeout(200)
    assert not f.transfer.seen, ("sent before its preview", f.transfer.seen[0]["samples"])
    f.hold(f.preview, 1)
    f.send.evaluate("b => b.click()")
    f.p.wait_for_timeout(500)
    assert not f.transfer.seen
    assert f.send.is_disabled()
    f.s.get_by_text("Waiting for the preview of this selection").wait_for()
    f.p.screenshot(path=fs02.OUT / "send-waits.png")
    f.preview.on = False
    f.preview.release()
    f.send.click()
    f.check_figure(names)
    print("Quick: Send waits for the preview of the current selection", flush=True)


def toggles(u, fixture):
    """Many quick ticks, with previews that return in the wrong order."""
    f = Figure(u)
    f.preview.on = True
    f.tick("Film A-1")
    f.hold(f.preview, 1)
    f.tick("Film A-2", "Blend B-1", "Film A-1", "Blend B-1", "Blend B-3")
    f.hold(f.preview, 2)
    f.tick("Blend B-1")
    f.hold(f.preview, 3)
    names = ["Film A-1", "Film A-3", "Blend B-2"]
    assert f.ticked() == names, f.ticked()
    f.preview.release(1)
    f.p.wait_for_timeout(600)
    assert f.send.is_disabled() and f.ticked() == names
    f.preview.release(0)
    f.p.wait_for_timeout(600)
    assert f.send.is_disabled() and f.ticked() == names
    f.preview.on = False
    f.preview.release(0)
    f.send.click()
    f.check_figure(names)
    print("Toggles: late and swapped previews never enable Send or change a tick", flush=True)


def settings(u, fixture):
    """Another setting changed before the preview keeps the tick."""
    f = Figure(u)
    f.preview.on = True
    f.tick("Film A-3")
    f.s.get_by_label("Height (mm)").evaluate("i => { i.value = '80'; i.dispatchEvent(new Event('change')); }")
    f.hold(f.preview, 1)
    f.preview.on = False
    f.preview.release()
    f.settle()
    names = [n for n in ALL if n != "Film A-3"]
    assert f.ticked() == names, ("the tick came back", f.ticked())
    assert f.s.get_by_label("Height (mm)").input_value() == "80"
    with f.p.expect_download() as d:
        f.s.locator("#saveBtn").click()
    d.value.save_as(fs02.OUT / "project.vdma")
    saved = json.loads((fs02.OUT / "project.vdma").read_text("utf-8"))["tensile"]["figure"]
    assert len(saved["samples"]) == 5 and saved["format"]["height_mm"] == 80
    with f.p.expect_response(lambda r: r.url.endswith("/mechanical-studio/api/project") and r.request.method == "POST") as opened:
        f.s.locator("#openFile").set_input_files(str(fs02.OUT / "project.vdma"))                 # "Opened" can be replaced by the next preview at once
    assert opened.value.ok
    f.p.wait_for_timeout(300)
    f.settle()
    assert f.ticked() == names
    f.send.click()
    f.check_figure(names)
    print("Settings: a tick survives another change, saving and opening", flush=True)


def reply(u, fixture):
    """The selection changes while the figure is being sent: the late reply is refused."""
    f = Figure(u)
    f.transfer.on = True
    f.send.click()
    f.hold(f.transfer, 1)
    f.tick("Film A-1")
    f.transfer.on = False
    f.transfer.release()
    f.s.locator("#status").filter(has_text="changed while it was being sent").wait_for()
    f.p.wait_for_timeout(400)
    assert not f.arrived() and f.ticked() == ALL[1:]
    f.p.screenshot(path=fs02.OUT / "stale-refused.png")
    f.settle()
    f.send.click()
    f.check_figure(ALL[1:])
    # A reply that holds other curves than the ticked ones is refused as well.
    f.back()
    f.p.unroute("**/mechanical-studio/api/figure/transfer")
    kept = []

    def without_one(route):
        body = route.fetch().json()
        kept.append(body["panels"][0]["traces"].pop(0)["label"])
        route.fulfill(json=body)
    f.p.route("**/mechanical-studio/api/figure/transfer", without_one)
    f.send.click()
    f.s.locator("#status").filter(has_text="do not match the selection").wait_for()
    assert kept and not f.arrived()
    print("Reply: a late or different reply is refused and nothing arrives", flush=True)


def repeat(u, fixture):
    """Pressed several times at once, one figure arrives. Sent again later, the new selection arrives."""
    f = Figure(u)
    f.transfer.on = True
    f.send.evaluate("b => { b.click(); b.click(); b.click(); }")
    f.hold(f.transfer, 1)
    f.p.wait_for_timeout(400)
    assert len(f.transfer.seen) == 1, len(f.transfer.seen)
    f.transfer.on = False
    f.transfer.release()
    f.check_figure(ALL)
    names = ALL
    for name in ("Film A-2", "Blend B-3"):
        f.back()
        f.tick(name)
        names = [n for n in names if n != name]
        f.send.click()
        u.b("Start new figure").click()
        f.check_figure(names)
    f.back()
    f.tick("Film A-2")
    f.send.click()
    u.b("Start new figure").click()
    f.check_figure(ALL[:-1])
    assert len(f.transfer.seen) == 4
    print("Repeat: one figure for each send, each with its own selection", flush=True)


def empty(u, fixture):
    """Nothing ticked: the preview falls back to all specimens, so nothing may be sent."""
    f = Figure(u)
    f.tick(*ALL)
    f.settle()
    f.send.evaluate("b => b.click()")
    f.p.wait_for_timeout(500)
    assert f.ticked() == [] and not f.transfer.seen, "sent without a selection"
    assert f.send.is_disabled()
    f.s.get_by_text("Tick at least one to send").wait_for()
    f.tick("Blend B-2")
    f.send.click()
    f.check_figure(["Blend B-2"])
    print("Empty: no selection cannot be sent", flush=True)


def switch(u, fixture):
    """Tensile and DMA change places while a preview is late. Each keeps its own selection."""
    f = Figure(u)
    f.preview.on = True
    f.tick("Film A-1")
    f.hold(f.preview, 1)
    f.s.get_by_role("group", name="Data kind").get_by_role("button").first.click()
    f.hold(f.preview, 2)
    dma = f.ticked()
    assert dma == ["Film A-1", "Film A-2", "Film A-3", "Blend B"], dma
    f.preview.on = False
    f.preview.release(0)
    f.p.wait_for_timeout(500)
    assert f.ticked() == dma and f.send.is_disabled()
    f.preview.release(0)
    f.settle()
    assert f.ticked() == dma
    f.open("Tensile", "T1")
    assert f.ticked() == ALL[1:]
    f.send.click()
    f.check_figure(ALL[1:])
    print("Switch: a late preview of one kind never touches the other", flush=True)


def refresh(u, fixture):
    """New data from the explorer arrives before the preview. The tick stays and the older preview is not sendable."""
    f = Figure(u)
    f.preview.on = True
    f.tick("Film A-1")
    f.s.get_by_label("Calculate mean ± SD").evaluate("i => i.click()")
    f.hold(f.preview, 1)
    f.p.wait_for_timeout(600)
    assert f.ticked() == ALL[1:], ("the tick came back", f.ticked())
    assert f.send.is_disabled()
    f.preview.on = False
    while f.preview.waiting:
        f.preview.release()
    f.send.click()
    f.check_figure(ALL[1:])
    print("Refresh: new data keeps the tick and needs a new preview", flush=True)


def leave(u, fixture):
    """Another tab is opened before the preview. The tick and the setting are there on return."""
    f = Figure(u)
    f.preview.on = True
    f.tick("Film A-1")
    f.s.get_by_label("Height (mm)").evaluate("i => { i.value = '80'; i.dispatchEvent(new Event('change')); }")
    f.s.get_by_role("tab", name="DMA ramp", exact=True).click()
    f.hold(f.preview, 1)
    f.preview.on = False
    f.preview.release()
    f.p.wait_for_timeout(700)
    f.s.get_by_role("tab", name="Tensile", exact=True).click()
    f.s.get_by_role("tab", name="Figure", exact=True).click()
    f.settle()
    assert f.ticked() == ALL[1:] and f.s.get_by_label("Height (mm)").input_value() == "80"
    f.send.click()
    f.check_figure(ALL[1:])
    print("Leave: a change made just before leaving the tab is kept", flush=True)


def dma(u, fixture):
    """The same for the two panels of a DMA comparison."""
    f = Figure(u, "DMA ramp", "F2")
    names = f.ticked()
    assert len(names) > 1
    f.preview.on = True
    f.tick(names[0])
    f.send.evaluate("b => b.click()")
    f.p.wait_for_timeout(200)
    assert not f.transfer.seen, ("sent before its preview", f.transfer.seen[0]["samples"])
    f.hold(f.preview, 1)
    f.send.evaluate("b => b.click()")
    f.p.wait_for_timeout(400)
    assert not f.transfer.seen
    f.preview.on = False
    f.preview.release()
    f.send.click()
    f.check_figure(names[1:], "DMA")
    print("DMA: both panels hold the ticked samples", flush=True)


def protocol(u, fixture):
    """A saved hold reaches Figure Studio with its gap, settings and warnings, and is exported. After its data are
    removed it can no longer be sent."""
    f = Figure(u)
    s, api = f.s, u.base + "/api/mechanical-studio/api/"
    s.get_by_role("tab", name="Protocols", exact=True).click()
    s.get_by_role("button", name="Load protocol demo").click()
    s.locator("#holdDataset option", has_text="Hold 150").first.wait_for(state="attached")
    state = json.loads(urlopen(api + "protocols/state").read())
    hold = state["datasets"][0]["dataset_id"]
    recipe = {"signal": "storage", "start": 0, "duration": 3600, "reference_time": 0, "method": "exact_row"}
    saved = f.p.request.post(api + "protocols/analysis", data={"kind": "hold", "name": "Hold at 150 °C",
                                                               "spec": {"dataset_id": hold, "recipe": recipe}}).json()
    aid = saved["analysis"]["id"]
    s.get_by_role("tab", name="Saved analyses").click()
    s.get_by_role("button", name=f"Open {aid}").click()
    s.get_by_role("button", name="Send to Figure Studio").click()
    s.locator("#status").filter(has_text="Choose which curves to send").wait_for()
    assert not f.arrived()
    s.locator("#protoSendQuantity").select_option("retention_percent")
    f.p.screenshot(path=fs02.OUT / "protocol-send.png")
    s.get_by_role("button", name="Send to Figure Studio").click()
    u.f("Figure name").wait_for()
    u.ready()
    [panel] = u.design()["design"]["panels"]
    [t] = panel["snapshot"]["traces"]
    known = [(x, y) for x, y in zip(t["x"], t["y"]) if y is not None]
    assert len(known) == len(t["x"]) - 1 and all(abs(y - 100 * (1 - 2e-5 * x)) < 1e-9 for x, y in known)
    assert t["pin"]["protocol_analysis_id"] == aid and t["pin"]["data_sha256"] == state["datasets"][0]["data_sha256"]
    f.p.screenshot(path=fs02.OUT / "protocol-figure.png")
    f.u.b("← Back to source").click()
    f.p.request.delete(api + f"protocols/dataset/{hold}".replace(" ", "%20").replace("°", "%C2%B0"))
    s.get_by_role("button", name="Send to Figure Studio").click()
    s.locator("#status").filter(has_text="was removed").wait_for()
    print("Protocol: a saved hold is sent with its record, a removed source is refused", flush=True)


PARTS = {"quick": quick, "toggles": toggles, "settings": settings, "reply": reply, "repeat": repeat, "empty": empty,
         "switch": switch, "refresh": refresh, "leave": leave, "dma": dma, "protocol": protocol}
for part, work in PARTS.items():
    setattr(fs02, "send_" + part, work)
    fs02.PORTS["send_" + part] = 8000

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run("send_" + sys.argv[1])
    else:
        sys.exit(max(subprocess.call([sys.executable, __file__, part]) for part in PARTS))
