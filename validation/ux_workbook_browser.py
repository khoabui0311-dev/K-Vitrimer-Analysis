"""Several files at once, proposals that need a decision, and typed settings that stay. Built app, synthetic data, temporary library.

    OUT=shots python validation/ux_workbook_browser.py [queue|settings]
"""
import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation import ux_workbook_speed as speed  # noqa: E402

LINES = speed.curve(160)


def write(name, header, lines=LINES):
    folder = fs02.OUT / "queue"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(("\r\n".join([*header, *lines]) + "\r\n").encode("utf-8"))
    return path


def state(u): return dict(u.p.evaluate("()=>[...document.querySelectorAll('[data-file-state]')].map(r=>[r.querySelector('button').innerText,r.dataset.fileState])"))
def row(u, name): return u.p.locator("[data-file-state]").filter(has=u.p.get_by_role("button", name=name, exact=True))
def press(u, start): u.p.get_by_role("button", name=start, exact=False).first.click()


def settled(u, n):
    u.p.wait_for_function("n=>{const r=[...document.querySelectorAll('[data-file-state]')];return r.length===n&&r.every(x=>x.dataset.fileState!=='reading')&&!document.querySelector('.loading')}", arg=n)


def workbook(u):
    """The sheets as the browser tab holds them."""
    u.p.wait_for_timeout(500)
    return json.loads(u.p.evaluate("()=>sessionStorage['vitrifit.workbook.quick']"))


def queue(u, fixture):
    head = ["Time (s),Relaxation modulus (MPa)"]
    good, unclear = write("P_140C.csv", head, speed.curve(140)), write("P_160C.csv", ["Time,Modulus", "s,MPa"])
    empty, one = write("empty_180C.csv", head, []), write("one.csv", ["Time (s)"], ["1", "2", "3"])
    tail = write("P_200C.csv", head, [*LINES, "Operator,Synthetic"])
    copy = write("copy_140C.csv", head, speed.curve(140))
    two = write("P_120C_130C.csv", head)
    bad = fs02.OUT / "queue" / "broken.xlsx"
    bad.write_bytes(b"not a workbook")
    u.p.goto(u.base)
    u.b("Workbook").first.click()
    u.f("Open data file").set_input_files([good, unclear, empty, one, tail, copy, two, bad])
    settled(u, 8)
    assert state(u) == {"P_140C.csv": "review", "P_160C.csv": "review", "empty_180C.csv": "refused", "one.csv": "refused", "P_200C.csv": "review",
                        "copy_140C.csv": "review", "P_120C_130C.csv": "review", "broken.xlsx": "refused"}, state(u)
    for name, reason in (("empty_180C.csv", "No data rows were found"), ("one.csv", "Only one column"), ("broken.xlsx", "could not be opened. Re-save it"),
                         ("P_200C.csv", "after the table is not imported"), ("P_200C.csv", "1 left out"), ("copy_140C.csv", "Same content as “P_140C.csv”"),
                         ("P_120C_130C.csv", "Several temperatures are stated"), ("P_160C.csv", "Choose the quantity")):
        assert reason in row(u, name).inner_text(), (name, row(u, name).inner_text())
    assert u.f("Accept broken.xlsx").is_disabled() and u.f("Accept empty_180C.csv").is_disabled()
    assert u.f("Temperature of P_120C_130C.csv").input_value() == "" and u.f("Temperature of P_140C.csv").input_value() == "140"
    u.p.screenshot(path=fs02.OUT / "queue-reasons.png", full_page=True)
    # Nothing exists before it is accepted, and accepting all leaves the files that need a look.
    assert not workbook(u)["datasets"]
    press(u, "Accept all without notes (1)")
    assert [k for k, v in state(u).items() if v == "accepted"] == ["P_140C.csv"]
    # A change takes the acceptance back.
    u.f("Temperature of P_140C.csv").fill("141")
    assert state(u)["P_140C.csv"] == "review" and "entered by you" in row(u, "P_140C.csv").inner_text()
    u.f("Temperature of P_140C.csv").fill("14O")
    assert "“14O” is not a number" in row(u, "P_140C.csv").inner_text() and u.f("Accept P_140C.csv").is_disabled()
    u.f("Temperature of P_140C.csv").fill("141")
    u.f("Accept P_140C.csv").click()
    u.f("Accept P_200C.csv").click()
    u.f("Leave out copy_140C.csv").click()
    press(u, "Import accepted files (2)")
    u.p.get_by_text("2 files imported.", exact=False).wait_for()
    assert set(state(u)) == {"P_160C.csv", "empty_180C.csv", "one.csv", "copy_140C.csv", "P_120C_130C.csv", "broken.xlsx"}
    wb = workbook(u)
    a, b = wb["datasets"]
    assert [[c["name"], c["quantity"], c["unit"]] for c in a["columns"]] == [["Time", "Time", "s"], ["Relaxation modulus", "Relaxation modulus", "MPa"]]
    assert a["cells"] == [line.split(",") for line in speed.curve(140)] and b["cells"] == [line.split(",") for line in LINES]
    assert wb["relaxation"][a["key"]]["temp"] == "141" and wb["relaxation"][b["key"]]["temp"] == "200"
    for d, path in ((a, good), (b, tail)):
        assert base64.b64decode(d["sourceBase64"]) == path.read_bytes() and d["file"]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    # A repaired connection: the same file is read again, the others keep their state.
    u.p.route("**/numeric/workbook/read", lambda r: r.abort())
    row(u, "broken.xlsx").get_by_role("button", name="Try again").click()
    settled(u, 6)
    u.p.unroute("**/numeric/workbook/read")
    row(u, "broken.xlsx").get_by_role("button", name="Try again").click()
    settled(u, 6)
    assert "could not be opened" in row(u, "broken.xlsx").inner_text()
    # The mapping is corrected for one file only.
    row(u, "P_160C.csv").get_by_role("button", name="P_160C.csv", exact=True).click()
    u.f("Quantity of column B").fill("Relaxation modulus")
    u.f("Accept P_160C.csv").click()
    press(u, "Import accepted files (1)")
    u.p.get_by_text("3 files imported.", exact=False).wait_for()
    for name in ("empty_180C.csv", "one.csv", "P_120C_130C.csv", "broken.xlsx"):
        u.f("Leave out " + name).click()
    press(u, "Close without the other files")
    # The same headers later: offered, not applied.
    again = write("Q_150C.csv", ["Time,Modulus", "s,MPa"], speed.curve(150))
    u.f("Open data file").set_input_files([again, write("R_170C.csv", ["Time,Modulus", "min,MPa"])])
    settled(u, 2)
    assert u.f("Quantity of column B").input_value() == ""
    assert u.p.get_by_text("Accept all without notes (0)").count() == 1
    press(u, "Use the settings you confirmed before")
    assert u.f("Quantity of column B").input_value() == "Relaxation modulus"
    assert "B Modulus" in row(u, "R_170C.csv").inner_text()      # other headers: untouched
    u.b("Cancel").click()
    # One file keeps the earlier dialog. Its proposals are used only when ticked.
    u.f("Open data file").set_input_files(good)
    tick = u.p.get_by_role("checkbox", name="Use what the headers", exact=False)
    tick.wait_for()
    assert not tick.is_checked()
    tick.check()
    assert u.f("Temperature").input_value() == "140"
    u.b("Create dataset and plot").click()
    u.p.get_by_role("tab", name="P_140C").nth(1).wait_for()
    assert workbook(u)["datasets"][-1]["columns"][0]["quantity"] == "Time"
    print("Queue: 8 files with their own reasons and decisions; rows, bytes and hashes as in the files; memory only offered", flush=True)


def settings(u, fixture):
    """Typed settings after edits and a refused fit; every missing item is named beside its control."""
    paths = [write("S_140C.csv", ["Time (s),Relaxation modulus (MPa)"], speed.curve(140)), write("S_b.csv", ["Time,Modulus"], LINES)]
    u.p.goto(u.base)
    u.b("Workbook").first.click()
    u.f("Open data file").set_input_files(paths)
    settled(u, 2)
    assert "Not set: unit of column A, quantity of column B, unit of column B, temperature." in row(u, "S_b.csv").inner_text(), row(u, "S_b.csv").inner_text()
    u.f("Accept S_140C.csv").click()
    u.f("Accept S_b.csv").click()
    press(u, "Import accepted files (2)")
    u.p.get_by_role("tab", name="S_b").wait_for()
    speed.tool(u, "Stress relaxation")
    line = u.p.get_by_role("table", name="Prepare datasets").locator("tr").filter(has_text="S_b")
    assert "Enter the temperature." in line.inner_text() and "Column A has no unit." in line.inner_text(), line.inner_text()
    assert "Ready" not in u.p.locator(".sr").inner_text()
    u.b("Fit selected (2)").click()
    alert = u.p.locator(".sr [role=alert]").inner_text()
    assert alert.startswith("Not fitted. S_b:") and "Enter the temperature." in alert, alert
    assert u.f("Temperature S_140C").input_value() == "140"       # kept after the refusal
    line.get_by_role("button", name="S_b").click()
    u.p.screenshot(path=fs02.OUT / "missing-fields.png")
    assert u.p.get_by_text("The curve appears when", exact=False).count() == 1 and u.p.get_by_text("Incompatible display units", exact=False).count() == 0
    u.f("Unit of the time column").select_option("s")
    assert u.f("Unit of the modulus column").count() == 0           # no modulus column is chosen yet
    u.p.locator(".sr-fields select").nth(1).select_option(index=2)
    u.b("Declare as Relaxation modulus").click()
    u.f("Unit of the modulus column").select_option("MPa")
    u.f("Temperature S_b").fill("160")
    assert u.p.locator(".sr-missing").count() == 0
    u.f("Exclude rows").fill("5")
    u.f("End (s)").fill("900")
    with u.p.expect_response(lambda r: r.url.endswith("/relaxation/preview") and r.request.post_data_json["mapping"]["temperature"] == 160) as reply:
        u.b("Fit selected (2)").click()
    sent = reply.value.request.post_data_json["mapping"]
    assert sent["excluded_rows"] == [5] and sent["end_s"] == 900 and sent["temperature_unit"] == "°C" and sent["model"] == "Single_KWW", sent
    u.p.wait_for_function("()=>document.querySelector('.sr-chart .js-plotly-plot')?.data?.length===4")
    # An edited sheet loses its fit, never its settings.
    u.b("← Back to workbook").click()
    u.p.get_by_role("tab", name="S_b").click()
    u.p.get_by_label("Row 60 column B", exact=True).fill("0.0001")
    speed.tool(u, "Stress relaxation")
    table = u.p.get_by_role("table", name="Series fits").locator("tr").filter(has_text="S_b")
    assert "The sheet changed after the fit. Fit again." in table.inner_text(), table.inner_text()
    u.p.locator(".sr-title nav button").nth(0).click()
    assert [u.f(n).input_value() for n in ("Temperature S_b", "Exclude rows", "End (s)")] == ["160", "5", "900"]
    # Moved rows: a row number would now mean another measurement.
    u.b("← Back to workbook").click()
    u.p.get_by_label("Row 2 column B", exact=True).click()
    u.b("Delete row").click()
    speed.tool(u, "Stress relaxation")
    u.p.get_by_text("Rows were inserted or deleted, so the row limits and excluded rows were cleared.", exact=False).wait_for()
    assert [u.f(n).input_value() for n in ("Temperature S_b", "Exclude rows", "End (s)")] == ["160", "", "900"]
    print("Settings: kept after refusal and edits, cleared only where rows moved; missing items named and declared in place", flush=True)


PARTS = {"queue": (queue, 8000), "settings": (settings, 5173)}
for name, (work, port) in PARTS.items():
    setattr(fs02, "wbq_" + name, work)
    fs02.PORTS["wbq_" + name] = port
if __name__ == "__main__":
    if sys.argv[1:]:
        fs02.run("wbq_" + sys.argv[1])
    else:
        jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in PARTS]
        sys.exit(max(job.wait() for job in jobs))
