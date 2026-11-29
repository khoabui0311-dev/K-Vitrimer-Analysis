"""Opt-in real VitriFit 2 browser acceptance harness, using synthetic data only.

Run from a checkout after installing the existing v2 dependencies and building
the web app. Playwright and an existing Chromium executable are optional
validation tools, not product dependencies. No network install, no workflow edits.
--backend-only exercises the real app HTTP surface but DOES NOT pass browser gate.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vitrifit2.actuation import (  # noqa: E402
    actuation_trace, attach_actuation_source, build_actuation_report,
    save_actuation_report,
)
from vitrifit2.actuation_stability import (  # noqa: E402
    build_stability_series, save_stability_series,
)
from vitrifit2.figure_composer import render_composition  # noqa: E402
from vitrifit2.persistence import VitriFitStore  # noqa: E402
from vitrifit2.sample_profile import create_measurement, create_specimen  # noqa: E402
from vitrifit2.thermal_workflow import (  # noqa: E402
    attach_thermal_workspace_file, create_thermal_workspace_analysis, import_thermal_csv,
)
from vitrifit2.backup_verify import verify_backup_bytes  # noqa: E402


def seed(root: Path) -> dict:
    """Write one isolated synthetic project using the real persistence/workflows."""
    store = VitriFitStore(root)
    project = store.create_project("Synthetic browser acceptance")
    sample = store.create_sample(project, "Synthetic network")
    specimen = create_specimen(store, sample, "Synthetic film")
    dma = create_measurement(store, specimen, "DMA", "temperature_ramp")
    dsc = create_measurement(store, specimen, "DSC", "calorimetry")
    act = create_measurement(store, specimen, "DMA", "other", {"mode": "tension"})

    dsc_raw = ("T,q\n" + "\n".join(
        f"{t},{1 if t < 60 else 3 if t > 80 else 1+(t-60)/10}"
        for t in range(20, 121)) + "\n").encode()
    dsc_cols = {"temperature_c": "T", "heat_flow": "q"}
    legacy = import_thermal_csv(
        store, dsc, "legacy.csv", dsc_raw, method="calorimetry", columns=dsc_cols,
        heat_flow_unit="mW", heating_rate_c_min=10)
    f = attach_thermal_workspace_file(store, dsc, "workspace.csv", dsc_raw)
    dsc_record = create_thermal_workspace_analysis(
        store, dsc, f["file_id"], columns=dsc_cols, reversal_threshold_c=5,
        heat_flow_unit="mW", scan_rate_c_min=10, label="Synthetic DSC midpoint",
        window={"row_start": 0, "row_end": 100, "direction": "heating"},
        midpoint_windows={"pre": {"row_start": 0, "row_end": 30},
                          "post": {"row_start": 70, "row_end": 100}})
    assert abs(dsc_record["results"]["dsc_midpoint"]["midpoint_temperature_c"] - 70) < 1e-9
    # Explicit observed tan-delta peak at 90 C with positive moduli.
    dma_raw = ("T,Ep,Epp\n" + "\n".join(
        f"{t},100,{50-abs(t-90)}" for t in range(60, 121, 5)) + "\n").encode()
    f = attach_thermal_workspace_file(store, dma, "dma.csv", dma_raw)
    dma_record = create_thermal_workspace_analysis(
        store, dma, f["file_id"], columns={"temperature_c": "T",
        "storage_modulus": "Ep", "loss_modulus": "Epp"},
        reversal_threshold_c=5, modulus_unit="MPa", label="Synthetic DMA alpha",
        window={"row_start": 0, "row_end": 12, "direction": "heating"})
    assert dma_record["results"]["tan_delta_peak"]["temperature_c"] == 90

    book = Workbook()
    book.remove(book.active)
    names = ["z_first", "a_second"]
    for i, name in enumerate(names):
        sheet = book.create_sheet(name)
        sheet.append(["Time", "Temperature", "Length"])
        for j, (temp, length) in enumerate([(25, 20), (100, 16+2*i), (25, 20)]):
            sheet.append([3*i+j, temp, length])
    data = io.BytesIO()
    book.save(data)
    book.close()
    file_id = attach_actuation_source(store, act, "cycles.xlsx", data.getvalue())["file_id"]
    mapping = dict(sheet=None, delimiter=",", decimal=".", first_row=2, last_row=4,
                   time_column=1, temperature_column=2, length_column=3,
                   time_unit="s", temperature_unit="C", length_unit="mm",
                   sheet_ranges=[{"sheet": n, "first_row": 2, "last_row": 4} for n in names])
    trace = actuation_trace(store, file_id, **mapping)
    draft = dict(file_id=file_id, mapping=mapping, expected_trace_digest=trace["trace_digest"],
                 series_kind="continuous_cycles", cycles=[
                     dict(number=100+i, start=3*i+1, hot=3*i+2, end=3*i+3,
                          included=True, reason="", cumulative_hold_h=None) for i in range(2)])
    preview = build_actuation_report(store, **draft)
    report = save_actuation_report(store, name="Synthetic actuation", confirmed=True,
                                   warnings_acknowledged=True,
                                   expected_preview_digest=preview["preview_digest"], **draft)
    draft = dict(exposure_kind="incremental", exposure_unit="min", entries=[
        dict(report_id=report["id"], cycle_number=100+i, hold_value=10*i,
             included=True, reason="") for i in range(2)])
    preview = build_stability_series(store, **draft)
    stability = save_stability_series(
        store, name="Synthetic stability", confirmed=True, warnings_acknowledged=True,
        expected_preview_digest=preview["preview_digest"], **draft)
    assert abs(stability["summary"]["last_included_retention_pct"]-50) < 1e-9

    design = {"columns": 1, "panels": [{"kind": "dsc_heat_flow",
              "measurement_analysis_ids": [legacy]}],
              "style": {"pub_relfont_family": "DejaVu Sans"}}
    _, _, frozen, provenance = render_composition(store, design)
    figure = store.save_figure_composition("Synthetic publication", frozen, provenance)
    return dict(project=project, sample=sample, specimen=specimen, dma=dma, dsc=dsc,
                thermal_dma=dma_record["analysis_id"], thermal_dsc=dsc_record["analysis_id"],
                legacy=legacy, report=report["id"], stability=stability["id"], figure=figure["id"])


@contextlib.contextmanager
def serve(root: Path):
    """Isolated loopback server; always terminate, never use user's real workspace."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ, VITRIFIT2_DATA_DIR=str(root))
    # The service and HTTP client must live in the same process/network environment.
    with tempfile.TemporaryFile(mode="w+b") as log:
        child = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1",
             "--port", str(port)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            with httpx.Client(base_url=url, trust_env=False, timeout=10) as client:
                for _ in range(60):
                    if child.poll() is not None:
                        log.seek(0)
                        raise RuntimeError("Server exited: " + log.read().decode(errors="replace"))
                    try:
                        if client.get("/api/health").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(.2)
                else:
                    raise RuntimeError("Loopback server did not become ready")
                yield url, client
        finally:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)


def backend(client, ids):
    def get(path):
        response = client.get(path)
        response.raise_for_status()
        return response
    assert "text/html" in get("/").headers["content-type"]
    assert any(p["id"] == ids["project"] for p in get("/api/projects").json())
    profile = get(f"/api/v2/samples/{ids['sample']}/profile").json()
    assert any(p["specimen_id"] == ids["specimen"] for p in profile["specimens"])
    for key, method in (("thermal_dma", "dma"), ("thermal_dsc", "dsc")):
        base = f"/api/v2/thermal/workspace/analyses/{ids[key]}"
        record = get(base).json()
        assert record["measurement_id"] == ids[method]
        assert get(base+"/verify").json()["reproduced"] is True
    matrix = get("/api/material-matrices/sources").json()
    found = {r["analysis_id"] for r in matrix}
    assert ids["legacy"] in found and ids["thermal_dsc"] not in found
    stability = get(f"/api/actuation/stability/series/{ids['stability']}").json()
    assert abs(stability["summary"]["last_included_retention_pct"] - 50) < 1e-9
    assert get(f"/api/actuation/reports/{ids['report']}").json()["id"] == ids["report"]
    saved = get(f"/api/figure-compositions/{ids['figure']}").json()
    assert saved["provenance"]["measurement_analysis_ids"] == [ids["legacy"]]
    assert get(f"/api/figure-compositions/{ids['figure']}/export?fmt=png&dpi=300").content.startswith(b"\x89PNG")
    assert verify_backup_bytes(get("/api/backup").content)["status"] == "verified"
    print("PASS: actual combined HTTP service, thermal verification, stability, catalog, publication export and backup")


def browser_smoke(url, ids, executable):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as pw:
        binary = Path(executable or pw.chromium.executable_path)
        if not binary.is_file():
            raise FileNotFoundError(f"Chromium executable missing: {binary}")
        with contextlib.ExitStack() as stack:
            browser = pw.chromium.launch(executable_path=str(binary), headless=True)
            stack.callback(browser.close)
            for width in (1440, 390):
                ctx = browser.new_context(viewport={"width": width, "height": 950})
                try:
                    page = ctx.new_page()
                    page_errors, console_errors, api_errors, external = [], [], [], []
                    page.on("pageerror", lambda error: page_errors.append(str(error)))
                    page.on("console", lambda msg: console_errors.append(msg.text)
                            if msg.type == "error" else None)
                    page.on("response", lambda r: api_errors.append((r.status, r.url))
                            if r.status >= 400 and r.url.startswith(url+"/api/") else None)
                    def only_local(route):
                        target = route.request.url
                        if target.startswith(url+"/") or target.startswith(("data:", "blob:")):
                            route.continue_()
                        else:
                            external.append(target)
                            route.abort()
                    ctx.route("**/*", only_local)
                    page.goto(url, wait_until="domcontentloaded")
                    page.get_by_label("Project", exact=True).select_option(ids["project"])
                    page.get_by_label("Sample", exact=True).select_option(ids["sample"])
                    page.get_by_role("button", name="Sample Profile", exact=True).click()
                    page.get_by_label("Specimen", exact=True).select_option(ids["specimen"])
                    for tech, method, label, quantity in (
                        ("DMA", "temperature_ramp", "Synthetic DMA alpha", "observed tan δ peak; not Tg"),
                        ("DSC", "calorimetry", "Synthetic DSC midpoint", "Tg (midpoint, half step height)"),
                    ):
                        page.get_by_role("button",name=f"{tech} · {method}",exact=False).click()
                        panel = page.get_by_label("Thermal analysis workspace")
                        expect(panel.get_by_role("heading", name=f"{tech} workspace", exact=True)).to_be_visible()
                        panel.get_by_text("1 saved workspace record", exact=True).click()
                        panel.get_by_role("button", name=label, exact=False).click()
                        expect(panel.get_by_text(quantity, exact=False)).to_be_visible()
                        panel.get_by_role("button",name="Verify against original file").click()
                        expect(panel.get_by_text("Recomputed from the original file: identical.",exact=True)).to_be_visible()
                    page.get_by_role("button", name="LCE Actuation", exact=True).click()
                    page.get_by_label("Open saved report", exact=True).select_option(ids["report"])
                    expect(page.get_by_text("Frozen report "+ids["report"],exact=True)).to_be_visible()
                    page.get_by_label("Open saved series", exact=True).select_option(ids["stability"])
                    expect(page.get_by_text("1 source-supported · 0 manual chronology required",exact=False)).to_be_visible()
                    page.get_by_role("button", name="Material Matrix", exact=True).click()
                    expect(page.get_by_role("heading", name="Material property matrix", exact=True)).to_be_visible()
                    expect(page.get_by_text("Synthetic network · Synthetic film · DSC",exact=True)).to_be_visible()
                    page.get_by_role("button", name="Multi-panel Studio", exact=True).click()
                    page.get_by_label("Reopen composition", exact=True).select_option(ids["figure"])
                    expect(page.get_by_role("heading", name="Saved publication project", exact=True)).to_be_visible()
                    image = page.get_by_alt_text("Saved multi-panel figure",exact=True)
                    expect(image).to_be_visible()
                    page.wait_for_function("img => img.complete && img.naturalWidth > 0", arg=image.element_handle())
                    page.wait_for_load_state("networkidle")
                    assert not page_errors, page_errors
                    assert not console_errors, console_errors
                    assert not api_errors, api_errors
                    assert not external, external
                    overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth")
                    print(f"PASS: real browser {width}px, five workspaces and saved records; horizontal-overflow advisory={overflow}")
                finally:
                    ctx.close()


def main():
    if not __debug__:
        raise RuntimeError("Do not run validation with Python -O; assertions are required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-only", action="store_true", help="HTTP smoke only; browser acceptance remains open")
    parser.add_argument("--browser-executable", help="Path to an already-installed Chromium binary")
    args = parser.parse_args()
    if not (ROOT / "vitrifit2/web/dist/index.html").is_file():
        print("BLOCKED: build the existing web app first; no fallback to mock HTML", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="vitrifit-real-smoke-") as temp:
        root = Path(temp) / "isolated-synthetic-workspace"
        ids = seed(root)
        with serve(root) as (url, client):
            backend(client, ids)
            if args.backend_only:
                print("NOT RUN: browser acceptance (--backend-only)")
                return 0
            try:
                browser_smoke(url, ids, args.browser_executable)
            except (ImportError, FileNotFoundError) as exc:
                print("BLOCKED: browser acceptance — " + str(exc), file=sys.stderr)
                return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
