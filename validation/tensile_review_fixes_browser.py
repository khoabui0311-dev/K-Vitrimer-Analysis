"""Findings F1–F5 of the independent Tensile review of 8aced33, step by step in Chromium. Synthetic data only.

    OUT=folder python -m validation.tensile_review_fixes_browser            # all parts, one after another
    OUT=folder python -m validation.tensile_review_fixes_browser toe        # one part

Needs vitrifit2/web/dist and port 8000 free. Each part writes what it saw to facts-<part>.json before it judges,
so the same script also shows a build that fails.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from playwright.sync_api import TimeoutError as Late, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
OUT = Path(os.environ.get("OUT", "tensile-review-shots"))
OPTIONS = {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0, "header_rows": 1}


def add(target, label, strain, stress_pa, **k):
    raw = ("strain,stress\n" + "\n".join(f"{a:.8g},{b:.8g}" for a, b in zip(strain * 100, stress_pa / 1e6))).encode()
    return target.add_sample(raw, filename=label + ".csv", label=label, mapping={"strain": 0, "stress": 1},
                             units={"strain": "%", "stress": "MPa"}, options=OPTIONS, geometry={}, **k)["sample_id"]


def two_crossings():
    """Demo with DMA and tensile data plus one curve that the offset line crosses twice. Crossing 2 is chosen."""
    from vitrifit_dma.workspace import Workspace
    ws = Workspace()
    ws.load_demo()
    e = np.linspace(0, .06, 121)
    sid = add(ws.tensile, "Amb", e, np.interp(e, [0, .005, .01, .02, .03, .04, .06], [0, 5.5e6, 10e6, 12e6, 29e6, 20e6, 21e6]))
    ws.tensile.set_recipe(sid, {"modulus": {"strain_low": 0, "strain_high": .009}, "break_row_id": None})
    ws.tensile.set_mechanics(sid, {"offset_yield": {"offset": .002, "choose": 1},
                                   "secant": {"strain_a": 0, "strain_b": .01, "reference": "origin"}})
    return ws


def unlike_cycles():
    """Identical cyclic curves with other settings, and one with another peak strain."""
    from vitrifit_dma.workspace import Workspace
    ws = Workspace()
    for name, matched, ref, peak in (("c1", .1, 0, .5), ("c2", .4, .3, .5), ("c3", .1, 0, 1.)):
        up, down = np.linspace(0, peak, 50), np.linspace(peak, .1 * peak, 50)[1:]
        sid = add(ws.tensile.cyclic, name, np.r_[up, down], np.r_[1e6 * up, 1e6 * peak * ((down - .1 * peak) / (.9 * peak)) ** 2], material="N")
        r = ws.tensile.cyclic.get(sid)["trace"]["row_ids"]
        ws.tensile.cyclic.set_recipe(sid, {"cycles": [{"start_row": r[0], "peak_row": r[49], "end_row": r[-1]}], "matched_strain": matched,
                                           "reference_stress": {"value": ref, "unit": "MPa"}})
    return ws


def toe_curve():
    from vitrifit_dma.workspace import Workspace
    ws, e = Workspace(), np.linspace(0, .04, 401)
    sid = add(ws.tensile, "Toe", e, np.where(e < .01, 5e6 * (e / .01) ** 2, np.where(e <= .02, 1e9 * (e - .005), 15e6 + 5e7 * (e - .02))))
    ws.tensile.set_recipe(sid, {"modulus": {"strain_low": .011, "strain_high": .019}, "break_row_id": None})
    ws.tensile.set_mechanics(sid, {"corrections": {"toe": True}, "offset_yield": {"offset": .002},
                                   "secant": {"strain_a": 0, "strain_b": .037, "reference": "origin"}})
    return ws


class Page:
    def __init__(self, page, tmp):
        self.p, self.tmp = page, Path(tmp)
        page.goto(BASE + "/", wait_until="networkidle")
        self.enter()

    def enter(self):
        self.p.get_by_role("button", name="DMA & Tensile", exact=True).click()
        self.f = self.p.frame_locator('iframe[title="DMA and Tensile Studio"]')
        self.f.locator("#newBtn").wait_for()
        self.p.wait_for_timeout(800)

    def open(self, ws):
        path = self.tmp / "project.vdma"
        path.write_text(json.dumps(ws.to_project()), encoding="utf-8")
        self.file(path)

    def file(self, path):
        self.f.locator("#openFile").set_input_files(str(path))
        self.p.wait_for_timeout(1500)
        return self.f.locator("#status").inner_text()

    def tab(self, name, section=None):
        self.f.get_by_role("tab", name=name, exact=True).click()
        if section:
            self.f.locator(f'[data-ext="{section}"]').click()
        self.p.wait_for_timeout(500)

    def api(self, path="state", body=None):
        frame = next(f for f in self.p.frames if "mechanical-studio" in f.url)
        return frame.evaluate("""([p,b])=>fetch('api/'+p,b?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}:{})
            .then(async r=>({status:r.status,body:await r.json().catch(()=>null)}))""", [path, body])

    def save(self, name):
        with self.p.expect_download() as d:
            self.f.locator("#saveBtn").click()
        path = self.tmp / name
        d.value.save_as(path)
        return path

    def download(self, button):
        """Text of the file, or None when the app refuses."""
        try:
            with self.p.expect_download(timeout=4000) as d:
                self.f.locator(button).click(timeout=2000)
            return Path(d.value.path()).read_text(encoding="utf-8-sig")
        except Late:
            return None

    def table(self, area):
        return self.f.locator(area).evaluate("e=>[...e.querySelectorAll('tbody tr')].map(r=>[...r.cells].map(c=>c.innerText))")

    def shot(self, name):
        self.p.screenshot(path=OUT / f"{name}.png", full_page=True)


def crossing(u):
    """F1: a chosen crossing, then an E window that leaves one crossing. Nothing else may stop working."""
    u.open(two_crossings())
    u.tab("Tensile")
    u.f.get_by_text("Amb", exact=True).first.click()
    u.p.wait_for_timeout(500)
    row = lambda: next((r for r in u.table("#mResults") if r[0] == "σy (offset)"), None)
    u.tab("Tensile methods", "methods")
    facts = {"yield with crossing 2": row()[1]}
    u.tab("Tensile")
    if not u.f.get_by_label("To (%)").count():
        u.f.locator("#settingsBtn").click()
    field = u.f.get_by_label("To (%)").first
    field.fill("0.4")
    field.press("Tab")
    u.p.wait_for_timeout(1200)
    facts["state after the window edit"] = u.api()["status"]
    u.p.reload(wait_until="networkidle")
    u.enter()
    body = u.api()["body"] or {}
    facts["DMA specimens after a reload"] = len(body.get("samples") or [])
    facts["tensile specimens after a reload"] = len((body.get("tensile") or {}).get("samples") or [])
    path = u.save("after-edit.vdma")
    facts["reopened"] = "Opened" in u.file(path)
    if facts["reopened"]:
        u.tab("DMA ramp")
        u.tab("Tensile")
        u.f.get_by_text("Amb", exact=True).first.click()
        u.p.wait_for_timeout(500)
        u.tab("Tensile methods", "methods")
        r = row()
        facts.update({"yield is withheld": r[1] == "—", "asks to choose again": "again" in r[4], "secant is still there": [x[1] for x in u.table("#mResults") if x[0] == "E sec"][0] != "—"})
        choice = u.f.locator("#mOffsetChoice")
        facts["old number is not filled in"] = choice.input_value() == ""
        u.shot("crossing-withheld")
        u.f.locator("#mApply").click()  # another edit does not take the old number to the new crossing
        u.p.wait_for_timeout(900)
        facts["still withheld after applying other settings"] = row()[1] == "—"
        choice.fill("1")
        u.f.locator("#mApply").click()
        u.p.wait_for_timeout(900)
        facts["value after choosing again"] = row()[1] != "—"
        kept = [s for s in u.api()["body"]["tensile"]["samples"] if s["label"] == "Amb"][0]["mechanics"]["offset_yield"]
        facts["earlier choice is kept"] = [x["choose"] for x in kept.get("selection", {}).get("earlier", [])]
    return facts, {"state after the window edit": 200, "DMA specimens after a reload": 4, "tensile specimens after a reload": 7, "reopened": True,
                   "yield is withheld": True, "asks to choose again": True, "secant is still there": True, "old number is not filled in": True,
                   "still withheld after applying other settings": True, "value after choosing again": True, "earlier choice is kept": [1]}


def compare(u):
    """F2: means over unmatched peak strains, reference stresses and matched strains."""
    u.open(unlike_cycles())
    u.tab("Tensile methods", "compare")
    u.f.locator("#ccAvg").check()
    u.f.locator("#ccRun").click()
    u.p.wait_for_timeout(900)
    groups = lambda: [r for r in u.table("#cmpCyc table >> nth=0") if r[0] == "N"]
    pick = lambda symbol: [(r[2], r[4]) for r in groups() if r[1] == symbol]
    facts = {"σ peak without a target peak strain (mean, n)": pick("σ peak")}
    facts["says why"] = "peak strain" in " ".join(" ".join(r) for r in groups()).lower()
    u.f.locator("#ccTarget").fill("50")
    u.f.locator("#ccRun").click()
    u.p.wait_for_timeout(900)
    for symbol in ("σ peak", "ε res", "σ(ε m)"):
        facts[symbol + " at 50 % (n)"] = sorted(r[4] for r in groups() if r[1] == symbol)
    text = u.f.locator("#cmpCyc").inner_text()
    facts["settings shown"] = "0.3 MPa" in text and "40 %" in text
    facts["c3 listed as unmatched"] = "unmatched condition" in text
    out = u.download("#ccCsv") or ""
    facts["settings in the CSV"] = "0.3 MPa" in out and "40 %" in out and "parameters" in out
    u.shot("compare")
    return facts, {"σ peak without a target peak strain (mean, n)": [("—", "0")], "says why": True, "σ peak at 50 % (n)": ["2"], "ε res at 50 % (n)": ["1", "1"],
                   "σ(ε m) at 50 % (n)": ["1", "1"], "settings shown": True, "c3 listed as unmatched": True, "settings in the CSV": True}


def toe(u):
    """F3 and F5: the toe shifts the strain axis only, and the corrected basis shows its reasons."""
    u.open(toe_curve())
    u.tab("Tensile methods", "methods")
    rows = {r[0]: r for r in u.table("#mResults table >> nth=0")}
    m = u.api()["body"]["tensile"]["samples"][0]["mechanics_result"]
    raw, cor = m["raw"]["methods"], m["corrected"]["methods"]
    of = lambda items, q: next(i for i in items if i["quantity"] == q)
    toe_strain = m["corrected"]["history"][0]["parameters"]["toe_strain"]
    facts = {"E raw and corrected (MPa)": rows["E"][1:3],
             "yield strain moved by the toe only": abs(of(raw, "offset_yield_stress")["strain_at_yield"] - toe_strain - (of(cor, "offset_yield_stress")["strain_at_yield"] or 0)) < 1e-9,
             "states which rows": "toe" in rows["E"][4],
             "reason of the corrected secant is shown": "Corrected" in rows["E sec"][4] and "strain_b" in rows["E sec"][4]}
    u.p.wait_for_timeout(700)
    u.shot("toe")
    # A window that is not linear: the warning is shown for the basis it belongs to.
    u.api("tensile/sample/Toe/recipe", {"recipe": {"modulus": {"strain_low": .002, "strain_high": .03}, "break_row_id": None}})
    u.p.reload(wait_until="networkidle")
    u.enter()
    u.tab("Tensile methods", "methods")
    e = next(r for r in u.table("#mResults table >> nth=0") if r[0] == "E")
    facts["warning of the corrected E is shown"] = "not linear" in e[4] and "orrected" in e[4]
    return facts, {"E raw and corrected (MPa)": ["1000", "1000"], "yield strain moved by the toe only": True, "states which rows": True,
                   "reason of the corrected secant is shown": True, "warning of the corrected E is shown": True}


def stale(u):
    """F4: inclusion, grouping and settings changed after a comparison."""
    u.f.get_by_role("button", name="Load synthetic demo").click()
    u.p.wait_for_timeout(1500)
    u.tab("Tensile methods", "cyclic")
    u.f.locator("#cycDemo").click()
    u.p.wait_for_timeout(900)
    u.tab("Tensile methods", "compare")
    facts = {}

    def run(kind):
        u.tab("Tensile methods", "compare")
        u.f.locator(f"#{kind}Avg").check()
        u.f.locator(f"#{kind}Run").click()
        u.p.wait_for_timeout(900)

    def look(area, button):
        u.tab("Tensile methods", "compare")
        return {"notice": u.f.locator(f"{area} .stale-note").count() > 0, "a file with other numbers was written": u.download(button) is not None}
    run("cc")
    facts["no notice at first"] = not look("#cmpCyc", "#ccCsv")["notice"]
    facts["CSV of the shown result"] = u.download("#ccCsv") is not None
    u.tab("Tensile methods", "cyclic")
    box = u.f.get_by_label("included")
    box.uncheck()
    u.f.get_by_role("button", name="Save", exact=True).last.click()
    u.p.wait_for_timeout(900)
    facts["cyclic, excluded"] = look("#cmpCyc", "#ccCsv")
    u.shot("stale")
    run("cc")
    u.tab("Tensile methods", "cyclic")
    u.f.locator("#cycMaterial").fill("Other")
    u.f.get_by_role("button", name="Save", exact=True).last.click()
    u.p.wait_for_timeout(900)
    facts["cyclic, material"] = look("#cmpCyc", "#ccCsv")
    refresh = lambda: (u.p.reload(wait_until="networkidle"), u.enter())
    refresh()
    run("cmp")
    # Another window of the app excludes a specimen: this page cannot know, the server refuses.
    u.api("tensile/sample/Film%20A-1/meta", {"included": False})
    facts["monotonic, excluded elsewhere: a file with other numbers was written"] = u.download("#cmpCsv") is not None
    run("cmp")
    state = u.api()["body"]["tensile"]
    u.api("tensile/groups", {"enabled": state["averaging"], "groups": [{**g, "members": g["members"][:-1]} for g in state["groups"]]})
    facts["monotonic, groups changed elsewhere: a file with other numbers was written"] = u.download("#cmpCsv") is not None
    run("cmp")
    u.f.locator("#cmpLow").fill("1")
    u.f.locator("#cmpHigh").fill("50")
    u.p.wait_for_timeout(300)
    facts["settings typed, not compared: notice"] = u.f.locator("#cmpMono .settings-note:visible").count() > 0
    good = {"notice": True, "a file with other numbers was written": False}
    return facts, {"no notice at first": True, "CSV of the shown result": True, "cyclic, excluded": good, "cyclic, material": good,
                   "monotonic, excluded elsewhere: a file with other numbers was written": False,
                   "monotonic, groups changed elsewhere: a file with other numbers was written": False, "settings typed, not compared: notice": True}


PARTS = {f.__name__: f for f in (crossing, compare, toe, stale)}


def main(name):
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                  env={**os.environ, "VITRIFIT2_DATA_DIR": tmp, "VITRIFIT2_PROFILE": "full"}, cwd=ROOT,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(160):
                try:
                    urlopen(BASE + "/api/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as driver:
                browser = driver.chromium.launch(args=["--no-sandbox"], executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or os.environ.get("CHROMIUM"))
                page = browser.new_page(viewport={"width": 1600, "height": 1100}, accept_downloads=True, device_scale_factor=float(os.environ.get("SCALE", 1)))
                page.set_default_timeout(15000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                facts, wanted = PARTS[name](Page(page, tmp))
                facts["page errors"], wanted["page errors"] = errors, []
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=15)
    facts = json.loads(json.dumps(facts))
    wrong = [k for k, v in json.loads(json.dumps(wanted)).items() if facts.get(k) != v]
    (OUT / f"facts-{name}.json").write_text(json.dumps({"seen": facts, "wrong": wrong}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"part": name, "seen": facts, "wrong": wrong}, indent=1, ensure_ascii=False), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(main(sys.argv[1]))
    sys.exit(max(subprocess.call([sys.executable, "-m", "validation.tensile_review_fixes_browser", part]) for part in PARTS))
