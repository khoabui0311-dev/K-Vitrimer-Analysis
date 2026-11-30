"""CL-15: isolated FTIR text import probe (proposal, not integrated runtime).

Parses a two-column FTIR spectrum text file (axis, signal) under settings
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

CL-35 layout opt-ins (Codex request on #6 7279857437; findings CL-33 F1-F5).
Each one is OFF by default: the default is exactly the strict CL-15 behaviour,
and an opt-in appears in ``settings`` only when it is switched on, so results,
tokens and saved sessions made without opt-ins are byte-identical to before.
Nothing is auto-detected and no row in the middle of the data is ever skipped:

* ``trailing_delimiter="ignore_one_empty"`` (F1): one EMPTY cell after a final
  delimiter is dropped; a non-empty extra cell is still refused. Not with
  ``delimiter="whitespace"`` (there is no trailing delimiter to ignore).
* ``footer_rows=N`` (F2): after blank lines at the very end of the file, the
  last N lines are footer (kept verbatim in ``footer_lines``); blank lines
  between data and footer are then treated as trailing blanks.
* ``columns={"column_count": W, "axis": i, "signal": j}`` (F3): every data line
  must have exactly W cells; the 1-based columns i and j are parsed, the others
  are kept only in the raw bytes (bound by the SHA-256), never interpreted.
* ``delimiter="whitespace"`` (F4): cells separated by runs of ASCII spaces/tabs.
* ``quote="double"`` (F5): a parsed cell may be wrapped in ONE pair of double
  quotes; any other quote character in a parsed cell is refused.

No peak detection, band assignment or chemical interpretation happens here.
No ISO/ASTM or instrument-format conformity is claimed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import hashlib
import math
import re

METHOD = "ftir_import_probe_v1"

DELIMITERS = {",": "comma", ";": "semicolon", "\t": "tab", "whitespace": "whitespace"}
TRAILING_DELIMITER = ("refuse", "ignore_one_empty")
QUOTES = ("none", "double")
MAX_FOOTER_ROWS = 1000
MAX_COLUMNS = 64
_WHITESPACE = re.compile(r"[ \t]+")
DECIMAL_MARKS = {".": "dot", ",": "comma"}
AXIS_UNITS = ("cm-1", "um")
SIGNAL_TYPES = ("absorbance", "transmittance_fraction", "transmittance_percent")
ENCODINGS = ("utf-8", "utf-8-sig", "ascii")
MIN_POINTS = 2

# Input-size bounds (resource guards checked before decoding/parsing; they are
# not scientific limits and can be revised by the owner).
MAX_RAW_BYTES = 16 * 1024 * 1024
MAX_HEADER_ROWS = 1000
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
    footer_lines: tuple = field(default_factory=tuple)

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
            **({"footer_lines": list(self.footer_lines)} if self.footer_lines else {}),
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


def _columns(columns):
    """Validate the optional CL-35 column mapping; returns (width, axis_i, signal_i) 0-based."""
    if columns is None:
        return 2, 0, 1
    if not isinstance(columns, dict) or set(columns) != {"column_count", "axis", "signal"}:
        raise FtirImportError("columns must be exactly {column_count, axis, signal} (1-based) or omitted")
    vals = [columns["column_count"], columns["axis"], columns["signal"]]
    if any(isinstance(v, bool) or not isinstance(v, int) for v in vals):
        raise FtirImportError("columns values must be integers")
    width, a, b = vals
    if not 2 <= width <= MAX_COLUMNS:
        raise FtirImportError(f"column_count must be 2..{MAX_COLUMNS}")
    if not (1 <= a <= width and 1 <= b <= width) or a == b:
        raise FtirImportError("axis and signal columns must be distinct 1-based indices within column_count")
    return width, a - 1, b - 1


def _unquote(text: str, *, quote: str, where: str) -> str:
    if quote == "double" and len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1].strip(" ")
    if '"' in text:
        raise FtirImportError(
            f"{where}: unexpected double quote in {text!r}"
            + ("" if quote == "double" else " (declare quote='double' for quoted cells)"))
    return text


def parse_ftir_text(raw: bytes, *, encoding: str, delimiter: str,
                    decimal_mark: str, header_rows: int, axis_unit: str,
                    signal_type: str, trailing_delimiter: str = "refuse",
                    footer_rows: int = 0, columns=None,
                    quote: str = "none") -> FtirProbeResult:
    """Parse FTIR text bytes under fully explicit settings.

    The six CL-15 settings have no defaults. The CL-35 layout opt-ins default
    to the strict CL-15 behaviour and must be switched on explicitly.
    """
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
    _require_choice("trailing_delimiter", trailing_delimiter, TRAILING_DELIMITER)
    _require_choice("quote", quote, QUOTES)
    if isinstance(footer_rows, bool) or not isinstance(footer_rows, int) \
            or not 0 <= footer_rows <= MAX_FOOTER_ROWS:
        raise FtirImportError(f"footer_rows must be an integer 0..{MAX_FOOTER_ROWS}")
    width, axis_col, signal_col = _columns(columns)
    if delimiter == "whitespace" and trailing_delimiter != "refuse":
        raise FtirImportError("trailing_delimiter does not apply to delimiter='whitespace'")
    if delimiter == decimal_mark:
        raise FtirImportError(
            "delimiter and decimal mark are both ',': ambiguous locale, refused")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw:
        raise FtirImportError("UTF-16/NUL bytes found; not a declared encoding")
    if raw.startswith(b"\xef\xbb\xbf") and encoding != "utf-8-sig":
        raise FtirImportError(
            "file starts with a UTF-8 BOM; declare encoding='utf-8-sig'")
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise FtirImportError(f"cannot decode as {encoding}: {exc}") from exc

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
    footer: list[str] = []
    if footer_rows:
        while body and body[-1].strip() == "":
            body.pop()
            trailing_blank += 1
        if len(body) < footer_rows:
            raise FtirImportError(
                f"footer_rows={footer_rows} exceeds the {len(body)} non-blank lines after the header")
        footer = body[len(body) - footer_rows:]
        body = body[:len(body) - footer_rows]
    while body and body[-1].strip() == "":
        body.pop()
        trailing_blank += 1

    if len(body) > MAX_DATA_ROWS:
        raise FtirImportError(f"more than {MAX_DATA_ROWS} data rows")
    pattern = _number_pattern(decimal_mark)
    points: list[FtirPoint] = []
    axis_decimals: list[Decimal] = []
    signal_decimals: list[Decimal] = []
    for offset, line in enumerate(body):
        line_number = header_rows + offset + 1
        if line.strip() == "":
            raise FtirImportError(f"line {line_number}: blank line inside data")
        if delimiter == "whitespace":
            cells = _WHITESPACE.split(line.strip(" \t"))
        else:
            cells = line.split(delimiter)
            if (trailing_delimiter == "ignore_one_empty" and len(cells) == width + 1
                    and cells[-1].strip(" \t") == ""):
                cells = cells[:-1]
        if len(cells) != width:
            raise FtirImportError(
                f"line {line_number}: expected exactly {width} cells separated by "
                f"{DELIMITERS[delimiter]}, found {len(cells)}")
        axis_raw, signal_raw = (cells[axis_col].strip(" "), cells[signal_col].strip(" "))
        if delimiter != "\t":
            axis_raw, signal_raw = axis_raw.strip("\t"), signal_raw.strip("\t")
        axis_raw = _unquote(axis_raw, quote=quote, where=f"line {line_number}, axis column")
        signal_raw = _unquote(signal_raw, quote=quote, where=f"line {line_number}, signal column")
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
    for k, text in enumerate(footer):
        # Not a refusal and not auto-detection: the declared count stands, but a
        # footer line that would parse as a data row is reported.
        try:
            if delimiter == "whitespace":
                fc = _WHITESPACE.split(text.strip(" \t"))
            else:
                fc = text.split(delimiter)
                if (trailing_delimiter == "ignore_one_empty" and len(fc) == width + 1
                        and fc[-1].strip(" \t") == ""):
                    fc = fc[:-1]
            if len(fc) == width:
                for col in (axis_col, signal_col):
                    _parse_cell(_unquote(fc[col].strip(" \t"), quote=quote, where="footer"),
                                decimal_mark=decimal_mark, pattern=pattern,
                                line_number=0, column="footer")
                warnings.append(
                    f"footer line {k + 1} of "
                    f"{len(footer)} parses as a data row under the declared settings; "
                    "check footer_rows (it is kept as footer, not data)")
        except FtirImportError:
            pass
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
    # CL-35 opt-ins are recorded only when switched on (legacy records unchanged).
    if trailing_delimiter != "refuse":
        settings["trailing_delimiter"] = trailing_delimiter
    if footer_rows:
        settings["footer_rows"] = footer_rows
    if columns is not None:
        settings["columns"] = {"column_count": width, "axis": axis_col + 1, "signal": signal_col + 1}
    if quote != "none":
        settings["quote"] = quote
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
        footer_lines=tuple(footer),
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
            signal_type=s["signal_type"],
            trailing_delimiter=s.get("trailing_delimiter", "refuse"),
            footer_rows=s.get("footer_rows", 0), columns=s.get("columns"),
            quote=s.get("quote", "none"))
        recorded = result.as_dict()
    except (FtirImportError, KeyError, TypeError, AttributeError):
        return False
    if not all(isinstance(p, FtirPoint) for p in result.points):
        return False
    return again.as_dict() == recorded
