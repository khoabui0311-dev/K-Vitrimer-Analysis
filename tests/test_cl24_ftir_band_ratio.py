"""CL-24: FTIR band ratio and conversion series, synthetic data only.

Oracle: hand arithmetic on exact triangle bands over a sloped linear baseline.
For a band with corrected values [0, h/2, h, h/2, 0] on unit spacing, the CL-17
height is h and the trapezoid area is 2h, so both ratios equal h_t / h_r.
"""
from __future__ import annotations

import ast
import json
import pathlib
from decimal import Decimal
from fractions import Fraction

import pytest

from vitrifit2 import ftir_band_ratio as fr
from vitrifit2.ftir_band_analysis import FtirBandError
from vitrifit2.ftir_band_ratio import FtirRatioError, band_ratio, conversion_series

N = 30
AXIS = [str(1000 + 2 * i) for i in range(N)]           # ascending, 2 cm^-1 spacing
TARGET = {"anchors": [4, 10], "band": [5, 9]}
REFERENCE = {"anchors": [17, 23], "band": [18, 22]}
TRI = [Decimal(0), Decimal("0.5"), Decimal(1), Decimal("0.5"), Decimal(0)]


def spectrum(h_t, h_r, slope="0.0005", offset="0.1"):
    s, o = Decimal(slope), Decimal(offset)
    y = [o + s * i for i in range(N)]
    for k, f in enumerate(TRI):
        y[5 + k] += Decimal(h_t) * f
        y[18 + k] += Decimal(h_r) * f
    return [str(v) for v in y]


COMMON = dict(signal_type="absorbance", axis_unit="cm^-1", relative_tolerance="0")


def ratio(sig, **over):
    kw = {**dict(target=TARGET, reference=REFERENCE, quantity="height"), **COMMON, **over}
    return band_ratio(AXIS, sig, **kw)


def series(sigs, **over):
    kw = {**dict(times=[str(10 * i) for i in range(len(sigs))], time_unit="min", target=TARGET,
                 reference=REFERENCE, quantity="height", direction="consumption", reference_index=0),
          **COMMON, **over}
    return conversion_series(AXIS, sigs, **kw)


def code_of(fn, *a, **k):
    with pytest.raises(FtirRatioError) as exc:
        fn(*a, **k)
    assert isinstance(exc.value, FtirBandError)
    return exc.value.code


# ---- band ratio ----------------------------------------------------------------

@pytest.mark.parametrize("quantity", ["height", "area"])
def test_ratio_hand_arithmetic(quantity):
    r = ratio(spectrum("0.6", "0.4"), quantity=quantity)
    assert Fraction(r["ratio"]["exact"]) == Fraction(3, 2)
    assert r["ratio"]["float"] == 1.5
    assert Fraction(r["target"]["peak_height"]["exact"]) == Fraction("0.6")
    # area = 2 h * spacing(2 cm^-1)
    assert Fraction(r["target"]["signed_area"]["exact"]) == Fraction("0.6") * 2 * 2
    assert r["target"]["peak_wavenumber_cm_inv"]["float"] == 1014.0
    assert r["reference"]["peak_wavenumber_cm_inv"]["float"] == 1040.0
    json.dumps(r, allow_nan=False)


def test_ratio_independent_of_path_length_scaling():
    # Beer-Lambert: doubling path length doubles every absorbance; the ratio is unchanged.
    a = ratio(spectrum("0.6", "0.4", slope="0.0005", offset="0.1"))
    b = ratio(spectrum("1.2", "0.8", slope="0.001", offset="0.2"))
    assert a["ratio"]["exact"] == b["ratio"]["exact"] == "3/2"


def test_descending_axis_same_ratio():
    sig = spectrum("0.6", "0.4")
    desc_axis = AXIS[::-1]
    t = {"anchors": [N - 1 - 10, N - 1 - 4], "band": [N - 1 - 9, N - 1 - 5]}
    r = {"anchors": [N - 1 - 23, N - 1 - 17], "band": [N - 1 - 22, N - 1 - 18]}
    out = band_ratio(desc_axis, sig[::-1], target=t, reference=r, quantity="area", **COMMON)
    assert out["ratio"]["exact"] == "3/2"


@pytest.mark.parametrize("signal_type", ["transmittance_fraction", "transmittance_percent", "Absorbance", None])
def test_transmittance_refused_not_converted(signal_type):
    kw = {**COMMON, "signal_type": signal_type}
    assert code_of(band_ratio, AXIS, spectrum("0.6", "0.4"), target=TARGET, reference=REFERENCE,
                   quantity="height", **kw) == "absorbance_required"


@pytest.mark.parametrize("quantity", [None, "Height", "peak", ["height"]])
def test_quantity_required(quantity):
    assert code_of(ratio, spectrum("0.6", "0.4"), quantity=quantity) == "invalid_quantity"


@pytest.mark.parametrize("ref", [
    {"anchors": [10, 16], "band": [11, 15]},     # shares anchor row 10
    {"anchors": [6, 12], "band": [7, 11]},       # overlaps band
    {"anchors": [0, 29], "band": [18, 22]},      # contains target
])
def test_overlapping_bands_refused(ref):
    assert code_of(ratio, spectrum("0.6", "0.4"), reference=ref) == "overlapping_bands"


@pytest.mark.parametrize("spec", [None, {"anchors": [17, 23]}, {"anchors": [17, 23], "band": [18, 22], "x": 1}])
def test_band_spec_shape(spec):
    assert code_of(ratio, spectrum("0.6", "0.4"), reference=spec) == "invalid_band_spec"


def test_cl17_refusals_are_wrapped():
    # reference band flat -> CL-17 "no positive feature" / tie refusal surfaces as band_refused
    assert code_of(ratio, spectrum("0.6", "0")) == "band_refused"
    sig = spectrum("0.6", "0.4")
    sig[3] = 0.1                                   # float input refused by CL-17
    assert code_of(ratio, sig) == "band_refused"


def test_nonpositive_reference_area_refused():
    # Reference band with a deep negative wing: positive interior peak, negative total area.
    sig = spectrum("0.6", "0.4")
    base = [Decimal("0.1") + Decimal("0.0005") * i for i in range(N)]
    for k, extra in enumerate(["-1", "-1", "0.1", "-1", "-1"]):
        sig[18 + k] = str(base[18 + k] + Decimal(extra))
    assert code_of(ratio, sig, quantity="area") == "nonpositive_reference"
    out = ratio(sig, quantity="height")
    assert out["ratio"]["exact"] == "6"
    assert any("negative baseline-corrected" in w for w in out["warnings"])


# ---- conversion series ----------------------------------------------------------

def test_consumption_hand_arithmetic():
    sigs = [spectrum(h, "0.4") for h in ("0.8", "0.6", "0.2", "0")[:3]] + [spectrum("0.1", "0.4")]
    out = series(sigs)
    alphas = [Fraction(r["conversion"]["exact"]) for r in out["rows"]]
    assert alphas == [0, Fraction(1, 4), Fraction(3, 4), Fraction(7, 8)]
    assert out["definition"] == "alpha = 1 - R_i / R_ref"
    assert [r["time"]["float"] for r in out["rows"]] == [0.0, 10.0, 20.0, 30.0]
    assert out["indices_outside_unit_interval"] == []
    json.dumps(out, allow_nan=False)


def test_consumption_cancels_reference_band_drift():
    # Sample thins over time: every absorbance scales, conversion is unchanged.
    plain = series([spectrum("0.8", "0.4"), spectrum("0.4", "0.4")])
    thin = series([spectrum("0.8", "0.4"), spectrum("0.2", "0.2")])
    assert plain["rows"][1]["conversion"]["exact"] == thin["rows"][1]["conversion"]["exact"] == "1/2"


def test_formation_hand_arithmetic_and_no_clipping():
    sigs = [spectrum(h, "0.5") for h in ("0.1", "0.3", "0.5", "0.6")]
    out = series(sigs, direction="formation", reference_index=0, end_index=2)
    alphas = [Fraction(r["conversion"]["exact"]) for r in out["rows"]]
    assert alphas == [0, Fraction(1, 2), 1, Fraction(5, 4)]
    assert out["indices_outside_unit_interval"] == [3]
    assert any("not clipped" in w for w in out["warnings"])


def test_negative_conversion_reported():
    out = series([spectrum("0.4", "0.4"), spectrum("0.5", "0.4")])
    assert Fraction(out["rows"][1]["conversion"]["exact"]) == Fraction(-1, 4)
    assert out["indices_outside_unit_interval"] == [1]


@pytest.mark.parametrize("over,code", [
    ({"direction": "up"}, "invalid_direction"),
    ({"direction": None}, "invalid_direction"),
    ({"time_unit": "sec"}, "invalid_time_unit"),
    ({"time_unit": None}, "invalid_time_unit"),
    ({"times": ["0", "0"]}, "invalid_times"),
    ({"times": ["10", "0"]}, "invalid_times"),
    ({"times": ["0"]}, "invalid_times"),
    ({"times": [0.0, 1.0]}, "invalid_times"),
    ({"times": "0,1"}, "invalid_times"),
    ({"reference_index": 2}, "invalid_index"),
    ({"reference_index": -1}, "invalid_index"),
    ({"reference_index": True}, "invalid_index"),
    ({"reference_index": None}, "invalid_index"),
    ({"end_index": 1}, "unexpected_end_index"),
    ({"direction": "formation"}, "invalid_index"),
    ({"direction": "formation", "end_index": 0}, "invalid_index"),
])
def test_series_declaration_refusals(over, code):
    sigs = [spectrum("0.8", "0.4"), spectrum("0.4", "0.4")]
    assert code_of(series, sigs, **over) == code


def test_series_shape_refusals():
    assert code_of(series, [spectrum("0.8", "0.4")]) == "invalid_series"
    assert code_of(series, "abc") == "invalid_series"
    assert code_of(series, [spectrum("0.8", "0.4")] * (fr.MAX_SPECTRA + 1),
                   times=[str(i) for i in range(fr.MAX_SPECTRA + 1)]) == "invalid_series"


def test_series_spectrum_on_different_grid_refused():
    sigs = [spectrum("0.8", "0.4"), spectrum("0.4", "0.4")[:-1]]   # one point short
    assert code_of(series, sigs) == "band_refused"


def test_zero_change_formation_refused():
    sigs = [spectrum("0.3", "0.4"), spectrum("0.3", "0.4")]
    assert code_of(series, sigs, direction="formation", end_index=1) == "zero_ratio_change"


def test_target_peak_position_echoed_per_row():
    out = series([spectrum("0.8", "0.4"), spectrum("0.4", "0.4")])
    assert {r["peak_wavenumber_target"]["float"] for r in out["rows"]} == {1014.0}


def test_engine_imports_stdlib_only():
    from vitrifit2.vendor import kpa_ftir
    assert fr.band_ratio is kpa_ftir.band_ratio
    tree = ast.parse(pathlib.Path(kpa_ftir.__file__).read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add("." * node.level + (node.module or ""))
    assert mods <= {"__future__", "decimal", "fractions", "math", "re"}
