"""CSV text that a spreadsheet cannot mistake for a formula."""
from __future__ import annotations

import csv
import io

from vitrifit2.comparison_points import _safe_cell


def csv_text(header, rows) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(header)
    w.writerows([["" if v is None else _safe_cell(v) for v in row] for row in rows])
    return out.getvalue()
