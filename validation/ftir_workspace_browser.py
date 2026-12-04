"""Synthetic browser smoke: run via python -m validation.ftir_workspace_browser."""
import os
import json
import hashlib
import base64
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


def main():
    with tempfile.TemporaryDirectory() as tmp:
        port=8000
        with socket.socket() as check:
            check.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            check.bind(("127.0.0.1",port))
        # Local middleware permits this Host header; no remote access.
        base=f"http://127.0.0.1:{port}"
        env={**os.environ,"VITRIFIT2_DATA_DIR":tmp}
        proc=subprocess.Popen([sys.executable,"-m","uvicorn","vitrifit2.api:app",
                               "--host","127.0.0.1","--port",str(port)],env=env,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(base,timeout=1).close(); break
                except OSError: time.sleep(.25)
            else: raise AssertionError("server not ready")
            # Use the production origin without bypassing localhost middleware.
            with sync_playwright() as p:
                opts={"args":["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"): opts["executable_path"]=os.environ["CHROMIUM_EXECUTABLE"]
                browser=p.chromium.launch(**opts)
                page=browser.new_page(viewport={"width":1440,"height":1000})
                page.goto(base)
                page.get_by_role("button",name="IR / FTIR",exact=True).click()
                page.get_by_label("Spectrum file").set_input_files({"name":"synthetic.csv","mimeType":"text/csv","buffer":b"axis,abs\n100,0.1\n101,0.12\n102,0.14\n103,0.14\n104,0.14\n"})
                for label,value in (("Encoding","utf-8"),("Delimiter",","),("Decimal mark","."),("Axis unit","cm-1"),("Signal","absorbance")):
                    page.get_by_role("combobox",name=label,exact=True).select_option(value)
                page.get_by_label("Header rows").fill("1")
                page.get_by_role("button",name="Confirm units & preview").click()
                page.get_by_text("5 points ·",exact=False).wait_for()
                page.evaluate("document.querySelectorAll('details.ftir-manual').forEach(d=>d.open=true)")  # CL-66: manual entry is under Advanced
                for label,value in (("Target anchors lower (cm⁻¹)","100"),("Target anchors upper (cm⁻¹)","104"),("Target band lower (cm⁻¹)","100"),("Target band upper (cm⁻¹)","104")):
                    page.get_by_label(label,exact=True).fill(value)
                page.get_by_label("Relative tie tolerance",exact=False).fill("0")
                page.get_by_role("button",name="Analyze selected band").click()
                page.get_by_text("Observed wavenumber:",exact=False).wait_for()
                assert "102" in page.get_by_text("Observed wavenumber:",exact=False).inner_text()
                assert "1/50" in page.get_by_text("Baseline-corrected height:",exact=False).inner_text()
                with page.expect_download() as d:
                    page.get_by_role("button",name="Download exact result JSON").click()
                assert d.value.suggested_filename=="vitrifit-ftir-band.json"
                from validation.axis_controls_browser import ftir_axes
                ftir_axes(page)
                page.get_by_label("Relative tie tolerance",exact=False).fill("0.001")
                assert page.get_by_text("Observed wavenumber:",exact=False).count()==0
                page.get_by_text("Source spectrum",exact=True).click()
                page.get_by_role("combobox",name="Encoding",exact=True).select_option("ascii")
                assert page.get_by_role("button",name="Analyze selected band").count()==0
                # CX-65 real controls: both byte orders and axis orientations,
                # midpoint mapping, exact results, refusals and v1 session reopening.
                for endian, descending in (("le", False), ("be", True)):
                    page.goto(base)
                    page.get_by_role("button", name="IR / FTIR", exact=True).click()
                    points=["100,0.1", "101,0.12", "102,0.14", "103,0.14", "104,0.14"]
                    if descending:
                        points.reverse()
                    raw=(b"\xff\xfe" if endian=="le" else b"\xfe\xff")+("Échantillon 🧪\r\n"+"\r\n".join(points)+"\r\n").encode("utf-16-"+endian)
                    picker=page.get_by_label("Spectrum file")
                    assert all(ext in picker.get_attribute("accept") for ext in (".dpt", ".prn", ".asc"))
                    picker.set_input_files({"name":"synthetic.dpt","mimeType":"text/plain","buffer":raw})
                    page.get_by_role("button",name="Suggest file settings").click()
                    page.get_by_text("Proposed import",exact=False).wait_for()
                    page.get_by_role("button",name="Apply proposed settings").click()
                    assert page.get_by_role("combobox",name="Encoding",exact=True).input_value()=="utf-16"
                    for unit in ("Axis unit","Signal"):
                        assert page.get_by_role("combobox",name=unit,exact=True).input_value()==""
                    page.get_by_role("button",name="Confirm units & preview").click()
                    page.get_by_role("alert").filter(has_text="declare all import settings").wait_for()
                    for unit,value in (("Axis unit","cm-1"),("Signal","absorbance")):
                        page.get_by_role("combobox",name=unit,exact=True).select_option(value)
                    page.get_by_role("button",name="Confirm units & preview").click()
                    page.get_by_text("5 points ·",exact=False).wait_for()
                    assert ("descending" if descending else "ascending") in page.get_by_text("5 points ·",exact=False).inner_text()
                    assert page.locator(".js-plotly-plot").first.evaluate("el=>Array.from(el.data[0].x)")==([104,103,102,101,100] if descending else [100,101,102,103,104])
                    page.evaluate("document.querySelectorAll('details.ftir-manual').forEach(d=>d.open=true)")  # CL-66: manual entry is under Advanced
                    for label,value in (("Target anchors lower (cm⁻¹)","100"),("Target anchors upper (cm⁻¹)","104"),
                                        ("Target band lower (cm⁻¹)","100.5"),("Target band upper (cm⁻¹)","103.5")):
                        page.get_by_label(label,exact=True).fill(value)
                    selected=page.get_by_role("group",name="Target band",exact=True)
                    assert "101 cm⁻¹" in selected.inner_text() and "103 cm⁻¹" in selected.inner_text()
                    assert selected.inner_text().count("midpoint → inside")==2
                    page.set_viewport_size({"width":390,"height":1000})
                    for field in selected.get_by_role("textbox").all():
                        box=field.bounding_box()
                        assert box["x"]>=0 and box["x"]+box["width"]<=390, box
                    page.set_viewport_size({"width":1440,"height":1000})
                    page.get_by_label("Relative tie tolerance",exact=False).fill("0")
                    page.get_by_role("button",name="Analyze selected band").click()
                    page.get_by_text("Observed wavenumber:",exact=False).wait_for()
                    with page.expect_download() as downloaded:
                        page.get_by_role("button",name="Download exact result JSON").click()
                    result=json.loads(downloaded.value.path().read_text(encoding="utf-8"))
                    assert result["selection"]["anchors"]==[0,4] and result["selection"]["band"]==[1,3]
                    assert result["result"]["peak_height"]["exact"]=="1/50"
                    assert result["raw_sha256"]==hashlib.sha256(raw).hexdigest()
                    page.get_by_label("Target band lower (cm⁻¹)",exact=True).fill("99.4")
                    assert page.get_by_text("Observed wavenumber:",exact=False).count()==0
                    page.get_by_role("button",name="Analyze selected band").click()
                    assert "outside" in page.get_by_role("alert").inner_text().lower()
                    page.get_by_label("Target band lower (cm⁻¹)",exact=True).fill("102")
                    page.get_by_label("Target band upper (cm⁻¹)",exact=True).fill("103")
                    page.get_by_role("button",name="Analyze selected band").click()
                    assert "3" in page.get_by_role("alert").inner_text()
                    page.get_by_role("button",name="Pin spectrum for comparison").click()
                    with page.expect_download() as downloaded:
                        page.get_by_role("button",name="Save FTIR session").click()
                    saved=downloaded.value.path().read_bytes(); document=json.loads(saved)
                    assert document["schema"]=="vitrifit-ftir-session-v1"
                    assert base64.b64decode(document["traces"][0]["raw_base64"])==raw
                    page.get_by_role("button",name="Remove trace_1").click()
                    page.get_by_label("Open saved FTIR session",exact=False).set_input_files({"name":"saved.json","mimeType":"application/json","buffer":saved})
                    page.get_by_text("Spectrum comparison (1/8)").wait_for()
                    page.get_by_role("button",name="Use trace_1 for analysis").click()
                    page.get_by_text("Source spectrum",exact=True).click()
                    assert page.get_by_role("combobox",name="Encoding",exact=True).input_value()=="utf-16"
                    assert page.get_by_label("Target band lower (cm⁻¹)",exact=True).input_value()==""
                    # No wavelength conversion: preview remains available, controls do not.
                    page.get_by_role("combobox",name="Axis unit",exact=True).select_option("um")
                    page.get_by_role("button",name="Confirm units & preview").click()
                    page.get_by_text("5 points ·",exact=False).wait_for()
                    assert page.get_by_role("button",name="Analyze selected band").is_disabled()
                    assert page.get_by_label("Target band lower (cm⁻¹)",exact=True).count()==0
                # A changed separator at the final data row must not become footer.
                page.get_by_label("Spectrum file").set_input_files({"name":"damaged.csv","mimeType":"text/csv",
                    "buffer":b"axis,signal\n100,0.1\n101,0.2\n102.0 0.3\n"})
                page.get_by_role("button",name="Suggest file settings").click()
                page.get_by_role("alert").filter(has_text="physical line(s) 4").wait_for()
                assert page.get_by_text("Proposed import",exact=False).count()==0
                page.get_by_label("Spectrum file").set_input_files({"name":"labelled.txt","mimeType":"text/plain",
                    "buffer":b"##XYPOINTS=(XY..XY)\n##YFACTOR=0.001\n4000,100\n3999,101\n3998,102.\n##END=\n"})
                page.get_by_role("button",name="Suggest file settings").click()
                page.get_by_role("alert").filter(has_text="scale factors").wait_for()
                assert page.get_by_text("Proposed import",exact=False).count()==0
                from validation.axis_controls_browser import large_ftir
                large_ftir(page,base)
                browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=10)
    print("PASS browser: FTIR cm-1 controls, both axis orders, strict UTF-16, actual bounds, midpoint/refusals, exact JSON, v1 session reopen and stale reset")


if __name__=="__main__":
    main()
