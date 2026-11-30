"""Synthetic browser smoke: run via python -m validation.ftir_workspace_browser."""
import os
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
                page.get_by_role("button",name="Load raw spectrum").click()
                page.get_by_text("5 points ·",exact=False).wait_for()
                for label,value in (("Anchor first","0"),("Anchor last","4"),("Band first","0"),("Band last","4")):
                    page.get_by_label(label,exact=True).fill(value)
                page.get_by_label("Relative tie tolerance",exact=False).fill("0")
                page.get_by_role("button",name="Analyze selected band").click()
                page.get_by_text("Observed wavenumber:",exact=False).wait_for()
                assert "102" in page.get_by_text("Observed wavenumber:",exact=False).inner_text()
                assert "1/50" in page.get_by_text("Baseline-corrected height:",exact=False).inner_text()
                with page.expect_download() as d:
                    page.get_by_role("button",name="Download exact result JSON").click()
                assert d.value.suggested_filename=="vitrifit-ftir-band.json"
                page.get_by_label("Relative tie tolerance",exact=False).fill("0.001")
                assert page.get_by_text("Observed wavenumber:",exact=False).count()==0
                page.get_by_role("combobox",name="Encoding",exact=True).select_option("ascii")
                assert page.get_by_role("button",name="Analyze selected band").count()==0
                browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=10)
    print("PASS browser: real upload/plot/band/JSON download and bound state invalidation")


if __name__=="__main__":
    main()
