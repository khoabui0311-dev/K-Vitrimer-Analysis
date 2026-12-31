"""What was measured, chosen and shown stays what is fitted and exported. These are the four P1 cases of the review in issue 89, and the low window.

Synthetic data only.

M  measured data can be seen, exported as CSV and drawn before anything is confirmed: relaxation without a temperature, DSC without a
   direction, TGA without atmosphere and reference, LCE length without cycles, LCE force without a size. No analysis is requested
Z  t0 = 0, typed and picked on the plot, is a choice of its own: same rows and same relaxation time; an empty field is the zero of the file
P  the plateau chosen for Single KWW comes back after Dual KWW, in the next fit and in the saved file
L  in a low window (a laptop at 150 %) most of the plot and the main button are on screen together, without scrolling
F  a figure can be exported only while the preview shows it: while a preview is delayed, without curves, after an error, in another document
"""
import csv
import io
import json
import math
import tempfile
from pathlib import Path

from playwright.sync_api import expect

from .safeguards import BASE, NO_PICKERS, table

CALCULATIONS = ("/fit", "/kinetics", "/master", "/run", "/cycles", "/find", "/pairs", "/blocking", "/stability")


def run(browser, shots, only=None):
    problems, folder = [], Path(tempfile.mkdtemp())

    def open_page():
        context = browser.new_context(viewport={"width": 1366, "height": 860}, accept_downloads=True)
        context.add_init_script(NO_PICKERS)
        page = context.new_page()
        page.set_default_timeout(15_000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.goto(BASE)
        return page

    def button(page, name, **more):
        return page.get_by_role("button", name=name, **more)

    def load(page, method, *files):
        button(page, method).click()
        page.set_input_files('input[aria-label="Data files"]', [str(f) for f in files])
        expect(page.get_by_role("heading", name="Check the data")).to_be_visible()

    def write(name, text):
        (folder / name).write_text(text, encoding="utf-8")
        return folder / name

    def rows_of(page, name):
        with page.expect_download() as d:
            button(page, name).click()
        return list(csv.DictReader(io.StringIO(Path(d.value.path()).read_text(encoding="utf-8-sig"))))

    def export(page, format="svg"):
        page.get_by_label("File format").select_option(format)
        with page.expect_download() as d:
            button(page, "Export figure").click()
        return Path(d.value.path()).read_bytes()

    seconds = [.5 * 1.25 ** i for i in range(24)]
    relaxation = lambda name, tau=12: write(name, table(seconds, [2 * math.exp(-t / tau) for t in seconds], header=[["Time", "Relaxation modulus"], ["s", "MPa"]]))
    degrees = [25 + i for i in range(120)]

    def measured():
        # (method, file, step that shows the data, CSV button, column and first value of the CSV, words of the caption)
        cases = [
            ("Stress relaxation", relaxation("Material A.csv"), "Fit", "Download measured data (CSV)", "modulus_mpa", 2 * math.exp(-.5 / 12), "not confirmed"),
            ("DSC", write("Material B.csv", table(degrees, [.1 + .001 * t for t in degrees], header=[["Temperature", "Heat Flow"], ["°C", "W/g"]])),
             "Analyse", "Download curves (CSV)", "value", .125, "direction is not stated"),
            ("TGA", write("Material C.csv", table(degrees, [10 - .02 * i for i in range(120)], header=[["Temperature", "Weight"], ["°C", "mg"]])),
             "Analyse", "Download curves (CSV)", "value", 10, "Atmosphere: not stated"),
            ("LCE", write("Material D.csv", table([10 * i for i in range(120)], degrees, [15 - .01 * i for i in range(120)],
                                                  header=[["Time (s)", "Temperature (°C)", "Length (mm)"]])), "Cycles", "Download measured data (CSV)", "length_mm", 15, "not confirmed"),
            ("LCE", write("Material E.csv", table([10 * i for i in range(120)], degrees, [20] * 120, [.02 + .001 * i for i in range(120)],
                                                  header=[["Time", "Temperature", "Length", "Force"], ["s", "°C", "mm", "N"]])), "Blocking force", "Download measured force (CSV)", "force_n", .02, "Nothing is subtracted")]
        for method, file, step, csv_button, column, first, caption in cases:
            page = open_page()
            asked = []
            page.on("request", lambda r: asked.append(r.url) if r.url.endswith(CALCULATIONS) else None)
            load(page, method, file)
            if method == "TGA":  # what 100 % is, is still open, so the mass stays in the unit of the file
                page.get_by_label("What 100 % is for Material C").select_option("row")
            expect(button(page, "Confirm this")).to_be_visible()
            button(page, "View without confirming").click()
            if page.locator("nav button[aria-current=step]").inner_text() != step:
                button(page, step, exact=True).click()
            expect(page.locator(".chart .scatterlayer .trace").first).to_be_attached()
            rows = rows_of(page, csv_button)
            assert len(rows) == (24 if method == "Stress relaxation" else 120), (method, len(rows))
            assert math.isclose(float(rows[0][column]), first, rel_tol=1e-9), (method, rows[0])
            button(page, "Figure", exact=True).click()
            expect(page.locator("img.paper")).to_be_visible()
            expect(page.locator(".caption")).to_contain_text(caption)
            assert b"<svg" in export(page), method
            if shots:
                page.screenshot(path=str(shots / f"measured {file.stem}.png"))
            assert not asked, (method, asked)
            page.context.close()

    def zero():
        clock = [-5, -4, -3, -2, -1] + [.5 * i for i in range(76)]
        file = write("Loading 140C.csv", table(clock, [.1 * abs(t) if t < 0 else 2 * math.exp(-t / 12) for t in clock], header=[["Time", "Relaxation modulus"], ["s", "MPa"]]))
        page, fits = open_page(), []
        load(page, "Stress relaxation", file)
        button(page, "Confirm this curve and continue").click()
        page.locator("tbody tr").first.get_by_role("button").first.click()
        page.get_by_label("Model", exact=True).select_option("Maxwell")
        field, source = page.get_by_label("t₀ in the file (s)"), page.get_by_label("Time counts from")

        def fit():
            with page.expect_response("**/stress_relaxation/fit") as answer:
                page.locator("aside button.primary").click()
            body = answer.value.json()
            fits.append((answer.value.request.post_data_json["curve"]["pick"].get("time_zero", "absent"), body.get("mapping", {}).get("source_rows"), body.get("results", {}).get("tau_s")))

        field.fill("2")
        page.keyboard.press("Enter")
        field.fill("0")
        page.keyboard.press("Enter")
        expect(field).to_have_value("0")
        fit()
        field.fill("")
        page.keyboard.press("Enter")
        expect(source).to_have_value("file")
        with page.expect_response("**/stress_relaxation/fit") as refused:
            page.locator("aside button.primary").click()
        assert refused.value.status == 422 and "time_zero" not in refused.value.request.post_data_json["curve"]["pick"]
        page.get_by_label("Log time").uncheck()
        button(page, "Pick t₀ on the plot").click()
        page.wait_for_timeout(500)
        spot = page.evaluate("""() => { const el = document.querySelector('.chart'), xa = el._fullLayout.xaxis, ya = el._fullLayout.yaxis, b = el.getBoundingClientRect();
          const d = el.data.find(d => d.mode === 'markers' && d.x.includes(0)), n = d.x.indexOf(0); return [b.x + xa._offset + xa.l2p(0), b.y + ya._offset + ya.l2p(d.y[n])]; }""")
        page.mouse.move(*spot)
        page.wait_for_timeout(200)
        page.mouse.click(*spot)
        expect(field).to_have_value("0")
        fit()
        assert fits[0] == fits[1] and fits[0][0] == 0 and len(fits[0][1]) == 76 and math.isclose(fits[0][2], 12, rel_tol=1e-6), fits
        page.context.close()

    def plateau():
        page = open_page()
        load(page, "Stress relaxation", relaxation("Material A 140C.csv"))
        button(page, "Confirm this curve and continue").click()
        model, mode, value = page.get_by_label("Model", exact=True), page.get_by_label("Long-time plateau"), page.get_by_label("Fixed plateau (MPa)")
        mode.select_option("Fixed")
        value.fill("0.2")
        page.keyboard.press("Enter")
        model.select_option("Dual_KWW")
        expect(mode).to_have_value("Zero")
        expect(mode).to_be_disabled()
        with page.expect_download() as d:
            button(page, "Save analysis").click()
        saved = folder / "plateau.vitrifit"
        d.value.save_as(saved)
        button(page, "VitriFit").click()
        page.set_input_files('input[aria-label="Analysis file"]', str(saved))
        button(page, "Fit", exact=True).click()
        model.select_option("Single_KWW")
        expect(mode).to_have_value("Fixed")
        expect(value).to_have_value("0.2")
        with page.expect_request("**/stress_relaxation/fit") as asked:
            page.locator("aside button.primary").click()
        assert asked.value.post_data_json["method"] == {"model": "Single_KWW", "component": "characteristic", "plateau_mode": "Fixed", "fixed_plateau_mpa": .2}
        mode.select_option("Zero")
        mode.select_option("Fixed")
        expect(value).to_have_value("0.2")
        page.context.close()

    def preview():
        page = open_page()
        load(page, "Stress relaxation", *[relaxation(f"Material A {t}C.csv", 12 * 160 / t) for t in (140, 160, 180)])
        button(page, "Confirm 3 curves and continue").click()
        button(page, "Fit all 3 curves").click()
        expect(page.get_by_text("Current", exact=True)).to_have_count(3)
        button(page, "Figure", exact=True).click()
        ready, waiting, image = button(page, "Export figure"), button(page, "Updating the preview…"), page.locator("img.paper")
        expect(ready).to_be_enabled()
        held, old = [], image.get_attribute("src")
        page.route("**/figure/preview", lambda route: held.append(route))
        with page.expect_request("**/figure/preview"):
            page.get_by_label("Show 180 °C").uncheck()
        expect(waiting).to_be_disabled()
        expect(image).to_have_attribute("aria-busy", "true")
        expect(page.get_by_text("The preview is being updated.")).to_be_visible()
        assert image.get_attribute("src") == old
        held.pop().continue_()
        expect(ready).to_be_enabled()
        expect(image).to_have_attribute("aria-busy", "false")
        assert image.get_attribute("src") != old
        content = export(page).decode()
        assert "140 °C" in content and "160 °C" in content and "180 °C" not in content
        # A preview that cannot be drawn leaves nothing to export, and the next change can repair it
        page.unroute("**/figure/preview")
        for t in (140, 160):
            page.get_by_label(f"Show {t} °C").uncheck()
        expect(page.get_by_role("alert")).to_be_visible()
        expect(image).to_have_count(0)
        expect(ready).to_be_disabled()
        page.get_by_label("Show 160 °C").check()
        expect(image).to_be_visible()
        expect(ready).to_be_enabled()
        # Another document never shows the figure of the one before
        with page.expect_download() as d:
            button(page, "Save analysis").click()
        saved = folder / "figure.vitrifit"
        d.value.save_as(saved)
        page.route("**/figure/preview", lambda route: held.append(route))
        page.set_input_files('input[aria-label="Analysis file"]', str(saved))
        expect(page.locator(".file")).to_contain_text("figure.vitrifit")
        with page.expect_request("**/figure/preview"):
            button(page, "Figure", exact=True).click()
        expect(waiting).to_be_disabled()
        expect(image).to_have_count(0)
        held.pop().continue_()
        expect(ready).to_be_enabled()
        page.context.close()

    def low():
        page = open_page()
        page.set_viewport_size({"width": 911, "height": 512})
        load(page, "Stress relaxation", relaxation("Material A 140C.csv"))
        button(page, "Confirm this curve and continue").click()
        for step, plot in (("Fit", ".chart"), ("Figure", "img.paper")):
            button(page, step, exact=True).click()
            expect(page.locator(plot)).to_be_visible()
            box, main = page.locator(plot).bounding_box(), page.locator("aside button.primary").bounding_box()
            assert 512 - box["y"] > .8 * box["height"] and main["y"] + main["height"] < 512, (step, box, main)
        page.context.close()

    for name, part in (("low", low), ("measured", measured), ("zero", zero), ("plateau", plateau), ("preview", preview)):
        if only in (None, name):
            part()
    assert not problems, problems
