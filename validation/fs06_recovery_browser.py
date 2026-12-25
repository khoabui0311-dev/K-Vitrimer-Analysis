"""FS-06 regression probes: unsaved figures whose saved record answers late, fails or is gone, and the size of the figure.

    python -m validation.fs06_recovery_browser [late|slow|failed|missing|windows|calculated|canvas]

Replies of GET /api/figure-compositions/<id> are held back or replaced in the browser. The stored records are never touched.
All parts fail on 66cb89c. Synthetic data. Needs a built vitrifit2/web/dist.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.fs04_publication_browser import settle, watch  # noqa: E402
from validation.fs05_backlog_browser import seed_fits  # noqa: E402
from validation.fs05_studio_browser import rest, studio  # noqa: E402
from validation.fs06_workspace_browser import SMALL, ZOOMED, outside, reload, three_axes  # noqa: E402

RED, GREEN, BLUE = "#cc0000", "#118811", "#0000cc"
status = lambda u: u.p.locator(".fs-foot [role=status]").inner_text()
stored = lambda u, record: json.loads(fs02.urlopen(u.base + "/api/figure-compositions/" + record["id"]).read())
color = lambda u: u.design()["design"]["panels"][0]["snapshot"]["traces"][0]["color"]


class Record:
    """The reply to the read of one saved figure: held back, replaced or normal."""
    def __init__(self, u, record):
        self.held, self.asked, self.how = [], 0, "normal"
        u.p.route(re.compile("/api/figure-compositions/" + record["id"] + "$"), self.answer)

    def answer(self, route):
        self.asked += 1
        if self.how == "hold":
            self.held.append(route)
        elif self.how == "drop":
            route.abort()
        elif self.how == "normal":
            route.continue_()
        else:
            route.fulfill(status=self.how, content_type="application/json", body=json.dumps({"detail": "synthetic %d" % self.how}))

    def release(self):
        self.how, held, self.held = "normal", self.held, []
        for route in held:
            route.continue_()


def two_figures(u):
    """Fig A and Fig B in the library, Fig B open."""
    three_axes(u)
    u.f("Figure name").fill("Fig A")
    a = u.save()
    u.f("Figure name").fill("Fig B")
    b = u.save()
    assert (a["name"], b["name"]) == ("Fig A", "Fig B")
    return a, b


def edited(u, record, value):
    """Open a saved figure and change it. Returns after the draft was kept."""
    choose(u, record)
    u.f("Curve color").fill(value)
    settle(u)
    u.p.wait_for_timeout(600)
    return u.draft()


def choose(u, record):
    """Open a saved figure from the start page or from the bar. An unsaved figure that cannot be saved now is kept for later."""
    start = u.p.get_by_label("Open a saved figure", exact=True)
    (start if start.count() else u.p.get_by_label("Reopen composition", exact=True)).select_option(record["id"])
    u.p.wait_for_timeout(200)
    if u.ask().count():
        assert not u.ask().get_by_role("button", name=re.compile("Save")).count(), "it can be saved without its record"
        u.ask().get_by_role("button", name="Keep for later").click()
    u.p.wait_for_function("n=>document.querySelector('.fs-name')?.value===n", arg=record["name"])
    settle(u)


def again(u):
    """Reload the window and open Figure Studio."""
    reload(u)
    u.p.get_by_role("button", name="Figure Studio", exact=True).first.click()
    u.p.wait_for_timeout(700)


def belongs(u, record):
    """The open figure is still the draft of this saved figure, although its record was not read."""
    text = status(u)
    assert record["name"] in text and record["id"][:8] in text and "Temporary" not in text, text
    assert not u.p.get_by_role("button", name=re.compile("^Save new figure")).count(), "a second, unrelated figure can be saved"
    asked = []
    heard = lambda r: r.method == "POST" and re.search("/figure-compositions(/[^/]+/versions)?$", r.url) and asked.append(r.url)
    u.p.on("request", heard)
    u.p.keyboard.press("Control+s")
    u.p.wait_for_timeout(400)
    u.p.remove_listener("request", heard)
    assert not asked, asked


def adds_version(u, record, draft):
    """Save changes adds version 2 of the same figure, with exactly the draft."""
    count = len(u.saved())
    with u.p.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/" + record["id"] + "/versions")) as reply:
        u.b("Save changes").click()
    second = reply.value.json()
    assert second["version"] == 2 and second["name"] == draft[0] and second["design"] == draft[1]
    assert len(u.saved()) == count and stored(u, record)["design"] == record["design"], "another figure or a changed first version"


def late(u, fixture):
    """A saved record that answers late never replaces the figure that was opened and edited meanwhile."""
    a, b = two_figures(u)
    left = edited(u, a, RED)
    reply = Record(u, a)
    reply.how = "hold"
    again(u)
    assert reply.held, "the record was not asked for"
    choose(u, b)
    u.f("Figure name").fill("Fig B edited")
    u.f("Curve color").fill(GREEN)
    settle(u)
    mine = u.draft()
    reply.release()
    u.p.wait_for_timeout(1200)
    assert u.draft() == mine, ("the late reply replaced the open figure", u.draft()[0])
    assert u.b("Undo").is_enabled() and b["id"][:8] in status(u)
    again(u)
    assert u.draft() == mine and b["id"][:8] in status(u)
    adds_version(u, b, mine)
    # The figure that was kept for later comes back with its changes and its saved figure.
    u.b("New figure").click()
    offered = u.p.locator(".fs-drafts")
    assert "Fig A" in offered.inner_text()
    offered.get_by_role("button", name="Open", exact=True).click()
    settle(u)
    assert u.draft() == left
    adds_version(u, a, left)
    print("Late record: the open figure keeps its edits; the earlier draft is kept for later and saved as version 2 of its own figure", flush=True)


def slow(u, fixture):
    """A figure opened before the kept drafts were even read is not replaced. The found draft is offered."""
    a, b = two_figures(u)
    left = edited(u, a, RED)
    u.p.add_init_script("""if(!sessionStorage.getItem('fast')){const get=IDBObjectStore.prototype.getAll;
      IDBObjectStore.prototype.getAll=function(){const r=get.call(this),f={};r.onsuccess=()=>setTimeout(()=>{f.result=r.result;f.onsuccess?.();},4000);return f;}}""")
    reply = Record(u, a)
    again(u)
    choose(u, b)
    u.f("Curve color").fill(GREEN)
    settle(u)
    mine = u.draft()
    u.p.wait_for_timeout(4500)
    assert u.draft() == mine and b["id"][:8] in status(u), "the found draft replaced the open figure"
    offer = u.p.locator(".fs-messages").get_by_role("button", name="Open it")
    assert "Fig A" in u.p.locator(".fs-messages").inner_text()
    offer.click()
    u.ask().get_by_role("button", name="Cancel").click()
    assert u.draft() == mine
    # Both survive another reload.
    u.p.wait_for_timeout(600)
    u.p.evaluate("sessionStorage.setItem('fast','1')")
    again(u)
    settle(u)
    assert u.draft() == mine
    u.b("New figure").click()
    u.ask().get_by_role("button", name="Discard changes").click()
    u.p.locator(".fs-drafts").get_by_role("button", name="Open", exact=True).click()
    settle(u)
    assert u.draft() == left and reply.asked
    print("Slow browser storage: the open figure stays, the found draft is offered and survives a reload", flush=True)


def failed(u, fixture):
    """A failed read keeps the draft, its name and its saved figure. Nothing is saved until the record was read again."""
    a, b = two_figures(u)
    left = edited(u, a, RED)
    reply = Record(u, a)
    for how in (503, "drop", 500):
        reply.how = how
        again(u)
        assert u.draft() == left
        belongs(u, a)
        u.p.get_by_role("button", name="Try again", exact=True).wait_for()
    u.p.screenshot(path=fs02.OUT / "record-not-read.png")
    # Editing, undo and export go on. A second failure changes nothing.
    u.f("Line width").fill("3")
    settle(u)
    changed = u.draft()
    u.p.get_by_role("button", name="Try again", exact=True).click()
    u.p.wait_for_timeout(400)
    belongs(u, a)
    assert u.draft() == changed and u.b("Export figure").is_enabled()
    u.b("Undo").click()
    settle(u)
    assert u.draft() == left
    u.b("Redo").click()
    settle(u)
    reply.how = "hold"
    u.p.get_by_role("button", name="Try again", exact=True).click()
    u.f("Line width").fill("2.5")  # an edit while the record is on its way
    settle(u)
    changed = u.draft()
    waiting = u.p.get_by_role("button", name="Save changes", exact=True).element_handle()
    reply.release()
    u.p.wait_for_function("()=>[...document.querySelectorAll('.fs-bar button')].some(b=>b.textContent==='Save changes'&&!b.disabled)")
    # The waiting button is the same one afterwards, so a press at that moment never saves an unrelated copy.
    assert waiting.evaluate("e=>e.isConnected&&e.textContent==='Save changes'"), "the waiting button became another one"
    assert u.draft() == changed and not u.p.get_by_role("button", name="Try again", exact=True).count()
    adds_version(u, a, changed)
    # Nothing unsaved is left.
    u.p.wait_for_timeout(600)
    again(u)
    u.p.get_by_role("region", name="Start a figure").wait_for()
    print("Failed reads (503, no connection, 500): the draft stays with its figure over three reloads; after Try again it becomes version 2", flush=True)


def missing(u, fixture):
    """A record that is really gone is said. The draft is detached only when a person asks for it."""
    a, b = two_figures(u)
    left = edited(u, a, RED)
    reply = Record(u, a)
    reply.how = 404
    for _ in range(2):
        again(u)
        assert u.draft() == left
        belongs(u, a)
        u.p.get_by_role("button", name="Keep as a new figure", exact=True).wait_for()
        assert "no longer" in u.p.locator(".fs-messages").inner_text()
    u.p.screenshot(path=fs02.OUT / "record-missing.png")
    count = len(u.saved())
    u.p.get_by_role("button", name="Keep as a new figure", exact=True).click()
    assert "Temporary figure" in status(u) and u.draft() == left and len(u.saved()) == count
    new = u.saving(u.b("Save new figure"))
    assert new["id"] != a["id"] and new["version"] == 1 and new["design"] == left[1]
    assert stored(u, a)["design"] == a["design"]
    print("Missing record: said over two reloads, detached only on request, then saved as an independent figure", flush=True)


def windows(u, fixture):
    """The same for a figure that was left in another window."""
    a, b = two_figures(u)
    left = edited(u, a, RED)
    with u.p.context.expect_page() as opened:
        u.p.evaluate("open(location.origin,'_blank','noopener')")
    second = opened.value
    v = fs02.Studio(second, u.base)
    v.open, v.geometry, v.checks = set(), [], []
    reply = Record(v, a)
    reply.how = "hold"
    v.b("Figure Studio").first.click()
    offered = second.locator(".fs-drafts")
    offered.get_by_role("button", name="Open", exact=True).click()
    second.wait_for_timeout(300)
    # Another figure is opened and edited before the reply.
    choose(v, b)
    v.f("Curve color").fill(GREEN)
    settle(v)
    mine = v.draft()
    reply.release()
    second.wait_for_timeout(1000)
    assert v.draft() == mine and b["id"][:8] in status(v), "the late reply replaced the open figure"
    # Kept for later, opened again with a failing record, edited, and read again.
    v.b("New figure").click()
    v.ask().get_by_role("button", name="Discard changes").click()
    reply.how = 503
    offered.get_by_role("button", name="Open", exact=True).click()
    second.get_by_role("button", name="Try again", exact=True).wait_for()
    settle(v)
    assert v.draft() == left
    belongs(v, a)
    second.wait_for_timeout(600)
    again(v)  # the draft belongs to this window now
    second.get_by_role("button", name="Try again", exact=True).wait_for()
    belongs(v, a)
    reply.how = "normal"
    second.get_by_role("button", name="Try again", exact=True).click()
    second.get_by_role("button", name="Save changes", exact=True).wait_for()
    assert v.draft() == left
    adds_version(v, a, left)
    assert not v.errors, v.errors
    second.close()
    print("Other windows: late and failed records keep the open figure, the draft and its saved figure", flush=True)


def calculated(u, fixture):
    """The same for a figure from saved analyses. Focus view can be left from every view of it."""
    watch(u)
    studio(u)
    u.p.locator(".composer-panel").nth(1).get_by_role("button", name="Remove").click()
    u.p.locator(".composer-source label").filter(has_text="Material A").first.locator("input").check()
    u.b("Preview composition").click()
    rest(u)
    u.f("Figure project name").fill("Relaxation")
    record = u.saving(u.b("Save new figure project"))
    u.f("Curve color").fill(RED)
    rest(u)
    u.p.wait_for_timeout(600)
    reply = Record(u, record)
    reply.how = 503
    again(u)
    u.p.get_by_text("Your unsaved figure is open again").wait_for()
    belongs(u, record)
    rest(u)
    assert u.f("Curve color").input_value() == RED
    reply.how = "normal"
    u.p.get_by_role("button", name="Try again", exact=True).click()
    with u.p.expect_response(lambda r: r.url.endswith("/" + record["id"] + "/versions")) as answer:
        u.b("Save changes").click()
    second = answer.value.json()
    assert second["version"] == 2 and second["design"]["panels"][0]["curve_styles"]["items"][0]["color"] == RED
    assert len(u.saved()) == 1 and stored(u, record)["design"] == record["design"]
    u.b("Focus figure").click()
    for view in ("Sources", "Saved version", "Figure"):
        u.view(view)
        assert u.b("Exit focus").is_visible(), view
    u.b("Exit focus").click()
    print("Calculated figure: a failed read keeps its saved figure; Try again and Save changes add version 2", flush=True)


def canvas(u, fixture):
    """The figure is large at 125 and 150 %, in the usual view and in focus view. Warnings are counted and all can be read."""
    three_axes(u)
    u.b("Save new figure").click()
    u.p.locator(".fs-status").filter(has_text="Research Library").first.wait_for()
    size = lambda: [round(u.p.locator(".fs-canvas img").bounding_box()[k]) for k in ("width", "height")]
    # Sizes of the same figure on 66cb89c, both sides open.
    earlier, report = json.loads((Path(__file__).parent / "fs06_canvas_66cb89c.json").read_text()), {}
    texts = lambda: u.p.locator("#fs-notes .fs-gap[role=status]").all_inner_texts()
    counter = u.p.locator(".fs-notes-toggle")
    full = None
    for name, window in (("1366", SMALL), ("1093", {"width": 1093, "height": 614}), ("911", ZOOMED)):
        u.p.set_viewport_size(window)
        settle(u)
        tools = [u.b(n) for n in ("Undo", "Copy figure", "Export figure", "Focus figure")] + [counter, u.p.locator(".fs-canvas")]
        assert not outside(u, *tools), (name, outside(u, *tools))
        if name == "1366":
            assert counter.get_attribute("aria-expanded") == "true"
            full = texts()
            assert full
        else:
            assert counter.get_attribute("aria-expanded") == "false" and not texts()
        assert str(len(full)) in counter.inner_text(), counter.inner_text()
        report[name] = {"open": size()}
        u.p.screenshot(path=fs02.OUT / f"canvas-{name}.png")
        # The keyboard opens the warnings, every one, and folds them again.
        if name != "1366":
            counter.focus()
            u.p.keyboard.press("Enter")
            assert texts() == full and size() == report[name]["open"], ("reading the warnings must not shrink the figure", size(), report[name])
            u.p.locator("#fs-notes .fs-gap").last.scroll_into_view_if_needed()
            assert not outside(u, u.b("Export figure"), u.p.locator(".fs-foot"), u.p.locator("#fs-notes"))
            u.p.screenshot(path=fs02.OUT / f"canvas-{name}-warnings.png")
            u.p.keyboard.press("Enter")
        before = u.draft()
        u.b("Focus figure").focus()
        u.p.keyboard.press("Enter")
        u.p.wait_for_timeout(200)
        report[name]["focus"] = size()
        u.p.screenshot(path=fs02.OUT / f"focus-{name}.png")
        exit_ = u.p.get_by_role("button", name="Exit focus", exact=True)
        assert not outside(u, exit_, counter, u.b("Export figure"), u.b("Save changes"), u.p.locator(".fs-canvas"))
        assert str(len(full)) in counter.inner_text() and not u.p.locator(".studio-topbar").is_visible()
        # A curve is still selected on the figure and edited by hand. Undo works.
        u.p.get_by_role("button", name="Show settings", exact=True).click()
        u.p.get_by_role("button", name="Show part list", exact=True).click()
        u.f("Line width").fill("4")
        settle(u)
        assert u.draft() != before and not outside(u, u.p.locator(".fs-canvas"))
        u.p.locator(".fs-artwork").click(position={"x": 3, "y": 3})
        u.p.keyboard.press("Control+z")
        settle(u)
        assert u.draft() == before, "focus view changed the figure"
        exit_.click()
        assert u.b("Hide settings").is_visible() and u.b("Hide part list").is_visible() and u.p.locator(".studio-topbar").is_visible()
        assert report[name]["open"][0] >= earlier[name][0], (name, report[name], earlier[name])
        if name != "1366":
            assert report[name]["open"][0] >= 1.15 * earlier[name][0] and report[name]["focus"][0] >= 1.6 * earlier[name][0], (name, report[name], earlier[name])
    print("Canvas:", json.dumps({"66cb89c": earlier, "now": report}), flush=True)


PARTS = {"late": (late, 5173), "slow": (slow, 8000), "failed": (failed, 5173), "missing": (missing, 8000), "windows": (windows, 5173), "canvas": (canvas, 8000), "calculated": (calculated, 5173)}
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
