"""WB-01: workbook file reading, optional explicit column quantity, save/reopen of a workbook dataset."""
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from vitrifit2 import numeric_dataset as nd
from vitrifit2.api import app

MANUAL_Q = {"names": ["Temperature", "E'", "E''", "tan d"], "units": ["°C", "MPa", "MPa", "1"],
            "quantities": ["Temperature", "Storage modulus", "", "Loss factor"],
            "cells": [["25", "2100.5", "85", "0.04"], ["50", "1500", "120", "0.08"]]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "lib"))
    monkeypatch.setenv("VITRIFIT2_PROFILE", "alpha")
    return TestClient(app)


def _xlsx():
    wb = Workbook()
    ws = wb.active
    ws.title = "Notes"
    ws.append(["Synthetic DMA, not a measurement"])
    ds = wb.create_sheet("DMA")
    ds.append(["Temperature", "E'", "E''"])
    ds.append(["°C", "MPa", "MPa"])
    ds.append([25, 2100.5, 85.25])
    ds.append([50.0, 1500, None])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_quantity_is_explicit_optional_and_never_inferred():
    cols, rows, original = nd.parse_manual(MANUAL_Q)
    assert cols[0] == {"id": "c1", "name": "Temperature", "unit": "°C", "quantity": "Temperature"}
    assert cols[2] == {"id": "c3", "name": "E''", "unit": "MPa"}          # undefined -> absent, not guessed
    assert b"quantities" in original
    ds = nd.check_dataset(nd.build_dataset(cols, rows))
    assert ds["columns"][3]["quantity"] == "Loss factor"
    # Without quantities nothing changes: same columns and same original bytes as before WB-01.
    plain = {k: v for k, v in MANUAL_Q.items() if k != "quantities"}
    cols2, _, original2 = nd.parse_manual(plain)
    assert all(set(c) == {"id", "name", "unit"} for c in cols2) and b"quantities" not in original2


def test_quantity_refusals():
    with pytest.raises(ValueError, match="quantity row"):
        nd.parse_manual({**MANUAL_Q, "quantities": ["Time"]})
    bad = nd.build_dataset(*nd.parse_manual(MANUAL_Q)[:2])
    bad["columns"][0]["quantity"] = "  "
    with pytest.raises(ValueError):
        nd.check_dataset(bad)


def test_read_csv_semicolon_and_windows_1252():
    out = nd.read_sheet("a.csv", "Temperature;E'\n°C;MPa\n25;2100\n".encode("cp1252"))
    assert out["cells"] == [["Temperature", "E'"], ["°C", "MPa"], ["25", "2100"]]
    assert any("Windows-1252" in n for n in out["notes"]) and out["sheets"] == []


def test_read_xlsx_sheet_choice_keeps_text_and_blanks():
    data = _xlsx()
    first = nd.read_sheet("dma.xlsx", data)
    assert first["sheets"] == ["Notes", "DMA"] and first["sheet"] == "Notes"
    dma = nd.read_sheet("dma.xlsx", data, "DMA")
    assert dma["cells"] == [["Temperature", "E'", "E''"], ["°C", "MPa", "MPa"], ["25", "2100.5", "85.25"],
                            ["50", "1500", ""]]
    with pytest.raises(ValueError, match="no sheet"):
        nd.read_sheet("dma.xlsx", data, "Missing")
    with pytest.raises(ValueError, match="could not be opened"):
        nd.read_sheet("broken.xlsx", b"not a zip")
    with pytest.raises(ValueError, match="CSV, TSV"):
        nd.read_sheet("x.raw", b"1")


def test_empty_first_sheet_and_sparse_columns_past_limit():
    book = Workbook()
    book.active.title = "Empty"
    book.create_sheet("Sparse").cell(1, nd.MAX_SHEET_COLUMNS + 2, "Signal")
    data = io.BytesIO()
    book.save(data)
    result = nd.read_sheet("example.xlsx", data.getvalue())
    assert result["cells"] == [] and result["sheets"] == ["Empty", "Sparse"]
    with pytest.raises(ValueError, match="at most 256 columns"):
        nd.read_sheet("example.xlsx", data.getvalue(), "Sparse")


def test_workbook_read_route_and_save_reopen_with_quantities(client):
    r = client.post("/api/v2/numeric/workbook/read", files={"file": ("dma.xlsx", _xlsx())}, data={"sheet": "DMA"})
    assert r.status_code == 200, r.text
    assert r.json()["sheet"] == "DMA"
    project = client.post("/api/projects", json={"name": "P"}).json()["id"]
    sample = client.post(f"/api/projects/{project}/samples", json={"name": "S"}).json()["id"]
    saved = client.post(f"/api/v2/numeric/samples/{sample}/datasets",
                        json={"kind": "manual", "manual": MANUAL_Q, "request_id": "wb01-save-1", "title": "DMA wb",
                              "display": {"x": "c1", "y1": "c2", "y2": "c4"}})
    assert saved.status_code == 201, saved.text
    reopened = client.get(f"/api/v2/numeric/datasets/{saved.json()['id']}").json()
    assert reopened["dataset"]["columns"][1]["quantity"] == "Storage modulus"
    assert reopened["dataset"]["display"] == {"x": "c1", "y1": "c2", "y2": "c4"}
    # A blank cell is refused at save with its row and column (the workbook shows it as a gap only).
    blank = {**MANUAL_Q, "cells": [["25", "", "85", "0.04"], ["50", "1500", "120", "0.08"]]}
    bad = client.post(f"/api/v2/numeric/samples/{sample}/datasets",
                      json={"kind": "manual", "manual": blank, "request_id": "wb01-save-2", "title": "x"})
    assert bad.status_code == 422 and "Row 1, column 2" in bad.text


def test_existing_relaxation_fit_accepts_a_workbook_dataset_with_quantities(client):
    import math
    times = [0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000]
    cells = [[str(t), repr(round(2.4 * math.exp(-(t / 120) ** 0.6), 6))] for t in times]
    cols, rows, _ = nd.parse_manual({"names": ["Time", "Modulus"], "units": ["s", "MPa"],
                                     "quantities": ["Time", "Relaxation modulus"], "cells": cells})
    ds = nd.build_dataset(cols, rows)
    r = client.post("/api/v2/numeric/relaxation/preview", json={"dataset": ds, "mapping": {
        "time": "c1", "modulus": "c2", "temperature_c": 160, "start_s": 0.5, "end_s": 2000,
        "model": "Single_KWW", "plateau_mode": "Zero"}})
    assert r.status_code == 200, r.text
    assert abs(r.json()["results"]["tau_s"] - 120) / 120 < 0.05
