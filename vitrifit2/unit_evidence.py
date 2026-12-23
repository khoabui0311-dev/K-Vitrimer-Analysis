"""What supports the source unit of a sweep: the instrument's own header, or only the researcher's choice.

Display names can be edited, so they are never evidence. The imported header is kept with a workbook dataset. For
datasets saved before that, the column is found again in the original file by its values. Nothing is rewritten,
converted or inferred. Statuses:

* stated          the instrument header states the chosen unit
* declared        the instrument header states no unit, the researcher chose it
* header_missing  no instrument header was recorded, only the workbook mapping can be attested
* unmatched       the saved column cannot be found in the original file
* contradictory   the instrument header states another, scaled or unrecognised unit

The last two cannot support a new verification or estimate.
"""
from __future__ import annotations

import functools
import hashlib
import re
from pathlib import Path

from . import numeric_dataset as nd
from .frequency_header import read_frequency_header
from .header_units import declared_unit
from .rheology_columns import shear_header

BLOCKING = ("contradictory", "unmatched")
FREQUENCY_UNITS = ("Hz", "rad/s")


def result(status, unit, header, reason=""):
    shown = header[:80]
    message = {
        "stated": f"The original column header '{shown}' states {unit}.",
        "declared": f"The original column header '{shown}' states no unit. The researcher chose {unit}.",
        "header_missing": f"No original column header is recorded. {unit} is the unit chosen in the workbook and "
                          "is not verified against the instrument file.",
        "unmatched": f"The unit {unit} cannot be verified. {reason}",
        "contradictory": f"The unit {unit} is not supported by the original column header. {reason}",
    }[status]
    return {"status": status, "unit": unit, "original_header": header or None, "message": message}


def header_evidence(header, unit, role):
    """Evidence from one instrument header, which must pass the same rules as a new import."""
    try:
        shear_header(header, unit, role)
    except ValueError as exc:
        return result("contradictory", unit, header, str(exc))
    stated = read_frequency_header(header)[0] if unit in FREQUENCY_UNITS else declared_unit(header)
    return result("stated" if stated else "declared" if header.strip() else "header_missing", unit, header)


def _cells_evidence(cells, unit, role):
    """A name cell with the cells below it. Each one is read as the unit of that name."""
    name, *below = cells or [""]
    found = [header_evidence(name, unit, role)]
    for line, cell in enumerate(below):
        inner = re.sub(r"^\s*[\[(](.*)[\])]\s*$", r"\1", cell, flags=re.S).strip()
        if not re.search(r"[\w%°]", inner) or line and any(e["status"] == "stated" for e in found):
            continue    # a dash, or a comment below a stated unit
        found.append(header_evidence(f"{name} ({inner})", unit, role))
    order = ("contradictory", "stated", "declared", "header_missing")
    return min(found, key=lambda e: order.index(e["status"]))


def _number(cell):
    text = cell.strip()
    if not nd._NUMBER.fullmatch(text):
        text = text.replace(",", ".", 1)
        if not nd._NUMBER.fullmatch(text):
            return None
    return float(text)


def _original(store, source):
    """The original cells and their numbers by column, or None when the file is not saved in this library."""
    if not source or store is None or not (store.blobs / source["sha256"]).is_file():
        return None    # never cached: the file may be saved next
    return _read_original(str(store.blobs), source["sha256"], source["name"], source["sheet"])


@functools.lru_cache(maxsize=4)
def _read_original(blobs, sha256, name, sheet):
    data = (Path(blobs) / sha256).read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise IOError("The original input of this dataset is missing or corrupt")
    try:
        grid = nd.source_grid({"name": name, "sheet": sheet}, data)
    except ValueError:
        return None
    return grid, [[_number(row[i]) for row in grid] for i in range(len(grid[0]) if grid else 0)]


def _find(values, column, *, exact):
    """Row where the saved values start in an original column. Unless exact, rows may have been deleted since."""
    first = next((i for i, v in enumerate(values) if v is not None), None)
    if first is None:
        return None
    # Compare one differing value before the whole block, so repeated values stay fast.
    probe = next((i for i, v in enumerate(values) if v is not None and v != values[first]), first)
    for start in range(len(column) - len(values) + 1):
        if (column[start+first] == values[first] and column[start+probe] == values[probe]
                and column[start:start+len(values)] == values):
            return start + first
    if exact:
        return None
    rest, start = iter(enumerate(column)), None
    for value in (v for v in values if v is not None):
        row = next((i for i, v in rest if v == value), None)
        if row is None:
            return None
        start = row if start is None else start
    return start


def _header_above(grid, numbers, index, row, name):
    """Header cells above an observation. A title or metadata line with a single cell is not a header."""
    cells = []
    while row > 0 and len(cells) < 3:
        row -= 1
        filled = [c for c in grid[row] if c.strip()]
        text = grid[row][index].strip()
        if numbers[index][row] is not None or not cells and (not filled or any(n[row] is not None for n in numbers)):
            if cells:
                break
            continue    # an observation that was not imported, or an empty line
        if len(filled) < 2 or grid[row][0].strip() == nd.TEMPLATE_MAGIC:
            break
        if text:
            cells.insert(0, text)
    if name in cells:
        cells = cells[cells.index(name):][:2]    # the units row follows the name, later lines are comments
    return cells


def column_evidence(store, dataset, key, unit, role):
    """Evidence for one workbook column mapped to a unit."""
    index = next(i for i, c in enumerate(dataset["columns"]) if c["id"] == key)
    name, meta = dataset["columns"][index]["name"].strip(), dataset.get("workbook", {})
    source, imported = meta.get("source"), meta.get("headers")
    kept = (imported or {}).get(key)
    candidates = [kept] if kept else []
    original = _original(store, source)
    if original:
        grid, numbers = original
        values = [float(v) if type(v) in (int, float) else None for v in (row[index] for row in dataset["rows"])]
        found = [_header_above(grid, numbers, i, at, name) for i, column in enumerate(numbers)
                 if (at := _find(values, column, exact=imported is not None)) is not None]
        if not kept or not any(set(kept) <= set(c) for c in found):
            candidates += [c for c in found if c and name in c] or found
    if not candidates:
        if source and imported is None:
            return result("unmatched", unit, "", "The saved column was not found in the original file."
                          if original else "The original file has not been checked.")
        return result("header_missing", unit, "")
    checked = [_cells_evidence(c, unit, role) for c in candidates]
    bad = [e for e in checked if e["status"] == "contradictory"]
    if bad and not kept and len(bad) < len(checked):
        return result("unmatched", unit, "", "Several columns of the original file hold these values, with different headers.")
    return bad[0] if bad else checked[0]


def sweep_evidence(store, dataset, config):
    """Evidence for the sweep axis. A contradictory modulus header blocks it as well."""
    axis = column_evidence(store, dataset, config["x"], config["x_unit"], "axis")
    if axis["status"] != "contradictory":
        for key, role in ((config["storage"], "storage_modulus"), (config["loss"], "loss_modulus")):
            found = column_evidence(store, dataset, key, config["modulus_unit"], role)
            if found["status"] == "contradictory":
                return found
    return axis


def figure_notices(store, traces, cache):
    """Notices for figure curves that use a frequency column. Saved coordinates are never changed."""
    from .numeric_rheology import get_run

    records, notices = [], []
    for trace in traces:
        pin = trace["pin"]
        key = pin.get("rheology_id") or pin.get("dataset_id")
        if not key or trace["role"] not in ("rheology", "raw"):
            continue
        try:
            if trace["role"] == "rheology":
                if key not in cache:
                    run = get_run(store, key)
                    dataset = nd.get_dataset(store, run["dataset_id"])["dataset"]
                    cache[key] = sweep_evidence(store, dataset, run["config"])
                found = [cache[key]]
            else:
                found = []
                for axis in ("x", "y"):
                    slot = (key, pin.get(axis + "_id"))
                    if (trace[axis + "Unit"] not in FREQUENCY_UNITS
                            or trace[axis + "Quantity"].casefold() not in ("frequency", "angular frequency")):
                        continue
                    if slot not in cache:
                        cache[slot] = column_evidence(store, nd.get_dataset(store, key)["dataset"], slot[1],
                                                      trace[axis + "Unit"], "axis")
                    found.append(cache[slot])
        except (KeyError, StopIteration):    # reopened where the source record does not exist
            found = [result("unmatched", trace["xUnit"], "", "The source record is not in this library.")]
        for evidence in found:
            records.append({"label": trace["label"], **evidence})
            if evidence["status"] in (*BLOCKING, "header_missing"):
                title = str(pin.get("title") or trace["label"])[:80]
                notices.append(f"{title} · {evidence['message']}")
    return records, list(dict.fromkeys(notices))
