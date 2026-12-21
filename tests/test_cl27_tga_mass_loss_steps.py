"""CL-27: TGA multi-step mass-loss summary on the CL-04 synthetic fixtures.

Oracle: exact rational hand arithmetic from the CL-04 packet (section 2) on the
golden fixtures, whose SHA-256 values are checked first.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import inspect
import json
import pathlib
import sys
from fractions import Fraction as F

import pytest

from vitrifit2 import tga_mass_loss_steps as mod
from vitrifit2.tga_mass_loss_steps import tga_mass_loss_steps
from vitrifit2.tga_onset_core import to_jsonable

FIX = pathlib.Path(__file__).resolve().parents[1] / "docs" / "v2" / "acceptance" / "fixtures" / "cl04"
SHA = {
    "tga_buoyancy_gain.csv": "ba2781ffd7f97c24c89978c056e47462094819da37012a20b08cbe04aae5ab77",
    "tga_isothermal_hold.csv": "d13e2061feb2eb76e1340949f032052659c474003fd5e31bf57652feb78925f5",
    "tga_percent_kelvin.csv": "0d012aa556e15bbe066cc1036a8425ec84c0895b672d3649fc88bac435ed7806",
}


def load(name):
    # Golden hashes are of the LF bytes; a Windows checkout may convert to CRLF (core.autocrlf).
    raw = (FIX / name).read_bytes().replace(b"\r\n", b"\n")
    if name in SHA:
        assert hashlib.sha256(raw).hexdigest() == SHA[name]
    rows = list(csv.DictReader(raw.decode().splitlines()))
    cols = list(rows[0])
    return {c: [r[c] for r in rows] for c in cols}


def main(**over):
    d = load("tga_main.csv")
    kw = dict(windows=[(0, 4), (6, 14), (18, 22)], temperature_unit="C", mass_unit="mg", reference_mass_mg="10.000")
    kw.update(over)
    return tga_mass_loss_steps(d["temperature_c"], d["mass_mg"], d["purge_gas"], **kw)


def refused(result, code):
    assert result["valid"] is False, result
    assert result["code"] == code, result
    assert "steps" not in result


# ---- packet oracles -----------------------------------------------------------------

def test_main_fixture_three_steps_exact():
    r = main()
    assert r["valid"] is True
    s = r["steps"]
    assert [x["loss_percent_of_reference"] for x in s] == [F(2), F("66.8"), F(20)]       # packet [V]
    assert [x["loss_mg"] for x in s] == [F("0.2"), F("6.68"), F(2)]
    assert [(x["temperature_start_c"], x["temperature_end_c"]) for x in s] == [(30, 150), (250, 450), (600, 800)]
    assert [x["gas"] for x in s] == ["N2", "N2", "air"]
    sm = r["summary"]
    assert sm["sum_of_window_losses_percent"] == F("88.8")
    assert sm["total_loss_to_last_window_end_percent"] == F(90)                         # residue 10 % at 800 C air
    assert sm["loss_outside_windows_mg"] == F("0.12")                                    # 150->250 C and 450->600 C
    assert sm["loss_outside_windows_mg"] == (F("9.800") - F("9.780")) + (F("3.100") - F("3.000"))
    assert sm["first_row_minus_reference_mg"] == 0 and r["warnings"] == []
    json.dumps(to_jsonable(r), allow_nan=False)


def test_touching_windows_allowed_and_additive():
    r = main(windows=[(0, 4), (4, 14)])
    assert r["valid"]
    assert r["summary"]["sum_of_window_losses_mg"] == F("10.000") - F("3.100")
    assert r["summary"]["loss_outside_windows_mg"] == 0


def test_gas_switch_window_refused():
    # Fixture switch rows 17/18 share 600 C: refused as not one heating pass.
    refused(main(windows=[(14, 20)]), "not_single_heating_pass")
    refused(main(windows=[(17, 18)]), "not_single_heating_pass")
    # A switch while T still rises: refused as a gas change.
    d = load("tga_main.csv")
    gas = list(d["purge_gas"])
    gas[16] = "air"
    r = tga_mass_loss_steps(d["temperature_c"], d["mass_mg"], gas, windows=[(14, 17)],
                            temperature_unit="C", mass_unit="mg", reference_mass_mg="10")
    refused(r, "gas_changes")
    assert r["row"] == 16


def test_crlf_checkout_gives_same_golden_bytes(tmp_path, monkeypatch):
    for name in SHA:
        (tmp_path / name).write_bytes((FIX / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    monkeypatch.setattr(sys.modules[__name__], "FIX", tmp_path)
    for name in SHA:
        load(name)                                   # SHA assertion inside


def test_refusal_provenance_is_cl27():
    r = main(reference_mass_mg=None)
    assert r["definition_id"] == "tga_mass_loss_steps_v1"
    assert r["algorithm_version"] == mod.ALGORITHM_VERSION == "cl27-steps-1"


def test_reference_is_declared_not_first_row():
    # Same data, declared reference 10.5 mg: every percentage changes, mg losses do not.
    r = main(reference_mass_mg="10.5")
    assert r["steps"][1]["loss_mg"] == F("6.68")
    assert r["steps"][1]["loss_percent_of_reference"] == F("6.68") / F("10.5") * 100
    assert r["summary"]["first_row_minus_reference_mg"] == F("-0.5")
    assert any("below the declared reference" in w for w in r["warnings"])
    assert r["summary"]["loss_outside_windows_mg"] == F("0.5") + F("0.12")


def test_percent_kelvin_parity_with_mg_celsius():
    d = load("tga_percent_kelvin.csv")
    gas = ["N2"] * len(d["temperature_k"])
    pk = tga_mass_loss_steps(d["temperature_k"], d["mass_percent"], gas, windows=[(0, 4), (6, 12)],
                             temperature_unit="K", mass_unit="percent", reference_mass_mg="10.000")
    mc = main(windows=[(0, 4), (6, 12)])
    assert pk["valid"] and mc["valid"]
    for a, b in zip(pk["steps"], mc["steps"]):
        assert a["loss_percent_of_reference"] == b["loss_percent_of_reference"]
        assert a["loss_mg"] == b["loss_mg"]
        assert a["temperature_start_c"] == b["temperature_start_c"]
    assert pk["mass_basis"]["declared_unit"] == "percent"
    assert pk["temperature"]["declared_unit"] == "K"


def test_buoyancy_gain_reported_not_clipped():
    d = load("tga_buoyancy_gain.csv")
    r = tga_mass_loss_steps(d["temperature_c"], d["mass_mg"], d["purge_gas"], windows=[(0, 2), (2, 8)],
                            temperature_unit="C", mass_unit="mg", reference_mass_mg="10.000")
    assert r["valid"]
    assert r["steps"][0]["loss_mg"] == F("-0.05") and r["steps"][0]["mass_gain"] is True
    assert any("mass increases" in w for w in r["warnings"])
    assert r["steps"][1]["loss_mg"] == F("6.05")
    assert r["summary"]["total_loss_to_last_window_end_percent"] == F(60)


def test_first_row_above_reference_warns():
    d = load("tga_buoyancy_gain.csv")
    r = tga_mass_loss_steps(d["temperature_c"], d["mass_mg"], d["purge_gas"], windows=[(1, 8)],
                            temperature_unit="C", mass_unit="mg", reference_mass_mg="9.990")
    assert r["summary"]["first_row_minus_reference_mg"] == F("0.01")
    assert any("exceeds the declared reference" in w for w in r["warnings"])


def test_isothermal_hold_inside_window_refused_but_around_it_allowed():
    d = load("tga_isothermal_hold.csv")
    kw = dict(temperature_unit="C", mass_unit="mg", reference_mass_mg="10.000")
    refused(tga_mass_loss_steps(d["temperature_c"], d["mass_mg"], d["purge_gas"], windows=[(0, 3)], **kw),
            "not_single_heating_pass")
    r = tga_mass_loss_steps(d["temperature_c"], d["mass_mg"], d["purge_gas"], windows=[(0, 1), (2, 3), (6, 7)], **kw)
    assert r["valid"]
    assert [s["loss_mg"] for s in r["steps"]] == [F("0.15"), F("0.1"), F("4.6")]
    # hold losses (rows 1->2 and 3->6) are outside the windows, and visible
    assert r["summary"]["loss_outside_windows_mg"] == F("0.05") + F("1.1")


# ---- refusals -----------------------------------------------------------------------

@pytest.mark.parametrize("ref,code", [(None, "reference_mass_required"), ("0", "invalid_reference_mass"),
                                      ("-1", "invalid_reference_mass"), ("nan", "nonfinite"),
                                      (True, "invalid_number"), ("1,5", "invalid_number")])
def test_reference_refusals(ref, code):
    refused(main(reference_mass_mg=ref), code)


@pytest.mark.parametrize("windows,code", [
    ([], "invalid_windows"),
    ("0,4", "invalid_windows"),
    (None, "invalid_windows"),
    ([(0, 4)] * 51, "invalid_windows"),
    ([(0, 0)], "too_few_points"),
    ([(4, 0)], "invalid_window"),
    ([(0, 99)], "invalid_window"),
    ([(-1, 4)], "invalid_window"),
    ([(0, 4.0)], "invalid_window"),
    ([(True, 4)], "invalid_window"),
    ([(0, 4, 5)], "invalid_window"),
    ([(0, 6), (5, 10)], "windows_overlap_or_unordered"),
    ([(6, 10), (0, 4)], "windows_overlap_or_unordered"),
])
def test_window_refusals(windows, code):
    refused(main(windows=windows), code)


@pytest.mark.parametrize("over,code", [
    ({"mass_unit": "g"}, "mass_unit_required"),
    ({"mass_unit": None}, "mass_unit_required"),
    ({"temperature_unit": "F"}, "temperature_unit_required"),
    ({"temperature_unit": None}, "temperature_unit_required"),
])
def test_unit_refusals(over, code):
    refused(main(**over), code)


def test_data_refusals():
    d = load("tga_main.csv")
    kw = dict(windows=[(0, 4)], temperature_unit="C", mass_unit="mg", reference_mass_mg="10")
    refused(tga_mass_loss_steps(d["temperature_c"], d["mass_mg"][:-1], d["purge_gas"], **kw), "invalid_input")
    refused(tga_mass_loss_steps(d["temperature_c"], d["mass_mg"], d["purge_gas"][:-1], **kw), "invalid_input")
    bad = list(d["mass_mg"]); bad[2] = "-0.1"
    refused(tga_mass_loss_steps(d["temperature_c"], bad, d["purge_gas"], **kw), "negative_mass")
    gas = list(d["purge_gas"]); gas[2] = ""
    refused(tga_mass_loss_steps(d["temperature_c"], d["mass_mg"], gas, **kw), "gas_not_declared")
    temps = list(d["temperature_c"]); temps[0] = "-300"
    refused(tga_mass_loss_steps(temps, d["mass_mg"], d["purge_gas"], **kw), "temperature_not_above_absolute_zero")
    refused(tga_mass_loss_steps("30,60", d["mass_mg"], d["purge_gas"], **kw), "invalid_input")


def test_percent_over_100_is_a_gain_not_refused():
    d = load("tga_percent_kelvin.csv")
    pct = list(d["mass_percent"]); pct[1] = "100.5"
    r = tga_mass_loss_steps(d["temperature_k"], pct, ["N2"] * len(pct), windows=[(0, 1)],
                            temperature_unit="K", mass_unit="percent", reference_mass_mg="10")
    assert r["valid"] and r["steps"][0]["mass_gain"] is True


def test_module_imports_only_stdlib_and_cl14():
    tree = ast.parse(pathlib.Path(inspect.getsourcefile(mod.tga_mass_loss_steps)).read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add("." * node.level + (node.module or ""))
    assert mods <= {"__future__", "decimal", "fractions", "math", "numbers", "re", "typing"}
