"""CL-15 synthetic tests for the isolated FTIR import probe.

All inputs are synthetic and built in-memory as bytes (so the SHA-256 pins
are independent of git line-ending conversion on any CI platform).
"""
from decimal import Decimal
import hashlib

import pytest

from vitrifit2.ftir_import_probe import (
    METHOD,
    FtirImportError,
    parse_ftir_text,
    verify_ftir_probe,
)


def _fixture_a() -> bytes:
    # semicolon delimiter, decimal comma, descending wavenumber, absorbance,
    # two header lines, CRLF line endings
    rows = [(4000 - 250 * i, f"0,{(i * 37) % 90 + 5:03d}") for i in range(13)]
    text = ("synthetic CL-15 fixture A (not measured data)\r\n"
            "Wavenumber;Absorbance\r\n"
            + "".join(f"{w},0;{s}\r\n" for w, s in rows))
    return text.encode()


def _fixture_b() -> bytes:
    # comma delimiter, dot decimal, ascending wavenumber, %T, one value > 100
    vals = [98.5, 97.25, 90.0, 72.125, 55.5, 61.0, 88.75, 99.0, 100.25, 99.5]
    text = "cm-1,%T\n" + "".join(
        f"{600 + 400 * i}.5,{v}\n" for i, v in enumerate(vals))
    return text.encode()


def _fixture_c() -> bytes:
    # tab delimiter, dot decimal, descending wavelength (um), fraction T,
    # no header, two trailing blank lines
    text = "".join(f"{25 - 1.5 * i:.2f}\t{0.9 - 0.05 * (i % 5):.3f}\n"
                   for i in range(8)) + "\n\n"
    return text.encode()


FIXTURE_SHA256 = {
    "a": "24ebab77dd85f5c6d6f8c967512ef6c282710004090fdfbee56f38e840e30355",
    "b": "b377f78e359d9feca104ab337b3e600f571c5db560d42394214509bf5d6cd8b7",
    "c": "e66d730ee2d862c889741631bb62617c76d471676c13f24f3b14f0309de997a3",
}

A_SETTINGS = dict(encoding="utf-8", delimiter=";", decimal_mark=",",
                  header_rows=2, axis_unit="cm-1", signal_type="absorbance")
B_SETTINGS = dict(encoding="utf-8", delimiter=",", decimal_mark=".",
                  header_rows=1, axis_unit="cm-1",
                  signal_type="transmittance_percent")
C_SETTINGS = dict(encoding="utf-8", delimiter="\t", decimal_mark=".",
                  header_rows=0, axis_unit="um",
                  signal_type="transmittance_fraction")
DOT = dict(encoding="utf-8", delimiter=",", decimal_mark=".", header_rows=0,
           axis_unit="cm-1", signal_type="absorbance")
COMMA = dict(DOT, delimiter=";", decimal_mark=",")


def test_fixture_hashes_are_pinned():
    for key, build in (("a", _fixture_a), ("b", _fixture_b), ("c", _fixture_c)):
        assert hashlib.sha256(build()).hexdigest() == FIXTURE_SHA256[key]


def test_semicolon_decimal_comma_descending_absorbance():
    raw = _fixture_a()
    r = parse_ftir_text(raw, **A_SETTINGS)
    assert r.method == METHOD
    assert r.raw_sha256 == FIXTURE_SHA256["a"]
    assert r.raw_byte_length == len(raw)
    assert r.axis_orientation == "descending"
    assert len(r.points) == 13
    assert r.header_lines == ("synthetic CL-15 fixture A (not measured data)",
                              "Wavenumber;Absorbance")
    # file order preserved, not re-sorted
    assert r.axis_values[:3] == (4000.0, 3750.0, 3500.0)
    assert r.axis_values[-1] == 1000.0
    p0 = r.points[0]
    assert (p0.line_number, p0.axis_raw, p0.signal_raw) == (3, "4000,0", "0,005")
    assert (p0.axis_decimal, p0.signal_decimal) == ("4000.0", "0.005")
    assert r.signal_values[1] == 0.042
    assert r.settings == {"encoding": "utf-8", "delimiter": "semicolon",
                          "decimal_mark": "comma", "header_rows": 2,
                          "axis_unit": "cm-1", "signal_type": "absorbance"}
    assert r.warnings == ()
    assert verify_ftir_probe(raw, r)


def test_comma_dot_ascending_percent_transmittance_not_clipped():
    raw = _fixture_b()
    r = parse_ftir_text(raw, **B_SETTINGS)
    assert r.axis_orientation == "ascending"
    assert len(r.points) == 10
    assert r.signal_values[8] == 100.25          # kept, not clipped to 100
    assert len(r.warnings) == 1
    assert "outside [0, 100]" in r.warnings[0] and "line 10" in r.warnings[0]
    assert verify_ftir_probe(raw, r)


def test_tab_dot_descending_wavelength_fraction_trailing_blanks():
    raw = _fixture_c()
    r = parse_ftir_text(raw, **C_SETTINGS)
    assert r.axis_orientation == "descending"
    assert len(r.points) == 8
    assert r.trailing_blank_lines == 2
    assert r.settings["axis_unit"] == "um"
    assert r.points[0].line_number == 1
    assert r.warnings == ()
    assert verify_ftir_probe(raw, r)


def test_same_values_ascending_and_descending_keep_row_identity():
    asc = b"1000,0.1\n1100,0.2\n1200,0.3\n"
    desc = b"1200,0.3\n1100,0.2\n1000,0.1\n"
    ra = parse_ftir_text(asc, **DOT)
    rd = parse_ftir_text(desc, **DOT)
    assert ra.axis_orientation == "ascending"
    assert rd.axis_orientation == "descending"
    assert ra.axis_values == tuple(reversed(rd.axis_values))
    assert rd.points[0].line_number == 1 and rd.points[0].axis == 1200.0


def test_exact_decimal_values_are_recorded():
    r = parse_ftir_text(b"1000,0.1\n1001,1e-3\n", **DOT)
    assert [Decimal(p.signal_decimal) for p in r.points] == [
        Decimal("0.1"), Decimal("0.001")]


def test_signal_type_and_unit_are_recorded_not_converted():
    raw = b"1000,50\n1100,60\n"
    pct = parse_ftir_text(raw, **dict(DOT, signal_type="transmittance_percent"))
    frac = parse_ftir_text(raw, **dict(DOT, signal_type="transmittance_fraction"))
    absb = parse_ftir_text(raw, **DOT)
    assert pct.signal_values == frac.signal_values == absb.signal_values == (50.0, 60.0)
    assert pct.warnings == ()
    assert frac.warnings and "outside [0, 1]" in frac.warnings[0]
    assert absb.warnings == ()


def test_negative_absorbance_kept_without_warning():
    r = parse_ftir_text(b"1000,-0.01\n1100,0.2\n", **DOT)
    assert r.signal_values[0] == -0.01 and r.warnings == ()


# ---- explicit settings: no defaults --------------------------------------

@pytest.mark.parametrize("missing", sorted(DOT))
def test_every_setting_is_required(missing):
    kwargs = {k: v for k, v in DOT.items() if k != missing}
    with pytest.raises(TypeError):
        parse_ftir_text(b"1000,0.1\n1100,0.2\n", **kwargs)


@pytest.mark.parametrize("key,bad", [
    ("delimiter", " "), ("delimiter", "|"), ("delimiter", None),
    ("decimal_mark", "'"), ("decimal_mark", True),
    ("axis_unit", "nm"), ("axis_unit", "cm^-1"), ("axis_unit", ""),
    ("signal_type", "transmittance"), ("signal_type", "auto"),
    ("signal_type", None), ("encoding", "latin-1"), ("encoding", "auto"),
    ("header_rows", -1), ("header_rows", True), ("header_rows", 1.0),
    ("header_rows", "1"),
])
def test_invalid_or_undeclared_setting_refused(key, bad):
    with pytest.raises(FtirImportError):
        parse_ftir_text(b"1000,0.1\n1100,0.2\n", **dict(DOT, **{key: bad}))


def test_comma_delimiter_with_decimal_comma_is_ambiguous():
    with pytest.raises(FtirImportError, match="ambiguous"):
        parse_ftir_text(b"1000,1,5\n", **dict(DOT, decimal_mark=","))


# ---- locale ambiguity -----------------------------------------------------

@pytest.mark.parametrize("raw,settings", [
    (b"1000;0.5\n1100;0,6\n", COMMA),          # mixed marks, comma declared
    (b"1000.5;0,5\n1100;0,6\n", COMMA),        # dot in axis, comma declared
    (b"1.000,5;0,5\n1.100,0;0,6\n", COMMA),    # thousands dot + decimal comma
    (b"1000;1,000.5\n1100;2\n", dict(DOT, delimiter=";")),  # thousands comma
])
def test_ambiguous_locale_refused(raw, settings):
    with pytest.raises(FtirImportError):
        parse_ftir_text(raw, **settings)


def test_dot_declared_but_decimal_comma_cell_refused_with_line():
    raw = b"1000;0.5\n1100;0,6\n"
    with pytest.raises(FtirImportError, match="line 2"):
        parse_ftir_text(raw, **dict(DOT, delimiter=";"))


def test_space_thousands_separator_refused():
    with pytest.raises(FtirImportError, match="not a plain decimal"):
        parse_ftir_text(b"1 000;0,5\n1 100;0,6\n", **COMMA)


# ---- nonfinite / empty / malformed cells ----------------------------------

@pytest.mark.parametrize("cell", [b"nan", b"NaN", b"inf", b"-Infinity", b"",
                                  b"1e400", b"0x10", b"--1", b"1e", b"abc",
                                  b"1_000"])
def test_bad_signal_cell_refused(cell):
    raw = b"1000," + cell + b"\n1100,0.2\n"
    with pytest.raises(FtirImportError, match="line 1"):
        parse_ftir_text(raw, **DOT)


def test_ragged_and_extra_columns_refused():
    for raw in (b"1000,0.1\n1100\n", b"1000,0.1,7\n1100,0.2\n",
                b"1000,0.1,\n1100,0.2\n"):
        with pytest.raises(FtirImportError, match="exactly 2 cells"):
            parse_ftir_text(raw, **DOT)


def test_blank_line_inside_data_refused():
    with pytest.raises(FtirImportError, match="blank line"):
        parse_ftir_text(b"1000,0.1\n\n1100,0.2\n", **DOT)


def test_header_text_is_not_interpreted():
    # header claims %T and nm, declared settings win and header is kept verbatim
    r = parse_ftir_text(b"nm,%T\n1000,0.1\n1100,0.2\n",
                        **dict(DOT, header_rows=1))
    assert r.header_lines == ("nm,%T",)
    assert r.settings["axis_unit"] == "cm-1"
    assert r.settings["signal_type"] == "absorbance"


def test_undeclared_header_row_is_refused_not_skipped():
    with pytest.raises(FtirImportError, match="line 1"):
        parse_ftir_text(b"cm-1,A\n1000,0.1\n1100,0.2\n", **DOT)


def test_header_rows_beyond_file_refused():
    with pytest.raises(FtirImportError, match="exceeds"):
        parse_ftir_text(b"1000,0.1\n", **dict(DOT, header_rows=5))


# ---- axis monotonicity ----------------------------------------------------

def test_duplicate_axis_refused():
    with pytest.raises(FtirImportError, match="line 3.*repeated"):
        parse_ftir_text(b"1000,0.1\n1100,0.2\n1100,0.3\n", **DOT)


def test_duplicate_axis_with_different_spelling_refused():
    with pytest.raises(FtirImportError, match="repeated"):
        parse_ftir_text(b"1000,0.1\n1100,0.2\n1100.00,0.3\n", **DOT)


def test_non_monotonic_axis_refused():
    with pytest.raises(FtirImportError, match="line 4.*not monotonic"):
        parse_ftir_text(b"1000,0.1\n1100,0.2\n1200,0.3\n1150,0.4\n", **DOT)


def test_nonpositive_axis_refused():
    for raw in (b"0,0.1\n100,0.2\n", b"-5,0.1\n100,0.2\n"):
        with pytest.raises(FtirImportError, match="positive"):
            parse_ftir_text(raw, **DOT)


def test_float_collision_refused():
    a = b"1.00000000000000001"
    raw = b"1," + b"0.1\n" + a + b",0.2\n"
    with pytest.raises(FtirImportError, match="collide"):
        parse_ftir_text(raw, **DOT)


def test_too_few_points_refused():
    with pytest.raises(FtirImportError, match="at least 2"):
        parse_ftir_text(b"1000,0.1\n", **DOT)


# ---- encoding / bytes -----------------------------------------------------

def test_utf16_and_nul_refused():
    raw = "1000,0.1\n1100,0.2\n".encode("utf-16")
    with pytest.raises(FtirImportError, match="UTF-16"):
        parse_ftir_text(raw, **DOT)


def test_bom_requires_explicit_utf8_sig():
    raw = b"\xef\xbb\xbf1000,0.1\n1100,0.2\n"
    with pytest.raises(FtirImportError, match="BOM"):
        parse_ftir_text(raw, **DOT)
    r = parse_ftir_text(raw, **dict(DOT, encoding="utf-8-sig"))
    assert r.raw_sha256 == hashlib.sha256(raw).hexdigest()
    assert r.points[0].axis == 1000.0


def test_bare_cr_line_endings_refused():
    with pytest.raises(FtirImportError, match="carriage-return"):
        parse_ftir_text(b"1000,0.1\r1100,0.2\r", **DOT)


def test_invalid_utf8_refused():
    with pytest.raises(FtirImportError, match="decode"):
        parse_ftir_text(b"1000,0.1\n1100,\xff\n", **DOT)


def test_empty_or_non_bytes_refused():
    with pytest.raises(FtirImportError):
        parse_ftir_text(b"", **DOT)
    with pytest.raises(FtirImportError):
        parse_ftir_text("1000,0.1\n1100,0.2\n", **DOT)


def test_verify_detects_changed_bytes():
    raw = _fixture_b()
    r = parse_ftir_text(raw, **B_SETTINGS)
    assert verify_ftir_probe(raw, r)
    assert not verify_ftir_probe(raw.replace(b"99.5", b"99.6"), r)
    assert not verify_ftir_probe(raw + b"\n", r)


def test_result_is_immutable_and_input_bytes_untouched():
    raw = bytearray(_fixture_a())
    snapshot = bytes(raw)
    r = parse_ftir_text(raw, **A_SETTINGS)
    assert bytes(raw) == snapshot
    with pytest.raises(Exception):
        r.method = "x"  # frozen dataclass
    with pytest.raises(Exception):
        r.points[0].axis = 1.0


# ---------------- Codex review 7263225249: tamper, underflow, size bounds

import dataclasses  # noqa: E402

from vitrifit2 import ftir_import_probe as probe  # noqa: E402


def _forge(result, index, **changes):
    pts = list(result.points)
    pts[index] = dataclasses.replace(pts[index], **changes)
    return dataclasses.replace(result, points=tuple(pts))


@pytest.mark.parametrize("field_name", ["axis", "signal"])
def test_forged_float_with_unchanged_decimal_text_fails_verification(field_name):
    raw = _fixture_b()
    r = parse_ftir_text(raw, **B_SETTINGS)
    assert verify_ftir_probe(raw, r)
    old = getattr(r.points[3], field_name)
    forged = _forge(r, 3, **{field_name: old + 1.0})
    assert getattr(forged.points[3], f"{field_name}_decimal") == getattr(r.points[3], f"{field_name}_decimal")
    assert not verify_ftir_probe(raw, forged)
    # one-ulp forgery is caught too
    assert not verify_ftir_probe(raw, _forge(r, 3, **{field_name: __import__("math").nextafter(old, 1e9)}))


def test_non_float_or_malformed_points_fail_verification():
    raw = _fixture_b()
    r = parse_ftir_text(raw, **B_SETTINGS)
    assert not verify_ftir_probe(raw, _forge(r, 0, signal=Decimal(r.points[0].signal_decimal)))
    assert not verify_ftir_probe(raw, _forge(r, 0, axis=int(r.points[0].axis) if r.points[0].axis.is_integer() else "600.5"))
    assert not verify_ftir_probe(raw, dataclasses.replace(r, points=r.points[:-1]))
    assert not verify_ftir_probe(raw, r.as_dict())


def test_as_dict_records_bit_exact_floats():
    r = parse_ftir_text(_fixture_b(), **B_SETTINGS)
    d = r.as_dict()["points"][0]
    assert float.fromhex(d["axis_float_hex"]) == r.points[0].axis == 600.5
    assert float.fromhex(d["signal_float_hex"]) == r.points[0].signal == 98.5


@pytest.mark.parametrize("row,column", [("1e-999,1.0", "axis"), ("1000,1e-999", "signal"),
                                        ("1000,-1e-999", "signal"), ("1e-400,0.5", "axis")])
def test_nonzero_values_underflowing_to_float_zero_are_refused(row, column):
    raw = f"{row}\n2000,0.5\n".encode()
    with pytest.raises(FtirImportError, match=rf"line 1, {column} column: .*underflows to float zero"):
        parse_ftir_text(raw, **DOT)


def test_exact_zero_signal_and_tiny_subnormal_are_kept():
    r = parse_ftir_text(b"1000,0\n2000,0.000\n3000,5e-324\n", **DOT)
    assert r.signal_values == (0.0, 0.0, 5e-324)


@pytest.mark.parametrize("cell", ["١٠٠٠", "１０００", "1٠"])
def test_non_ascii_digits_refused(cell):
    with pytest.raises(FtirImportError, match="not a plain decimal number"):
        parse_ftir_text(f"{cell},0.5\n2000,0.5\n".encode(), **DOT)


def test_input_size_bounds(monkeypatch):
    with pytest.raises(FtirImportError, match="cell longer than"):
        parse_ftir_text(("1" * 65 + ",0.5\n2000,0.5\n").encode(), **DOT)
    with pytest.raises(FtirImportError, match="header_rows must be at most"):
        parse_ftir_text(b"1000,0.5\n2000,0.5\n", **{**DOT, "header_rows": probe.MAX_HEADER_ROWS + 1})
    monkeypatch.setattr(probe, "MAX_DATA_ROWS", 3)
    with pytest.raises(FtirImportError, match="more than 3 data rows"):
        parse_ftir_text(b"1,0\n2,0\n3,0\n4,0\n", **DOT)
    monkeypatch.setattr(probe, "MAX_RAW_BYTES", 10)
    with pytest.raises(FtirImportError, match="larger than 10 bytes"):
        parse_ftir_text(b"1000,0.5\n2000,0.5\n", **DOT)
