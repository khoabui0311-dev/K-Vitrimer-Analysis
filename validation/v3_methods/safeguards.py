"""What the researcher entered must not change by itself: units after another column, edits during an import, work in two tabs.

These are the three P0 cases of the review in issue 89. Synthetic data only.

U  another column brings the unit that the file states for it, or none; the curve needs a new confirmation; a unit that differs
   from the file is named; the fit request and the CSV carry 10 MPa, not 10 000 MPa
I  an import that ends late keeps what was typed meanwhile, also in the saved file, and does not enter another analysis
T  two tabs that share their session storage keep two copies of unsaved work, and a reload keeps its own
"""
import json
import math
import tempfile
from pathlib import Path

from playwright.sync_api import expect

BASE = "http://127.0.0.1:8030"
NO_PICKERS = "delete window.showSaveFilePicker; delete window.showOpenFilePicker;"


def table(*columns, header):
    return "\n".join([",".join(h) for h in header] + [",".join(f"{v:.10g}" for v in r) for r in zip(*columns)]) + "\n"


def run(browser, shots, only=None):
    problems, folder = [], Path(tempfile.mkdtemp())

    def new_page(context):
        page = context.new_page()
        page.set_default_timeout(15_000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.goto(BASE)
        return page

    def new_context():
        context = browser.new_context(viewport={"width": 1366, "height": 860}, accept_downloads=True)
        context.add_init_script(NO_PICKERS)
        return context

    def button(page, name, **more):
        return page.get_by_role("button", name=name, **more)

    def load(page, *files, method="Stress relaxation"):
        if page.get_by_role("heading", name="What do you want to analyse?").count():
            button(page, method).click()
        page.set_input_files('input[aria-label="Data files"]', [str(f) for f in files])

    def write(name, text):
        (folder / name).write_text(text, encoding="utf-8")
        return folder / name

    seconds = [.5 * 1.25 ** i for i in range(24)]
    decay = [math.exp(-t / 12) for t in seconds]
    file = write("units 140C.csv", table(seconds, [2 * v for v in decay], [10_000 * v for v in decay], [t / 60 for t in seconds], [5 * v for v in decay],
                                         header=[["Time", "Relaxation modulus", "Other signal", "Clock", "Bare"], ["s", "MPa", "kPa", "min", ""]]))

    one, two = (write(f"{n} {t}C.csv", table(seconds, decay, header=[["Time", "Relaxation modulus"], ["s", "MPa"]]) + end) for n, t, end in (("one", 120, ""), ("two", 160, "\n")))

    def units():
        context = new_context()
        page = new_page(context)
        requests = []
        page.on("request", lambda r: requests.append(r.post_data_json) if r.url.endswith("/stress_relaxation/fit") else None)
        load(page, file)
        unit, column = page.get_by_label("Modulus unit"), page.get_by_label("Modulus column")
        expect(unit).to_have_value("MPa")
        button(page, "Confirm this curve and continue").click()
        button(page, "Data", exact=True).click()
        column.select_option("2")
        expect(unit).to_have_value("kPa")
        expect(page.get_by_text("Confirmed", exact=True)).to_have_count(0)
        page.get_by_label("Time column").select_option("3")
        expect(page.get_by_label("Time unit")).to_have_value("min")
        unit.select_option("MPa")
        expect(page.get_by_text("The file states kPa")).to_be_visible()
        unit.select_option("kPa")
        expect(page.get_by_text("The file states kPa")).to_have_count(0)
        column.select_option("4")
        expect(unit).to_have_value("")
        expect(button(page, "Confirm this curve and continue")).to_be_disabled()
        column.select_option("2")
        button(page, "Confirm this curve and continue").click()
        button(page, "Fit this curve").click()
        expect(page.get_by_text("Current", exact=True)).to_have_count(1)
        pick = requests[-1]["curve"]["pick"]
        assert (pick["modulus_column"], pick["modulus_unit"], pick["time_column"], pick["time_unit"]) == (2, "kPa", 3, "min"), pick
        with page.expect_download() as d:
            button(page, "Download curves (CSV)").click()
        lines = [r.split(",") for r in Path(d.value.path()).read_text(encoding="utf-8-sig").splitlines()]
        head = next(i for i, r in enumerate(lines) if any("mpa" in c.lower() for c in r))
        at, clock = next(i for i, c in enumerate(lines[head]) if "mpa" in c.lower()), next(i for i, c in enumerate(lines[head]) if c.startswith("time"))
        assert math.isclose(float(lines[head + 1][at]), 10 * decay[0], rel_tol=1e-9), lines[head:head + 2]
        assert math.isclose(float(lines[head + 1][clock]), seconds[0], rel_tol=1e-6), lines[head:head + 2]
        context.close()

        # U in the methods that share the column choice
        grid = [float(i) for i in range(20, 60)]
        for method, name, text, what, start, other in (
                ("DMA", "d.csv", table(grid, [2000 - 30 * g for g in grid], [10 + g for g in grid], [9e6 - g for g in grid],
                                       header=[["Temperature", "Storage modulus", "Loss modulus", "Spare"], ["°C", "MPa", "MPa", "kPa"]]), "E′", "MPa", "kPa"),
                ("Rheology", "r.csv", table([.1 * 1.2 ** i for i in range(24)], [1e4 + i for i in range(24)], [1e3 + i for i in range(24)], [10. + i for i in range(24)],
                                            header=[["Angular frequency", "Storage modulus", "Loss modulus", "Spare"], ["rad/s", "Pa", "Pa", "kPa"]]), "G′", "Pa", "kPa"),
                ("TGA", "t.csv", table(grid, [10 - .01 * g for g in grid], [9000 - g for g in grid],
                                       header=[["Temperature", "Mass", "Spare"], ["°C", "mg", "µg"]]), "Mass", "mg", "µg"),
                ("Tensile", "s.csv", table([.1 * i for i in range(40)], [.5 * i for i in range(40)], [700. + i for i in range(40)],
                                           header=[["Strain", "Stress", "Spare"], ["%", "MPa", "kPa"]]), "Stress", "MPa", "kPa"),
                ("DSC", "h.csv", table(grid, [.1 + .001 * g for g in grid], [5 + .01 * g for g in grid],
                                       header=[["Temperature", "Heat Flow", "Spare"], ["°C", "W/g", "mW"]]), "Heat flow", "W/g", "mW"),
                ("IR spectra", "i.csv", table([4000. - 10 * i for i in range(40)], [.1 + .01 * i for i in range(40)], [80. - i for i in range(40)],
                                              header=[["Wavenumber", "Absorbance", "Spare"], ["cm⁻¹", "Absorbance", "%T"]]), "Signal", "Absorbance", ""),  # the scale of a transmittance is asked, not taken
                ("LCE", "l.csv", table([10. * i for i in range(40)], grid, [15 - .01 * i for i in range(40)], [1.5 - .001 * i for i in range(40)],
                                       header=[["Time", "Temperature", "Length", "Spare"], ["s", "°C", "mm", "cm"]]), "Length", "mm", "cm")):
            context = new_context()
            page = new_page(context)
            load(page, write(name, text), method=method)
            unit, column = page.get_by_label(f"{what} unit of").first, page.get_by_label(f"{what} column of").first
            expect(unit).to_have_value(start)
            column.select_option(label=next(t for t in column.locator("option").all_inner_texts() if "Spare" in t))
            expect(unit).to_have_value(other)
            context.close()

    def imports():
        context = new_context()
        page = new_page(context)
        held = []

        def hold(name):
            page.route("**/api/read", lambda route: held.append(route) if route.request.post_data_json["name"] == name else route.continue_())

        load(page, one)
        temperature = page.get_by_label("Temperature of one 120C")
        expect(temperature).to_have_value("120")
        hold("two 160C.csv")
        with page.expect_request("**/api/read"):
            load(page, two)
        temperature.fill("135")
        page.keyboard.press("Enter")
        page.get_by_label("Series of one 120C").fill("Mine")
        page.keyboard.press("Enter")
        held.pop().continue_()
        expect(page.get_by_label("Temperature of two 160C")).to_have_value("160")
        expect(temperature).to_have_value("135")
        expect(page.get_by_label("Series of one 120C")).to_have_value("Mine")
        with page.expect_download() as d:
            button(page, "Save analysis").click()
        saved = folder / "saved.vitrifit"
        d.value.save_as(saved)
        assert sorted(c["temperature"] for c in json.loads(saved.read_text(encoding="utf-8"))["analysis"]["curves"]) == [135, 160]
        # The analysis is closed and another one is opened while its import still runs
        three = write("three 180C.csv", two.read_text(encoding="utf-8") + "\n")
        hold("three 180C.csv")
        with page.expect_request("**/api/read"):
            load(page, three)
        page.set_input_files('input[aria-label="Analysis file"]', str(saved))
        expect(page.locator(".file")).to_contain_text("saved.vitrifit")
        held.pop().continue_()
        expect(page.get_by_text("three 180C.csv was not added")).to_be_visible()
        expect(page.locator("tbody tr")).to_have_count(2)
        expect(page.locator(".file span")).to_have_text("Saved")
        context.close()

    def tabs():
        for first in (0, 1):
            context = new_context()
            page = new_page(context)
            page.reload()
            with context.expect_page() as opened:
                page.evaluate("window.open(location.href)")
            copy = opened.value
            copy.set_default_timeout(15_000)
            expect(copy.get_by_role("heading", name="What do you want to analyse?")).to_be_visible()
            load(page, one)
            load(copy, two)
            for p in (page, copy):
                expect(p.get_by_role("heading", name="Check the data")).to_be_visible()
            page.wait_for_timeout(1500)
            both = [page, copy]
            both.pop(first).close(run_before_unload=False)
            both[0].close(run_before_unload=False)
            page = new_page(context)
            expect(button(page, "Restore")).to_have_count(2)
            button(page, "Restore").first.click()
            expect(page.locator(".file")).to_contain_text("Not saved yet")
            page.wait_for_timeout(1200)
            page.once("dialog", lambda q: q.accept())
            page.reload()  # the same tab finds its own work again, and the other work is still there
            expect(button(page, "Restore")).to_have_count(2)
            button(page, "Restore").nth(0).click()
            expect(page.locator(".file")).to_contain_text("Not saved yet")
            context.close()

    for name, part in (("units", units), ("imports", imports), ("tabs", tabs)):
        if only in (None, name):
            part()
    assert not problems, problems
