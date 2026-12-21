"""CL-51 Stage 4: reproducible UI/UX capture of the implemented VitriFit Studio (synthetic data only).

Usage (from a checkout with a built UI, vitrifit2/web/dist):
    CHROMIUM_EXECUTABLE=/path/to/chrome python docs/v2/acceptance/cl51/capture_ui.py [out_dir]
Seeds the CL-51 synthetic laboratory project, serves it on 127.0.0.1:8000, and writes PNGs plus ui_metrics.json.
Windows display scaling is emulated as CSS viewport = physical / scale with deviceScaleFactor = scale.
Window chrome (title bar, taskbar) is NOT subtracted, so real usable height is smaller than shown.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[4]
FIX = ROOT / "docs" / "v2" / "acceptance" / "fixtures" / "cl51"
PORT = 8000  # the localhost-only middleware allowlists this host:port
BASE = f"http://127.0.0.1:{PORT}"
VIEWPORTS = {  # name: (css width, css height, device scale factor)
    "1920x1080_100": (1920, 1080, 1.0),
    "1366x768_100": (1366, 768, 1.0),
    "1920x1080_125": (1536, 864, 1.25),
    "1920x1080_150": (1280, 720, 1.5),
    "1366x768_150": (911, 512, 1.5),
}
DMA_COLS = {"temperature_c": "T (C)", "storage_modulus": "Ep (MPa)", "loss_modulus": "Epp (MPa)"}


def seed(data_dir):
    os.environ["VITRIFIT2_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    c = TestClient(app)
    raw = lambda n: (FIX / n).read_bytes()
    ids = {"project": c.post("/api/projects", json={"name": "Synthetic vitrimer programme"}).json()["id"]}
    for sys_, batches in (("A", ("1", "2")), ("B", ("1", "2")), ("C", ("1",))):
        for b in batches:
            sid = c.post(f"/api/projects/{ids['project']}/samples", json={"name": f"System {sys_} / Batch {b}"}).json()["id"]
            ids.setdefault("samples", {})[f"{sys_}{b}"] = sid
            for k in (1, 2):
                spec = c.post(f"/api/v2/samples/{sid}/specimens", json={"label": f"{sys_}{b}-{k}", "metadata": {
                    "material_system": sys_, "batch": b,
                    "formulation": {"theoretical": {"hardener_eq": 1.0}, "actual": {"hardener_eq": 0.97}}}}).json()["id"]
                ids.setdefault("specimens", {})[f"{sys_}{b}-{k}"] = spec
                if b == "1" and k == 1:
                    m = c.post(f"/api/v2/specimens/{spec}/measurements", json={"technique": "DMA", "method": "temperature_ramp",
                               "conditions": {"frequency_hz": 1, "heating_rate_c_min": 3, "deformation_mode": "tension"}}).json()["id"]
                    base = f"/api/v2/measurements/{m}/thermal/workspace"
                    fid = c.post(base + "/files", files={"file": (f"dma_{sys_}.csv", raw(f"dma_{sys_}.csv"), "text/csv")}).json()["file_id"]
                    c.post(base + "/analyses", json={"file_id": fid, "columns": DMA_COLS, "reversal_threshold_c": 5,
                           "modulus_unit": "MPa", "window": {"row_start": 0, "row_end": 140, "direction": "heating"},
                           "label": "first heating"})
                    c.post(f"/api/v2/specimens/{spec}/measurements", json={"technique": "Tensile", "method": "tensile_test",
                           "conditions": {"temperature_c": 25}})
    for tc in (120, 135, 150, 165):
        n = f"relax_A_{tc}C.csv"
        c.post(f"/api/samples/{ids['samples']['A1']}/experiments", files={"file": (n, raw(n), "text/csv")})
    return ids


def metrics(page):
    return page.evaluate("""() => {
      const d=document.documentElement, b=document.body;
      const named=[...document.querySelectorAll('button,[role=button],a[href],input,select,textarea')];
      const unnamed=named.filter(e=>{const n=(e.getAttribute('aria-label')||e.innerText||e.value||e.title||'').trim();
        const lab=e.id&&document.querySelector(`label[for="${e.id}"]`); return !n && !lab && !e.closest('label');}).length;
      return {scrollWidth:Math.max(d.scrollWidth,b.scrollWidth), clientWidth:d.clientWidth,
              horizontalOverflow:Math.max(d.scrollWidth,b.scrollWidth)>d.clientWidth+1,
              scrollHeight:Math.max(d.scrollHeight,b.scrollHeight), clientHeight:d.clientHeight,
              screensOfScroll:+(Math.max(d.scrollHeight,b.scrollHeight)/d.clientHeight).toFixed(2),
              interactive:named.length, interactiveWithoutAccessibleName:unnamed};}""")


def capture(page, name, out, record, vp):
    page.wait_for_timeout(400)
    path = out / f"{vp}_{name}.png"
    page.screenshot(path=str(path))
    record.setdefault(vp, {})[name] = metrics(page)


def run_viewport(browser, vp, size, ids, out, record):
    w, h, dsf = size
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=dsf)
    page = ctx.new_page()
    page.goto(BASE)
    page.get_by_role("button", name="Research Workspace", exact=True).click()
    capture(page, "1_research_empty", out, record, vp)
    page.get_by_role("combobox", name="Project", exact=True).select_option(ids["project"])
    page.get_by_role("combobox", name="Sample", exact=True).select_option(ids["samples"]["A1"])
    page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
    page.get_by_role("combobox", name="Specimen", exact=True).select_option(ids["specimens"]["A1-1"])
    capture(page, "2_sample_profile", out, record, vp)
    notes = []
    try:
        page.get_by_role("button", name="DMA · temperature_ramp", exact=False).first.click()
        ws = page.get_by_role("region", name="Thermal analysis workspace")
        ws.wait_for(timeout=5000)
        capture(page, "3a_dma_reopened_default", out, record, vp)   # what a returning user sees first
        try:
            page.locator("summary", has_text="saved workspace record").first.click(timeout=3000)
            page.get_by_role("button", name="first heating", exact=False).first.click(timeout=3000)
            page.wait_for_timeout(1200)
        except Exception as exc:                      # recorded, never hidden
            notes.append(f"saved analysis not opened: {type(exc).__name__}")
        try:
            page.locator("summary", has_text="Axis").first.click(timeout=3000)
        except Exception as exc:
            labels = page.evaluate("()=>[...document.querySelectorAll('summary')].map(s=>s.textContent.trim().slice(0,40))")
            notes.append(f"axis properties not opened: {type(exc).__name__}; summaries={labels}")
        capture(page, "3_dma_workspace", out, record, vp)
    except Exception as exc:
        notes.append(f"DMA workspace not reached: {type(exc).__name__}: {str(exc)[:120]}")
    page.get_by_role("button", name="Figure Studio", exact=True).click()
    capture(page, "4_figure_studio", out, record, vp)
    page.get_by_role("button", name="Quick Analysis", exact=True).click()
    capture(page, "5_quick_analysis", out, record, vp)
    record[vp]["notes"] = notes
    ctx.close()


def keyboard_audit(browser, ids):
    ctx = browser.new_context(viewport={"width": 1366, "height": 768})
    page = ctx.new_page()
    page.goto(BASE)
    page.get_by_role("button", name="Research Workspace", exact=True).click()
    page.get_by_role("combobox", name="Project", exact=True).select_option(ids["project"])
    page.get_by_role("combobox", name="Sample", exact=True).select_option(ids["samples"]["A1"])
    page.locator("body").click(position={"x": 5, "y": 5})
    steps = []
    for _ in range(30):
        page.keyboard.press("Tab")
        steps.append(page.evaluate("""() => {const e=document.activeElement; if(!e||e===document.body) return null;
          const s=getComputedStyle(e); const r=e.getBoundingClientRect();
          return {tag:e.tagName.toLowerCase(), name:(e.getAttribute('aria-label')||e.innerText||e.value||'').trim().slice(0,40),
                  focusVisible:(s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0)||s.boxShadow!=='none',
                  inViewport:r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth};}"""))
    ctx.close()
    return steps


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    out.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as tmp:
        ids = seed(Path(tmp) / "ws")
        with socket.socket() as s:          # fails if something is LISTENING; tolerates TIME_WAIT
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", PORT))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", str(PORT)],
                                cwd=ROOT, env={**os.environ, "VITRIFIT2_DATA_DIR": str(Path(tmp) / "ws")},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(BASE, timeout=1).close(); break
                except OSError:
                    time.sleep(.25)
            record = {}
            with sync_playwright() as p:
                opts = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    opts["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = p.chromium.launch(**opts)
                for vp, size in VIEWPORTS.items():
                    run_viewport(browser, vp, size, ids, out, record)
                record["keyboard_1366x768"] = keyboard_audit(browser, ids)
                browser.close()
        finally:
            proc.terminate(); proc.wait(10)
    (out / "ui_metrics.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print("PASS capture:", ", ".join(VIEWPORTS))


if __name__ == "__main__":
    main()
