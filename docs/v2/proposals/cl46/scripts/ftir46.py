import os, sys
from playwright.sync_api import sync_playwright
S = sys.argv[1]; B = "http://127.0.0.1:8000"
n = 0
def act(desc):
    global n; n += 1; print(f"{n:2}. {desc}")
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"], args=["--no-sandbox"])
    p = b.new_page(viewport={"width": 1440, "height": 900})
    errs=[]; p.on("pageerror", lambda e: errs.append(str(e)))
    p.goto(B); p.wait_for_timeout(800)
    p.get_by_role("button", name="IR / FTIR").first.click(); act("open IR / FTIR")
    p.wait_for_timeout(500)
    p.get_by_label("Spectrum file").set_input_files(f"{S}/synthetic_ftir_A.csv"); act("choose file A")
    p.get_by_role("button", name="Suggest file settings").click(); act("Suggest file settings"); p.wait_for_timeout(700)
    p.screenshot(path=f"{S}/cl46shots/10_ftir_suggestion.png", full_page=True)
    p.get_by_role("button", name="Apply proposed settings").click(); act("Apply proposed settings")
    p.get_by_label("Axis unit").select_option("cm-1"); act("axis unit cm-1")
    p.locator("label.field", has_text="Signal").locator("select").select_option("absorbance"); act("signal absorbance")
    p.get_by_role("button", name="Confirm units & preview").click(); act("Confirm units & preview"); p.wait_for_timeout(1200)
    vals = {"Target anchors lower (cm⁻¹)": "1640", "Target anchors upper (cm⁻¹)": "1780", "Target band lower (cm⁻¹)": "1660", "Target band upper (cm⁻¹)": "1760"}
    for k, v in vals.items():
        p.get_by_label(k).fill(v); act(f"type {k} = {v}")
    p.get_by_label("Relative tie tolerance (0 to <1)").fill("0.001"); act("type tolerance")
    p.get_by_role("button", name="Analyze selected band").click(); act("Analyze selected band"); p.wait_for_timeout(1200)
    p.screenshot(path=f"{S}/cl46shots/11_ftir_band_result.png", full_page=True)
    print("visible text sample:", p.locator("main, body").first.inner_text()[:0])
    txt = p.locator("body").inner_text()
    import re
    for key in ("Selected:", "measured points", "Peak", "height", "area", "Area", "Height"):
        for m in re.finditer(re.escape(key), txt):
            print("   ...", txt[max(0,m.start()-60):m.start()+120].replace("\n"," | ")); break
    print("errors:", errs)
    b.close()
