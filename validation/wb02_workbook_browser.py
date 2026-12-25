"""One local WB-02 demonstration in the alpha profile, the only one that shows its fit panel. In the full application the
relaxation series does this work (validation/sr01_workbook_browser.py). Run from the repository root with a built UI and Playwright."""
import hashlib
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5173"
EX = Path("examples/workbook")
OUT = Path(os.environ.get("OUT", "shots"))
API = "/api/v2/numeric"


def demonstrate(browser):
    page = browser.new_page(viewport={"width": 1480, "height": 1024})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(12000)
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    label = lambda name: page.get_by_label(name, exact=True)

    def capture(name):
        page.mouse.move(2, 2)
        page.evaluate("document.activeElement?.blur()")
        page.screenshot(path=OUT / (name + ".png"), full_page=True)

    def plot():
        page.wait_for_function("document.querySelector('.wb-plot .js-plotly-plot')?.data[0]?.y?.length===31")
        return page.locator(".wb-plot .js-plotly-plot").evaluate("g=>g.data[0].y[0]")

    def fit():
        with page.expect_response(BASE + API + "/relaxation/preview") as response:
            button("Fit (not saved)").click()
        assert response.value.ok, response.value.text()
        return response.value.json()

    def library():
        button("Library").click()
        label("Library project").select_option(project)
        label("Library sample").select_option(sample)

    project = page.request.post(BASE + "/api/projects", data={"name": "Synthetic relaxation"}).json()["id"]
    sample = page.request.post(f"{BASE}/api/projects/{project}/samples", data={"name": "WB-02"}).json()["id"]
    page.goto(BASE)
    button("Workbook").click()
    results = []
    for metric, file, title in [(False, "wb02_seconds_mpa.csv", "A · Seconds and MPa"),
                                (True, "wb02_minutes_pa.csv", "B · Minutes and Pa")]:
        label("Open data file").set_input_files(EX / file)
        label("Imported dataset name").fill(title)
        button("Create dataset and plot").click()
        label("Quantity column A").fill("Time")
        panel = page.locator(".wb-analysis")
        if not panel.evaluate("el=>el.open"):
            panel.locator("summary").first.click()
        if metric:
            label("Quantity column B").fill("Storage modulus")
            label("Relaxation modulus column").select_option(index=2)
            assert button("Fit (not saved)").is_disabled()
            assert "Storage modulus" in panel.get_by_role("alert").inner_text()
            assert plot() == 2000000
            capture("02-incompatible-quantity")
        label("Quantity column B").fill("Relaxation modulus")
        label("Temperature unit").select_option("K" if metric else "°C")
        label("Relaxation temperature").fill("433.15" if metric else "160")
        label("Fit window start").fill("0")
        label("Fit window end").fill("150")
        expected = 2000000 if metric else 2
        assert plot() == expected
        result = fit()
        results.append(result)
        assert result["selection"]["rows"] == list(range(1, 27))
        assert float(label("Row 1 column B").input_value()) == expected
        assert label("Row 1 column C").input_value() == ""
        page.locator(".relaxation-result .js-plotly-plot").wait_for()
        capture("03-converted-fit" if metric else "01-reference-fit")
        print(title, result["results"]["tau_s"], result["mapping"]["conversions"], flush=True)
    assert math.isclose(results[0]["results"]["tau_s"], results[1]["results"]["tau_s"], rel_tol=1e-6)
    for field in ("time_s", "modulus_mpa"):
        assert all(math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)
                   for a, b in zip(results[0][field], results[1][field], strict=True))

    library()
    dest = f"{BASE}{API}/samples/{sample}/datasets"
    with page.expect_response(lambda r: r.url == dest and r.request.method == "POST") as saved:
        button("Save to library").click()
    assert saved.value.status == 201, saved.value.text()
    rec = saved.value.json()
    endpoint = f"{BASE}{API}/datasets/{rec['id']}"
    original = (EX / file).read_bytes()
    assert rec["source_sha256"] == hashlib.sha256(original).hexdigest()
    assert page.request.get(endpoint + "/source").body() == original
    with page.expect_download() as downloaded:
        button("Export JSON").click()
    assert json.loads(downloaded.value.path().read_text()) == rec
    with page.expect_response(lambda r: r.url == endpoint + "/relaxation-fits" and r.request.method == "POST") as run:
        button("Save fit").click()
    assert run.value.status == 201, run.value.text()
    record = run.value.json()
    assert record["mapping"] == result["mapping"] and record["dataset_id"] == rec["id"]
    # New browser context: reopen the original file-backed record and the pinned result from the library.
    page.close()
    page = browser.new_page(viewport={"width": 1480, "height": 1024})
    page.set_default_timeout(12000)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(BASE)
    button("Workbook").click()
    library()
    page.locator(".wb-saved").get_by_role("button", name=title).click()
    button("Library").click()
    assert label("Unit column B").input_value() == "Pa"
    assert label("Quantity column B").input_value() == "Relaxation modulus"
    assert label("Row 1 column C").input_value() == ""
    axis = page.locator(".wb-plot .axis-properties")
    axis.locator("summary").first.click()
    axis.locator(".axis-editor").nth(1).locator("summary").click()
    axis.get_by_label("Y1 display unit").select_option("MPa")
    button("Apply display settings").click()
    axis.locator("summary").first.click()
    page.wait_for_function("document.querySelector('.wb-plot .js-plotly-plot')?.data[0]?.y[0]===2")
    assert float(label("Row 1 column B").input_value()) == 2000000
    page.locator(".wb-analysis > summary").click()
    with page.expect_response(f"{BASE}{API}/relaxation-fits/{record['run_id']}") as response:
        page.locator(".relaxation-saved button").first.click()
    assert response.value.json() == record
    page.locator(".wb-pins summary").click()
    assert label("Temperature unit").input_value() == "K"
    assert label("Relaxation temperature").input_value() == "433.15"
    page.locator(".relaxation-result .js-plotly-plot").wait_for()
    capture("04-reopened-revision")
    assert not errors, errors
    print("Reopened exact dataset, selection, original units, conversions and fit revision", record["revision_id"])


if __name__ == "__main__":
    # Never point the demo at an already running library.
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", 5173))
        probe.listen()
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, VITRIFIT2_DATA_DIR=folder, VITRIFIT2_PROFILE="alpha")
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1",
                                   "--port", "5173", "--no-access-log"], env=env)
        try:
            for _ in range(90):
                if server.poll() is not None:
                    raise RuntimeError("Could not start the test server")
                try:
                    with urlopen(BASE + "/api/profile", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.5)
            else:
                raise RuntimeError("No response from test server")
            with sync_playwright() as driver:
                browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
                try:
                    if server.poll() is not None:
                        raise RuntimeError("The isolated server exited")
                    demonstrate(browser)
                finally:
                    browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
