"""CL-17 synthetic tests for the isolated FTIR band analysis.

Every input is artificial. The cases mirror the independent CX-15 oracle
(``validation/science_contract_oracles.py`` at ``c28e688``, exact rational
arithmetic) but are written out here so the test needs no other file. Expected
values were derived by hand (see the comment on the trapezoid sum) and agree
with the oracle's ``--json`` output.
"""
from decimal import Decimal
from fractions import Fraction as F

import pytest

from vitrifit2.ftir_band_analysis import (
    ALGORITHM_VERSION,
    METHOD,
    FtirBandError,
    analyze_band,
    analyze_probe_band,
)
from vitrifit2.ftir_import_probe import parse_ftir_text

TOL = "0.000000001"
X = [1000, 1005, 1010, 1018, 1030, 1040, 1050]
ABS = ["0.1", "0.101", "0.302", "0.6036", "0.306", "0.108", "0.11"]
BASE = dict(anchors=[0, 6], band=[1, 5], signal_type="absorbance", axis_unit="cm^-1",
            relative_tolerance=TOL)


def run(x=X, y=ABS, **over):
    kw = {**BASE, **over}
    return analyze_band(x, y, **kw)


def exact(q):
    return F(q["exact"])


def test_absorbance_peak_hand_arithmetic():
    r = run()
    # corrected rows 1..5 = 0, 1/5, 1/2, 1/5, 0 at x = 1005, 1010, 1018, 1030, 1040
    # trapezoids: 5*(0+.2)/2 + 8*(.2+.5)/2 + 12*(.5+.2)/2 + 10*(.2+0)/2 = .5+2.8+4.2+1 = 8.5
    assert r["method"] == METHOD and r["algorithm_version"] == ALGORITHM_VERSION
    assert r["feature"] == "peak" and r["axis_orientation"] == "ascending"
    assert r["peak_row"] == 3 and exact(r["peak_wavenumber_cm_inv"]) == 1018
    assert exact(r["peak_height"]) == F(1, 2)
    assert exact(r["signed_area"]) == F(17, 2)
    assert exact(r["baseline_slope"]) == F(1, 5000)
    assert r["has_negative_residual"] is False
    assert [exact(s) for s in r["local_axis_spacing_cm_inv"]] == [8, 12]


def test_descending_axis_gives_the_same_area_and_height():
    x = [1060] + X[::-1]
    y = [str(Decimal("0.1") + Decimal("0.0002") * 60)] + ABS[::-1]
    r = analyze_band(x, y, anchors=[0, 7], band=[2, 6], signal_type="absorbance",
                     axis_unit="cm^-1", relative_tolerance=TOL)
    assert r["axis_orientation"] == "descending" and r["peak_row"] == 4
    assert exact(r["peak_wavenumber_cm_inv"]) == 1018
    assert exact(r["signed_area"]) == F(17, 2) and exact(r["peak_height"]) == F(1, 2)


def test_transmittance_dip_fraction_and_percent_are_distinct_definitions():
    frac = ["0.9", "0.9", "0.8", "0.65", "0.8", "0.9", "0.9"]
    r = run(y=frac, signal_type="transmittance_fraction")
    assert r["feature"] == "dip"
    assert exact(r["peak_height"]) == F(1, 4) and exact(r["signed_area"]) == F(17, 4)
    pct = ["90", "90", "80", "65", "80", "90", "90"]
    r = run(y=pct, signal_type="transmittance_percent")
    assert exact(r["peak_height"]) == 25 and exact(r["signed_area"]) == 425
    # a dip file analysed as absorbance has no positive peak (here the band-edge rows tie
    # at zero): refused, never converted into the other definition
    with pytest.raises(FtirBandError, match="not unique|no positive"):
        run(y=pct, signal_type="absorbance")


def test_negative_residual_is_reported_and_not_clipped():
    y = list(ABS)
    y[1] = "0.091"
    r = run(y=y)
    assert r["has_negative_residual"] is True
    assert exact(r["signed_area"]) == F(339, 40)      # a clipped area would be larger


@pytest.mark.parametrize("name, over, match", [
    ("ambiguous peak", dict(y=["0.1", "0.101", "0.302", "0.6036", "0.606", "0.108", "0.11"]), "not unique"),
    ("near tie inside tolerance", dict(y=["0.1", "0.101", "0.302", "0.6036", "0.6059999999", "0.108", "0.11"]), "not unique"),
    ("peak on band edge", dict(band=[3, 5]), "first or last"),
    ("anchors do not bracket", dict(anchors=[2, 6]), "bracket"),
    ("duplicate axis", dict(x=[1000, 1005, 1010, 1010, 1030, 1040, 1050]), "strictly monotonic"),
    ("non-monotonic axis", dict(x=[1000, 1005, 1003, 1018, 1030, 1040, 1050]), "strictly monotonic"),
    ("unknown axis unit", dict(axis_unit="unknown"), "wavenumber unit"),
    ("micrometre axis", dict(axis_unit="um"), "wavenumber unit"),
    ("unknown signal type", dict(signal_type="unknown"), "signal type"),
    ("fraction given as percent", dict(y=["90"] * 7, signal_type="transmittance_fraction"), "outside 0..1"),
    ("percent above 100", dict(y=["90"] * 6 + ["101"], signal_type="transmittance_percent"), "outside 0..100"),
    ("non-finite signal", dict(y=ABS[:3] + ["inf"] + ABS[4:]), "finite decimal"),
    ("nan signal", dict(y=ABS[:3] + ["NaN"] + ABS[4:]), "finite decimal"),
    ("NaN tolerance", dict(relative_tolerance="NaN"), "finite decimal"),
    ("tolerance 1", dict(relative_tolerance="1"), "0 <= tol < 1"),
    ("negative tolerance", dict(relative_tolerance="-0.1"), "0 <= tol < 1"),
    ("missing tolerance", dict(relative_tolerance=None), "required"),
    ("zero wavenumber", dict(x=[0, 5, 10, 18, 30, 40, 50]), "positive"),
    ("band of two rows", dict(band=[1, 2]), "invalid row range"),
    ("band outside file", dict(band=[1, 9], anchors=[0, 6]), "invalid row range"),
    ("one anchor row", dict(anchors=[3, 3]), "invalid row range"),
    ("bool row index", dict(band=[True, 5]), "integer"),
    ("float row index", dict(band=[1.0, 5]), "integer"),
    ("length mismatch", dict(y=ABS[:6]), "same length"),
    ("float signal", dict(y=[0.1, 0.101, 0.302, 0.6036, 0.306, 0.108, 0.11]), "floats"),
    ("bool signal", dict(y=[True] + ABS[1:]), "booleans"),
    ("huge exponent", dict(y=["1e999"] + ABS[1:]), "exponent"),
    ("flat band, no feature", dict(y=["0.1"] * 7), "not unique"),
])
def test_refusals(name, over, match):
    with pytest.raises(FtirBandError, match=match):
        run(**over)


def test_inputs_are_not_modified_and_result_is_deterministic():
    x, y = list(X), list(ABS)
    a = run(x=x, y=y)
    assert x == X and y == ABS
    assert a == run(x=tuple(X), y=tuple(ABS))


def test_exact_arithmetic_has_no_binary_rounding():
    # 0.1 + 0.2 style values: with floats the corrected peak would not be exactly 1/2
    r = run()
    assert exact(r["peak_height"]) == F(1, 2) and r["peak_height"]["float"] == 0.5


def _probe_bytes():
    rows = "".join(f"{a},{s}\n" for a, s in zip(X, ABS))
    return ("Wavenumber,Absorbance\n" + rows).encode()


def _probe(raw=None, axis_unit="cm-1", signal_type="absorbance"):
    raw = raw or _probe_bytes()
    return raw, parse_ftir_text(raw, encoding="utf-8", delimiter=",", decimal_mark=".",
                                header_rows=1, axis_unit=axis_unit, signal_type=signal_type)


def test_probe_adapter_matches_the_direct_call_and_reports_physical_lines():
    raw, probe = _probe()
    r = analyze_probe_band(raw, probe, anchors=[0, 6], band=[1, 5], relative_tolerance=TOL)
    assert exact(r["signed_area"]) == F(17, 2) and r["peak_row"] == 3
    # header is physical line 1, so row 3 is line 5 and the anchors are lines 2 and 8
    assert r["row_labels"] == {"peak": 5, "anchors": [2, 8]}


def test_probe_adapter_refuses_a_probe_that_does_not_match_the_raw_bytes():
    raw, probe = _probe()
    with pytest.raises(FtirBandError, match="does not match"):
        analyze_probe_band(raw + b"1060,0.5\n", probe, anchors=[0, 6], band=[1, 5], relative_tolerance=TOL)
    with pytest.raises(FtirBandError, match="does not match"):
        analyze_probe_band(raw, "not a probe", anchors=[0, 6], band=[1, 5], relative_tolerance=TOL)


def test_probe_adapter_refuses_a_micrometre_axis():
    raw, probe = _probe(axis_unit="um")
    with pytest.raises(FtirBandError, match="no implicit conversion"):
        analyze_probe_band(raw, probe, anchors=[0, 6], band=[1, 5], relative_tolerance=TOL)


def test_probe_adapter_uses_the_declared_signal_type():
    pct = "".join(f"{a},{s}\n" for a, s in zip(X, ["90", "90", "80", "65", "80", "90", "90"]))
    raw, probe = _probe(("w,T\n" + pct).encode(), signal_type="transmittance_percent")
    r = analyze_probe_band(raw, probe, anchors=[0, 6], band=[1, 5], relative_tolerance=TOL)
    assert r["feature"] == "dip" and exact(r["peak_height"]) == 25
