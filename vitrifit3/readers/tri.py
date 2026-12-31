"""TA Instruments TRIOS files (.tri) of a DMA850 or a DSC25.

TA does not publish this format. The layout and the meaning of each code below were found by comparing files with the Excel export
that TRIOS wrote from the same measurement. Only values that agreed with the export in every row are given. The file holds more
signals. They are named by their codes in the notes and left out.

Two kinds of record are read:
- a value: its code (16 bytes), its type (2 is float64, 4 is text) and the value, in SI units;
- a signal: its code, the number of points, a flag for each point or none, and that many float32 values. A value with a flag is an
  empty cell in the export. Every step begins with the running time.

The sheets have the layout of the TRIOS Excel export: "Details", then one sheet per step with a title, names, units and data.
Lengths are written in mm, as TRIOS does, by moving the decimal point of the stored value. The modulus is not among the stored
signals that could be identified. For an oscillation step in a film clamp it is calculated here, and the notes say so.
A DSC25 file gives the heat flow as it is stored, not divided by the sample mass, and the mass is in "Details".
"""
from __future__ import annotations

import re
import struct
from decimal import Decimal
from uuid import UUID

import numpy as np

SUFFIXES = (".tri",)

_SIGNAL = re.compile(
    rb"\x00\x00\x21\x06(.{4})(.{16})\x01\x00\x00\x00\x01\x00\x00\x00\x00\xf2\x21\x01\x04\x00\x00\x00\x00\x00\x00\x00\x01\x00(.{4})"
    rb"\x01\x10\x21\x01(.{4})(.{4})", re.S)
_VALUE = re.compile(rb"\x02\x20\x04.{4}(.{16}).{32}\x01\x07\x20\x01.{4}\x00\x06\x20\x01.{4}([\x02\x04])\x00\x00\x00\x01\x00\x00\x00", re.S)

TIME = "448bc112-3fe6-4ab7-8e86-36dca875114c"
TEMPERATURE = "f79c919e-6fa6-4856-92f8-6e5868f792f5"
FORCE = "a3cc3ee2-09fd-4d25-bac8-eeed1ce76449"
DISPLACEMENT = "00df1759-df13-4e86-aad9-d4af3f6448a2"
LENGTH = "94411d75-361a-4cd4-a298-841a22dd9a83"
FREQUENCY = "fa189102-89f7-4723-860d-82df3fd58ce5"
# Known only from an oscillation step. The phase angle is the first phase minus the second.
FORCE_AMPLITUDE = "01676a4d-0959-4fe3-8613-eb5f44bf9339"
DISPLACEMENT_AMPLITUDE = "bc4c41c1-0a12-4601-b2af-bcf9a50307c4"
PHASES = ("8ebd5b08-3291-4df5-bf19-5702e4ec184e", "68c53eea-2027-45b8-aea4-6a8522e84f7c")
# A DSC25 has its own code for the running time and stores the heat flow in W and the sample mass in kg.
DSC_TIME = "cbc6046f-49d7-415c-946e-7bfa2cd99287"
HEAT_FLOW = "a2b78e93-cf94-4a36-b738-3bed96e287e7"
SAMPLE_MASS = "2c4b6eb9-fda7-4faa-802e-465430223da1"
OSCILLATION = (FORCE_AMPLITUDE, DISPLACEMENT_AMPLITUDE, *PHASES)

NAME = "d467abca-26c2-4afa-8ce7-23e95909709d"  # of the sample, the clamp, the procedure and each step
STEP_START = "3b9560a4-2ab9-4e0c-a7a9-260d925b0417"  # running time at which a step begins
SAMPLE = {"Length": "e6af0cc3-2de4-4d4c-978f-928a898657a2", "Width": "8f04aa49-2bfb-40be-8891-9d1ad0c33c8c",
          "Thickness": "6f162149-80ea-4f29-b447-79782566435b"}
# code, name, unit, power of ten from the stored SI value
SIGNALS = ((TEMPERATURE, "Temperature", "°C", 0), (FORCE, "Force", "N", 0),
           (DISPLACEMENT, "Displacement", "mm", 3), (LENGTH, "Length", "mm", 3), (FREQUENCY, "Angular frequency", "rad/s", 0),
           (HEAT_FLOW, "Heat Flow", "mW", 3),
           (FORCE_AMPLITUDE, "Oscillation force", "N", 0), (DISPLACEMENT_AMPLITUDE, "Oscillation displacement", "mm", 3))


def _code(raw):
    return str(UUID(bytes_le=raw))


def _values(data):
    """(position, code, value) of every number and text."""
    for m in _VALUE.finditer(data):
        at = m.end()
        if m[2] == b"\x02":
            if at + 8 <= len(data):
                yield m.start(), _code(m[1]), struct.unpack_from("<d", data, at)[0]
        elif at < len(data) and data[at] < 128:  # the length of a longer text takes more bytes, and no name is that long
            yield m.start(), _code(m[1]), data[at + 1:at + 1 + data[at]].decode("utf-8", "replace").strip()


def _steps(name, data):
    """[(position, {code: float32 values})] in the order of the measurement."""
    steps, end = [], 0
    for m in _SIGNAL.finditer(data):
        if m.start() < end:
            continue  # bytes inside the values of the signal before
        size, n, block, flags = (struct.unpack("<I", m[i])[0] for i in (1, 3, 4, 5))
        start = m.end() + 4 * flags + 6
        if flags not in (0, n) or block != 4 * flags + 4 or size != 4 * (n + flags) + 63 or start + 4 * n > len(data) \
                or data[start - 6:start] != b"\x01\x00" + m[3]:
            raise ValueError(f"{name} is damaged or incomplete. Export the test from TRIOS to Excel and open that file.")
        end, code = start + 4 * n, _code(m[2])
        if code in (TIME, DSC_TIME):
            code = TIME
            steps.append((m.start(), {}))
        if not steps or code in steps[-1][1] or n != len(steps[-1][1].get(TIME, range(n))):
            raise ValueError(f"The steps of {name} are not stored as in the TRIOS files that VitriFit knows. "
                             "Export the test from TRIOS to Excel and open that file.")
        values = np.frombuffer(data, "<f4", n, start)
        steps[-1][1][code] = np.where(np.frombuffer(data, "<u4", n, m.end()) == 0, values, np.float32("nan")) if flags else values
    return [s for s in steps if len(s[1][TIME])]


def _text(value, power=0):
    """The shortest text that gives the stored number back. A power of ten moves the decimal point and rounds nothing."""
    if not np.isfinite(value):
        return ""
    return format(Decimal(str(value)).scaleb(power).normalize(), "f") if power else str(value)


def _oscillation(signals, area):
    """Stress, strain and moduli of a film in tension. This is what TRIOS exports, within the digits of the export."""
    s = {k: signals[k].astype(float) for k in (*OSCILLATION, LENGTH)}
    with np.errstate(all="ignore"):
        stress, strain = s[FORCE_AMPLITUDE] / area, s[DISPLACEMENT_AMPLITUDE] / s[LENGTH]
        delta = s[PHASES[0]] - s[PHASES[1]]
        modulus = stress / strain / 1e6
        return (("Storage modulus", "MPa", modulus * np.cos(delta)), ("Loss modulus", "MPa", modulus * np.sin(delta)),
                ("Tan(delta)", "", np.tan(delta)), ("Oscillation stress", "MPa", stress / 1e6), ("Oscillation strain", "%", strain * 100))


def _sheet(title, signals, first, start, size, film):
    known = [(n, u, [_text(v, p) for v in signals[c]]) for c, n, u, p in SIGNALS if c in signals]
    # As in the TRIOS export, "Time" counts from the start of the first step and "Step time" from the start of this one.
    known[:0] = [(n, "s", [_text(round(float(v) - zero, 6)) for v in signals[TIME]]) for n, zero in (("Time", first), ("Step time", start))]
    notes = ["TA does not publish the .tri format. The columns were identified by comparison with TRIOS Excel exports. "
             "Check a few rows against TRIOS before you use them."]
    if HEAT_FLOW in signals:
        notes.append("The heat flow is given as it is stored, not divided by the sample mass. In the file used to check this, it has the sign "
                     "of an export with the exotherm direction up.")
    elif all(c in signals for c in OSCILLATION) and LENGTH in signals:
        if film and size.get("Width", 0) > 0 and size.get("Thickness", 0) > 0:
            known[3:3] = [(n, u, [_text(float(f"{v:.9g}")) for v in values])
                          for n, u, values in _oscillation(signals, size["Width"] * size["Thickness"])]
            notes.append("Stress, strain, storage modulus, loss modulus and tan δ are calculated from the stored force, displacement, "
                         "phase and length with the width and thickness in the file. In the oscillation test used to check this, they "
                         "agreed with the TRIOS export in every row.")
        else:
            notes.append("The modulus is not given, because it can be calculated only for a film clamp with a known width and thickness. "
                         "Export this test from TRIOS to Excel.")
    else:
        notes.append("A tensile analysis calculates engineering stress and strain from the force, the length and the size. A TRIOS export shows the same "
                     "stress only when “Use constant volume (true stress/strain)” is off. A .tri file does not say whether it was on.")
    left = sorted(set(signals) - {c for c, *_ in SIGNALS} - {TIME, *PHASES})
    if left:
        notes.append(f"{len(left)} more signal{'s are' if len(left) > 1 else ' is'} in the file, but the meaning is not known, so nothing of it is shown. "
                     f"Code{'s' if len(left) > 1 else ''} in the file: {', '.join(left)}.")
    if missing := sum(not v for _, _, values in known for v in values):
        notes.append(f"{missing} cells are empty, because the file holds no number there.")
    names, units, values = zip(*known)
    blank = [""] * (len(names) - 1)
    return {"sheet": title, "cells": [[title, *blank], list(names), list(units), *map(list, zip(*values))], "notes": notes}


def read(name: str, data: bytes) -> list[dict]:
    steps, values = _steps(name, data), list(_values(data))
    if not steps:
        raise ValueError(f"{name} holds no test data that VitriFit can read. Export the test from TRIOS to Excel and open that file.")
    # The size before the test comes first. The size after it stands behind the last step, so without it the end of the file is missing.
    if not any(c in (*SAMPLE.values(), SAMPLE_MASS) and at > steps[-1][0] for at, c, _ in values):
        raise ValueError(f"{name} is damaged or incomplete. Export the test from TRIOS to Excel and open that file.")
    mass = [v for _, c, v in values if c == SAMPLE_MASS and v > 0]
    size = {k: next((v for _, c, v in values if c == code and v > 0), 0.0) for k, code in SAMPLE.items()}
    head = [v for at, c, v in values if c == NAME and at < steps[0][0]]
    clamp = next((v for v in head if v.lower().endswith("clamp")), "")
    starts = [(at, v) for at, c, v in values if c == STEP_START]
    if len({v for _, v in starts}) != len(steps):
        raise ValueError(f"VitriFit found {len(steps)} steps in {name}, but the file states {len({v for _, v in starts})}. "
                         "Export the test from TRIOS to Excel and open that file.")
    details, said = [["Clamp", clamp], *([k, _text(v, 3) + " mm" if v else ""] for k, v in size.items())], "size"
    if any(HEAT_FLOW in signals for _, signals in steps):
        details, said = [["Sample mass", _text(mass[0], 6) + " mg" if mass else ""]], "mass"
    out = [{"sheet": "Details", "cells": details, "notes": [f"The sample {said} that the file states for the start of the test."]}]
    used = {"Details"}
    for i, (at, signals) in enumerate(steps, 1):
        stated = [v for p, c, v in values if c == NAME and p < at and (i == 1 or p > steps[i - 2][0])]
        title = base = stated[-1] if stated and stated[-1] else f"Step {i}"
        copy = 1
        while title in used:
            copy += 1
            title = f"{base} ({copy})"
        used.add(title)
        out.append(_sheet(title, signals, starts[0][1], [v for p, v in starts if p < at][-1], size, "film clamp" in clamp.lower()))
    return out
