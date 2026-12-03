import os, sys, json, requests
from playwright.sync_api import sync_playwright
S=sys.argv[1]; ids=json.load(open(f"{S}/ids46.json")); B="http://127.0.0.1:8000"; H={"Origin":B}
spec=requests.post(f"{B}/api/v2/samples/{ids['sid']}/specimens",json={"label":"P-03 legacy unit check"},headers=H).json()["id"]
mid=requests.post(f"{B}/api/v2/specimens/{spec}/measurements",json={"technique":"DMA","method":"temperature_ramp"},headers=H).json()["id"]
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"],args=["--no-sandbox"])
    p=b.new_page(viewport={"width":1440,"height":1000}); p.goto(B); p.wait_for_timeout(700)
    ws=lambda: p.get_by_role("region",name="Thermal analysis workspace")
    p.get_by_role("button",name="Research Workspace",exact=True).click()
    p.get_by_role("combobox",name="Project").select_option(ids["pid"]); p.get_by_role("combobox",name="Sample").select_option(ids["sid"])
    p.get_by_role("button",name="DMA · DSC · Rheology · Tensile",exact=True).click()
    p.get_by_role("combobox",name="Specimen").select_option(label="P-03 legacy unit check"); p.wait_for_timeout(600)
    p.get_by_role("button",name="DMA · temperature_ramp").first.click(); p.wait_for_timeout(1200)
    ws().get_by_label("CSV file / Excel workbook").set_input_files(f"{S}/legacy_mpa_values.csv")
    ws().get_by_role("button",name="Use legacy CSV header mapping").click()
    for name,v in (("Temperature column","T"),("E′ column","Ep"),("E″ column","Epp")): ws().get_by_label(name,exact=True).fill(v)
    unit=ws().get_by_role("combobox",name="Modulus unit")
    print("unit shown before any user choice:", repr(unit.input_value()), "| Store enabled:", ws().get_by_role("button",name="Store file and plot").is_enabled())
    ws().get_by_role("button",name="Store file and plot").click(); p.wait_for_timeout(2500)
    print("alerts:", ws().get_by_role("alert").all_inner_texts())
    bound=ws().get_by_text("This plot and any record you save use",exact=False)
    print("bound:", bound.inner_text() if bound.count() else None)
    hb=ws().get_by_role("button",name="heating",exact=False)
    if hb.count():
        hb.first.click(); ws().get_by_role("button",name="Save analysis (new immutable record)").click(); p.wait_for_timeout(2000)
        t=ws().inner_text(); i=t.find("Analysis ·"); print(t[i:i+500].replace("\n"," | "))
    p.screenshot(path=f"{S}/cl46shots/50_legacy_default_pa.png",full_page=True)
    b.close()
