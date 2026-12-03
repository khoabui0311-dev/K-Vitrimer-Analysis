import os, sys, json, re
from playwright.sync_api import sync_playwright
S = sys.argv[1]; B = "http://127.0.0.1:8000"; ids = json.load(open(f"{S}/ids46.json"))
n = 0
def act(d):
    global n; n += 1; print(f"{n:2}. {d}")
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"], args=["--no-sandbox"])
    p = b.new_page(viewport={"width": 1440, "height": 900}); p.on("dialog", lambda d: (print("   DIALOG:", d.type, repr(d.message)), d.accept("P-01"))); errs = []; p.on("pageerror", lambda e: errs.append(str(e)))
    p.goto(B); p.wait_for_timeout(800)
    ws = lambda: p.get_by_role("region", name="Thermal analysis workspace")
    p.get_by_role("button", name="Research Workspace", exact=True).click(); act("Research Workspace")
    p.get_by_role("combobox", name="Project").select_option(ids["pid"]); act("choose project")
    p.get_by_role("combobox", name="Sample").select_option(ids["sid"]); act("choose sample")
    p.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click(); act("DMA tab")
    p.get_by_role("button", name="+ New specimen").click(); act("+ New specimen"); act("type label in browser prompt + OK"); p.wait_for_timeout(500)
    print("   after new specimen, labels:", [x.inner_text()[:30] for x in p.locator("label").all() if x.is_visible()][:12])
    p.screenshot(path=f"{S}/cl46shots/20_dma_new_specimen.png", full_page=True)
    box = p.get_by_label("Specimen label", exact=False)
    if box.count():
        box.first.fill("P-01"); act("type specimen label")
    btns = [x.inner_text() for x in p.get_by_role("button").all() if x.is_visible()]
    print("   buttons:", btns[-12:])
    for name in ("Create specimen", "Save specimen", "Add specimen"):
        if p.get_by_role("button", name=name).count():
            p.get_by_role("button", name=name).click(); act(name); break
    p.wait_for_timeout(800)
    btns = [x.inner_text() for x in p.get_by_role("button").all() if x.is_visible()]
    print("   buttons:", btns[-14:])
    p.get_by_role("button", name="New DMA measurement (temperature ramp)", exact=True).click(); act("New DMA measurement")
    p.wait_for_timeout(800)
    ws().get_by_label("CSV file / Excel workbook").set_input_files(f"{S}/synthetic_dma_ramp.txt"); act("choose file")
    ws().get_by_role("button", name="Inspect & map file (Excel / text)").click(); act("Inspect & map file"); p.wait_for_timeout(1200)
    print("   encoding preselected:", ws().get_by_role("combobox", name="Text encoding").input_value())
    ws().get_by_role("combobox", name="Separator").select_option("\t"); act("separator tab")
    ws().get_by_role("combobox", name="Decimal mark").select_option("."); act("decimal mark")
    ws().get_by_role("button", name="Preview rows").click(); act("Preview rows"); p.wait_for_timeout(1000)
    p.screenshot(path=f"{S}/cl46shots/21_dma_inspect.png", full_page=True)
    ws().get_by_label("First data row", exact=True).fill("39"); act("type first data row 39 (heating segment, found by scrolling)")
    ws().get_by_label("Last data row", exact=True).fill("289"); act("type last data row 289")
    for name, v in (("Temperature column number", "2"), ("E′ column number", "3"), ("E″ column number", "4")):
        ws().get_by_role("combobox", name=name).select_option(v); act(f"{name} = {v}")
    ws().get_by_role("combobox", name="Modulus unit").select_option("MPa"); act("modulus unit MPa")
    ws().get_by_role("button", name="Store file and plot").click(); act("Store file and plot"); p.wait_for_timeout(2500)
    print("   alerts:", ws().get_by_role("alert").all_inner_texts())
    p.screenshot(path=f"{S}/cl46shots/22_dma_plotted.png", full_page=True)
    hb = ws().get_by_role("button", name="heating", exact=False)
    print("   heating buttons:", hb.all_inner_texts()[:4])
    if hb.count():
        hb.first.click(); act("choose heating window")
        ws().get_by_role("button", name="Save analysis (new immutable record)").click(); act("Save analysis"); p.wait_for_timeout(2000)
    p.screenshot(path=f"{S}/cl46shots/23_dma_saved.png", full_page=True)
    txt = ws().inner_text()
    for key in ("tan δ", "peak", "Tg", "onset", "°C"):
        m = re.search(re.escape(key), txt)
        if m: print("   ...", txt[max(0, m.start()-80):m.start()+120].replace("\n", " | "))
    print("errors:", errs)
    b.close()
