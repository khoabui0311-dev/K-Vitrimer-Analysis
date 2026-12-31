"""The .tri reader of VitriFit 3, on files built here. No instrument file is in this repository."""
from __future__ import annotations

import base64
import struct
from uuid import UUID

import numpy as np
import pytest

from vitrifit3 import common
from vitrifit3.readers import reader_for, tri

ANGLE = 0.3


def code(text):
    return UUID(text).bytes_le


def value(guid, v):
    raw = struct.pack("<d", v) if isinstance(v, float) else bytes([len(v.encode())]) + v.encode()
    kind = b"\x02" if isinstance(v, float) else b"\x04"
    size = struct.pack("<I", len(raw) + 8)
    return (b"\x02\x20\x04" + size + code(guid) * 3 + b"\x01\x07\x20\x01" + size + b"\x00\x06\x20\x01" + size + kind
            + b"\x00\x00\x00\x01\x00\x00\x00" + raw + b"\x01\x00" * 5)


def signal(guid, v):
    a = np.asarray(v, "<f4").tobytes()
    n = struct.pack("<I", len(a) // 4)
    return (b"\x00\x00\x21\x06" + struct.pack("<I", len(a) + 63) + code(guid) + b"\x01\x00\x00\x00\x01\x00\x00\x00\x00\xf2\x21\x01\x04"
            + b"\x00" * 7 + b"\x01\x00" + n + b"\x01\x10\x21\x01\x04" + b"\x00" * 7 + b"\x01\x00" + n + a)


def step(name, start, n=5, oscillation=False, unknown=0):
    t = np.arange(1, n + 1)
    out = value(tri.STEP_START, start) + value(tri.NAME, name) + signal(tri.TIME, start + t) + signal(tri.TEMPERATURE, 20 + t)
    out += signal(tri.LENGTH, np.full(n, 0.01)) + signal(tri.FORCE, 0.1 * t) + signal(tri.DISPLACEMENT, 1e-5 * t)
    if oscillation:  # width 5 mm, thickness 0.2 mm, strain 0.1 %, so 0.002 N gives |E*| = 2 MPa
        out += signal(tri.FREQUENCY, np.full(n, 6.2831855)) + signal(tri.FORCE_AMPLITUDE, np.full(n, 0.002))
        out += signal(tri.DISPLACEMENT_AMPLITUDE, np.full(n, 1e-5)) + signal(tri.PHASES[0], np.full(n, 1.3)) + signal(tri.PHASES[1], np.full(n, 1.3 - ANGLE))
    return out + b"".join(signal(str(UUID(int=i + 1)), t) for i in range(unknown))


def trios(*steps, clamp="Film Clamp"):
    size = value(tri.SAMPLE["Thickness"], 0.0002) + value(tri.SAMPLE["Width"], 0.005) + value(tri.SAMPLE["Length"], 0.01)
    after = value(tri.SAMPLE["Length"], 0.0123)
    return b"TRIOS" + value(tri.NAME, "Material A") + value(tri.NAME, clamp) + size + b"".join(steps) + after


def test_steps_names_units_and_exact_values():
    sheets = tri.read("a.tri", trios(step("Ramp - 1", 13.5, unknown=2), step("Hold - 2", 100.25, n=3)))
    assert [s["sheet"] for s in sheets] == ["Details", "Ramp - 1", "Hold - 2"]
    assert sheets[0]["cells"] == [["Clamp", "Film Clamp"], ["Length", "10 mm"], ["Width", "5 mm"], ["Thickness", "0.2 mm"]]
    first, second = sheets[1]["cells"], sheets[2]["cells"]
    assert first[:3] == [["Ramp - 1", *[""] * 5], ["Time", "Step time", "Temperature", "Force", "Displacement", "Length"],
                         ["s", "s", "°C", "N", "mm", "mm"]]
    assert first[3] == ["1.0", "1.0", "21.0", "0.1", "0.01", "10"]
    assert len(first) == 8 and len(second) == 6 and all(len(r) == 6 for r in first + second)
    assert second[3][:2] == ["87.75", "1.0"]
    assert np.float32(float(first[5][3])) == np.float32(0.3)  # the text gives the stored number back
    assert any(n.startswith("2 more signals") and str(UUID(int=1)) in n and str(UUID(int=2)) in n for n in sheets[1]["notes"])
    assert not any("more signals" in n for n in sheets[2]["notes"])


def test_modulus_of_a_film_has_the_known_answer():
    cells = tri.read("a.tri", trios(step("Temperature Ramp - 1", 0.0, oscillation=True)))[1]["cells"]
    row = dict(zip(cells[1], cells[3]))
    assert float(row["Storage modulus"]) == pytest.approx(2 * np.cos(ANGLE), rel=1e-6)
    assert float(row["Loss modulus"]) == pytest.approx(2 * np.sin(ANGLE), rel=1e-6)
    assert float(row["Tan(delta)"]) == pytest.approx(np.tan(ANGLE), rel=1e-6)
    assert float(row["Oscillation strain"]) == pytest.approx(0.1, rel=1e-6)


def test_no_modulus_for_another_clamp():
    sheet = tri.read("a.tri", trios(step("Ramp - 1", 0.0, oscillation=True), clamp="Dual Cantilever"))[1]
    assert "Storage modulus" not in sheet["cells"][1]
    assert any("only for a film clamp" in n for n in sheet["notes"])


def test_equal_step_names_stay_apart():
    assert [s["sheet"] for s in tri.read("a.tri", trios(step("Hold", 1.0), step("Hold", 9.0)))][1:] == ["Hold", "Hold (2)"]


def test_a_missing_number_is_an_empty_cell():
    data = trios(value(tri.STEP_START, 0.0) + value(tri.NAME, "Ramp") + signal(tri.TIME, [1, 2]) + signal(tri.TEMPERATURE, [20, np.nan]))
    sheet = tri.read("a.tri", data)[1]
    assert sheet["cells"][4][2] == "" and any("1 cells are empty" in n for n in sheet["notes"])


def test_files_it_cannot_read_are_refused():
    good = trios(step("Ramp - 1", 0.0), step("Hold - 2", 50.0))
    with pytest.raises(ValueError, match="no test data"):
        tri.read("a.tri", b"something else")
    last = good.rindex(b"\x00\x00\x21\x06")
    for cut in (last, last + 40, last + 90, len(good) - 120):  # before, in and after the last signal
        with pytest.raises(ValueError, match="damaged or incomplete"):
            tri.read("a.tri", good[:cut])
    # a step whose signals are stored in another way must not disappear without a word
    lost = good.replace(code(tri.TIME), code(str(UUID(int=99))))
    with pytest.raises(ValueError, match="not stored as"):
        tri.read("a.tri", lost)
    with pytest.raises(ValueError, match="found 1 steps .* states 2"):
        tri.read("a.tri", trios(step("Ramp - 1", 0.0), value(tri.STEP_START, 50.0)))


def test_the_app_uses_it():
    assert reader_for("A.TRI") is tri.read
    data = trios(step("Ramp - 1", 0.0))
    read = common.read_file(common.Source(name="a.tri", base64=base64.b64encode(data).decode()))
    assert [s["sheet"] for s in read["sheets"]] == ["Details", "Ramp - 1"]


def dsc_step(name, start, heat, flags=None):
    """A step of a DSC25, whose signals can carry a flag for each value."""
    n = len(heat)
    t = np.arange(n) / 10
    out = value(tri.STEP_START, start) + value(tri.NAME, name) + value(tri.SAMPLE_MASS, 5e-6) + signal(tri.DSC_TIME, start + t) + signal(tri.TEMPERATURE, 20 + t)
    if flags is None:
        return out + signal(tri.HEAT_FLOW, heat)
    count, a, marks = struct.pack("<I", n), np.asarray(heat, "<f4").tobytes(), np.asarray(flags, "<u4").tobytes()
    return (out + b"\x00\x00\x21\x06" + struct.pack("<I", 8 * n + 63) + code(tri.HEAT_FLOW) + b"\x01\x00\x00\x00\x01\x00\x00\x00\x00\xf2\x21\x01\x04" + b"\x00" * 7 + b"\x01\x00" + count
            + b"\x01\x10\x21\x01" + struct.pack("<I", 4 * n + 4) + count + marks + b"\x01\x00" + count + a)


def test_heat_flow_of_a_dsc():
    data = b"TRIOS" + dsc_step("Ramp - 1", 0.0, [-5e-5, 1e-4, 2e-4]) + dsc_step("Ramp - 2", 60.0, [1e-3, 2e-3, 3e-3], [0, 0, 8]) + value(tri.SAMPLE_MASS, 5e-6)
    details, first, second = tri.read("a.tri", data)
    assert details["cells"] == [["Sample mass", "5 mg"]]
    assert first["cells"][1:4] == [["Time", "Step time", "Temperature", "Heat Flow"], ["s", "s", "°C", "mW"], ["0.0", "0.0", "20.0", "-0.05"]]
    assert [r[3] for r in second["cells"][3:]] == ["1", "2", ""]
    assert any("exotherm direction up" in n for n in first["notes"]) and any("1 cells are empty" in n for n in second["notes"])
    with pytest.raises(ValueError, match="damaged or incomplete"):
        tri.read("a.tri", data[:-60])
