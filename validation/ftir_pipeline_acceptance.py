"""Independent synthetic FTIR raw-byte → band acceptance gate (CX review).

Run from root: python validation/ftir_pipeline_acceptance.py
No private spectra, pytest, API, or network required. Exits nonzero until all
readiness probes pass; the JSON summary separates the scientific and intake
checks from known robustness blockers. Re-run against later CL-15/17 revisions.
"""
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import hashlib
import json
import math
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vitrifit2.ftir_import_probe import (  # noqa: E402
    FtirImportError, parse_ftir_text, verify_ftir_probe,
)
from vitrifit2.ftir_band_analysis import (  # noqa: E402
    FtirBandError, analyze_band, analyze_probe_band,
)

SETTINGS = dict(encoding="utf-8", delimiter=",", decimal_mark=".",
                header_rows=2, axis_unit="cm-1", signal_type="absorbance")
OPTIONS = dict(anchors=[0, 8], band=[1, 7], relative_tolerance="0")
CHECKS = []


def check(name, fn):
    try:
        fn()
    except Exception as exc:
        CHECKS.append(dict(name=name, status="FAIL", detail=f"{type(exc).__name__}: {exc}"))
    else:
        CHECKS.append(dict(name=name, status="PASS"))


def refuses(fn, typ):
    try:
        fn()
    except typ:
        return
    raise AssertionError(f"expected {typ.__name__}")


def decimal_text(value):
    return format(value, "f")


def synthetic_case(seed, kind, descending, locale):
    """Construct a sloping baseline and known signed residuals independently.

    Generate exact integer milli-signal units; scale to percent/fraction
    without converting between signal representations inside the software.
    """
    rnd = random.Random(seed)
    x = [rnd.randrange(700, 1300)]
    for _ in range(8):
        x.append(x[-1] + rnd.randrange(1, 20))
    # Known, unique interior maximum; include negative areas deliberately.
    h = [0, -rnd.randint(1, 5), 12, 24, 55, 20, -3, 2, 0]
    for i in (2, 3, 5, 7):
        h[i] += rnd.randrange(-4, 5)
    sign = 1 if kind == "absorbance" else -1
    scale = Decimal("0.001") if kind != "transmittance_percent" else Decimal("0.1")
    y = [(Decimal(600 + (v-x[0]) + sign*z) * scale) for v, z in zip(x, h)]
    if descending:
        x, y, h = x[::-1], y[::-1], h[::-1]
    comma = locale == "comma"
    delim, mark = (";", ",") if comma else (",", ".")
    rows = [f"{a}{delim}{decimal_text(b).replace('.', mark)}" for a, b in zip(x, y)]
    raw = ("Synthetic acceptance case\r\nAxis,signal\r\n" +
           "\r\n".join(rows) + "\r\n\r\n").encode()
    settings = SETTINGS | dict(delimiter=delim, decimal_mark=mark, signal_type=kind)
    p = parse_ftir_text(raw, **settings)
    assert p.raw_sha256 == hashlib.sha256(raw).hexdigest()
    assert verify_ftir_probe(raw, p)
    assert p.trailing_blank_lines == 1
    out = analyze_probe_band(raw, p, **OPTIONS)
    # Oracle: area of signed residual segments = left rectangle plus
    # triangular adjustment; signal is known before the baseline is applied.
    residual = [Fraction(z)*Fraction(scale) for z in h]
    expected = sum(abs(x[i+1]-x[i]) *
                   (residual[i]+(residual[i+1]-residual[i])/2) for i in range(1,7))
    peak = h.index(max(h))
    assert Fraction(out["signed_area"]["exact"]) == expected
    assert Fraction(out["peak_height"]["exact"]) == residual[peak]
    assert Fraction(out["peak_wavenumber_cm_inv"]["exact"]) == x[peak]
    assert out["peak_row"] == peak
    assert out["has_negative_residual"] is True
    assert out["row_labels"] == {"peak": peak+3, "anchors": [3,11]}
    assert out["axis_orientation"] == ("descending" if descending else "ascending")
    assert out["signal_type"] == kind
    assert out["feature"] == ("peak" if sign == 1 else "dip")
    assert out["band"] == [1,7]
    json.dumps(out, allow_nan=False)
    return raw, p, out


def mutations():
    raw,p,_ = synthetic_case(11, "absorbance", False, "dot")
    assert not verify_ftir_probe(raw+b"\n", p)
    pt = p.points[4]
    for change in (dict(axis=math.nextafter(pt.axis, math.inf)),
                   dict(signal=math.nextafter(pt.signal, math.inf)),
                   dict(signal_decimal="0.123456"),
                   dict(line_number=99)):
        forged = replace(p, points=p.points[:4]+(replace(pt,**change),)+p.points[5:])
        assert not verify_ftir_probe(raw, forged)
        refuses(lambda: analyze_probe_band(raw, forged, **OPTIONS), FtirBandError)


def import_refusals():
    settings = SETTINGS | dict(header_rows=0)
    for bad in (
        b"1000,1e-999\n1001,0\n",
        b"1000,0\n1000.00000000000001,0\n",
        "١٠٠٠,0\n1001,0\n".encode(),
        b"1000,0\n1000,1\n",
        b"1000,0\n1001,nan\n",
    ):
        refuses(lambda: parse_ftir_text(bad, **settings), FtirImportError)


def direct(y, **over):
    options = dict(anchors=[0,4],band=[0,4],axis_unit="cm-1",
                   signal_type="absorbance",relative_tolerance="0")
    return analyze_band([1000,1001,1002,1003,1004], y, **(options|over))


def main():
    for seed in range(12):
        for kind in ("absorbance","transmittance_fraction","transmittance_percent"):
            for descending in (False,True):
                for locale in ("dot","comma"):
                    check(f"science/{seed}/{kind}/{descending}/{locale}",
                          lambda: synthetic_case(seed,kind,descending,locale))
    check("intake/tamper", mutations)
    check("intake/refusals", import_refusals)
    check("science/edge_peak", lambda: refuses(
        lambda: direct([0,0,1,0,0],band=[2,4]),FtirBandError))
    check("science/tied_peak", lambda: refuses(
        lambda: direct([0,1,1,0,0]),FtirBandError))
    # Readiness requires equivalent bounds for all accepted numeric input
    # types, and only typed refusal, not leaked overflow or quantized zero.
    check("guard/ascii_grammar", lambda: refuses(
        lambda: direct(["0","0","١","0","0"]),FtirBandError))
    check("guard/decimal_overflow", lambda: refuses(
        lambda: direct([0,0,Decimal("1e400"),0,0]),FtirBandError))
    check("guard/decimal_underflow", lambda: refuses(
        lambda: direct([0,0,Decimal("1e-400"),0,0]),FtirBandError))
    check("guard/unit_type", lambda: refuses(
        lambda: direct([0,0,1,0,0],axis_unit=[]),FtirBandError))
    summary = {}
    for r in CHECKS:
        group = r["name"].split("/")[0]
        counts = summary.setdefault(group, {"PASS":0,"FAIL":0})
        counts[r["status"]] += 1
    fails = [r for r in CHECKS if r["status"]=="FAIL"]
    print(json.dumps(dict(summary=summary, failures=fails),indent=2,allow_nan=False))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
