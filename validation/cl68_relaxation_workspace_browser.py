"""CL-68 browser check: unified Stress Relaxation Analysis workspace (end to end, synthetic data).

One toolbar entry opens three connected views (Prepare Data, Fit & Overlay, Kinetics) that share
the project, sample, relaxation run, curve and specimen context. Checks: no re-selection between
views; a non-destructive trim makes the earlier fit stale (kept, not overwritten); fitting selected
curves adds revisions; consolidated fit table; measured-vs-fitted overlay from pinned revisions;
kinetics includes/excludes temperatures and gives the same Arrhenius Ea as the existing compare API;
VFT available; saved kinetics opens in Compare (cross-sample tools kept separate); all earlier
records preserved; no overflow at 390 px.
Requires a built UI. Set CHROMIUM_EXECUTABLE if needed and CL68_SCREENSHOTS to save screenshots.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CL68_SCREENSHOTS"]) if os.environ.get("CL68_SCREENSHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["VITRIFIT2_DATA_DIR"] = tmp
        sys.path.insert(0, str(ROOT))
        from fastapi.testclient import TestClient
        from vitrifit2.api import app
        from validation.cl68_seed import seed
        from validation.workspace_nav import choose_sample
        c = TestClient(app)
        ids = seed(c)
        seeded = {r["id"]: r for r in c.get("/api/analyses").json()}
        c110 = next(cv for cv in ids["curves"] if cv["temperature_c"] == 110)
        t110 = c.get(f"/api/curves/{c110['id']}").json()["time_s"]
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 8000))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                cwd=ROOT, env={**os.environ}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(BASE, timeout=1).close(); break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as p:
                opts = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    opts["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = p.chromium.launch(**opts)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                shot = lambda name: shots and page.screenshot(path=str(shots / name))
                tools = page.get_by_role("navigation", name="Research tools")
                views = page.get_by_role("navigation", name="Stress relaxation views")
                view = lambda name: views.get_by_role("button", name=name, exact=True)
                run_select = page.get_by_role("combobox", name="Relaxation run")
                curve_select = page.get_by_role("combobox", name="Curve", exact=True)

                page.goto(BASE)
                page.get_by_role("button", name="Research Workspace", exact=True).click()
                page.get_by_role("combobox", name="Project", exact=True).select_option(ids["project"])
                choose_sample(page, sample_id=ids["sample"])
                expect(tools.get_by_role("button", name="Prepare relaxation curves")).to_have_count(0)
                expect(tools.get_by_role("button", name="Relaxation fitting")).to_have_count(0)
                tools.get_by_role("button", name="Stress relaxation", exact=True).click()
                expect(page.get_by_role("heading", level=1, name="Stress Relaxation Analysis")).to_be_visible()
                expect(view("1 · Prepare Data")).to_have_attribute("aria-current", "page")

                # --- 1 · Prepare Data: run, curve, normalization, a non-destructive trim.
                expect(page.locator("details.relaxation-import")).not_to_have_attribute("open", "")
                run_select.select_option(ids["experiment"])
                expect(curve_select.locator("option")).to_have_count(5)
                curve_select.select_option(c110["id"])
                page.get_by_label("Normalized modulus").uncheck(); page.get_by_label("Normalized modulus").check()
                page.get_by_label("Action").select_option("exclude")
                page.get_by_label("Start (s)").fill(repr(t110[0] * 0.9))
                page.get_by_label("End (s)").fill(repr(t110[2] * 1.01))
                page.get_by_role("button", name="Apply", exact=True).click()
                expect(page.get_by_role("button", name="↶ Undo")).to_be_enabled()
                expect(page.get_by_label("Relaxation context")).to_contain_text("Specimen: Unassigned (sample-level relaxation)")
                page.evaluate("window.scrollTo(0, 0)"); page.wait_for_timeout(300)
                shot("after-01-prepare-data-1440x1000.png")

                # --- 2 · Fit & Overlay: same run and curve, no re-selection.
                view("2 · Fit & Overlay").click()
                expect(run_select).to_have_value(ids["experiment"])
                expect(curve_select).to_have_value(c110["id"])
                table = page.get_by_role("table", name="Fit results")
                expect(table.locator("tbody tr")).to_have_count(4)
                row = lambda t: table.locator("tbody tr", has_text=f"{t} °C")
                expect(row(110)).to_contain_text("Not fitted")            # the earlier fit is stale after the trim ...
                expect(row(110)).to_contain_text("1 (1 stale)")            # ... and still kept
                expect(row(120)).to_contain_text("Single_KWW")
                expect(row(130)).to_contain_text("Not fitted")
                for t in (110, 130, 140):
                    page.get_by_label(f"Fit {t} °C").check()
                page.get_by_role("button", name="Fit 3 selected curves").click()
                expect(page.get_by_role("status").filter(has_text="fits saved")).to_have_text("3 fits saved · 0 failed")
                for t in (110, 120, 130, 140):
                    expect(row(t)).to_contain_text("Single_KWW")
                expect(row(110)).to_contain_text("2 (1 stale)")
                page.get_by_role("button", name="Overlay all latest fits").click()
                overlay = page.get_by_label("Measured and fitted overlay")
                expect(overlay.locator(".js-plotly-plot")).to_be_visible()
                assert overlay.locator(".js-plotly-plot").evaluate("el=>el.data.length") == 8   # 4 measured + 4 fitted
                c130 = next(cv["id"] for cv in ids["curves"] if cv["temperature_c"] == 130)
                r130 = [r for r in c.get("/api/analyses").json() if r["curve_id"] == c130 and r["is_current"]][-1]
                page.get_by_role("button", name="Show fit 130 °C").click()
                expect(curve_select).to_have_value(c130)
                expect(page.locator(".stats", has_text="τ")).to_contain_text(f"{r130['results']['tau_s']:.5g}".split("e")[0][:5])
                overlay.scroll_into_view_if_needed(); page.mouse.move(5, 5); page.wait_for_timeout(400)
                shot("after-02-fit-and-overlay-1440x1000.png")

                # --- 3 · Kinetics: the overlaid fits arrive preselected; include/exclude temperatures.
                page.get_by_role("button", name="Use overlaid fits in Kinetics").click()
                expect(view("3 · Kinetics")).to_have_attribute("aria-current", "page")
                expect(run_select).to_have_value(ids["experiment"])
                kin = page.get_by_role("region", name="Kinetics")
                boxes = kin.get_by_role("group", name="Saved fits for kinetics").get_by_role("checkbox")
                checked = [boxes.nth(i).is_checked() for i in range(boxes.count())]
                assert boxes.count() == 5 and sum(checked) == 4, (boxes.count(), checked)   # 2 seeded (110 °C now stale) + 3 new
                expect(kin.locator("fieldset", has_text="110 °C").get_by_role("checkbox").first).to_be_disabled()
                kin.get_by_role("button", name="Calculate Arrhenius").click()
                result = kin.get_by_role("table", name="Kinetic result")
                expect(result).to_contain_text("99.77")                   # Ea = R·12000 K for the synthetic data
                latest = [r for r in c.get("/api/analyses").json() if r["is_current"]]
                latest = {r["curve_id"]: r["id"] for r in latest}          # creation order → newest per curve
                api = c.post("/api/compare", json={"run_ids": list(latest.values()), "mode": "kinetics", "temperature_c": 0,
                                                   "kinetic_model": "Arrhenius", "windows": {}, "arrhenius_policy": "equal_temperature_mean_ln_tau_v1"}).json()
                assert f"{api['samples'][0]['Ea_kj_mol']:.2f}" in result.inner_text()
                expect(result).to_contain_text("4")
                kin.locator("fieldset", has_text="140 °C").get_by_role("checkbox").uncheck()
                expect(kin.get_by_text("Calculate again to update")).to_be_visible()
                kin.get_by_role("button", name="Calculate Arrhenius").click()
                expect(result.locator("tbody td").first).to_have_text("3")
                shot("after-03-kinetics-1440x1000.png")
                kin.get_by_role("combobox", name="Kinetic model").select_option("VFT")
                kin.get_by_role("button", name="Calculate VFT").click()
                expect(result).to_contain_text("T₀ (K)")
                kin.get_by_role("combobox", name="Kinetic model").select_option("Arrhenius")
                kin.get_by_role("button", name="Calculate Arrhenius").click()
                page.once("dialog", lambda d: d.accept("A-1 Arrhenius (110–130 °C)"))
                kin.get_by_role("button", name="Save kinetic analysis").click()
                expect(kin.get_by_role("status")).to_contain_text("Saved “A-1 Arrhenius (110–130 °C)”")

                # Leaving and returning keeps the view and the context.
                tools.get_by_role("button", name="Overview", exact=True).click()
                tools.get_by_role("button", name="Stress relaxation", exact=True).click()
                expect(view("3 · Kinetics")).to_have_attribute("aria-current", "page")
                expect(run_select).to_have_value(ids["experiment"])

                # Cross-sample comparison stays separate and opens the saved kinetics with its advanced tools.
                kin.get_by_role("button", name="Calculate Arrhenius").click()
                page.once("dialog", lambda d: d.accept("A-1 Arrhenius again"))
                kin.get_by_role("button", name="Save kinetic analysis").click()
                kin.get_by_role("button", name="Open in Compare for predictions, windows and trends").click()
                expect(page.get_by_role("heading", level=1, name="Compare")).to_be_visible()
                expect(page.get_by_label("Reopen saved comparison")).to_have_value(
                    next(s["id"] for s in c.get("/api/comparisons").json() if s["name"] == "A-1 Arrhenius again"))

                page.set_viewport_size({"width": 390, "height": 844})
                tools.get_by_role("button", name="Stress relaxation", exact=True).click()
                view("2 · Fit & Overlay").click()
                page.wait_for_timeout(400)
                assert page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0
                browser.close()
        finally:
            proc.terminate(); proc.wait(10)
        # Provenance: every earlier fit is kept; the trimmed curve's earlier fit is now stale; 3 new fits added.
        runs = {r["id"]: r for r in c.get("/api/analyses").json()}
        assert set(seeded) <= set(runs) and len(runs) == len(seeded) + 3
        old110 = next(r for r in seeded.values() if r["curve_id"] == c110["id"])
        assert runs[old110["id"]]["is_current"] is False and runs[old110["id"]]["results"] == old110["results"]
        assert all(runs[i]["results"] == seeded[i]["results"] for i in seeded)
    print("PASS CL-68 browser: one Stress relaxation entry with Prepare Data / Fit & Overlay / Kinetics views sharing "
          "run, curve and specimen context; non-destructive trim marks the earlier fit stale and keeps it; selected "
          "curves fitted as new revisions; consolidated fit table; measured-vs-fitted overlay; kinetics include/exclude "
          "temperatures, Arrhenius Ea equal to the compare API, VFT available; saved kinetics opens in Compare; earlier "
          "records unchanged; no overflow at 390 px")


if __name__ == "__main__":
    main()
