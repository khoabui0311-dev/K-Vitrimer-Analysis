"""CL-33: FTIR instrument-export *layout* acceptance through the real API (synthetic only).

Each case builds a synthetic spectrum in a common text-export layout and sends it
through /api/ftir/preview, /api/ftir/band and /api/ftir/ratio. No vendor content
or real data is used; only the layout (header lines, delimiter, decimal mark,
orientation, notation, line endings, footer, column count) is imitated.

Fixtures are generated here rather than committed, so a Windows checkout cannot
rewrite their line endings (the CL-27 CRLF lesson).

Oracle (exact): absorbance = sloped baseline + triangle bands [0, h/2, h, h/2, 0]
on a 4 cm^-1 grid, so CL-17 height = h and signed area = 2 h * 4; the CL-24 ratio
target/reference = h_t / h_r for both height and area.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal as D
from fractions import Fraction as F

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from vitrifit2.api import app  # noqa: E402

N = 901                                   # 4000 .. 400 cm^-1, step 4 (descending in "file order")
STEP = 4
H_T, H_R = D("0.6"), D("0.4")             # carbonyl-like target, aromatic-like reference (synthetic)
T_ROWS, R_ROWS = (568, 572), (598, 602)   # 1728..1712 and 1608..1592 cm^-1
T_ANCH, R_ANCH = (566, 574), (596, 604)
TRI = [D(0), D("0.5"), D(1), D("0.5"), D(0)]


def absorbance():
    y = [D("0.05") + D("0.00001") * i for i in range(N)]
    for k, f in enumerate(TRI):
        y[T_ROWS[0] + k] += H_T * f
        y[R_ROWS[0] + k] += H_R * f
    return y


AXIS = [D(4000 - STEP * i) for i in range(N)]


def fmt(v: D, decimal=".", sci=False):
    s = f"{v:.6E}" if sci else format(v.normalize() if v == v.to_integral() else v, "f")
    return s.replace(".", decimal)


def layout(*, delim=",", decimal=".", header=(), ascending=False, sci=False, nl="\n", bom=False,
           trailing_blank=0, trailing_delim=False, footer=(), extra_col=False, signal=None, axis=None):
    ax = axis or AXIS
    sig = signal or absorbance()
    rows = list(zip(ax, sig))
    if ascending:
        rows = rows[::-1]
    lines = list(header)
    for a, s in rows:
        cells = [fmt(a, decimal, sci), fmt(s, decimal, sci)]
        if extra_col:
            cells.append(fmt(D(100) - s, decimal, sci))
        lines.append(delim.join(cells) + (delim if trailing_delim else ""))
    lines += [""] * trailing_blank + list(footer)
    text = nl.join(lines) + nl
    return (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")


def settings(**over):
    s = dict(encoding="utf-8", delimiter=",", decimal_mark=".", header_rows=0,
             axis_unit="cm-1", signal_type="absorbance")
    s.update(over)
    return s


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def post(client, path, raw, cfg, sel=None):
    data = {"settings": json.dumps(cfg)}
    if sel is not None:
        data["selection"] = json.dumps(sel)
    return client.post("/api/ftir/" + path, files={"file": ("spectrum.txt", raw, "text/plain")}, data=data)


def rows_for(ascending):
    """Row indices of the bands in file order."""
    def m(pair):
        return [N - 1 - pair[1], N - 1 - pair[0]] if ascending else list(pair)
    return m(T_ANCH), m(T_ROWS), m(R_ANCH), m(R_ROWS)


def full_check(client, raw, cfg, ascending=False, expect_lines_offset=None):
    p = post(client, "preview", raw, cfg)
    assert p.status_code == 200, p.text
    pv = p.json()
    assert pv["point_count"] == N
    assert pv["axis_orientation"] == ("ascending" if ascending else "descending")
    ta, tb, ra, rb = rows_for(ascending)
    band = post(client, "band", raw, cfg, dict(source_token=pv["source_token"], anchors=ta, band=tb,
                                               relative_tolerance="0"))
    assert band.status_code == 200, band.text
    res = band.json()["result"]
    assert F(res["peak_height"]["exact"]) == F(H_T)
    assert F(res["signed_area"]["exact"]) == F(H_T) * 2 * STEP
    assert F(res["peak_wavenumber_cm_inv"]["exact"]) == 1720
    if expect_lines_offset is not None:
        peak_row = res["peak_row"]
        assert res["row_labels"]["peak"] == peak_row + 1 + expect_lines_offset
    for q in ("height", "area"):
        r = post(client, "ratio", raw, cfg, dict(source_token=pv["source_token"],
                                                 target=dict(anchors=ta, band=tb),
                                                 reference=dict(anchors=ra, band=rb),
                                                 relative_tolerance="0", quantity=q))
        assert r.status_code == 200, r.text
        assert r.json()["result"]["ratio"]["exact"] == "3/2"
    return pv


def refused(client, raw, cfg, needle):
    p = post(client, "preview", raw, cfg)
    assert p.status_code == 422, p.text
    assert needle in p.text, p.text
    return p.json()["detail"]


# ---- accepted layouts (exact results) ----------------------------------------------------

def test_a_no_header_comma_descending(client):
    pv = full_check(client, layout(), settings(), expect_lines_offset=0)
    assert pv["physical_lines"][0] == 1


def test_b_tab_ascending_one_header(client):
    raw = layout(delim="\t", ascending=True, header=["cm-1\tAbsorbance"])
    full_check(client, raw, settings(delimiter="\t", header_rows=1), ascending=True, expect_lines_offset=1)


def test_c_semicolon_comma_decimal(client):
    raw = layout(delim=";", decimal=",", header=["Wavenumber;A"])
    full_check(client, raw, settings(delimiter=";", decimal_mark=",", header_rows=1), expect_lines_offset=1)


def test_d_two_title_lines(client):
    raw = layout(header=["Synthetic sample S-1 (anonymous)", "Wavenumber (cm-1),Absorbance"])
    full_check(client, raw, settings(header_rows=2), expect_lines_offset=2)


def test_e_scientific_notation(client):
    raw = layout(sci=True)                                   # Python Decimal style: E+3 / E-2
    assert raw.startswith(b"4.000000E+3,5.000000E-2")
    full_check(client, raw, settings())
    padded = re.sub(rb"E([+-])(\d)\b", rb"E\g<1>0\2", raw)  # instrument style: E+03 / E-02
    assert padded.startswith(b"4.000000E+03,5.000000E-02")
    full_check(client, padded, settings())
    lower = raw.replace(b"E", b"e")
    full_check(client, lower, settings())


def test_f_crlf_with_bom(client):
    raw = layout(nl="\r\n", bom=True, header=["Wavenumber,Absorbance"])
    full_check(client, raw, settings(encoding="utf-8-sig", header_rows=1))
    refused(client, raw, settings(header_rows=1), "UTF-8 BOM")


def test_g_trailing_blank_lines_accepted(client):
    full_check(client, layout(trailing_blank=3), settings())


def test_h_percent_transmittance_dip(client):
    # %T = 90 - 0.01*i baseline minus triangle dips of depth 30 / 20 %T.
    sig = [D(90) - D("0.01") * i for i in range(N)]
    for k, f in enumerate(TRI):
        sig[T_ROWS[0] + k] -= D(30) * f
        sig[R_ROWS[0] + k] -= D(20) * f
    raw = layout(signal=sig, header=["Wavenumber,%T"])
    cfg = settings(header_rows=1, signal_type="transmittance_percent")
    pv = post(client, "preview", raw, cfg).json()
    b = post(client, "band", raw, cfg, dict(source_token=pv["source_token"], anchors=list(T_ANCH),
                                            band=list(T_ROWS), relative_tolerance="0")).json()["result"]
    assert b["feature"] == "dip" and F(b["peak_height"]["exact"]) == 30
    r = post(client, "ratio", raw, cfg, dict(source_token=pv["source_token"],
                                             target=dict(anchors=list(T_ANCH), band=list(T_ROWS)),
                                             reference=dict(anchors=list(R_ANCH), band=list(R_ROWS)),
                                             relative_tolerance="0", quantity="height"))
    assert r.status_code == 422 and "absorbance" in r.text      # ratios are absorbance-only


def test_i_wavelength_um_previews_but_band_refused(client):
    axis = [D("2.5") + D("0.01") * i for i in range(N)]
    raw = layout(axis=axis, header=["um,A"])
    cfg = settings(header_rows=1, axis_unit="um")
    pv = post(client, "preview", raw, cfg)
    assert pv.status_code == 200 and pv.json()["axis_orientation"] == "ascending"
    b = post(client, "band", raw, cfg, dict(source_token=pv.json()["source_token"], anchors=list(T_ANCH),
                                            band=list(T_ROWS), relative_tolerance="0"))
    assert b.status_code == 422 and "wavenumber" in b.text


# ---- F1-F5: refused by DEFAULT (strict CL-15), accepted only with the CL-35 opt-in ----------

def test_j_trailing_delimiter_refused(client):
    refused(client, layout(trailing_delim=True), settings(), "found 3")


def test_j_trailing_delimiter_opt_in(client):
    pv = full_check(client, layout(trailing_delim=True), settings(trailing_delimiter="ignore_one_empty"))
    assert pv["settings"]["trailing_delimiter"] == "ignore_one_empty"


def test_k_metadata_footer_refused(client):
    refused(client, layout(trailing_blank=1, footer=["##END="]), settings(), "blank line inside data")
    refused(client, layout(footer=["End of data"]), settings(), "found 1")
    refused(client, layout(footer=["Resolution,4"]), settings(), "Resolution")


def test_k_metadata_footer_opt_in(client):
    # one footer line after one blank line: the blank between data and footer is a trailing blank
    pv = full_check(client, layout(trailing_blank=1, footer=["##END="]), settings(footer_rows=1))
    assert pv["footer_lines"] == ["##END="]
    pv = full_check(client, layout(footer=["Resolution,4", "Scans,32"], trailing_blank=0) + b"\n\n", settings(footer_rows=2))
    assert pv["footer_lines"] == ["Resolution,4", "Scans,32"]
    # a footer count that would eat a data row is not silently accepted: the last row would vanish
    pv = post(client, "preview", layout(), settings(footer_rows=1)).json()
    assert pv["point_count"] == N - 1 and pv["footer_lines"][0].startswith("400,")


def test_l_three_column_export_refused(client):
    refused(client, layout(extra_col=True), settings(), "found 3")


def test_l_three_column_export_mapped(client):
    cols = dict(column_count=3, axis=1, signal=2)
    pv = full_check(client, layout(extra_col=True), settings(columns=cols))
    assert pv["settings"]["columns"] == cols
    # same file, mapping the %T column as signal: a different declared quantity, still exact
    raw = layout(extra_col=True)
    t = post(client, "preview", raw, settings(columns=dict(column_count=3, axis=1, signal=3),
                                               signal_type="transmittance_percent")).json()
    b = post(client, "band", raw, settings(columns=dict(column_count=3, axis=1, signal=3),
                                           signal_type="transmittance_percent"),
             dict(source_token=t["source_token"], anchors=list(T_ANCH), band=list(T_ROWS),
                  relative_tolerance="0")).json()["result"]
    assert b["feature"] == "dip" and F(b["peak_height"]["exact"]) == F(H_T)


def test_m_space_separated_refused(client):
    raw = layout(delim="  ")
    for d in (",", ";", "\t"):
        assert post(client, "preview", raw, settings(delimiter=d)).status_code == 422


def test_m_whitespace_opt_in(client):
    full_check(client, layout(delim="  "), settings(delimiter="whitespace"))
    full_check(client, layout(delim=" \t "), settings(delimiter="whitespace"))
    raw = b"".join(b"  %s   %s  \n" % (fmt(a, ",").encode(), fmt(s, ",").encode()) for a, s in zip(AXIS, absorbance()))
    full_check(client, raw, settings(delimiter="whitespace", decimal_mark=","))


def test_n_quoted_cells_refused(client):
    raw = b"".join(b'"%s","%s"\n' % (fmt(a).encode(), fmt(s).encode()) for a, s in zip(AXIS, absorbance()))
    refused(client, raw, settings(), "declare quote='double'")


def test_n_quoted_cells_opt_in(client):
    raw = b"".join(b'"%s","%s"\n' % (fmt(a).encode(), fmt(s).encode()) for a, s in zip(AXIS, absorbance()))
    full_check(client, raw, settings(quote="double"))
    semi = b"".join(b'"%s";"%s"\n' % (fmt(a, ",").encode(), fmt(s, ",").encode()) for a, s in zip(AXIS, absorbance()))
    full_check(client, semi, settings(quote="double", delimiter=";", decimal_mark=","))


def test_all_opt_ins_together(client):
    # header, 4 quoted columns (index, wavenumber, absorbance, %T), trailing ';', footer
    lines = ['"idx";"cm-1";"A";"T%"'] + [
        '"%d";"%s";"%s";"%s";' % (i, fmt(a, ","), fmt(s, ","), fmt(D(100) - s, ","))
        for i, (a, s) in enumerate(zip(AXIS, absorbance()))] + ["", "##END=", ""]
    raw = ("\r\n".join(lines) + "\r\n").encode()
    cfg = settings(delimiter=";", decimal_mark=",", header_rows=1, quote="double",
                   trailing_delimiter="ignore_one_empty", footer_rows=1,
                   columns=dict(column_count=4, axis=2, signal=3))
    pv = full_check(client, raw, cfg, expect_lines_offset=1)
    assert pv["footer_lines"] == ["##END="]


# ---- refusals that are intended (data integrity) ----------------------------------------

def test_o_integrity_refusals(client):
    good = layout().decode()
    lines = good.splitlines()
    dup = "\n".join(lines[:10] + [lines[9]] + lines[10:]) + "\n"
    refused(client, dup.encode(), settings(), "repeated axis value")
    refused(client, good.replace("\n", "\r").encode(), settings(), "bare carriage-return")
    refused(client, layout(decimal=",", delim=";").replace(b"0,6", b"0.6", 1), settings(delimiter=";", decimal_mark=","),
            "declared decimal mark")
    nanf = "\n".join(lines[:5] + ["3980,nan"] + lines[6:]) + "\n"
    refused(client, nanf.encode(), settings(), "line 6")
    gap = "\n".join(lines[:5] + [""] + lines[5:]) + "\n"
    refused(client, gap.encode(), settings(), "blank line inside data")
