"""CL-45: extra synthetic FTIR fixtures for the numeric-block suggestion contract (stdlib only).

Complements ../cl44 (reused unchanged). Every file is SYNTHETIC: the same made-up band as
CL-44 (1800 -> 1700 cm-1, step 5, 21 points), arranged to exercise metadata headers,
multiple numeric blocks, locale ambiguity and rows next to the data block.

    python make_fixtures.py <output dir>      # rewrites the fixture files
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent


def _cl44():
    spec = importlib.util.spec_from_file_location("cl44_make_fixtures", _HERE.parent / "cl44" / "make_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    old, sys.dont_write_bytecode = sys.dont_write_bytecode, True   # keep the fixture dirs clean
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = old
    return mod


def build():
    m = _cl44()
    rows, text, absorbance, axis = m.rows, m.text, m.absorbance, m.axis
    r = rows()
    f = {}
    # metadata: key,value lines whose FIRST cell is text are metadata, never data
    f["metadata_key_value.csv"] = text(["Instrument,synthetic", "Scans,32", "Resolution,4", "",
                                        "Wavenumber,Absorbance"] + r).encode("ascii")
    # European export: Windows-1252 metadata, tab + decimal comma
    f["metadata_cp1252_tab_comma.txt"] = text(["Gerät\tsynthetisch", "Auflösung\t4,0", "Messung 25 °C",
                                               "Wellenzahl\tAbsorption"] + rows("\t", ","), "\r\n").encode("cp1252")
    f["semicolon_dot.csv"] = text(["x;y"] + rows(";")).encode("ascii")
    # footer after a blank line: proposed as footer, with a warning
    f["text_footer.csv"] = text(["Wavenumber,Absorbance"] + r + ["", "Total points,21"]).encode("ascii")
    # a short numeric table of ANOTHER shape (3 columns) in the header: not data, reported
    f["other_shape_table_in_header.csv"] = text(["Calibration", "1.0,2.0,3.0", "2.0,3.0,4.0", "3.0,4.0,5.0", "",
                                                 "Wavenumber,Absorbance"] + r).encode("ascii")
    # a numeric pair of the SAME shape in the header: cannot be told apart from data -> refuse
    f["same_shape_pair_in_header.csv"] = text(["Synthetic export", "Range", "4000.0,400.0", "",
                                               "Wavenumber,Absorbance"] + r).encode("ascii")
    # two spectra (sample + background) of the same shape -> refuse
    f["two_spectra_same_shape.csv"] = text(["Sample", "Wavenumber,Absorbance"] + r + ["", "Background",
                                           "Wavenumber,Absorbance"] + r).encode("ascii")
    # a long 3-column monotonic table plus the 2-column spectrum -> refuse (which one is the spectrum?)
    f["two_blocks_two_shapes.csv"] = text(["Temperature log", "t,T,P"]
                                          + [f"{i}.0,{25 + i * 0.1:.1f},1.0" for i in range(1, 13)]
                                          + ["", "Wavenumber,Absorbance"] + r).encode("ascii")
    # integers only: decimal mark is undeterminable (tab) or the comma is ambiguous
    f["integer_only_tab.txt"] = text(["x\ty"] + [f"{x}\t{int(float(absorbance(x)) * 10000)}" for x in axis()]).encode("ascii")
    f["integer_only_comma.csv"] = text(["x,y"] + [f"{x},{int(float(absorbance(x)) * 10000)}" for x in axis()]).encode("ascii")
    # the signal is in column 1, the wavenumber in column 2: never swapped silently
    f["signal_first_column.csv"] = text(["Absorbance,Wavenumber"] + [f"{absorbance(x)},{x}.0" for x in axis()]).encode("ascii")
    # too short to be proposed as a spectrum
    f["short_block.csv"] = text(["Wavenumber,Absorbance"] + r[:6]).encode("ascii")
    # a lone numeric cell directly BEFORE the block (mirror of cl44 truncated_row.csv)
    f["leading_partial_row.csv"] = text(["Wavenumber,Absorbance", "1805.0"] + r).encode("ascii")
    # a last data row written with ANOTHER separator: must not be dropped silently as "footer"
    f["trailing_row_other_separator.csv"] = text(["Wavenumber,Absorbance"] + r + ["1695.0 0.0600"]).encode("ascii")
    return f


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else _HERE)
    built = build()
    for name, data in built.items():
        (out / name).write_bytes(data)
    print(f"wrote {len(built)} fixtures to {out}")
