"""Browser helpers for the audit. Disposable library, synthetic data, ports 5173/8000 only (the app's origin guard)."""
import json, os, re, subprocess, sys, tempfile, time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

EX = Path("examples/workbook")


@contextmanager
def app(port, viewport=(1500, 1000), scale=1, seed=None):
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as d:
        fixture = seed(d) if seed else None
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                             env=dict(os.environ, VITRIFIT2_DATA_DIR=d, VITRIFIT2_PROFILE="full"))
        try:
            for _ in range(80):
                try:
                    urlopen(base+"/api/health", timeout=1).close(); break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as pw:
                b = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
                pg = b.new_page(viewport=dict(width=viewport[0], height=viewport[1]), accept_downloads=True, device_scale_factor=scale)
                pg.set_default_timeout(8000)
                u = UI(pg, base); u.fixture = fixture; 
                try:
                    yield u
                except Exception:
                    if os.environ.get('FAILSHOT'): pg.screenshot(path=f"{os.environ['FAILSHOT']}_{port}.png", full_page=True)
                    raise
                b.close()
        finally:
            p.terminate(); p.wait(10)


class UI:
    def __init__(s, page, base):
        s.p, s.base, s.errors, s.posts = page, base, [], []
        page.on("pageerror", lambda e: s.errors.append(str(e)))
        page.on("request", lambda r: s.posts.append((r.url, r.post_data)) if r.method == "POST" else None)

    def b(s, n): return s.p.get_by_role("button", name=n, exact=True)
    def l(s, n): return s.p.get_by_label(n, exact=True)

    def f(s, n):
        """Field inside a wrapping label (a select's option text is part of the label text)."""
        return s.p.locator(".fs-composer label.field").filter(has_text=re.compile("^"+re.escape(n))).locator("input,select").first

    def ready(s):
        s.p.wait_for_function("()=>{const i=document.querySelector('.fs-preview img');return i&&i.complete&&i.naturalWidth&&i.style.opacity=='1'}")

    def sheet(s, path, quantities, name=None):
        path = Path(path); s.l("Open data file").set_input_files(path)
        s.b("Create dataset and plot").click(); s.p.get_by_role("tab", name=name or path.stem).wait_for()
        for c, q in zip("ABCDEF", quantities):
            s.l("Quantity column "+c).fill(q)

    def design(s):
        s.ready()
        with s.p.expect_download() as d:
            s.b("Data JSON").click()
        return json.loads(Path(d.value.path()).read_text())["design"]

    def export(s, fmt, out):
        s.ready(); s.l("Export format").select_option(fmt)
        with s.p.expect_download() as d:
            s.b("Export figure").click()
        d.value.save_as(out); return Path(out)

    def shot(s, out, full=True):
        s.p.screenshot(path=str(out), full_page=full)

    def region(s, a, b, wait=True):
        """Drag an analysis window on the thermal graph (same gesture as validation/th01)."""
        g = s.p.locator(".th-work .js-plotly-plot"); bx = g.locator(".nsewdrag").first.bounding_box()
        l, r = g.evaluate("(g,xs)=>xs.map(x=>g._fullLayout.xaxis.l2p(x))", [a, b]); y = bx["y"]+bx["height"]*.45
        s.p.mouse.move(bx["x"]+l, y); s.p.mouse.down(); s.p.mouse.move(bx["x"]+r, y, steps=14); s.p.mouse.up()
        if wait: s.p.locator(".th-readout").filter(has_text=f"{a} → {b} °C").wait_for()

    def readout(s): return s.p.locator(".th-readout").inner_text()
