"""CL-45: acceptance contract for automatic FTIR numeric-block suggestions (prepares CX-66).

Test/docs only. Contract: docs/v2/proposals/CL45_FTIR_NUMERIC_BLOCK_CONTRACT.md.
Fixtures: docs/v2/acceptance/fixtures/cl44 (reused unchanged) and .../cl45 (new). All synthetic.

Three layers:
1. ``EXPECT``: hand-written expected outcome for every fixture (proposal or refusal).
2. ``oracle_suggest``: an independent reference implementation of the contract. It is
   checked against ``EXPECT`` and against today's XYDATA suggestion, so the table and the
   rules agree with each other before any production code exists.
3. Adapters: the same table and invariants run against the production suggestion and the
   HTTP ``/api/ftir/suggest`` endpoint. They are skipped until CX-66 lands, detected as
   either a new ``suggest_ftir_import_settings`` function or a generalised
   ``suggest_xydata_settings`` that accepts a plain CSV.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from vitrifit2 import ftir_import_probe as probe
from vitrifit2.ftir_import_probe import FtirImportError, parse_ftir_text, verify_ftir_probe

ROOT = Path(__file__).resolve().parents[1] / "docs" / "v2" / "acceptance" / "fixtures"
FIX44, FIX45 = ROOT / "cl44", ROOT / "cl45"


def _load(path, name):
    old, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.dont_write_bytecode = old


def raw_of(name):
    return ((FIX45 / name) if (FIX45 / name).exists() else (FIX44 / name)).read_bytes()


# ----------------------------------------------------------------------------- the contract
MIN_SUGGEST_POINTS = 10           # a proposed spectrum block has at least this many rows
LOCALES = ((",", "."), (";", "."), (";", ","), ("\t", "."), ("\t", ","))
_NUM = {m: re.compile(rf"[+-]?(?:[0-9]+(?:{re.escape(m)}[0-9]*)?|{re.escape(m)}[0-9]+)(?:[eE][+-]?[0-9]+)?")
        for m in ".,"}
UTF16 = "utf-16" in probe.ENCODINGS   # proposals for BOM-marked UTF-16 only once FTIR accepts it


class Refused(Exception):
    def __init__(self, code, lines=()):
        super().__init__(f"{code} {list(lines)}")
        self.code, self.lines = code, tuple(lines)


def _cell(text, delimiter):
    text = text.strip(" ")
    return text if delimiter == "\t" else text.strip("\t")


def _row(line, d, m):
    """Shape (column_count, trailing_empty) and numeric cells, or None for a non-data line."""
    if not line.strip():
        return None
    cells = line.split(d)
    trailing = len(cells) >= 3 and _cell(cells[-1], d) == ""
    if trailing:
        cells = cells[:-1]
    if len(cells) < 2:
        return None
    cells = [_cell(c, d) for c in cells]
    if not all(_NUM[m].fullmatch(c) for c in cells):
        return None
    return (len(cells) + trailing, trailing), cells


def _dec(text, m):
    return Decimal(text.replace(",", ".") if m == "," else text)


def _axis_failure(rows, m):
    """Physical line where column 1 stops being a positive, strictly monotonic axis (or None)."""
    values = [_dec(cells[0], m) for _, cells in rows]
    if values[0] <= 0:
        return rows[0][0]
    direction = None
    for i in range(1, len(values)):
        if values[i] <= 0 or values[i] == values[i - 1]:
            return rows[i][0]
        step = values[i] > values[i - 1]
        if direction is None:
            direction = step
        elif step != direction:
            return rows[i][0]
    return None


def oracle_suggest(raw: bytes) -> dict:
    """Reference implementation of the CL-45 contract. Raises Refused(code, cited lines)."""
    # 1. encoding: from the bytes only; never guessed from a missing BOM
    if not raw or len(raw) > probe.MAX_RAW_BYTES or raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        raise Refused("encoding")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        if not UTF16:
            raise Refused("encoding")
        encoding, codec = "utf-16", "utf-16"
    elif b"\x00" in raw:
        raise Refused("encoding")
    elif raw.startswith(b"\xef\xbb\xbf"):
        encoding = codec = "utf-8-sig"
    else:
        try:
            raw.decode("utf-8")
            encoding = codec = "utf-8"
        except UnicodeDecodeError:
            encoding = codec = "windows-1252"
    try:
        text = raw.decode(codec)
    except UnicodeDecodeError:
        raise Refused("encoding") from None
    if "\x00" in text:
        raise Refused("encoding")
    if "\r" in text.replace("\r\n", ""):
        raise Refused("bare_cr")
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    nonblank = [i for i, s in enumerate(lines) if s.strip()]
    if not nonblank:
        raise Refused("no_spectral_block")

    # 2. maximal runs of consecutive numeric rows with one shape, per locale
    blocks = {}
    for d, m in LOCALES:
        runs, cur = [], None
        for i, line in enumerate(lines, 1):
            r = _row(line, d, m)
            if r and cur and cur["shape"] == r[0] and cur["last"] == i - 1:
                cur["rows"].append((i, r[1]))
                cur["last"] = i
            elif r:
                cur = {"shape": r[0], "first": i, "last": i, "rows": [(i, r[1])]}
                runs.append(cur)
            else:
                cur = None
        blocks[(d, m)] = runs

    # 3. spectral candidates: >= MIN_SUGGEST_POINTS rows, column 1 a positive monotonic axis
    cands, failures = [], []
    for loc, runs in blocks.items():
        for b in runs:
            if len(b["rows"]) >= MIN_SUGGEST_POINTS:
                bad = _axis_failure(b["rows"], loc[1])
                (failures if bad else cands).append((loc, b) if not bad else (len(b["rows"]), bad))
    if not cands:
        if failures:
            raise Refused("axis", [max(failures)[1]])
        raise Refused("no_spectral_block")
    if len(cands) > 1:
        if len({(b["first"], b["last"]) for _, b in cands}) == 1:
            raise Refused("ambiguous_locale")
        raise Refused("multiple_blocks", sorted({b["first"] for _, b in cands}))
    (d, m), block = cands[0]

    # 4. safety checks around the chosen block
    if d == "," and not any("." in c for _, cells in block["rows"] for c in cells):
        raise Refused("ambiguous_comma")       # "1800,5" may be one decimal-comma number
    same = [b for b in blocks[(d, m)] if b is not block and b["shape"] == block["shape"]]
    if same:
        raise Refused("fragmented", sorted({block["first"], *(b["first"] for b in same)}))
    for j in (block["first"] - 1, block["last"] + 1):     # first token split on ANY separator or space
        if 1 <= j <= len(lines) and lines[j - 1].strip() and \
                _NUM[m].fullmatch(re.split(r"[,;\t ]+", lines[j - 1].strip())[0]):
            raise Refused("adjacent_row", [j])

    # 5. proposal: layout only. Units and signal type are never proposed.
    width, trailing = block["shape"]
    numeric = width - trailing
    footer = nonblank[-1] + 1 - block["last"]
    layout = dict(footer_rows=footer, column_count=width, axis_column=1, signal_column=2 if numeric == 2 else None)
    settings = dict(encoding=encoding, delimiter=d, decimal_mark=m, header_rows=block["first"] - 1, layout=layout)
    try:
        checked = parse_ftir_text(raw, **{**settings, "layout": {**layout, "signal_column": 2}},
                                  axis_unit="cm-1", signal_type="absorbance")   # validation only, never returned
    except FtirImportError as exc:
        raise Refused("parser", [int(n) for n in re.findall(r"line (\d+)", str(exc))[:1]]) from exc
    warnings = list(checked.warnings)
    if footer:
        warnings.append(f"Lines {block['last'] + 1}-{nonblank[-1] + 1} after the numeric block are proposed as footer; "
                        "confirm this does not omit data.")
    outside = [i for i in range(1, len(lines) + 1)
               if not block["first"] <= i <= block["last"] and _row(lines[i - 1], d, m)]
    if outside:
        warnings.append(f"Numeric rows outside the proposed block (first at line {outside[0]}) are not imported.")
    out = {"settings": settings, "point_count": len(checked.points),
           "first_line": checked.points[0].line_number, "last_line": checked.points[-1].line_number,
           "first_axis": checked.points[0].axis, "last_axis": checked.points[-1].axis, "warnings": warnings}
    if numeric > 2:
        out["signal_column_choices"] = list(range(2, numeric + 1))
    return out


# ----------------------------------------------------------------------------- expected results
def P(lines, axis=("1800", "1700"), encoding="utf-8", delimiter=",", decimal_mark=".", footer=0, width=2,
      signal=2, choices=None, warn=()):
    return {"settings": dict(encoding=encoding, delimiter=delimiter, decimal_mark=decimal_mark, header_rows=lines[0] - 1,
                             layout=dict(footer_rows=footer, column_count=width, axis_column=1, signal_column=signal)),
            "lines": lines, "axis": axis, "choices": choices, "warn": warn}


def R(code, *cite):
    return ("refused", code, cite)


ASC = ("1700", "1800")
EXPECT = {
    # ---- CL-44 "supported" files: all get a proposal equal to the manual CL-44 settings
    "plain_header.csv": P((2, 22)),
    "headerless_point_table.csv": P((1, 21)),
    "tab_ascending.tsv": P((2, 22), ASC, delimiter="\t"),
    "semicolon_decimal_comma.csv": P((2, 22), delimiter=";", decimal_mark=","),
    "tab_decimal_comma.txt": P((2, 22), delimiter="\t", decimal_mark=","),
    "crlf_header.csv": P((2, 22)),
    "trailing_blank_lines.csv": P((2, 22)),
    "utf8_bom.csv": P((2, 22), encoding="utf-8-sig"),
    "cp1252_percent_t.csv": P((3, 23), encoding="windows-1252"),
    "scientific_negative.csv": P((2, 22)),
    "multi_column.csv": P((2, 22), width=4, signal=None, choices=[2, 3, 4]),
    "trailing_delimiter.csv": P((2, 22), width=3),
    "xydata_metadata_footer.txt": P((18, 38), delimiter="\t", footer=3, warn=("footer",)),
    "um_axis.csv": P((2, 22), ("5.882353", "5.555556")),
    # ---- CL-44 "future" files
    "utf16le_bom_unicode_text.txt": P((2, 22), encoding="utf-16", delimiter="\t") if UTF16 else R("encoding"),
    "utf16be_bom.txt": P((2, 22), encoding="utf-16", delimiter="\t") if UTF16 else R("encoding"),
    "space_aligned.txt": R("no_spectral_block"),       # needs a declared whitespace delimiter first
    "quoted_fields.csv": R("no_spectral_block"),
    "jcamp_affn.jdx": R("no_spectral_block"),          # JCAMP-DX needs its own reader
    "shift_jis_header.txt": R("encoding"),
    # ---- CL-44 "refused by design" files: must stay refused, citing the line where stated
    "duplicate_axis.csv": R("axis", 7),
    "non_monotonic.csv": R("axis", 8),
    "nan_cell.csv": R("fragmented", 2, 8),
    "empty_cell.csv": R("fragmented", 2, 8),
    "blank_line_inside.csv": R("fragmented", 2, 8),
    "bare_cr.csv": R("bare_cr"),
    "mixed_decimal_marks.csv": R("fragmented", 2, 8),
    "thousands_separator.csv": R("no_spectral_block"),
    "text_in_data.csv": R("fragmented", 2, 8),
    "truncated_row.csv": R("adjacent_row", 23),
    "utf16le_no_bom.txt": R("encoding"),
    "comma_comma.csv": R("ambiguous_comma"),
    # ---- CL-45 files
    "metadata_key_value.csv": P((6, 26)),
    "metadata_cp1252_tab_comma.txt": P((5, 25), encoding="windows-1252", delimiter="\t", decimal_mark=","),
    "semicolon_dot.csv": P((2, 22), delimiter=";"),
    "text_footer.csv": P((2, 22), footer=2, warn=("footer",)),
    "other_shape_table_in_header.csv": P((7, 27), warn=("2",)),
    "same_shape_pair_in_header.csv": R("fragmented", 3, 6),
    "two_spectra_same_shape.csv": R("multiple_blocks", 3, 27),
    "two_blocks_two_shapes.csv": R("multiple_blocks", 3, 17),
    "integer_only_tab.txt": R("ambiguous_locale"),
    "integer_only_comma.csv": R("ambiguous_comma"),
    "signal_first_column.csv": R("axis", 13),
    "short_block.csv": R("no_spectral_block"),
    "leading_partial_row.csv": R("adjacent_row", 2),
    "trailing_row_other_separator.csv": R("adjacent_row", 23),
}
PROPOSED = [k for k, v in EXPECT.items() if isinstance(v, dict)]


def _check_proposal(name, got):
    exp = EXPECT[name]
    assert got["settings"] == exp["settings"], (name, got["settings"])
    first, last = exp["lines"]
    assert (got["first_line"], got["last_line"], got["point_count"]) == (first, last, last - first + 1)
    assert (got["first_axis"], got["last_axis"]) == tuple(float(Decimal(a)) for a in exp["axis"])
    assert got.get("signal_column_choices") == exp["choices"]
    for needle in exp["warn"]:
        assert any(needle in w.lower() for w in got["warnings"]), (name, needle, got["warnings"])


def _cites(message, lines):
    for n in lines:
        assert re.search(rf"(?<!\d){n}(?!\d)", message), f"refusal should cite line {n}: {message}"


# ----------------------------------------------------------------------------- fixtures
def test_cl45_fixtures_match_generator():
    built = _load(FIX45 / "make_fixtures.py", "cl45_make_fixtures").build()
    on_disk = {p.name for p in FIX45.iterdir() if p.name not in ("make_fixtures.py", ".gitattributes")
               and not p.name.startswith("__")}
    assert on_disk == set(built)
    for name, data in built.items():
        assert (FIX45 / name).read_bytes() == data, name


def test_every_fixture_has_exactly_one_expectation():
    names = {p.name for d in (FIX44, FIX45) for p in d.iterdir()
             if p.name not in ("make_fixtures.py", ".gitattributes") and not p.name.startswith("__")}
    assert names == set(EXPECT)


# ----------------------------------------------------------------------------- oracle vs table
@pytest.mark.parametrize("name", list(EXPECT))
def test_oracle_matches_expected_table(name):
    exp, raw = EXPECT[name], raw_of(name)
    if isinstance(exp, dict):
        _check_proposal(name, oracle_suggest(raw))
    else:
        with pytest.raises(Refused) as e:
            oracle_suggest(raw)
        assert (e.value.code, e.value.lines) == exp[1:], name


def test_oracle_agrees_with_todays_xydata_suggestion():
    raw = raw_of("xydata_metadata_footer.txt")
    today = probe.suggest_xydata_settings(raw)
    mine = oracle_suggest(raw)
    assert mine["settings"] == today["settings"]
    assert {k: mine[k] for k in ("point_count", "first_line", "last_line", "first_axis", "last_axis")} == \
           {k: today[k] for k in ("point_count", "first_line", "last_line", "first_axis", "last_axis")}


def test_header_words_never_change_the_proposal():
    """Units/signal words in the header are not read: replacing them changes nothing."""
    raw = raw_of("plain_header.csv")
    for header in (b"Wavelength (um),Transmittance (%)", b"x,y", b"cm-1,Absorbance"):
        other = header + raw[raw.index(b"\n"):]
        assert oracle_suggest(other) == oracle_suggest(raw)


def test_decimal_comma_and_dot_proposals_import_identical_values():
    dot, comma = raw_of("plain_header.csv"), raw_of("semicolon_decimal_comma.csv")
    a = parse_ftir_text(dot, **oracle_suggest(dot)["settings"], axis_unit="cm-1", signal_type="absorbance")
    b = parse_ftir_text(comma, **oracle_suggest(comma)["settings"], axis_unit="cm-1", signal_type="absorbance")
    assert [(p.axis_decimal, p.signal_decimal) for p in a.points] == [(p.axis_decimal, p.signal_decimal) for p in b.points]


# ----------------------------------------------------------------------------- invariants
_FORBIDDEN = {"axis_unit", "signal_type", "unit", "units", "y_unit", "x_unit"}


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


def check_invariants(name, suggest):
    raw = raw_of(name)
    before = hashlib.sha256(raw).hexdigest()
    got = suggest(raw)
    # (a) never proposes units or a signal type, and the settings contain only layout fields
    assert not _FORBIDDEN & set(_keys(got)), name
    assert set(got["settings"]) == {"encoding", "delimiter", "decimal_mark", "header_rows", "layout"}
    assert set(got["settings"]["layout"]) == {"footer_rows", "column_count", "axis_column", "signal_column"}
    # (b) deterministic and JSON-safe
    assert json.loads(json.dumps(got)) == json.loads(json.dumps(suggest(raw)))
    # (c) applying it after the USER declares units imports the original bytes unchanged, in file order
    layout = dict(got["settings"]["layout"])
    if layout["signal_column"] is None:
        layout["signal_column"] = got["signal_column_choices"][0]        # the user's explicit pick
    unit = "um" if name == "um_axis.csv" else "cm-1"
    r = parse_ftir_text(raw, **{**got["settings"], "layout": layout}, axis_unit=unit, signal_type="absorbance")
    assert r.raw_sha256 == before == hashlib.sha256(raw).hexdigest()
    assert verify_ftir_probe(raw, r)
    assert [p.line_number for p in r.points] == list(range(got["first_line"], got["last_line"] + 1))
    assert (r.points[0].axis, r.points[-1].axis) == (got["first_axis"], got["last_axis"])


@pytest.mark.parametrize("name", PROPOSED)
def test_oracle_invariants(name):
    check_invariants(name, oracle_suggest)


@pytest.mark.parametrize("name", ["plain_header.csv", "um_axis.csv", "multi_column.csv", "metadata_key_value.csv"])
def test_http_preview_still_requires_declared_units_for_a_proposal(name):
    """A proposal is not a confirmation: the preview refuses it until the user declares units."""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    raw, got = raw_of(name), oracle_suggest(raw_of(name))
    settings = dict(got["settings"])
    if settings["layout"]["signal_column"] is None:
        settings["layout"] = {**settings["layout"], "signal_column": got["signal_column_choices"][0]}
    unit = "um" if name == "um_axis.csv" else "cm-1"
    with TestClient(app) as c:
        def post(s):
            return c.post("/api/ftir/preview", files={"file": (name, raw, "text/plain")}, data={"settings": json.dumps(s)})
        for missing in ("axis_unit", "signal_type"):
            full = {**settings, "axis_unit": unit, "signal_type": "absorbance"}
            full.pop(missing)
            assert post(full).status_code == 422, missing
        ok = post({**settings, "axis_unit": unit, "signal_type": "absorbance"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["raw_sha256"] == hashlib.sha256(raw).hexdigest()
    assert ok.json()["point_count"] == got["point_count"]


# ----------------------------------------------------------------------------- CX-66 adapters
def _implementation():
    fn = getattr(probe, "suggest_ftir_import_settings", None)
    if fn is not None:
        return fn
    try:
        probe.suggest_xydata_settings(raw_of("plain_header.csv"))
    except FtirImportError:
        return None
    return probe.suggest_xydata_settings


IMPL = _implementation()
needs_impl = pytest.mark.skipif(IMPL is None, reason="CX-66 numeric-block suggestion not implemented yet")


@needs_impl
@pytest.mark.parametrize("name", list(EXPECT))
def test_implementation_matches_expected_table(name):
    exp, raw = EXPECT[name], raw_of(name)
    if isinstance(exp, dict):
        _check_proposal(name, IMPL(raw))
    else:
        with pytest.raises(FtirImportError) as e:
            IMPL(raw)
        _cites(str(e.value), exp[2])


@needs_impl
@pytest.mark.parametrize("name", PROPOSED)
def test_implementation_invariants(name):
    check_invariants(name, IMPL)


@needs_impl
@pytest.mark.parametrize("name", ["plain_header.csv", "multi_column.csv", "xydata_metadata_footer.txt",
                                  "nan_cell.csv", "two_spectra_same_shape.csv", "integer_only_tab.txt"])
def test_http_suggest_endpoint_follows_the_contract(name):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    raw = raw_of(name)
    with TestClient(app) as c:
        r = c.post("/api/ftir/suggest", files={"file": (name, raw, "text/plain")})
    if isinstance(EXPECT[name], dict):
        assert r.status_code == 200, r.text
        _check_proposal(name, r.json())
    else:
        assert r.status_code == 422, r.text
        _cites(r.text, EXPECT[name][2])
