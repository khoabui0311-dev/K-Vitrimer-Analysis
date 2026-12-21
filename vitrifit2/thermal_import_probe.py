"""Bounded read-only thermal layout proposals; CL-47 contract, no inferred units."""
import math
import re

ROLE_PATTERNS = {
    "temperature_c": r"t|temp\.?|temperature|sample temp\.?",
    "storage_modulus": r"e'|e′|ep|g'|g′|storage modulus",
    "loss_modulus": r"e''|e″|epp|g''|g″|loss modulus",
    "heat_flow": r"heat ?flow|hf|heat",
    "tan_delta": r"tan ?delta|tan ?δ|tan d",
}
TIME_UNIT_TEXT = {"s", "sec", "secs", "second", "seconds", "ms", "us", "µs", "μs", "ns",
                  "min", "mins", "minute", "minutes", "h", "hr", "hrs", "hour", "hours", "d", "day", "days"}
UNIT_TEXT = re.compile(r"\s*[\[(]([^\])]*)[\])]\s*$")


def number(value, decimal):
    if type(value) in (float, int):
        value = float(value)
    else:
        token = str(value).strip()
        d = re.escape(decimal)
        if not re.fullmatch(rf"[+-]?(?:\d+(?:{d}\d*)?|{d}\d+)(?:[eE][+-]?\d+)?", token):
            return None
        try:
            value = float(token.replace(",", ".") if decimal == "," else token)
        except (ValueError, OverflowError):
            return None
    return value if math.isfinite(value) else None


def runs(table, decimal):
    """Maximal consecutive numeric rows of equal width, with physical coordinates."""
    out = []
    for row, original in table:
        cells = list(original)
        if cells and (cells[-1] is None or str(cells[-1]).strip() == ""):
            cells.pop()  # one empty trailing cell, never an interior one
        values = [number(v, decimal) for v in cells]
        if len(values) < 2 or any(v is None for v in values):
            continue
        if out and out[-1]["last_line"] == row-1 and out[-1]["column_count"] == len(values):
            out[-1]["last_line"] = row
            out[-1]["values"].append(values)
        else:
            out.append({"first_line": row, "last_line": row, "column_count": len(values), "values": [values]})
    return out


def suggest_thermal_layout(raw, *, kind=".csv", sheet=None):
    from .thermal_workflow import _thermal_table, _decode_thermal_text
    encoding, warnings = "utf-8-sig", []
    if kind == ".csv":
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            encoding = "utf-16"
        else:
            try:
                _decode_thermal_text(raw, encoding)
            except ValueError:
                encoding = "windows-1252"
        _decode_thermal_text(raw, encoding)
        if encoding == "utf-8-sig" and any(b >= 128 for b in raw):
            warnings.append("Encoding may also be Windows-1252; compare the preview with the original file.")
    candidates = []
    for delimiter in ((",", ";", "\t") if kind == ".csv" else (",",)):
        table = _thermal_table(raw, kind, sheet, delimiter, encoding)
        if any(isinstance(v, str) and ("\n" in v or "\r" in v) for _, row in table for v in row):
            continue
        for decimal in ((".", ",") if kind == ".csv" and delimiter != "," else (".",)):
            all_runs = runs(table, decimal)
            blocks = [b for b in all_runs if len(b["values"]) >= 10]
            if blocks:
                candidates.append((sum(len(b["values"]) for b in blocks), delimiter, decimal, table, all_runs, blocks))
    if not candidates:
        raise ValueError("No numeric block of at least 10 rows; use manual mapping.")
    best = max(c[0] for c in candidates)
    winners = [c for c in candidates if c[0] == best]
    if len(winners) != 1:
        raise ValueError("Decimal mark/separator ambiguous; use manual settings.")
    _, delimiter, decimal, table, all_runs, blocks = winners[0]
    rows = dict(table)
    numeric = {n for b in all_runs for n in range(b["first_line"], b["last_line"]+1)}
    if kind == ".csv" and delimiter == "," and not any("." in str(v) for n, cells in table if n in numeric for v in cells):
        raise ValueError("Comma-separated integers: decimal mark ambiguous; use manual settings.")
    fragments = sorted(n for b in all_runs if len(b["values"]) < 10 for n in range(b["first_line"], b["last_line"]+1))
    if fragments:
        warnings.append("Short numeric rows not proposed (manual mapping available): physical lines " + ", ".join(map(str, fragments[:20])))
    previous_header, previous_width = None, None
    for block in blocks:
        first, last, width = block["first_line"], block["last_line"], block["column_count"]
        header, inherited = None, False
        n = first-1
        while n >= 1 and n not in numeric:
            cells = rows.get(n, [])
            if len(cells) == width and any(str(v or "").strip() and number(v, decimal) is None for v in cells):
                if all(number(v, decimal) is None for v in cells):
                    header = n
                    break
            n -= 1
        if header is None and previous_header is not None and previous_width == width:
            header, inherited = previous_header, True
        cells = [str(v) if v is not None else "" for v in rows.get(header, [])]
        issues = []
        for n in (first-1, last+1):
            adjacent = rows.get(n, [])
            if adjacent and n != header:
                token = re.split(r"[,;\s]+", str(adjacent[0]).strip())[0]
                if (n in numeric or any(number(v, decimal) is not None for v in adjacent)
                        or re.match(r"^[+-]?(?:\d|\.\d|nan\b|inf\b)", token, re.I)):
                    issues.append(n)
        roles = {}
        for i, cell in enumerate(cells, 1):
            name = UNIT_TEXT.sub("", cell).strip().lower()
            suffix = UNIT_TEXT.search(cell)
            time_axis = (cell.strip() == "t" or
                         suffix is not None and suffix.group(1).strip().lower().rstrip(".") in TIME_UNIT_TEXT)
            for role, pattern in ROLE_PATTERNS.items():
                if role == "temperature_c" and time_axis:
                    continue
                if re.fullmatch(pattern, name):
                    roles.setdefault(role, []).append(i)
        values = block.pop("values")
        block.update(n_rows=len(values), header_line=header, header_inherited=inherited, header_cells=cells,
                     header_unit_text=[m.group(1) if (m := UNIT_TEXT.search(c)) else None for c in cells],
                     role_suggestions={r: v[0] if len(v) == 1 else None for r, v in roles.items() if r != "tan_delta"},
                     compare_only_columns=roles.get("tan_delta", []), issues=issues,
                     columns=[{"first": col[0], "last": col[-1], "min": min(col), "max": max(col),
                               "direction": "heating" if all(b >= a for a, b in zip(col, col[1:])) and col[-1] > col[0]
                               else "cooling" if all(b <= a for a, b in zip(col, col[1:])) and col[-1] < col[0]
                               else "other / mixed"} for col in zip(*values)])
        previous_header, previous_width = header, width
    return {"encoding": encoding, "delimiter": delimiter, "decimal_mark": decimal, "warnings": warnings, "blocks": blocks}


def suggest_thermal_import(raw, *, kind=".csv", sheet=None):
    """UI envelope: a refusal leaves the manual path available."""
    try:
        return {"status": "suggested", "reason": "Select a block, review columns and confirm units. All other source rows remain in the original file.",
                **suggest_thermal_layout(raw, kind=kind, sheet=sheet)}
    except ValueError as exc:
        return {"status": "manual_required", "reason": str(exc), "blocks": [], "warnings": []}
