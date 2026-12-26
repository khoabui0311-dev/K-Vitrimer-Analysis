"""The findings of the independent review of 2e813ef, each with literal expected values. Built app, synthetic data, temporary library.

    OUT=shots python validation/ux_workbook_review_browser.py [identity|doubts|headerless|focus]

Every case is run and listed, also after a failure, so that one run on an old version shows all of its findings.
"""
import base64
import hashlib
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.ux_workbook_browser import press, row, settled, state, workbook  # noqa: E402
from validation.ux_workbook_speed import tool  # noqa: E402

# Straight, exact numbers that no code of the app has produced: 61 rows, time = row - 1, modulus = 2 - (row - 1) / 50.
FIRST = [f"{i},{(100 - i) / 50}" for i in range(61)]
# Another curve with the same number of rows: time = 2 (row - 1), modulus = 5 - (row - 1) / 20.
SECOND = [f"{2 * i}\t{(100 - i) / 20}" for i in range(61)]
HEAD = ["Time (s),Relaxation modulus (MPa)"]


class Cases:
    def __init__(self, name): self.name, self.bad, self.n = name, [], 0

    def same(self, what, got, want):
        self.n += 1
        print("ok  " if got == want else "FAIL", what, "" if got == want else f"| expected {want!r}, got {got!r}", flush=True)
        if got != want:
            self.bad.append(what)

    def end(self): assert not self.bad, f"{self.name}: {len(self.bad)} of {self.n} fail"


def write(name, header, lines=FIRST):
    folder = fs02.OUT / "review-files"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(("\n".join([*header, *lines]) + "\n").encode("utf-8"))
    return folder / name


def start(u, paths):
    u.p.evaluate("addEventListener('pagehide', () => sessionStorage.clear())") if u.p.url.startswith("http") else None
    u.p.goto(u.base)
    u.b("Workbook").first.click()
    u.f("Open data file").set_input_files(paths)
    settled(u, len(paths))


FIELDS = ("First row", "Exclude rows", "End (s)", "Temperature A_160C")


def identity(u, fixture):
    """Row limits, exclusions and interval belong to the measurements they were set on."""
    c = Cases("identity")

    def begin(extra=False):
        head = ["Time (s),Relaxation modulus (MPa),Second (MPa)"] if extra else HEAD
        lines = [f"{line},{(300 - i) / 100}" for i, line in enumerate(FIRST)] if extra else FIRST
        start(u, [write("A_160C.csv", head, lines), write("B_180C.csv", HEAD, SECOND)])
        u.f("Accept A_160C.csv").click()
        press(u, "Import accepted files (1)")
        u.f("Leave out B_180C.csv").click()
        press(u, "Close without the other files")
        u.p.get_by_role("tab", name="A_160C").wait_for()
        tool(u, "Stress relaxation")
        for name, value in zip(FIELDS, ("3", "20, 21", "40", "161")):
            u.f(name).fill(value)
        u.b("← Back to workbook").click()

    def paste(cell, text):
        u.p.get_by_label(cell, exact=True).click()
        u.p.evaluate("t=>{const d=new DataTransfer();d.setData('text/plain',t);document.activeElement.dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}))}", text)

    def look(what, want, said):
        tool(u, "Stress relaxation") if u.b("← Back to workbook").count() == 0 else None
        c.same(what, [u.f(n).input_value() for n in FIELDS], want)
        text = u.p.locator(".sr").inner_text()
        c.same(what + ": explained", said in text if said else "were cleared" not in text and "was cleared" not in text, True)
    cleared = ["", "", "", "161"]
    begin()
    paste("Row 1 column A", "\n".join(SECOND))
    look("another curve pasted over the sheet", cleared, "Pasted values replaced measurements")
    with u.p.expect_response(lambda r: r.url.endswith("/relaxation/preview")) as reply:
        u.b("Fit selected (1)").click()
    sent = reply.value.request.post_data_json
    c.same("the refit uses all 61 new rows", [sent["mapping"].get(k) for k in ("first_row", "last_row", "excluded_rows", "start_s", "end_s", "temperature")], [1, 61, [], 0, 120, 161])
    c.same("the refit sends the new curve", sent["dataset"]["rows"][20], [40, 4])
    c.same("the explanation is on the fit page too", "Pasted values replaced measurements" in u.p.locator(".sr").inner_text(), True)
    begin()
    paste("Row 1 column B", "\n".join(line.split("\t")[1] for line in SECOND))
    look("only the modulus column pasted", cleared, "Pasted values replaced measurements")
    begin(extra=True)
    u.f("Quantity column B").fill("")
    u.f("Quantity column B").fill("Storage modulus")
    u.f("Quantity column C").fill("Relaxation modulus")
    look("modulus declared on another column", cleared, "The modulus column changed")
    begin(extra=True)
    u.f("Quantity column C").fill("Relaxation modulus")
    tool(u, "Stress relaxation")
    u.p.locator(".sr-fields select").nth(1).select_option(index=3)
    look("modulus column chosen in the tool", cleared, "The modulus column changed")
    begin(extra=True)
    u.f("Quantity column A").fill("Storage modulus")
    u.f("Quantity column C").fill("Time")
    u.f("Unit column C").fill("s")
    look("time declared on another column", cleared, "The time column changed")
    # Edits that leave the measurements what they are.
    kept = ["3", "20, 21", "40", "161"]
    begin()
    u.p.get_by_label("Row 30 column B", exact=True).fill("1.4")
    look("one corrected cell", kept, "")
    begin()
    paste("Row 1 column A", "\n".join(line.replace(",", "\t") for line in FIRST))
    look("the same values pasted again", kept, "")
    begin(extra=True)
    paste("Row 1 column C", "9\n8\n7")
    look("paste into a column that is not used", kept, "")
    begin()
    u.f("Dataset name").fill("A_160C")
    u.f("Name column B").fill("Modulus of film")
    look("a renamed column", kept, "")
    c.end()


META = ["Instrument,Synthetic", "Operator,Nobody", "Mode,Tension", "Geometry,Film"]


def doubts(u, fixture):
    """(file, header) -> temperature, unit, whether 'Accept all' may include it, and what a person reads."""
    c = Cases("doubts")
    files = [  # name, header, temperature shown, temperature unit, without notes, text of the question
        ("PDMS−40C.csv", HEAD, "", "°C", False, "“−40C”"),
        ("PDMS-40C.csv", HEAD, "", "°C", False, "“-40C”"),
        ("Arrhenius-160C.csv", HEAD, "", "°C", False, "“-160C”"),
        ("PDMS - 40C.csv", HEAD, "", "°C", False, "“- 40C”"),
        ("run_-300C.csv", HEAD, "", "°C", False, "absolute zero"),
        ("PDMS_200K.csv", HEAD, "", "°C", False, "molar mass"),
        ("P_140-160C.csv", HEAD, "", "°C", False, "range"),
        ("P_160C_line.csv", [*META, "Temperature,150,C", "End,", *HEAD], "", "°C", False, "150"),
        ("P_160C_text.csv", [*META, "Temperature: 150 °C", "End,", *HEAD], "", "°C", False, "150"),
        ("P_160C_name.csv", ["Time (s),Relaxation modulus at temperature 150 °C (MPa)"], "", "°C", False, "150"),
        ("P_line.csv", [*META, "Temperature,-459,F", "End,", *HEAD], "", "°C", False, "Temperature"),
        ("film_-40C.csv", HEAD, "-40", "°C", True, ""),
        ("film_−45°C.csv", HEAD, "-45", "°C", True, ""),
        ("P_160C.csv", HEAD, "160", "°C", True, ""),
        ("P_170C_same.csv", [*META, "Temperature,170,C", "End,", *HEAD], "170", "°C", False, "not imported as values"),
        # Review of #72: the words before a number do not make it safe.
        ("film_140_160C.csv", HEAD, "", "°C", False, "another number"),
        ("sample_140_160C.csv", HEAD, "", "°C", False, "another number"),
        ("P_140, 160C.csv", HEAD, "", "°C", False, "another number"),
        ("test_140→160C.csv", HEAD, "", "°C", False, "range"),
        ("run_2_160C.csv", HEAD, "160", "°C", True, ""),
        ("film_4 0C.csv", HEAD, "", "°C", False, "another number"),
        ("20C_Tg.csv", HEAD, "", "°C", False, "relative"),
        ("scan 140 & 160C.csv", HEAD, "", "°C", False, "another number"),
        ("P_140,160C.csv", HEAD, "", "°C", False, "joined"),
        ("film_01_160C.csv", HEAD, "160", "°C", True, ""),
    ]
    for at in range(0, len(files), 5):
        some = files[at:at + 5]
        # Different first values: equal files would be reported as copies and never be accepted together.
        start(u, [write(name, head, [f"0,{3 + (at + k) / 100}", *FIRST[1:]]) for k, (name, head, *_) in enumerate(some)])
        for name, _, value, unit, _, said in some:
            c.same(name + ": temperature", [u.f("Temperature of " + name).input_value(), u.f("Temperature unit of " + name).input_value()], [value, unit])
            c.same(name + ": reason", said in row(u, name).locator(".wb-check").inner_text(), True)
        if at == 0:
            u.p.screenshot(path=fs02.OUT / "doubts.png", full_page=True)
        every = u.p.get_by_role("button", name="Accept all without notes", exact=False)
        every.click() if every.is_enabled() else None
        got = state(u)
        c.same("accepted together", sorted(k for k, v in got.items() if v == "accepted"), sorted(f[0] for f in some if f[4]))
    # Units: a unit in the name that differs from the units row, also one the app does not know.
    units = [("ms.csv", ["Time (ms),Relaxation modulus (psi)", "s,MPa"], ["", ""]), ("under.csv", ["time_ms,modulus_psi", "s,MPa"], ["", ""]),
             ("slash.csv", ["Time / min,Relaxation modulus / Pa", "s,MPa"], ["", ""]), ("agree.csv", ["Time (sec),G(t)", "s,MPa"], ["s", "MPa"]),
             ("only.csv", ["Time (ms),Relaxation modulus (MPa)"], ["", "MPa"])]
    start(u, [write(n, h, [f"0,{4 + k / 100}", *FIRST[1:]]) for k, (n, h, _) in enumerate(units)])
    for name, _, want in units:
        u.b(name).first.click()
        c.same(name + ": units", [u.f(f"Unit of column {x}").input_value() for x in "AB"], want)
    press(u, "Accept all without notes (1)") if u.b("Accept all without notes (1)").count() else None
    c.same("units accepted together", [k for k, v in state(u).items() if v == "accepted"], ["agree.csv"])
    # One click on a reading settles one file only. An impossible typed value stops the import.
    start(u, [write("PDMS-40C.csv", HEAD), write("PDMS-50C.csv", HEAD, SECOND)])
    minus = row(u, "PDMS-40C.csv").get_by_role("button", name="Use -40 °C", exact=True)
    c.same("the readings are offered", [minus.count(), row(u, "PDMS-40C.csv").get_by_role("button", name="Use 40 °C", exact=True).count()], [1, 1])
    if minus.count():
        minus.click()
        c.same("one file is settled", [u.f("Temperature of PDMS-40C.csv").input_value(), u.f("Temperature of PDMS-50C.csv").input_value()], ["-40", ""])
    u.f("Temperature of PDMS-50C.csv").fill("-273.16")
    c.same("below absolute zero cannot be accepted", u.f("Accept PDMS-50C.csv").is_disabled(), True)
    u.f("Temperature of PDMS-50C.csv").fill("-273.14")
    c.same("just above can", u.f("Accept PDMS-50C.csv").is_disabled(), False)
    u.f("Temperature unit of PDMS-50C.csv").select_option("K")
    c.same("the unit counts", u.f("Accept PDMS-50C.csv").is_disabled(), True)
    # The chosen sign reaches the settings, and the file is stored as it is on the disk.
    if minus.count() or u.f("Temperature of PDMS-40C.csv").input_value() == "-40":
        u.f("Accept PDMS-40C.csv").click()
        press(u, "Import accepted files (1)")
        u.p.get_by_text("1 file imported.", exact=False).wait_for()
        wb, original = workbook(u), (fs02.OUT / "review-files" / "PDMS-40C.csv").read_bytes()
        d = wb["datasets"][0]
        c.same("imported temperature", [wb["relaxation"][d["key"]][k] for k in ("temp", "unit")], ["-40", "°C"])
        c.same("cells, bytes and hash of the file", [d["cells"], base64.b64decode(d["sourceBase64"]), d["file"]["sha256"]], [[x.split(",") for x in FIRST], original, hashlib.sha256(original).hexdigest()])
    c.end()


def headerless(u, fixture):
    """Files without the same named headers never share a mapping, and the review stays."""
    c = Cases("headerless")
    share = u.p.get_by_role("button", name="Use these columns for", exact=False)
    three = [f"{line},{i}" for i, line in enumerate(FIRST)]
    sets = {"no header, 2 and 3 columns": ([], FIRST, [], three, 0), "no header, 2 and 2 columns": ([], FIRST, [], [x.replace("\t", ",") for x in SECOND], 0),
            "blank names": ([",", "s,MPa"], FIRST, [",", "s,MPa"], [x.replace("\t", ",") for x in SECOND], 0),
            "same names, one more data column": (["Time,Modulus", "s,MPa"], FIRST, ["Time,Modulus", "s,MPa"], three, 0),
            "ragged rows": (["Time,Modulus"], ["0", "1,2,3,4", *FIRST[2:]], ["Time,Modulus"], FIRST, 0),
            "same names": (["Time,Modulus", "s,MPa"], FIRST, ["Time,Modulus", "s,MPa"], [x.replace("\t", ",") for x in SECOND], 1)}
    for what, (h1, l1, h2, l2, want) in sets.items():
        u.errors.clear()
        start(u, [write("one.csv", h1, l1), write("two.csv", h2, l2)])
        u.f("Temperature of two.csv").fill("77")
        u.b("one.csv").first.click()
        c.same(what + ": offered", share.count(), want)
        u.f("Quantity of column A").fill("Time")
        if share.count():
            share.first.click()
            u.p.wait_for_timeout(200)
        alive = u.f("Temperature of two.csv").count() == 1 and u.f("Temperature of two.csv").input_value() == "77"
        c.same(what + ": review still there", [alive, list(u.errors)], [True, []])
        if alive:
            u.b("two.csv").first.click()
            c.same(what + ": other file", u.f("Quantity of column A").input_value(), "Time" if want or h2 and not h2[0].startswith(",") else "")
    u.errors.clear()
    # The same for settings remembered from an earlier import.
    start(u, [write("m1.csv", ["Time,Modulus", "s,MPa"]), write("m2.csv", ["Time,Modulus", "s,MPa"], three), write("m3.csv", [], FIRST[::-1])])
    c.same("nothing remembered", u.p.get_by_role("button", name="Use the settings you confirmed before", exact=False).count(), 0)
    c.same("sheets untouched", workbook(u)["datasets"], [])
    c.end()


def focus(u, fixture):
    """The keyboard keeps its place, and the confirmation buttons are on the screen at every scale."""
    c = Cases("focus")
    now = "()=>{const e=document.activeElement;return e.getAttribute('aria-label')||e.innerText.trim()}"

    def key(name):
        u.p.get_by_role("button", name=name, exact=True).first.focus()
        u.p.keyboard.press("Enter")
        u.p.wait_for_timeout(150)
        return u.p.evaluate(now)
    paths = [write(f"P_{t}C.csv", HEAD, [f"0,{t}", *FIRST[1:]]) for t in (140, 160, 180)]
    start(u, paths)
    c.same("after Accept", key("Accept P_140C.csv"), "Undo P_140C.csv")
    u.p.keyboard.press("Tab")
    c.same("next Tab is the next file", u.p.evaluate(now), "P_160C.csv")
    c.same("after Undo", key("Undo P_140C.csv") if u.b("Undo P_140C.csv").count() else "", "Accept P_140C.csv")
    c.same("after Leave out", key("Leave out P_180C.csv"), "Undo P_180C.csv")
    c.same("after Accept all", key("Accept all without notes (2)"), "Import accepted files (2)")
    u.p.keyboard.press("Enter")
    u.p.get_by_role("tab", name="P_160C").wait_for()
    u.p.wait_for_timeout(200)
    c.same("after import", u.p.evaluate("()=>document.activeElement!==document.body"), True)
    for width, height in ((1366, 768), (1093, 614), (911, 512)):
        u.p.set_viewport_size({"width": width, "height": height})
        start(u, paths)
        u.p.evaluate("scrollTo(0,0)")
        for name in ("Accept all without notes (3)", "Import accepted files (0)"):
            c.same(f"{width}x{height}: {name} on the screen", u.b(name).evaluate("e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight&&document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===e}"), True)
        c.same(f"{width}x{height}: no sideways scroll", u.p.evaluate("document.documentElement.scrollWidth-innerWidth"), 0)
        u.p.screenshot(path=fs02.OUT / f"review-{width}.png")
    c.end()


PARTS = {"identity": (identity, 8000), "doubts": (doubts, 5173), "headerless": (headerless, 8000), "focus": (focus, 5173)}
for name, (work, port) in PARTS.items():
    setattr(fs02, "wbr_" + name, work)
    fs02.PORTS["wbr_" + name] = port
if __name__ == "__main__":
    if sys.argv[1:]:
        fs02.run("wbr_" + sys.argv[1])
    else:   # two at a time, one on each port the app accepts
        failed = 0
        for pair in (("identity", "doubts"), ("headerless", "focus")):
            jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in pair]
            failed |= max(job.wait() for job in jobs)
        sys.exit(failed)
