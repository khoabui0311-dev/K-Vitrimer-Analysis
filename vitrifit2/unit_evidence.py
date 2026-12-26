"""What supports the source unit of a sweep: the instrument's own header, or only the researcher's choice.

Display names can be edited, so they are never evidence. The imported header is kept with a workbook dataset. For
datasets saved before that, the column is found again in the original file by its values. If columns with different
headers hold the same values, the source is not established. Nothing is rewritten,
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
AMBIGUOUS = ("Several columns or tables of the original file hold these values, with different headers. The display name "
             "does not show which one was saved. Import the original file again.")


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


def _latest(rows, columns):
    """Last original row where the saved rows can start, in order. Rows may have been deleted since the import."""
    left = len(rows) - 1
    for at in range(len(columns[0])-1, -1, -1):
        if all(v is None or v == c[at] for v, c in zip(rows[left], columns)):
            left -= 1
            if left < 0:
                return at
    return None


def _starts(saved, columns, *, exact=False):
    """Original rows where saved columns can start in the given original columns."""
    rows = [r for r in zip(*saved) if any(v is not None for v in r)]
    if not rows:
        return
    if not exact:
        ends = (rows[0], rows[-1])    # a fast test for the many columns that do not match
        if any(v is not None and v not in c for r in ends for v, c in zip(r, columns)):
            return
        latest = _latest(rows, columns)
        if latest is not None:
            yield from (at for at in range(latest+1)
                        if all(v is None or v == c[at] for v, c in zip(rows[0], columns)))
        return
    (values,), (column,) = saved, columns
    first = next(i for i, v in enumerate(values) if v is not None)
    # Compare one differing value before the whole block, so repeated values stay fast.
    probe = next((i for i, v in enumerate(values) if v is not None and v != values[first]), first)
    for start in range(len(column) - len(values) + 1):
        if (column[start+first] == values[first] and column[start+probe] == values[probe]
                and column[start:start+len(values)] == values):
            yield start + first


def _header_ends(grid, numbers, index):
    """For each original row, the last header row above it, or None."""
    ends, end, observed = [], None, False
    for row, cells in enumerate(grid):
        ends.append(end)
        if numbers[index][row] is not None:
            observed = True
        elif re.search(r"[\w%°]", cells[index]):
            # Text among observations is a missing reading. Below a header it is still part of the header.
            if not observed or all(n[row] is None for n in numbers):
                end, observed = row, False
        elif any(c.strip() for c in cells) and all(n[row] is None for n in numbers):
            end, observed = row, False
    return ends


def _header(grid, numbers, index, end):
    """Header cells of a column, from the row of names down to the row `end`.

    The names are in the fullest row, the uppermost of equals. Rows below it are units or comments, also when only
    one cell is filled. Rows above it are a title or metadata."""
    block, row = [], end
    while row is not None and row >= 0 and numbers[index][row] is None and grid[row][0].strip() != nd.TEMPLATE_MAGIC:
        filled = sum(1 for c in grid[row] if c.strip())
        if filled or len(block) < 2:    # one empty line may separate the names from the units
            block.insert(0, (filled, grid[row][index].strip()))
        else:
            break
        row -= 1
    if not block:
        return []
    names = max(range(len(block)), key=lambda i: block[i][0])    # the first of equals
    return [text for _, text in block[names:] if text]


def _source_headers(original, dataset, index, *, exact):
    """Headers of every original column and table the saved values can come from. Display names play no part."""
    grid, numbers = original
    saved = [[float(v) if type(v) in (int, float) else None for v in column] for column in zip(*dataset["rows"])]
    ends, found = {}, []

    def places(i, starts):
        if i not in ends:
            ends[i] = _header_ends(grid, numbers, i)
        return {(i, ends[i][at]) for at in starts}

    for i, column in enumerate(numbers):
        found += sorted(places(i, _starts([saved[index]], [column], exact=exact)), key=lambda p: (p[0], p[1] or 0))
    # The other saved columns came from the same rows. That can rule out a place, never choose between equal ones.
    others = [c for j, c in enumerate(saved) if j != index and len(set(c) - {None}) > 1]
    for other in others[:4]:
        if len(found) < 2:
            break
        paired = set()
        for column in numbers:
            if any(True for _ in _starts([other], [column])):
                for i in {i for i, _ in found}:
                    paired |= places(i, _starts([saved[index], other], [numbers[i], column]))
        found = [p for p in found if p in paired] or found
    return [_header(grid, numbers, i, end) for i, end in found]


def column_evidence(store, dataset, key, unit, role):
    """Evidence for one workbook column mapped to a unit."""
    index = next(i for i, c in enumerate(dataset["columns"]) if c["id"] == key)
    meta = dataset.get("workbook", {})
    source, imported = meta.get("source"), meta.get("headers")
    kept = (imported or {}).get(key)
    original = _original(store, source)
    found = _source_headers(original, dataset, index, exact=imported is not None) if original else []
    if kept:
        # The import recorded which column was read. Its header in the file can hold more than the recorded cells.
        own = [cells for cells in found if set(kept) <= set(cells)]
        checked = [_cells_evidence(c, unit, role) for c in ([kept, *own] if own else [kept, *found])]
        return next((e for e in checked if e["status"] == "contradictory"), checked[0])
    if not found:
        if source and imported is None:
            return result("unmatched", unit, "", "The saved column was not found in the original file."
                          if original else "The original file has not been checked.")
        return result("header_missing", unit, "")
    checked = [_cells_evidence(c, unit, role) for c in found]
    if len({e["status"] for e in checked}) > 1:
        return result("unmatched", unit, "", AMBIGUOUS)
    return checked[0]


def sweep_evidence(store, dataset, config):
    """Evidence for the sweep axis. A contradictory modulus header blocks it as well."""
    axis = column_evidence(store, dataset, config["x"], config["x_unit"], "axis")
    if axis["status"] != "contradictory":
        for key, role in ((config["storage"], "storage_modulus"), (config["loss"], "loss_modulus")):
            found = column_evidence(store, dataset, key, config["modulus_unit"], role)
            if found["status"] == "contradictory" or AMBIGUOUS in found["message"]:
                return found
    return axis


def figure_notices(store, traces, cache):
    """Notices for figure curves that use a frequency column. Saved coordinates are never changed."""
    from .numeric_rheology import get_run

    records, notices = [], []
    for trace in traces:
        pin = trace["pin"]
        key = pin.get("rheology_id") or pin.get("dataset_id")
        if not key or trace["role"] not in ("rheology", "raw", "data"):  # "data": a plot of any workbook columns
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
