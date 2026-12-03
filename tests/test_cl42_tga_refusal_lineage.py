"""CL-42: named refusal coverage that the ported CL-14/18/27 lineage did not name.

R4 (#6 7361622375) found ``loss_tangent_not_decreasing`` reachable but untested. These
cases pin the code at the numerical core and at the HTTP layer, where the refusal must
surface as a 422 carrying the same code (not only a status code). Synthetic data only.
"""

from __future__ import annotations

import json

import pytest

from vitrifit2.tga_onset_core import tga_onset_two_window

T = [str(10 * i) for i in range(10)]          # 0..90 C, strictly increasing
GAS = ["N2"] * 10
BASE = [0, 3]
LOSS = [5, 8]


def _onset(mass, **kw):
    return tga_onset_two_window(T, mass, GAS, baseline_rows=BASE, loss_rows=LOSS,
                                temperature_unit="C", mass_unit="mg", **kw)


# Baseline flat at 10 mg; only the loss window changes between cases.
FLAT_LOSS = ["10", "10", "10", "10", "10", "9", "9", "9", "9", "9"]
GAIN_LOSS = ["10", "10", "10", "10", "10", "9", "9.5", "10", "10.5", "11"]
REAL_LOSS = ["10", "10", "10", "10", "10", "9", "8", "7", "6", "5"]


@pytest.mark.parametrize("policy", [None, "after_baseline_end_to_loss_end"])
@pytest.mark.parametrize("mass, slope", [(FLAT_LOSS, "0"), (GAIN_LOSS, "1/20")])
def test_loss_window_without_mass_loss_is_refused(mass, slope, policy):
    kw = {} if policy is None else {"onset_bounds": policy}
    r = _onset(mass, **kw)
    assert r["valid"] is False
    assert r["code"] == "loss_tangent_not_decreasing"
    assert f"slope {slope} " in r["reason"]
    assert "onset_temperature_c" not in r


def test_control_real_loss_is_accepted():
    r = _onset(REAL_LOSS, onset_bounds="after_baseline_end_to_loss_end")
    assert r["valid"] is True, r


def test_decreasing_check_precedes_steeper_check():
    # Baseline itself decreasing faster than a flat loss window: both conditions fail;
    # the documented order reports "not decreasing" first, never a computed onset.
    mass = ["13", "12", "11", "10", "10", "9", "9", "9", "9", "9"]
    r = _onset(mass)
    assert r["code"] == "loss_tangent_not_decreasing"


def test_http_surfaces_the_same_code():
    fastapi = pytest.importorskip("fastapi")  # noqa: F841
    from fastapi.testclient import TestClient
    from vitrifit2.api import app

    cfg = dict(encoding="utf-8", delimiter=",", decimal_mark=".", header_rows=1,
               temperature_unit="C", mass_unit="mg", reference_mass_mg="10",
               gas_mode="constant", gas="N2")
    raw = ("T,m\n" + "\n".join(f"{t},{m}" for t, m in zip(T, FLAT_LOSS)) + "\n").encode()

    def send(path, selection=None):
        form = {"settings": json.dumps(cfg)}
        if selection is not None:
            form["selection"] = json.dumps(selection)
        return c.post("/api/tga/" + path, files={"file": ("synthetic.csv", raw, "text/plain")}, data=form)

    with TestClient(app) as c:
        p = send("preview")
        assert p.status_code == 200, p.text
        r = send("analyze", dict(source_token=p.json()["source_token"], method="onset",
                                 baseline=BASE, loss=LOSS,
                                 bounds_policy="after_baseline_end_to_loss_end"))
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "loss_tangent_not_decreasing"
    assert detail["valid"] is False
