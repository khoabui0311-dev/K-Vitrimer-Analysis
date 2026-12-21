"""CL-15: isolated FTIR text import probe (proposal, not integrated runtime).

Parses a two-column FTIR spectrum text file (axis, signal), or an explicit
column layout and footer count, under settings
that the caller must declare explicitly. Nothing is guessed:

* delimiter (``,`` ``;`` or tab) and decimal mark (``.`` or ``,``) are
  required; a comma delimiter with a decimal comma is refused as ambiguous;
* the axis unit (``cm-1`` wavenumber or ``um`` wavelength) and the signal
  type (``absorbance``, ``transmittance_fraction``, ``transmittance_percent``)
  are required and recorded verbatim; no conversion between them is made;
* the number of header lines is required; header text is preserved but never
  interpreted (no unit or signal inference from header words);
* every data cell must be a plain decimal number in the declared locale;
  the other decimal mark, thousands separators, empty cells, ``nan``/``inf``
  and values that overflow to a nonfinite float are refused with the
  1-based physical line number;
* a nonzero decimal that underflows to float zero is refused (either column),
  so no value is silently quantized to 0; the axis must be positive both as
  an exact decimal and as a float;
* the raw size, header rows, data rows and cell length are bounded;
* the axis must be strictly ascending or strictly descending and positive;
  its orientation is recorded and the rows are NOT reordered;
* signal values are never clipped, smoothed, rescaled or baseline-corrected.
  Transmittance outside its nominal range only produces a warning count.

The raw bytes are hashed (SHA-256) and every parsed point keeps its physical
line number and its raw cell text, so the result can be re-verified against
the original bytes with :func:`verify_ftir_probe`.

No peak detection, band assignment or chemical interpretation happens here.
No ISO/ASTM or instrument-format conformity is claimed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import hashlib
import math
import re

from .text_encoding import decode_instrument_text

METHOD = "ftir_import_probe_v1"

DELIMITERS = {",": "comma", ";": "semicolon", "\t": "tab"}
DECIMAL_MARKS = {".": "dot", ",": "comma"}
AXIS_UNITS = ("cm-1", "um")
SIGNAL_TYPES = ("absorbance", "transmittance_fraction", "transmittance_percent")
ENCODINGS = ("utf-8", "utf-8-sig", "ascii", "windows-1252", "utf-16")
MIN_POINTS = 2

# Input-size bounds (resource guards checked before decoding/parsing; they are
# not scientific limits and can be revised by the owner).
MAX_RAW_BYTES = 16 * 1024 * 1024
MAX_HEADER_ROWS = 1000
MAX_FOOTER_ROWS = 1000
MAX_COLUMNS = 64
MAX_DATA_ROWS = 200_000
MAX_CELL_CHARS = 64

_NOMINAL_RANGE = {
    "transmittance_fraction": (Decimal(0), Decimal(1)),
    "transmittance_percent": (Decimal(0), Decimal(100)),
}


class FtirImportError(ValueError):
    """Refusal with an explicit reason (and physical line number if any)."""


@dataclass(frozen=True)
class FtirPoint:
    line_number: int          # 1-based physical line in the decoded text
    axis_raw: str             # cell text exactly as found (whitespace-stripped)
    signal_raw: str
    axis_decimal: str         # canonical dot-decimal text of the exact value
    signal_decimal: str
    axis: float
    signal: float


@dataclass(frozen=True)
class FtirProbeResult:
    method: str
    raw_sha256: str
    raw_byte_length: int
    settings: dict
    header_lines: tuple
    points: tuple
    axis_orientation: str     # "ascending" | "descending" (file order kept)
    trailing_blank_lines: int
    warnings: tuple = field(default_factory=tuple)

    @property
    def axis_values(self) -> tuple:
        return tuple(p.axis for p in self.points)

    @property
    def signal_values(self) -> tuple:
        return tuple(p.signal for p in self.points)

    def as_dict(self) -> dict:
        """JSON-safe record: exact decimal text AND the float values used for
        computation (as ``float.hex`` strings, so -0.0/0.0 and every bit are
        kept)."""
        return {
            "method": self.method,
            "raw_sha256": self.raw_sha256,
            "raw_byte_length": self.raw_byte_length,
            "settings": dict(self.settings),
            "header_lines": list(self.header_lines),
            "axis_orientation": self.axis_orientation,
            "n_points": len(self.points),
            "trailing_blank_lines": self.trailing_blank_lines,
            "warnings": list(self.warnings),
            "points": [
                {
                    "line_number": p.line_number,
                    "axis_raw": p.axis_raw,
                    "signal_raw": p.signal_raw,
                    "axis_decimal": p.axis_decimal,
                    "signal_decimal": p.signal_decimal,
                    "axis_float_hex": _float_hex(p.axis),
                    "signal_float_hex": _float_hex(p.signal),
                }
                for p in self.points
            ],
        }


def _float_hex(value) -> str:
    if type(value) is not float:
        raise TypeError(f"point value must be a float, got {type(value).__name__}")
    return value.hex()


def _number_pattern(decimal_mark: str) -> re.Pattern:
    dm = re.escape(decimal_mark)
    # [0-9], not \d: \d also matches non-ASCII digits that Decimal accepts.
    return re.compile(
        rf"[+-]?(?:[0-9]+(?:{dm}[0-9]*)?|{dm}[0-9]+)(?:[eE][+-]?[0-9]+)?")


_NONFINITE_WORDS = {"nan", "+nan", "-nan", "inf", "+inf", "-inf",
                    "infinity", "+infinity", "-infinity"}


def _parse_cell(text: str, *, decimal_mark: str, pattern: re.Pattern,
                line_number: int, column: str) -> tuple[Decimal, float]:
    where = f"line {line_number}, {column} column"
    if text == "":
        raise FtirImportError(f"{where}: empty cell")
    if len(text) > MAX_CELL_CHARS:
        raise FtirImportError(f"{where}: cell longer than {MAX_CELL_CHARS} characters")
    if text.lower() in _NONFINITE_WORDS:
        raise FtirImportError(f"{where}: nonfinite value {text!r}")
    other = "." if decimal_mark == "," else ","
    if other in text:
        raise FtirImportError(
            f"{where}: {text!r} contains {other!r} but the declared decimal "
            f"mark is {decimal_mark!r} (ambiguous locale or thousands "
            "separator; refused)")
    if not pattern.fullmatch(text):
        raise FtirImportError(f"{where}: {text!r} is not a plain decimal number")
    canonical = text.replace(decimal_mark, ".") if decimal_mark == "," else text
    try:
        value = Decimal(canonical)
    except InvalidOperation as exc:  # pragma: no cover - guarded by regex
        raise FtirImportError(f"{where}: {text!r} is not a number") from exc
    as_float = float(value)
    if not math.isfinite(as_float):
        raise FtirImportError(f"{where}: {text!r} is not finite as a float")
    if as_float == 0 and value != 0:
        raise FtirImportError(
            f"{where}: nonzero value {text!r} underflows to float zero; refused "
            "(no silent quantization to 0)")
    return value, as_float


def _require_choice(name: str, value, allowed) -> None:
    if isinstance(value, bool) or not isinstance(value, str) or value not in allowed:
        raise FtirImportError(
            f"{name} must be declared explicitly as one of {sorted(allowed)!r}; "
            f"got {value!r}")


def _decode_ftir_text(raw: bytes, encoding: str) -> str:
    # Keep historical FTIR BOM rules for every existing encoding. Only the new
    # BOM-marked UTF-16 option delegates to the shared strict decoder.
    if encoding == "utf-16":
        try:
            return decode_instrument_text(raw, encoding)
        except ValueError as exc:
            raise FtirImportError(str(exc)) from exc
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw:
        raise FtirImportError("UTF-16/NUL bytes found; not a declared encoding")
    if raw.startswith(b"\xef\xbb\xbf") and encoding != "utf-8-sig":
        raise FtirImportError(
            "file starts with a UTF-8 BOM; declare encoding='utf-8-sig'")
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise FtirImportError(f"cannot decode as {encoding}: {exc}") from exc


def parse_ftir_text(raw: bytes, *, encoding: str, delimiter: str,
                    decimal_mark: str, header_rows: int, axis_unit: str,
                    signal_type: str, layout: dict | None = None) -> FtirProbeResult:
    """Parse FTIR text bytes under fully explicit settings (no defaults)."""
    if not isinstance(raw, (bytes, bytearray)):
        raise FtirImportError("raw input must be bytes")
    raw = bytes(raw)
    if not raw:
        raise FtirImportError("input is empty")
    if len(raw) > MAX_RAW_BYTES:
        raise FtirImportError(f"input is larger than {MAX_RAW_BYTES} bytes")
    _require_choice("encoding", encoding, ENCODINGS)
    _require_choice("delimiter", delimiter, DELIMITERS)
    _require_choice("decimal_mark", decimal_mark, DECIMAL_MARKS)
    _require_choice("axis_unit", axis_unit, AXIS_UNITS)
    _require_choice("signal_type", signal_type, SIGNAL_TYPES)
    if isinstance(header_rows, bool) or not isinstance(header_rows, int) \
            or header_rows < 0:
        raise FtirImportError(
            f"header_rows must be a non-negative integer; got {header_rows!r}")
    if header_rows > MAX_HEADER_ROWS:
        raise FtirImportError(f"header_rows must be at most {MAX_HEADER_ROWS}")
    # Optional explicit physical-row and column mapping. The legacy format
    # remains exactly two columns with no footer.
    footer_rows, width, axis_col, signal_col = 0, 2, 1, 2
    if layout is not None:
        keys = {"footer_rows", "column_count", "axis_column", "signal_column"}
        if type(layout) is not dict or set(layout) != keys or any(type(v) is not int for v in layout.values()):
            raise FtirImportError("layout requires exactly four integer settings")
        footer_rows, width, axis_col, signal_col = (layout[k] for k in
            ("footer_rows", "column_count", "axis_column", "signal_column"))
        if not 0 <= footer_rows <= MAX_FOOTER_ROWS:
            raise FtirImportError("footer_rows must be between 0 and 1000")
        if not 2 <= width <= MAX_COLUMNS or not 1 <= axis_col <= width or not 1 <= signal_col <= width or axis_col == signal_col:
            raise FtirImportError("layout requires distinct axis and signal columns within declared width 2–64")
    if delimiter == decimal_mark:
        raise FtirImportError(
            "delimiter and decimal mark are both ',': ambiguous locale, refused")
    text = _decode_ftir_text(raw, encoding)

    if "\r" in text.replace("\r\n", ""):
        raise FtirImportError("bare carriage-return line endings are refused")
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]  # final newline terminator, not a blank line
    if len(lines) < header_rows:
        raise FtirImportError(
            f"header_rows={header_rows} exceeds the {len(lines)} lines present")
    header_lines = tuple(lines[:header_rows])

    body = lines[header_rows:]
    trailing_blank = 0
    while body and body[-1].strip() == "":
        body.pop()
        trailing_blank += 1

    # Count footer rows from the last nonblank physical line. Only trailing
    # blanks and explicitly declared footer rows are excluded.
    if footer_rows:
        if len(body) - footer_rows < MIN_POINTS:
            raise FtirImportError("footer_rows would leave fewer than two data rows")
        body = body[:-footer_rows]
    if len(body) > MAX_DATA_ROWS:
        raise FtirImportError(f"more than {MAX_DATA_ROWS} data rows")
    pattern = _number_pattern(decimal_mark)
    points: list[FtirPoint] = []
    axis_decimals: list[Decimal] = []
    signal_decimals: list[Decimal] = []
    for offset, line in enumerate(body):
        line_number = header_rows + offset + 1
        if line.strip() == "":
            raise FtirImportError(f"line {line_number}: blank line inside data; if the spectrum has a footer, declare footer rows explicitly")
        if layout is not None and '"' in line:
            raise FtirImportError(f"line {line_number}: quoted fields are not supported in explicit layout")
        cells = line.split(delimiter, width)
        if len(cells) != width:
            raise FtirImportError(
                f"line {line_number}: expected exactly {width} cells separated by "
                f"{DELIMITERS[delimiter]}, found {len(cells)}")
        axis_raw, signal_raw = (cells[i-1].strip(" ") for i in (axis_col, signal_col))
        if delimiter != "\t":
            axis_raw, signal_raw = axis_raw.strip("\t"), signal_raw.strip("\t")
        a_dec, a_val = _parse_cell(axis_raw, decimal_mark=decimal_mark,
                                   pattern=pattern, line_number=line_number,
                                   column="axis")
        s_dec, s_val = _parse_cell(signal_raw, decimal_mark=decimal_mark,
                                   pattern=pattern, line_number=line_number,
                                   column="signal")
        if a_dec <= 0 or not a_val > 0:
            raise FtirImportError(
                f"line {line_number}: axis value {axis_raw!r} must be positive "
                f"for {axis_unit}")
        axis_decimals.append(a_dec)
        signal_decimals.append(s_dec)
        points.append(FtirPoint(line_number, axis_raw, signal_raw,
                                str(a_dec), str(s_dec), a_val, s_val))

    if len(points) < MIN_POINTS:
        raise FtirImportError(
            f"need at least {MIN_POINTS} data rows, found {len(points)}")

    orientation = None
    for i in range(1, len(axis_decimals)):
        prev, cur = axis_decimals[i - 1], axis_decimals[i]
        if cur == prev:
            raise FtirImportError(
                f"line {points[i].line_number}: repeated axis value "
                f"{points[i].axis_raw!r}; duplicates are refused")
        step = "ascending" if cur > prev else "descending"
        if orientation is None:
            orientation = step
        elif step != orientation:
            raise FtirImportError(
                f"line {points[i].line_number}: axis is not monotonic "
                f"(file starts {orientation}, then turns {step})")
        # exact float order must agree with exact decimal order
        if (points[i].axis > points[i - 1].axis) != (cur > prev) or \
                points[i].axis == points[i - 1].axis:
            raise FtirImportError(
                f"line {points[i].line_number}: axis values are distinct as "
                "decimals but collide as floats; refused")

    warnings: list[str] = []
    if encoding == "windows-1252" and any(b >= 128 for b in raw):
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            warnings.append("Bytes also decode as UTF-8; verify the declared Windows-1252 encoding.")
    if any(_xy_marker(line) for line in header_lines):
        # Diagnostics only: compare declared metadata with the raw axis, never
        # change any source point or infer the physical unit.
        warnings.extend(_xy_axis_diagnostics(header_lines, points, decimal_mark))
        # A diagnostic, not a uniform-spacing requirement or a row exclusion.
        counts = [int(m.group(1)) for line in header_lines
                  if (m := re.fullmatch(r"\s*NPOINTS\s*[,;:=\t ]\s*([0-9]{1,9})\s*", line, re.I))]
        if len(counts) == 1 and counts[0] != len(points):
            warnings.append(f"XYDATA NPOINTS declares {counts[0]} points but {len(points)} were read; check header/footer.")
        if len(points) >= 6:
            from statistics import median
            steps = [abs(points[i].axis - points[i-1].axis) for i in range(1, len(points))]
            typical = median(steps[:-1])
            if typical > 0 and steps[-1] / typical > 5:
                warnings.append("Final XYDATA axis step exceeds 5× the median preceding step; check for a numeric footer. No points removed.")
    if signal_type in _NOMINAL_RANGE:
        lo, hi = _NOMINAL_RANGE[signal_type]
        outside = [p.line_number for p, s in zip(points, signal_decimals)
                   if s < lo or s > hi]
        if outside:
            warnings.append(
                f"{len(outside)} {signal_type} value(s) outside [{lo}, {hi}] "
                f"(first at line {outside[0]}); kept unchanged, not clipped")

    settings = {
        "encoding": encoding,
        "delimiter": DELIMITERS[delimiter],
        "decimal_mark": DECIMAL_MARKS[decimal_mark],
        "header_rows": header_rows,
        "axis_unit": axis_unit,
        "signal_type": signal_type,
    }
    if layout is not None:
        settings["layout"] = dict(layout)
    return FtirProbeResult(
        method=METHOD,
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        raw_byte_length=len(raw),
        settings=settings,
        header_lines=header_lines,
        points=tuple(points),
        axis_orientation=orientation,
        trailing_blank_lines=trailing_blank,
        warnings=tuple(warnings),
    )


_SETTING_KEYS = {
    "delimiter": {v: k for k, v in DELIMITERS.items()},
    "decimal_mark": {v: k for k, v in DECIMAL_MARKS.items()},
}


def verify_ftir_probe(raw: bytes, result: FtirProbeResult) -> bool:
    """Re-parse ``raw`` with the recorded settings and compare exactly.

    Returns True only if the bytes hash to the recorded digest and the
    re-parsed result is identical: line numbers, raw cells, exact decimals AND
    the float axis/signal values (bit-exact via ``float.hex``), settings,
    header, orientation and warnings. A forged float with unchanged decimal
    text, a non-float value or a malformed result returns False.
    """
    if not isinstance(result, FtirProbeResult):
        return False
    if hashlib.sha256(bytes(raw)).hexdigest() != result.raw_sha256:
        return False
    s = result.settings
    try:
        again = parse_ftir_text(
            bytes(raw), encoding=s["encoding"],
            delimiter=_SETTING_KEYS["delimiter"][s["delimiter"]],
            decimal_mark=_SETTING_KEYS["decimal_mark"][s["decimal_mark"]],
            header_rows=s["header_rows"], axis_unit=s["axis_unit"],
            signal_type=s["signal_type"], layout=s.get("layout"))
        recorded = result.as_dict()
    except (FtirImportError, KeyError, TypeError, AttributeError):
        return False
    if not all(isinstance(p, FtirPoint) for p in result.points):
        return False
    return again.as_dict() == recorded


def _xy_marker(line: str) -> bool:
    return bool(re.match(r"^\s*XYDATA(?:\s|[;,:=]|$)", line, re.I))


def _xy_axis_diagnostics(header_lines, points, decimal_mark):
    """Warn on explicit instrument metadata discrepancies, never remove rows.

    Endpoint tolerance: max(1e-6 raw axis units, 1e-6 relative).
    Step tolerance: max(1e-6 raw axis units, 0.1% of declared DELTAX).
    Add half a printed decimal quantum per participating value, assuming
    nearest rounding. Coarse printing can make a discrepancy ambiguous.
    Float comparison describes a diagnostic, not a validated instrument spec.
    """
    entries = {key: [] for key in ("FIRSTX", "LASTX", "DELTAX")}
    for line in header_lines:
        match = re.fullmatch(r"\s*(FIRSTX|LASTX|DELTAX)\s*[,;:=\t ]\s*(.*?)\s*", line, re.I)
        if match:
            entries[match[1].upper()].append(match[2])
    result = []
    pattern = _number_pattern(decimal_mark)
    values = {}
    rounding = {}

    def half_quantum(value: Decimal) -> float:
        # Nonzero, finite binary64 metadata/axes have a bounded positive
        # exponent; Decimal preserves trailing zeros and scientific notation.
        return float(Decimal(5).scaleb(value.as_tuple().exponent - 1))

    for key, candidates in entries.items():
        if not candidates:
            continue
        if len(candidates) != 1:
            result.append(f"XYDATA {key} is repeated; cannot check that metadata field.")
            continue
        try:
            decimal_value, value = _parse_cell(candidates[0], decimal_mark=decimal_mark,
                                   pattern=pattern, line_number=0, column=key)
            if (key == "DELTAX" and value == 0) or (key != "DELTAX" and value <= 0):
                raise FtirImportError("Invalid axis metadata")
        except FtirImportError:
            result.append(f"XYDATA {key} is not valid under the declared number format; cannot check it.")
            continue
        values[key] = value
        rounding[key] = half_quantum(decimal_value)
    axis_rounding = [half_quantum(Decimal(p.axis_decimal)) for p in points]
    for key, point, uncertainty in (("FIRSTX", points[0], axis_rounding[0]), ("LASTX", points[-1], axis_rounding[-1])):
        if key not in values:
            continue
        difference = abs(point.axis-values[key])
        base = max(1e-6, 1e-6*abs(values[key]))
        if difference > base + uncertainty + rounding[key]:
            result.append(f"XYDATA {key} disagrees with observed axis at physical line {point.line_number} (tolerance 1 ppm or 1e-6 axis units, whichever is larger, plus printed rounding allowance). Check header/footer; no points removed.")
        elif difference > base:
            result.append(f"XYDATA {key} differs from the observed axis at physical line {point.line_number}, but is ambiguous at printed precision. Confirm the data extent; no points removed.")
    if "DELTAX" in values:
        expected = values["DELTAX"]
        tolerance = max(1e-6, 0.001*abs(expected))
        mismatch = [p.line_number for i, (a,p) in enumerate(zip(points, points[1:]))
                    if abs((p.axis-a.axis)-expected) > tolerance + rounding["DELTAX"] + axis_rounding[i] + axis_rounding[i+1]]
        if mismatch:
            result.append(f"XYDATA DELTAX disagrees with {len(mismatch)} observed step(s), first ending at physical line {mismatch[0]} (tolerance 0.1% or 1e-6 axis units, whichever is larger, plus printed rounding allowance). Check numeric footer or spacing; no points removed.")
    if "LASTX" not in values:
        result.append("XYDATA has no usable LASTX metadata; confirm the observed last axis value and data extent. No endpoint inferred.")
    return result


def _suggestion_text(raw: bytes):
    if not raw or len(raw) > MAX_RAW_BYTES:
        raise FtirImportError("Empty, oversized or non-text spectrum.")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    elif raw.startswith(b"\xef\xbb\xbf"):
        encoding = "utf-8-sig"
    else:
        try:
            raw.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            encoding = "windows-1252"
    try:
        text = _decode_ftir_text(raw, encoding)
    except (UnicodeDecodeError, FtirImportError) as exc:
        raise FtirImportError("Cannot suggest a supported text encoding; choose settings manually.") from exc
    if "\r" in text.replace("\r\n", ""):
        raise FtirImportError("Bare carriage returns are unsupported.")
    lines = text.replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    return encoding, lines


def suggest_xydata_settings(raw: bytes) -> dict:
    """Propose a two-column XYDATA layout only; never import or assign units."""
    encoding, lines = _suggestion_text(raw)
    markers = [i for i, line in enumerate(lines) if _xy_marker(line)]
    if len(markers) != 1 or markers[0] >= MAX_HEADER_ROWS:
        raise FtirImportError("No unique XYDATA header found; enter import settings manually.")
    first = markers[0] + 1
    candidates = []
    for delimiter in DELIMITERS:
        for decimal in DECIMAL_MARKS:
            if delimiter == decimal:
                continue
            pattern = _number_pattern(decimal)
            n = 0
            for line in lines[first:]:
                cells = line.split(delimiter, 2)
                if len(cells) != 2 or any(not pattern.fullmatch(c.strip()) for c in cells):
                    break
                n += 1
            footer = len(lines) - first - n
            if not MIN_POINTS <= n <= MAX_DATA_ROWS or footer > MAX_FOOTER_ROWS:
                continue
            layout = dict(footer_rows=footer, column_count=2, axis_column=1, signal_column=2)
            cfg = dict(encoding=encoding, delimiter=delimiter, decimal_mark=decimal, header_rows=first, layout=layout)
            try:
                # Probe numeric/axis validity only. These placeholders are never returned.
                probe = parse_ftir_text(raw, **cfg, axis_unit="cm-1", signal_type="absorbance")
            except FtirImportError:
                continue
            candidates.append((n, cfg, probe))
    if not candidates:
        raise FtirImportError("No valid contiguous two-column XYDATA block; enter settings manually.")
    longest = max(n for n, _, _ in candidates)
    best = [(cfg, probe) for n, cfg, probe in candidates if n == longest]
    if len(best) != 1:
        # Integer-only decimal marks are equivalent, but no silent ambiguity.
        raise FtirImportError("More than one valid XYDATA layout; specify delimiter and decimal mark manually.")
    cfg, probe = best[0]
    return _suggestion_result(cfg, probe)


def _suggestion_result(cfg, probe):
    warnings = list(probe.warnings)
    if cfg["layout"]["footer_rows"]:
        warnings.append("Rows after the first contiguous numeric block are proposed as footer; confirm this does not omit data.")
    return {"settings": cfg, "point_count": len(probe.points),
            "first_line": probe.points[0].line_number, "last_line": probe.points[-1].line_number,
            "first_axis": probe.points[0].axis, "last_axis": probe.points[-1].axis,
            "warnings": warnings}


def suggest_ftir_settings(raw: bytes) -> dict:
    """Suggest one unambiguous two-column block; require review and explicit units.

    XYDATA retains its existing interpretation. Generic text may contain metadata
    and a textual footer, but numeric-looking rows outside the block are refused
    rather than silently discarded. Multiple blocks/locale candidates are refused.
    """
    encoding, lines = _suggestion_text(raw)
    if any(re.match(r"^\s*##[^=]*=", line) for line in lines):
        raise FtirImportError("Labelled ## records may contain JCAMP data or scale factors; export a plain point table before suggesting settings.")
    if any(_xy_marker(line) for line in lines):
        return suggest_xydata_settings(raw)
    candidates = []
    excluded_numeric_lines = set()
    for delimiter in DELIMITERS:
        for decimal in DECIMAL_MARKS:
            if delimiter == decimal:
                continue
            pattern = _number_pattern(decimal)
            flags = []
            for line in lines:
                cells = line.split(delimiter, 2)
                flags.append(len(cells) == 2 and all(pattern.fullmatch(c.strip()) for c in cells))
            runs = []
            for i, numeric in enumerate(flags):
                if numeric and (i == 0 or not flags[i-1]):
                    runs.append([i, i+1])
                elif numeric:
                    runs[-1][1] = i+1
            if len(runs) != 1:
                continue
            first, end = runs[0]
            footer = len(lines)-end
            if not MIN_POINTS <= end-first <= MAX_DATA_ROWS or first > MAX_HEADER_ROWS or footer > MAX_FOOTER_ROWS:
                continue
            # Without a decimal dot, comma-separated integer pairs could instead
            # be decimal-comma single-column values. Require explicit settings.
            if delimiter == "," and not any("." in line for line in lines[first:end]):
                continue
            # A partial numeric row can be corrupt data or numeric metadata. Do
            # not decide for the user which to exclude, even at the block ends.
            outside = list(enumerate(lines[:first], 1)) + list(enumerate(lines[end:], end+1))
            def looks_numeric(number, line):
                # Another separator or quoting on a damaged boundary row must
                # not turn data into a proposed header/footer. The first token
                # check is independent of the candidate delimiter and locale.
                token = re.split(r"[,;\s]+", line.lstrip(" \t\"'"))[0].strip("\"'")
                # At the boundary, unrecognized punctuation, Unicode spacing or
                # a damaged digit must not hide a row containing numeric values.
                adjacent = number in (first, end+1)
                numeric_parts = re.findall(r"[+-]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]+)(?:[eE][+-]?[0-9]+)?", line)
                return ((adjacent and (len(numeric_parts) >= 2 or re.match(r"^\W*(?:nan|inf|infinity)\b", line, re.I)))
                        or any(pattern.fullmatch(cell.strip()) for cell in line.split(delimiter))
                        or _number_pattern(".").fullmatch(token)
                        or _number_pattern(",").fullmatch(token)
                        or token.lower() in _NONFINITE_WORDS)
            excluded = [number for number, line in outside if looks_numeric(number, line)]
            if excluded:
                excluded_numeric_lines.update(excluded)
                continue
            cfg = dict(encoding=encoding, delimiter=delimiter, decimal_mark=decimal, header_rows=first,
                       layout=dict(footer_rows=footer,column_count=2,axis_column=1,signal_column=2))
            try:
                probe = parse_ftir_text(raw, **cfg, axis_unit="cm-1", signal_type="absorbance")
            except FtirImportError:
                continue
            candidates.append((cfg, probe))
    if len(candidates) != 1:
        if not candidates and excluded_numeric_lines:
            cited = ", ".join(str(n) for n in sorted(excluded_numeric_lines)[:5])
            raise FtirImportError(f"Numeric-looking row outside the proposed block at physical line(s) {cited}; confirm rows and separators manually. No rows were excluded.")
        raise FtirImportError("No unique complete two-column numeric block; confirm encoding, separator, decimal mark, rows and columns manually.")
    cfg, probe = candidates[0]
    result = _suggestion_result(cfg, probe)
    result["warnings"].append("Suggested two-column block only. Confirm all data rows and axis/signal columns against the original export; units are not inferred.")
    return result
