"""CL-51 Stage 2: cross-module scientific audit (test/docs only, synthetic data).

DMA/DSC are covered by CL-47/CL-48, rheology/tensile by CL-50 and axis display by CL-49; not repeated here.
  S  safeguards verified in TGA, FTIR, relaxation import, kinetics and actuation (must not regress)
  F  strict-xfail findings (owner approval needed where a validated v1 algorithm is involved)
See docs/v2/proposals/CL51_BETA_READINESS.md §3.
"""
import numpy as np
import pytest
from pydantic import ValidationError

from can_relax.core.kinetics import KineticsEngine
from vitrifit2.actuation import propose_cycles
from vitrifit2.ftir_workspace import Settings as FtirSettings
from vitrifit2.import_adapter import preview_relaxation_upload
from vitrifit2.tga_workspace import Settings as TgaSettings

TGA_OK = {"encoding": "utf-8", "delimiter": ",", "decimal_mark": ".", "header_rows": 1, "temperature_unit": "C",
          "mass_unit": "mg", "reference_mass_mg": "10.0", "gas_mode": "constant", "gas": "N2"}
FTIR_OK = {"encoding": "utf-8", "delimiter": ",", "decimal_mark": ".", "header_rows": 1, "axis_unit": "cm-1",
           "signal_type": "absorbance"}


def relaxation_csv(header, times=(1, 2, 4, 8, 16, 32), temp=150):
    rows = "\n".join(f"{temp},{t},{2.0 * 0.9 ** i}" for i, t in enumerate(times))
    return (header + "\n" + rows + "\n").encode()


# ============================================================ S. safeguards
@pytest.mark.parametrize("missing", ["temperature_unit", "mass_unit", "reference_mass_mg"])
def test_s1_tga_units_and_reference_mass_have_no_defaults(missing):
    TgaSettings(**TGA_OK)
    with pytest.raises(ValidationError):
        TgaSettings(**{k: v for k, v in TGA_OK.items() if k != missing})


@pytest.mark.parametrize("bad", [{"temperature_unit": "F"}, {"mass_unit": "g"}, {"mass_unit": "%"}])
def test_s1b_tga_unknown_units_refused(bad):
    with pytest.raises(ValidationError):
        TgaSettings(**{**TGA_OK, **bad})


@pytest.mark.parametrize("missing", ["axis_unit", "signal_type"])
def test_s2_ftir_axis_unit_and_signal_type_have_no_defaults(missing):
    FtirSettings(**FTIR_OK)
    with pytest.raises(ValidationError):
        FtirSettings(**{k: v for k, v in FTIR_OK.items() if k != missing})


def test_s3_relaxation_declared_units_are_converted_exactly():
    c = preview_relaxation_upload("r.csv", relaxation_csv("Temp (C),Time (min),Modulus (kPa)"))["curves"][0]
    assert c["last_time_s"] == 32 * 60 and c["first_modulus_mpa"] == pytest.approx(2e-3)


@pytest.mark.parametrize("header", ["Temp (C),Time (h),Modulus (MPa)", "Temp (C),Time (s),Modulus (GPa)",
                                    "Temp (F),Time (s),Modulus (MPa)", "Temp (C),Time (ms),Modulus (MPa)"])
def test_s3b_relaxation_unsupported_units_are_refused(header):
    with pytest.raises(ValueError):
        preview_relaxation_upload("r.csv", relaxation_csv(header))


def test_s4_vft_requires_four_distinct_temperatures_not_four_points():
    T = [100, 100, 120, 120, 140, 140]                       # six points, three temperatures
    tau = np.exp(-20 + 12000 / (np.array(T) + 273.15))
    assert KineticsEngine().fit_vft(T, tau) is None


def test_s5_actuation_cycles_need_increasing_explicit_thresholds():
    with pytest.raises(ValueError):
        propose_cycles([], 80.0, 30.0)


def test_s6_kinetic_prediction_requires_explicit_extrapolation_permission():
    from vitrifit2.kinetic_prediction import predict_saved_kinetics
    with pytest.raises(ValueError, match="explicit extrapolation permission"):
        predict_saved_kinetics(None, "c", "s", [150.0], "yes", None)


# ============================================================ F. findings
xfail = lambda reason: pytest.mark.xfail(strict=True, reason=reason)


@xfail("X-P1-1: relaxation headers without units are read as s/MPa with no warning (validated v1 parser)")
def test_f1_unitless_relaxation_headers_are_flagged_or_refused():
    try:
        preview = preview_relaxation_upload("r.csv", relaxation_csv("Temp (C),Time,Modulus"))
    except ValueError:
        return
    text = " ".join(preview["curves"][0]["warnings"] + preview.get("warnings", [])).lower()
    assert "unit" in text and ("assum" in text or "confirm" in text)


@xfail("X-P2-1: 'Modulus (mPa)' (millipascal) is lower-cased and read as MPa, a 1e9 error")
def test_f2_millipascal_is_not_megapascal():
    with pytest.raises(ValueError):
        preview_relaxation_upload("r.csv", relaxation_csv("Temp (C),Time (s),Modulus (mPa)"))


@xfail("X-P2-2: a VFT fit whose T0 sits on its bound (0 K or T_min-1 K) is returned with no boundary flag")
def test_f3_vft_boundary_solution_is_flagged():
    T = np.array([100, 110, 120, 130, 140.])
    tau = np.exp(-20 + 12000 / (T + 273.15))                # pure Arrhenius: VFT degenerates to T0 = 0 K
    fit = KineticsEngine().fit_vft(T, tau)
    assert fit is not None and fit["Params"]["T0"] == pytest.approx(0.0, abs=1e-6)
    flags = " ".join(str(fit.get(k, "")) for k in ("Warning", "Warnings", "Flags", "boundary")).lower()
    assert "bound" in flags
