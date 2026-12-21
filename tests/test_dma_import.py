"""Import of DMA exports through the vendored Library WB-IMPORT-01 tool."""
import io

import pytest

from vitrifit_dma import dataio, synthetic
from vitrifit_dma.engine import DMAError

MAP = {"time": 0, "temperature": 1, "storage": 2, "loss": 3, "tan_delta": 4}


def test_preview_suggests_layout_after_instrument_preamble():
    text = synthetic.to_csv(synthetic.ramp(step=2.0), delimiter=";", decimal=",",
                            preamble=["Instrument;DMA 850", "Sample;Film A", ""])
    p = dataio.preview(text.encode("cp1252"), "a.txt")
    assert p["encoding"] == "cp1252"
    assert p["suggested"]["delimiter"] == ";" and p["suggested"]["decimal"] == ","
    assert p["suggested"]["skip_lines"] == 3 and p["suggested"]["header_rows"] == 1
    m = p["suggested_mapping"]
    assert m["temperature"]["index"] == 1 and m["storage"] == {"index": 2, "unit": "MPa"}
    assert m["loss"]["index"] == 3 and m["tan_delta"]["index"] == 4 and m["time"]["unit"] == "min"


def test_import_keeps_original_line_numbers_and_hash():
    text = synthetic.to_csv(synthetic.ramp(step=2.0), delimiter=";", decimal=",",
                            preamble=["Instrument;DMA 850", "Sample;Film A", ""])
    raw = text.encode("utf-8")
    tr = dataio.import_trace(raw, filename="a.txt", sample_id="A", label="Film A", mapping=MAP,
                             units={"temperature": "°C", "modulus": "MPa", "time": "min"},
                             options={"encoding": "utf-8", "delimiter": ";", "decimal": ",", "skip_lines": 3,
                                      "header_rows": 1})
    assert tr["row_ids"][0] == "line-5"  # 3 preamble lines + header -> first data on line 5
    assert tr["temperature_c"][0] == 20.0 and tr["storage_pa"][0] > 2e9
    assert tr["source"]["original_sha256"] and tr["source"]["library_tool"] == "WB-IMPORT-01"


def test_import_refuses_conflicting_decimal_and_reports_row():
    text = synthetic.to_csv(synthetic.ramp(step=10.0))
    with pytest.raises(DMAError, match="Import refused"):
        dataio.import_trace(text.encode(), filename="a.csv", sample_id="A", label="", mapping=MAP,
                            units={"modulus": "MPa", "time": "min"},
                            options={"encoding": "utf-8", "delimiter": ",", "decimal": ",", "skip_lines": 0,
                                     "header_rows": 1})


def test_mapping_rules():
    raw = synthetic.to_csv(synthetic.ramp(step=10.0)).encode()
    opts = {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0, "header_rows": 1}
    with pytest.raises(DMAError, match="E″ or a tan δ"):
        dataio.import_trace(raw, filename="a", sample_id="A", label="", mapping={"temperature": 1, "storage": 2},
                            units={"modulus": "MPa"}, options=opts)
    with pytest.raises(DMAError, match="one role"):
        dataio.import_trace(raw, filename="a", sample_id="A", label="",
                            mapping={"temperature": 1, "storage": 2, "loss": 2}, units={"modulus": "MPa"},
                            options=opts)


def test_xlsx_import():
    from openpyxl import Workbook
    d = synthetic.ramp(step=5.0)
    wb = Workbook()
    ws = wb.active
    ws.title = "DMA"
    ws.append(["Run", "synthetic"])
    ws.append(["Time (min)", "Temperature (°C)", "E' (MPa)", "E'' (MPa)", "tan delta"])
    for i in range(len(d["temperature_c"])):
        ws.append([float(d[k][i]) for k in ("time_min", "temperature_c", "storage_mpa", "loss_mpa", "tan_delta")])
    buf = io.BytesIO()
    wb.save(buf)
    raw = buf.getvalue()
    p = dataio.preview(raw, "a.xlsx")
    assert p["kind"] == "xlsx" and p["suggested"]["skip_lines"] == 1 and p["suggested"]["header_rows"] == 1
    tr = dataio.import_trace(raw, filename="a.xlsx", sample_id="X", label="", mapping=MAP,
                             units={"modulus": "MPa", "time": "min"},
                             options={"sheet": "DMA", "skip_lines": 1, "header_rows": 1})
    assert tr["row_ids"][0] == "sheet-row-3" and len(tr["temperature_c"]) == len(d["temperature_c"])
