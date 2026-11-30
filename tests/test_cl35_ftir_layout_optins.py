"""CL-35: explicit FTIR import layout opt-ins (CL-33 F1-F5), synthetic only.

Focus: legacy compatibility (records, tokens, sessions unchanged without opt-ins),
strict validation of every opt-in, bit-exact re-verification, and malicious or
ambiguous inputs. Exact band/ratio results per layout are in test_cl33.
"""
from __future__ import annotations

import hashlib
import json

import pytest

from vitrifit2.ftir_band_analysis import analyze_probe_band
from vitrifit2.ftir_import_probe import (
    FtirImportError,
    parse_ftir_text,
    verify_ftir_probe,
)

SIX = dict(encoding="utf-8", delimiter=",", decimal_mark=".", header_rows=0,
           axis_unit="cm-1", signal_type="absorbance")
RAW = b"1010,0.10\n1008,0.12\n1006,0.20\n1004,0.13\n1002,0.11\n1000,0.10\n"
LEGACY_KEYS = {"method", "raw_sha256", "raw_byte_length", "settings", "header_lines", "axis_orientation",
               "n_points", "trailing_blank_lines", "warnings", "points"}


def parse(raw=RAW, **over):
    return parse_ftir_text(raw, **{**SIX, **over})


def refuse(needle, raw=RAW, **over):
    with pytest.raises(FtirImportError) as exc:
        parse(raw, **over)
    assert needle in str(exc.value), str(exc.value)


# ---- legacy compatibility ----------------------------------------------------------------

def test_legacy_record_shape_unchanged():
    r = parse()
    d = r.as_dict()
    assert set(d) == LEGACY_KEYS                                   # no footer_lines key
    assert d["settings"] == {"encoding": "utf-8", "delimiter": "comma", "decimal_mark": "dot",
                             "header_rows": 0, "axis_unit": "cm-1", "signal_type": "absorbance"}


def test_explicit_defaults_equal_legacy():
    assert parse(trailing_delimiter="refuse", footer_rows=0, columns=None, quote="none").as_dict() == parse().as_dict()


def test_verify_legacy_and_opt_in_records():
    assert verify_ftir_probe(RAW, parse())
    raw = RAW.replace(b"\n", b",\n") + b"##END=\n"
    r = parse(raw, trailing_delimiter="ignore_one_empty", footer_rows=1)
    assert verify_ftir_probe(raw, r)
    assert r.settings["trailing_delimiter"] == "ignore_one_empty" and r.settings["footer_rows"] == 1
    assert not verify_ftir_probe(raw.replace(b"0.20", b"0.21"), r)            # tampered bytes
    # a record whose opt-ins were stripped no longer verifies (it would re-parse differently)
    stripped = type(r)(**{**r.__dict__, "settings": dict(SIX, delimiter="comma", decimal_mark="dot")})
    assert not verify_ftir_probe(raw, stripped)


def test_band_analysis_through_opt_in_record():
    raw = b"x,cm,A,junk\n" + b"".join(b"%d,%s,%s,zz\n" % (i, *l.split(b",")) for i, l in enumerate(RAW.splitlines()))
    r = parse(raw, header_rows=1, columns={"column_count": 4, "axis": 2, "signal": 3})
    out = analyze_probe_band(raw, r, anchors=[0, 5], band=[1, 4], relative_tolerance="0")
    legacy = analyze_probe_band(RAW, parse(), anchors=[0, 5], band=[1, 4], relative_tolerance="0")
    assert out["peak_height"] == legacy["peak_height"] and out["signed_area"] == legacy["signed_area"]
    assert out["row_labels"]["peak"] == legacy["row_labels"]["peak"] + 1             # header line offset


# ---- each opt-in: strict semantics ---------------------------------------------------------

def test_trailing_delimiter_rules():
    raw = RAW.replace(b"\n", b",\n")
    refuse("found 3", raw)
    assert [p.signal_decimal for p in parse(raw, trailing_delimiter="ignore_one_empty").points] == \
        [p.signal_decimal for p in parse().points]
    refuse("found 3", RAW.replace(b"\n", b",9\n"), trailing_delimiter="ignore_one_empty")   # non-empty extra cell
    refuse("found 4", RAW.replace(b"\n", b",,\n"), trailing_delimiter="ignore_one_empty")   # only ONE is ignored
    refuse("does not apply", RAW.replace(b",", b" "), delimiter="whitespace", trailing_delimiter="ignore_one_empty")
    refuse("trailing_delimiter", trailing_delimiter="ignore")


def test_footer_rules():
    raw = RAW + b"\n##END=\n\n"
    r = parse(raw, footer_rows=1)
    assert r.footer_lines == ("##END=",) and len(r.points) == 6 and r.warnings == ()
    assert r.as_dict()["footer_lines"] == ["##END="]
    refuse("blank line inside data", RAW[:20] + b"\n" + RAW[20:] + b"##END=\n", footer_rows=1)  # middle blank still refused
    refuse("exceeds", RAW, footer_rows=7)
    refuse("footer_rows", footer_rows=-1)
    refuse("footer_rows", footer_rows=True)
    refuse("footer_rows", footer_rows=1001)
    # declared footer that is really data: kept as footer (declared) but WARNED, never silent
    r = parse(RAW, footer_rows=1)
    assert len(r.points) == 5 and r.footer_lines == ("1000,0.10",)
    assert any("parses as a data row" in w for w in r.warnings)


def test_column_mapping_rules():
    raw = b"".join(b"a,%s,b,%s\n" % tuple(l.split(b",")) for l in RAW.splitlines())
    r = parse(raw, columns={"column_count": 4, "axis": 2, "signal": 4})
    assert [p.axis_decimal for p in r.points] == [p.axis_decimal for p in parse().points]
    assert r.settings["columns"] == {"column_count": 4, "axis": 2, "signal": 4}
    refuse("found 4", raw)                                                          # no mapping -> strict 2
    refuse("found 4", raw, columns={"column_count": 5, "axis": 2, "signal": 4})     # exact width
    refuse("not a plain decimal", raw, columns={"column_count": 4, "axis": 1, "signal": 4})
    for bad in ({"column_count": 4, "axis": 2, "signal": 2}, {"column_count": 4, "axis": 0, "signal": 4},
                {"column_count": 4, "axis": 2, "signal": 5}, {"column_count": 1, "axis": 1, "signal": 1},
                {"column_count": 65, "axis": 1, "signal": 2}, {"column_count": 4, "axis": True, "signal": 4},
                {"column_count": 4, "axis": 2}, {"column_count": 4, "axis": 2, "signal": 4, "x": 1}, [4, 2, 4], "4"):
        with pytest.raises(FtirImportError):
            parse(raw, columns=bad)


def test_whitespace_rules():
    raw = RAW.replace(b",", b"  \t ")
    assert [p.signal_decimal for p in parse(raw, delimiter="whitespace").points] == [p.signal_decimal for p in parse().points]
    assert parse(b"  " + RAW.replace(b",", b" ").replace(b"\n", b"  \n  "), delimiter="whitespace").points
    refuse("found 3", RAW.replace(b",", b" ").replace(b"\n", b" 7\n"), delimiter="whitespace")
    # only ASCII space/tab separate; a no-break space is not silently treated as a separator
    refuse("found 1", RAW.replace(b",", " ".encode()), delimiter="whitespace")
    assert parse(RAW.replace(b",", b" ").replace(b".", b","), delimiter="whitespace", decimal_mark=",").points


def test_quote_rules():
    raw = b"".join(b'"%s","%s"\n' % tuple(l.split(b",")) for l in RAW.splitlines())
    assert [p.signal_decimal for p in parse(raw, quote="double").points] == [p.signal_decimal for p in parse().points]
    refuse("declare quote='double'", raw)
    refuse("unexpected double quote", raw.replace(b'"0.20"', b'"0.2"0"'), quote="double")   # inner quote
    refuse("unexpected double quote", raw.replace(b'"0.20"', b'"0.20'), quote="double")     # unmatched
    refuse("found 4", b'"1010","0,1","x"\n' * 2, quote="double")      # quoted delimiter is not re-joined
    refuse("quote", quote="single")


def test_settings_echo_only_switched_on():
    raw = b'"1010";"0,1";\n"1008";"0,2";\nEND\n'
    r = parse(raw, delimiter=";", decimal_mark=",", quote="double", trailing_delimiter="ignore_one_empty", footer_rows=1)
    assert set(r.settings) == set(SIX) | {"quote", "trailing_delimiter", "footer_rows"}


# ---- API: tokens and echo ------------------------------------------------------------------

fastapi = pytest.importorskip("fastapi")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from vitrifit2.api import app
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def preview(client, raw, cfg):
    return client.post("/api/ftir/preview", files={"file": ("s.txt", raw)}, data={"settings": json.dumps(cfg)})


def legacy_token(raw, six):
    """Token formula as in CX-35 (six keys only), written out independently."""
    sha = hashlib.sha256(raw).digest()
    enc = json.dumps(six, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(b"ftir-workspace-v1\0" + sha + enc).hexdigest()


def test_api_legacy_token_and_settings_unchanged(client):
    r = preview(client, RAW, SIX).json()
    assert r["source_token"] == legacy_token(RAW, SIX)
    assert r["settings"] == SIX and "footer_lines" not in r
    # explicitly sending a default value is the same declaration
    r2 = preview(client, RAW, {**SIX, "trailing_delimiter": "refuse", "footer_rows": 0, "quote": "none", "columns": None}).json()
    assert r2["source_token"] == r["source_token"] and r2["settings"] == SIX


def test_api_opt_ins_change_token_and_are_echoed(client):
    raw = RAW + b"##END=\n"
    r = preview(client, raw, {**SIX, "footer_rows": 1}).json()
    assert r["settings"] == {**SIX, "footer_rows": 1} and r["footer_lines"] == ["##END="]
    assert r["source_token"] != legacy_token(raw, SIX)
    assert r["source_token"] == legacy_token(raw, {**SIX, "footer_rows": 1})


@pytest.mark.parametrize("bad", [
    {"footer_rows": "1"}, {"footer_rows": True}, {"footer_rows": -1}, {"trailing_delimiter": "yes"},
    {"quote": "single"}, {"columns": {"column_count": 2, "axis": 1}}, {"columns": {"column_count": 2, "axis": 1, "signal": 2, "x": 0}},
    {"columns": {"column_count": "3", "axis": 1, "signal": 2}}, {"delimiter": " "}, {"layout": {}},
])
def test_api_invalid_opt_ins_refused(client, bad):
    assert preview(client, RAW, {**SIX, **bad}).status_code == 422


def test_api_semantic_opt_in_refusals(client):
    assert "does not apply" in preview(client, RAW.replace(b",", b" "),
                                       {**SIX, "delimiter": "whitespace", "trailing_delimiter": "ignore_one_empty"}).text
    assert preview(client, RAW, {**SIX, "columns": {"column_count": 2, "axis": 1, "signal": 1}}).status_code == 422
