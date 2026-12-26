"""CX-67 assertions run inside the existing thermal/FTIR cumulative gates."""
import json
import os
from pathlib import Path
from playwright.sync_api import expect
from validation.workspace_nav import open_older_viewer


def open_axis(scope, index):
    props = scope if (scope.get_attribute("class") or "").find("axis-properties") >= 0 else None
    if props is not None and props.get_attribute("open") is None:   # CL-66: FTIR Axis Properties start collapsed
        props.locator("summary").first.click()
    editor = scope.locator(".axis-editor").nth(index)
    if editor.get_attribute("open") is None:
        editor.locator("summary").click()
    return editor


def capture(page, name):
    folder = os.environ.get("CX67_SCREENSHOTS")
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
        # Wait for Plotly's transient download notices to dismiss naturally.
        page.locator('.plotly-notifier .notifier-note').first.wait_for(state='hidden', timeout=15000)
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(Path(folder) / (name + ".png")))


def thermal_raw_axes(page, scope):
    page.set_viewport_size({"width":1366,"height":768})
    props = scope.locator(".axis-properties")
    props.get_by_role("combobox", name="X variable", exact=True).select_option("row")
    props.get_by_role("button", name="Apply display settings").click()
    plot = scope.locator(".js-plotly-plot")
    # Deliberately conflicting pointIndex: the model must use canonical source-row metadata.
    plot.evaluate("el=>el.emit('plotly_selected',{points:[{pointIndex:999,customdata:el.data[0].customdata[20]},{pointIndex:998,customdata:el.data[1].customdata[40]}]})")
    scope.get_by_role("button", name="Apply selection", exact=False).click()
    assert scope.get_by_label("Window rows", exact=True).input_value() == "20–40"
    props.get_by_role("checkbox", name="X reverse axis", exact=True).check()
    props.get_by_role("button", name="Apply display settings").click()
    assert scope.get_by_label("Window rows", exact=True).input_value() == "20–40"
    assert scope.get_by_role("checkbox", name="I confirm temperature").is_checked()
    # Restore the original scientifically selected window, without reimporting anything.
    scope.get_by_role("button", name="Segment 1: heating", exact=False).click()
    props.get_by_role("combobox", name="X variable", exact=True).select_option("temperature")
    props.get_by_role("button", name="Apply display settings").click()


def thermal_saved_axes(page, scope):
    page.set_viewport_size({"width":1366,"height":768})
    props = scope.locator(".axis-properties")
    plot = scope.locator(".js-plotly-plot")
    with page.expect_download() as downloaded:
        scope.get_by_role("button", name="Export saved observations CSV").click()
    original = downloaded.value.path().read_bytes()
    assert plot.evaluate('el=>el.data[1].line.dash') == 'dot'
    assert plot.evaluate('el=>el.data[2].line.dash') == 'dash'
    writes = []
    listener = lambda req: writes.append(req.url) if req.method in ("POST","PUT","DELETE","PATCH") and "/api/" in req.url else None
    page.on("request", listener)
    y1 = open_axis(props, 1)
    y1.get_by_role("combobox", name="Y1 range", exact=True).select_option("manual")
    y1.get_by_label("Y1 minimum", exact=False).fill("1")
    y1.get_by_label("Y1 maximum", exact=False).fill("3000")
    y1.get_by_label("Y1 tick spacing", exact=False).fill("500")
    y2 = open_axis(props, 2)
    y2.get_by_role("combobox", name="Y2 scale", exact=True).select_option("log")
    y2.get_by_role("combobox", name="Y2 range", exact=True).select_option("manual")
    y2.get_by_label("Y2 minimum", exact=False).fill("0")
    y2.get_by_label("Y2 maximum", exact=False).fill("10")
    props.get_by_role("button", name="Apply display settings").click()
    expect(props.get_by_role("alert")).to_contain_text("positive")
    assert plot.evaluate("el=>el._fullLayout.yaxis2.type") == "linear"
    y2.get_by_label("Y2 minimum", exact=False).fill("0.001")
    props.get_by_role("button", name="Apply display settings").click()
    expect(props.get_by_role("alert")).to_have_count(0)
    page.wait_for_function("document.querySelector('.thermal-studio .js-plotly-plot')._fullLayout.yaxis2.type==='log'")
    assert plot.evaluate("el=>el.layout.yaxis.range") == [0, __import__('math').log10(3000)]
    assert plot.evaluate("el=>el.layout.yaxis.dtick") == "L500"
    assert plot.evaluate("el=>el.layout.yaxis2.range") == [-3,1]
    # Reject mixing a dimensionless trace with MPa on the same axis.
    y1.get_by_role("checkbox", name="Y1 tan δ", exact=True).check()
    props.get_by_role("button", name="Apply display settings").click()
    expect(props.get_by_role("alert")).to_contain_text("Incompatible")
    y1.get_by_role("checkbox", name="Y1 tan δ", exact=True).uncheck()
    props.get_by_role("button", name="Apply display settings").click()
    # Unit changes reset the draft range, rather than reinterpreting MPa limits as GPa.
    y1.get_by_role("combobox", name="Y1 display unit", exact=True).select_option("GPa")
    assert y1.get_by_role("combobox", name="Y1 range", exact=True).input_value() == "auto"
    props.get_by_role("button", name="Apply display settings").click()
    assert "(GPa)" in plot.evaluate("el=>el.layout.yaxis.title.text")
    with page.expect_download() as downloaded:
        scope.get_by_role("button", name="Export saved observations CSV").click()
    assert downloaded.value.path().read_bytes() == original
    assert not writes, writes
    page.remove_listener("request", listener)
    # Capture actual UI and reset independently; figure export must use the shown axes.
    for width,height in ((1280,720),(1366,768),(685,499)):
        page.set_viewport_size({"width":width,"height":height})
        page.evaluate("window.scrollTo(0,0);document.querySelectorAll('.workspace-center,.workspace-property-scroll').forEach(e=>e.scrollTop=0)")
        page.wait_for_timeout(200)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        capture(page,f"dma-axis-{width}x{height}")
        if width == 685:
            x=open_axis(props,0)
            x.get_by_role('combobox',name='X range',exact=True).select_option('manual')
            x.get_by_label('X minimum',exact=False).focus()
            page.keyboard.press('Tab')
            assert page.evaluate("""()=>{const el=document.activeElement,r=el.getBoundingClientRect();
              return el.closest('label')?.textContent.includes('X maximum') &&
              document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===el;}""")
            x.get_by_role('combobox',name='X range',exact=True).select_option('auto')
    page.set_viewport_size({"width":1366,"height":768})
    x=open_axis(props,0)
    x.get_by_role('checkbox',name='X reverse axis',exact=True).check()
    y2.get_by_role("button", name="Reset Y2 to automatic range").click()
    assert plot.evaluate("el=>el.layout.yaxis2.autorange") is True
    assert plot.evaluate('el=>el.layout.xaxis.autorange') is True
    assert x.get_by_role('checkbox',name='X reverse axis',exact=True).is_checked()
    x.get_by_role('checkbox',name='X reverse axis',exact=True).uncheck()
    plot.hover()
    with page.expect_download() as downloaded:
        plot.locator('.modebar-btn[data-title="Download plot"]').click()
    assert downloaded.value.suggested_filename.endswith(".svg")
    svg=downloaded.value.path().read_text(encoding="utf-8")
    assert "GPa" in svg and "Temperature" in svg
    print("PASS CX-67 thermal axes: row identity, dual log axes, rejection, unit conversion, unchanged CSV/analysis requests, SVG and narrow viewports")


def ftir_axes(page):
    scope=page.locator(".ftir-studio .studio-workspace")
    props=scope.locator(".axis-properties")
    plot=scope.locator(".js-plotly-plot")
    with page.expect_download() as downloaded:
        scope.get_by_role("button",name="Download exact result JSON").click()
    result=json.loads(downloaded.value.path().read_text())
    assert plot.evaluate('el=>el.data[2].marker.size') == 10
    assert plot.evaluate("el=>el._fullLayout.xaxis.range[0]>el._fullLayout.xaxis.range[1]")
    x=open_axis(props,0)
    x.get_by_role("combobox",name="X range",exact=True).select_option("manual")
    x.get_by_label("X minimum",exact=False).fill("100")
    x.get_by_label("X maximum",exact=False).fill("104")
    x.get_by_label("X tick spacing",exact=False).fill("1")
    props.get_by_role("button",name="Apply display settings").click()
    assert plot.evaluate("el=>el.layout.xaxis.range") == [104,100]
    x.get_by_role("combobox",name="X scale",exact=True).select_option("log")
    props.get_by_role("button",name="Apply display settings").click()
    assert plot.evaluate("el=>el.layout.xaxis.range[0]>el.layout.xaxis.range[1]")
    # Display variable changes never reset or rewrite the exact analytical result.
    x.get_by_role("combobox",name="X variable",exact=True).select_option("row")
    props.get_by_role("button",name="Apply display settings").click()
    assert props.get_by_text("zero/negative",exact=False).count() >= 1
    assert plot.evaluate("el=>el.data[0].x[0]") is None
    plot.hover()
    with page.expect_download() as downloaded:
        plot.locator('.modebar-btn[data-title="Download plot"]').click()
    svg=downloaded.value.path().read_text(encoding="utf-8")
    assert "Display gaps (source unchanged)" in svg and "Series 1" in svg
    with page.expect_download() as downloaded:
        scope.get_by_role("button",name="Download exact result JSON").click()
    assert json.loads(downloaded.value.path().read_text()) == result
    x.get_by_role("combobox",name="X variable",exact=True).select_option("axis")
    x.get_by_role("combobox",name="X scale",exact=True).select_option("linear")
    props.get_by_role("button",name="Apply display settings").click()
    for width,height in ((1280,720),(1366,768),(685,499)):
        page.set_viewport_size({"width":width,"height":height})
        page.evaluate("window.scrollTo(0,0);document.querySelectorAll('.workspace-center,.workspace-property-scroll').forEach(e=>e.scrollTop=0)")
        page.wait_for_timeout(200)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        capture(page,f"ftir-axis-{width}x{height}")
    page.set_viewport_size({"width":1440,"height":1000})
    print("PASS CX-67 FTIR axes: reversed actual-unit limits, row-variable log gaps and byte-identical exact results")


def dsc_axes(page, scope):
    props=scope.locator(".axis-properties")
    plot=scope.locator(".js-plotly-plot")
    original=plot.evaluate("el=>[...el.data[0].y]")
    drawer=scope.locator('.source-drawer')
    if drawer.get_attribute('open') is not None:
        drawer.locator('summary').first.click()
    y1=open_axis(props,1)
    y1.get_by_role("combobox",name="Y1 display unit",exact=True).select_option("W")
    y1.get_by_role("combobox",name="Y1 range",exact=True).select_option("manual")
    y1.get_by_label("Y1 minimum",exact=False).fill("-0.01")
    y1.get_by_label("Y1 maximum",exact=False).fill("0.01")
    props.get_by_role("button",name="Apply display settings").click()
    assert plot.evaluate("el=>el.layout.yaxis.range") == [-.01,.01]
    converted=plot.evaluate("el=>[...el.data[0].y]")
    assert all(abs(a/1000-b)<1e-14 for a,b in zip(original,converted))
    for width,height in ((1280,720),(1366,768)):
        page.set_viewport_size({"width":width,"height":height})
        page.evaluate("window.scrollTo(0,0);document.querySelectorAll('.workspace-center,.workspace-property-scroll').forEach(e=>e.scrollTop=0)")
        page.wait_for_timeout(200)
        capture(page,f"dsc-axis-{width}x{height}")
    y1.get_by_role("combobox",name="Y1 display unit",exact=True).select_option("mW")
    props.get_by_role("button",name="Apply display settings").click()
    assert plot.evaluate("el=>[...el.data[0].y]") == original
    print("PASS CX-67 DSC axes: W/mW display conversion, signed manual limits and exact restoration")


def plot_zoom(page, scope):
    plot=scope.locator('.js-plotly-plot')
    original=plot.evaluate('el=>[...el._fullLayout.xaxis.range]')
    plot.hover()
    plot.locator('.modebar-btn[data-title="Zoom"]').click()
    box=plot.locator('.nsewdrag').bounding_box()
    page.mouse.move(box['x']+box['width']*.2,box['y']+box['height']*.2)
    page.mouse.down()
    page.mouse.move(box['x']+box['width']*.8,box['y']+box['height']*.8,steps=8)
    page.mouse.up()
    page.wait_for_timeout(250)
    zoomed=plot.evaluate('el=>[...el._fullLayout.xaxis.range]')
    assert zoomed != original
    # Draft edits trigger React renders without resetting the displayed zoom.
    x=open_axis(scope.locator('.axis-properties'),0)
    x.get_by_role('checkbox',name='X reverse axis',exact=True).check()
    assert plot.evaluate('el=>[...el._fullLayout.xaxis.range]') == zoomed
    x.get_by_role('checkbox',name='X reverse axis',exact=True).uncheck()
    plot.hover()
    plot.locator('.modebar-btn[data-title="Reset axes"]').click()
    page.wait_for_timeout(250)
    restored=plot.evaluate('el=>[...el._fullLayout.xaxis.range]')
    assert all(abs(a-b)<1e-10 for a,b in zip(original,restored))
    print('PASS CX-67 actual drag zoom, persistence through draft edits and modebar reset')


def large_plot_draft(page, scope, count, started, label):
    import time
    plot=scope.locator('.js-plotly-plot').first
    page.wait_for_function("n=>{const el=document.querySelector('.studio-workspace .js-plotly-plot');return el?.data?.[0]?.x.length===n&&el?.calcdata?.[0]?.length===n;}",arg=count,timeout=90000)
    plot.locator('.main-svg').first.wait_for(timeout=90000)
    loaded=time.perf_counter()-started
    # Identity is the regression guard: changing a draft must not copy/rebuild
    # the maximum-sized display arrays or trigger a new scientific request.
    plot.evaluate('el=>{window.cx67LargeX=el.data[0].x;window.cx67LargeY=el.data[0].y}')
    props=scope.locator('.axis-properties').first
    x=open_axis(props,0)
    start=time.perf_counter()
    x.get_by_role('combobox',name='X range',exact=True).select_option('manual',timeout=30000)
    x.get_by_label('X minimum',exact=False).fill('1',timeout=30000)
    page.wait_for_timeout(100)
    edit=time.perf_counter()-start
    assert plot.evaluate('el=>el.data[0].x===window.cx67LargeX&&el.data[0].y===window.cx67LargeY')
    assert edit < 5, (label,edit)
    print(f'PASS CX-67 maximum {label}: {count} points retained; import/render {loaded:.2f}s; draft edit {edit:.2f}s; arrays reused')


def large_ftir(page, base):
    import time
    page.goto(base)
    open_older_viewer(page, "FTIR")
    raw=('axis,signal\n'+''.join(f'{200000-i},{1+(i%997)/1000:.3f}\n' for i in range(200000))).encode()
    page.get_by_label('Spectrum file').set_input_files({'name':'synthetic-max-ftir.csv','mimeType':'text/csv','buffer':raw})
    for label,value in [('Encoding','utf-8'),('Delimiter',','),('Decimal mark','.'),('Axis unit','cm-1'),('Signal','absorbance')]:
        page.get_by_role('combobox',name=label,exact=True).select_option(value)
    page.get_by_label('Header rows').fill('1')
    started=time.perf_counter()
    page.get_by_role('button',name='Confirm units & preview').click()
    large_plot_draft(page,page.locator('.ftir-studio .studio-workspace'),200000,started,'FTIR')
