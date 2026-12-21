"""CX-65: strict FTIR UTF-16 and reviewable numeric-block suggestions."""
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app
from vitrifit2.ftir_import_probe import FtirImportError, parse_ftir_text, suggest_ftir_settings, verify_ftir_probe

FIX = Path(__file__).resolve().parents[1] / "docs/v2/acceptance/fixtures/cl44"
CFG = dict(encoding="utf-16", delimiter=",", decimal_mark=".", header_rows=1,
           axis_unit="cm-1", signal_type="absorbance")
TEXT = "Échantillon 🧪\r\n100,0.1\r\n101,0.12\r\n102,0.14\r\n103,0.14\r\n104,0.14\r\n"


@pytest.mark.parametrize("endian,bom", [("le", b"\xff\xfe"), ("be", b"\xfe\xff")])
def test_utf16_ftir_exact_analysis_raw_binding_and_reverification(endian, bom):
    raw = bom + TEXT.encode("utf-16-" + endian)
    probe = parse_ftir_text(raw, **CFG)
    assert verify_ftir_probe(raw, probe)
    assert probe.header_lines == ("Échantillon 🧪",)
    reference = parse_ftir_text(TEXT.encode(), **{**CFG, "encoding": "utf-8"})
    assert probe.points == reference.points
    assert probe.raw_sha256 == hashlib.sha256(raw).hexdigest()
    assert probe.raw_byte_length == len(raw)
    with TestClient(app) as c:
        def send(path, data, source=raw):
            return c.post("/api/ftir/" + path, files={"file": ("synthetic.dpt", source)}, data=data)
        form = {"settings": json.dumps(CFG)}
        p = send("preview", form).raise_for_status().json()
        assert p["physical_lines"] == [2, 3, 4, 5, 6]
        chosen = dict(source_token=p["source_token"], anchors=[0, 4], band=[0, 4], relative_tolerance="0")
        result = send("band", {**form, "selection": json.dumps(chosen)}).raise_for_status().json()
        assert result["result"]["peak_height"]["exact"] == "1/50"
        assert result["result"]["signed_area"]["exact"] == "1/25"
        assert result["raw_sha256"] == hashlib.sha256(raw).hexdigest()
        assert send("band", {**form, "selection": json.dumps(chosen)}, raw + bom).status_code == 422
        for encoding in ("utf-8", "utf-8-sig", "windows-1252"):
            assert send("preview", {"settings": json.dumps({**CFG, "encoding": encoding})}).status_code == 422
        proposal = c.post("/api/ftir/suggest", files={"file": ("synthetic.dpt", raw)}).raise_for_status().json()
        assert proposal["settings"]["encoding"] == "utf-16"
        assert "axis_unit" not in proposal["settings"] and "signal_type" not in proposal["settings"]
        assert send("preview", {"settings": json.dumps(proposal["settings"])}).status_code == 422


@pytest.mark.parametrize("raw,reason", [
    (TEXT.encode("utf-16-le"), "requires a byte-order mark"),
    (TEXT.encode("utf-16-be"), "requires a byte-order mark"),
    (b"\xff\xfeA", "Cannot decode"), (b"\xfe\xff\x00", "Cannot decode"),
    (b"\xff\xfe\x00\xd8", "Cannot decode"), (b"\xfe\xff\xdc\x00", "Cannot decode"),
    (b"\xff\xfeA\x00\x00\x00", "NUL characters"),
    (b"\xff\xfe\x00\x00", "UTF-32"), (b"\x00\x00\xfe\xff", "UTF-32"),
])
def test_utf16_refusals_keep_ftir_exception(raw, reason):
    with pytest.raises(FtirImportError, match=reason):
        parse_ftir_text(raw, **CFG)
    with pytest.raises(FtirImportError):
        suggest_ftir_settings(raw)


@pytest.mark.parametrize("name,encoding,delimiter,decimal,header,orientation", [
    ("plain_header.csv", "utf-8", ",", ".", 1, "descending"),
    ("headerless_point_table.csv", "utf-8", ",", ".", 0, "descending"),
    ("semicolon_decimal_comma.csv", "utf-8", ";", ",", 1, "descending"),
    ("tab_ascending.tsv", "utf-8", "\t", ".", 1, "ascending"),
    ("tab_decimal_comma.txt", "utf-8", "\t", ",", 1, "descending"),
    ("utf8_bom.csv", "utf-8-sig", ",", ".", 1, "descending"),
    ("utf16le_bom_unicode_text.txt", "utf-16", "\t", ".", 1, "descending"),
    ("utf16be_bom.txt", "utf-16", "\t", ".", 1, "descending"),
])
def test_generic_suggestions_reuse_cl44_fixtures(name, encoding, delimiter, decimal, header, orientation):
    raw = (FIX / name).read_bytes()
    proposal = suggest_ftir_settings(raw)
    settings = proposal["settings"]
    assert settings == dict(encoding=encoding, delimiter=delimiter, decimal_mark=decimal, header_rows=header,
                            layout=dict(footer_rows=0, column_count=2, axis_column=1, signal_column=2))
    assert proposal["point_count"] == 21
    assert (proposal["first_line"], proposal["last_line"]) == (header+1, header+21)
    assert "axis_unit" not in settings and "signal_type" not in settings
    parsed = parse_ftir_text(raw, **settings, axis_unit="cm-1", signal_type="absorbance")
    assert parsed.axis_orientation == orientation and verify_ftir_probe(raw, parsed)


@pytest.mark.parametrize("raw", [
    b"axis;signal\n100;1\n101;2\n",  # both decimal marks fit; no guess
    b"axis,signal\n100,1\n101,2\n",  # could be decimal-comma single-column data
    b"axis,signal\n100,0.1\n101,0.2\nEND\n102,0.3\n103,0.4\n",  # two blocks
    b"axis,signal\n99,bad\n100,0.1\n101,0.2\n",  # malformed first row
    b"axis,signal\n100,0.1\n101,0.2\n102,bad\n",  # malformed last row
    b"NPOINTS,2\naxis,signal\n100,0.1\n101,0.2\n",  # numeric metadata: manual extent
    b"axis,signal\n100,0.1\n\n101,0.2\n",  # interior blank
] + [(FIX / name).read_bytes() for name in (
    "duplicate_axis.csv", "non_monotonic.csv", "nan_cell.csv", "empty_cell.csv",
    "truncated_row.csv", "text_in_data.csv", "bare_cr.csv", "multi_column.csv", "jcamp_affn.jdx")])
def test_generic_suggestion_never_chooses_between_ambiguous_or_damaged_blocks(raw):
    with pytest.raises(FtirImportError):
        suggest_ftir_settings(raw)


def test_generic_textual_footer_requires_review_and_numeric_footer_is_kept():
    raw = b"axis,signal\n100,0.1\n101,0.2\n102,0.3\nEND\noperator,synthetic\n"
    proposal = suggest_ftir_settings(raw)
    assert proposal["settings"]["layout"]["footer_rows"] == 2
    assert any("confirm this does not omit data" in warning for warning in proposal["warnings"])
    numeric = suggest_ftir_settings(raw.replace(b"END\noperator,synthetic", b"103,0.4"))
    assert numeric["point_count"] == 4 and numeric["settings"]["layout"]["footer_rows"] == 0


@pytest.mark.parametrize("row", [b"1695.0 0.0600", b"1695.0\t0.0600", b'"1695.0","0.0600"',
                                 b'" 1695.0","0.0600"', b"1695,0;0,0600",
                                 b"1695.0|0.0600", b"1695.0:0.0600", b",1695.0 0.0600",
                                 b";1695.0;0.0600", "\u00a01695.0 0.0600".encode(),
                                 b"(1695.0 0.0600)", "“1695.0” 0.06".encode(),
                                 b"169O.0 0.0600", b"1695.0cm-1 0.0600", b"nan|0.06"])
def test_different_separator_boundary_row_is_never_proposed_as_footer(row):
    # Claude CX-65 review P2-1: the CL-44 source ends on physical line 22.
    raw = (FIX / "plain_header.csv").read_bytes().rstrip(b"\r\n") + b"\n" + row + b"\n"
    with pytest.raises(FtirImportError, match=r"Numeric-looking.*physical line\(s\) 23"):
        suggest_ftir_settings(raw)
    with TestClient(app) as c:
        r = c.post("/api/ftir/suggest", files={"file": ("synthetic.csv", raw)})
        assert r.status_code == 422 and "23" in r.text


def test_plain_export_comment_is_not_claimed_to_be_jcamp():
    raw = b"## exported by synthetic\n" + (FIX / "plain_header.csv").read_bytes()
    proposal = suggest_ftir_settings(raw)
    assert proposal["settings"]["header_rows"] == 2 and proposal["point_count"] == 21


@pytest.mark.parametrize("marker", ["##JCAMPDX=4.24", "##JCAMP DX=4.24", "##XYPOINTS=(XY..XY)",
                                    "##XY DATA=(XY..XY)", "##PEAK TABLE=(XY..XY)", "XYDATA\n##XFACTOR=2.0"])
def test_labelled_records_never_suggest_unscaled_jcamp_points(marker):
    raw = ("##TITLE=synthetic\n" + marker + "\n##XFACTOR=2.0\n##YFACTOR=0.001\n"
           "4000, 100\n3999, 101\n3998, 102.\n##END=\n").encode()
    with pytest.raises(FtirImportError, match="Labelled ## records"):
        suggest_ftir_settings(raw)
    # Each record is independently refused, even without the other labels.
    with pytest.raises(FtirImportError, match="Labelled ## records"):
        suggest_ftir_settings(marker.encode() + b"\n4000,100.0\n3999,101.0\n3998,102.0\n")
    with TestClient(app) as c:
        r = c.post("/api/ftir/suggest", files={"file": ("synthetic.txt", raw)})
        assert r.status_code == 422 and "scale factors" in r.text
