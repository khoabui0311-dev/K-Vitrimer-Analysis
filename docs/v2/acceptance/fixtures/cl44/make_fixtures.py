"""CL-44: deterministic generator for synthetic FTIR export fixtures (stdlib only).

Every file is SYNTHETIC: a smooth made-up absorbance/transmittance band, no laboratory
data. Layouts imitate common export *shapes* (plain CSV, headerless point tables,
European locale, metadata-header text, Excel "Unicode text", aligned columns,
JCAMP-DX-like); no vendor format conformity is claimed.

    python make_fixtures.py <output dir>      # rewrites the fixture files
The acceptance test checks each committed file against the SHA-256 in manifest.json.
"""
from __future__ import annotations

import sys
from pathlib import Path

N = 21


def axis(desc=True):
    xs = [1800 - 5 * i for i in range(N)]          # 1800 .. 1700 cm-1, step 5
    return xs if desc else xs[::-1]


def absorbance(x):
    # synthetic band centred at 1750 cm-1 on a small sloping baseline; exact 4-decimal text
    peak = {1750: 0.8, 1745: 0.5, 1755: 0.5, 1740: 0.2, 1760: 0.2}.get(x, 0.0)
    return f"{0.05 + (1800 - x) * 0.0001 + peak:.4f}"


def rows(delim=",", dec=".", desc=True, sig=absorbance, fmt=lambda x: f"{x}.0"):
    out = []
    for x in axis(desc):
        a, s = fmt(x), sig(x)
        if dec == ",":
            a, s = a.replace(".", ","), s.replace(".", ",")
        out.append(f"{a}{delim}{s}")
    return out


def text(lines, nl="\n"):
    return nl.join(lines) + nl


def build():
    f = {}
    f["plain_header.csv"] = text(["Wavenumber (cm-1),Absorbance"] + rows()).encode("ascii")
    f["headerless_point_table.csv"] = text(rows()).encode("ascii")                 # e.g. a .dpt-style table
    f["tab_ascending.tsv"] = text(["cm-1\tA"] + rows("\t", desc=False)).encode("ascii")
    f["semicolon_decimal_comma.csv"] = text(["Wellenzahl;Absorption"] + rows(";", ",")).encode("ascii")
    f["tab_decimal_comma.txt"] = text(["Nombre d'onde\tAbsorbance"] + rows("\t", ",")).encode("ascii")
    f["crlf_header.csv"] = text(["Wavenumber,Absorbance"] + rows(), "\r\n").encode("ascii")
    f["trailing_blank_lines.csv"] = (text(["Wavenumber,Absorbance"] + rows()) + "\n\n").encode("ascii")
    f["utf8_bom.csv"] = b"\xef\xbb\xbf" + text(["Wavenumber (cm⁻¹),Absorbance"] + rows()).encode("utf-8")
    f["cp1252_percent_t.csv"] = text(["Probe 25 °C µm-film", "Wavenumber,Transmittance (%)"]
                                     + rows(sig=lambda x: f"{100 * 10 ** -float(absorbance(x)):.3f}")).encode("cp1252")
    f["scientific_negative.csv"] = text(["x,y"] + [f"{x:.4E},{float(absorbance(x)) - 0.06:.3e}" for x in axis()]).encode("ascii")
    f["multi_column.csv"] = text(["Wavenumber,S1,S2,S3"] + [f"{x}.0,{absorbance(x)},{float(absorbance(x)) * 2:.4f},0.0100" for x in axis()]).encode("ascii")
    f["trailing_delimiter.csv"] = text(["Wavenumber,Absorbance,"] + [r + "," for r in rows()]).encode("ascii")
    meta = ["TITLE\tsynthetic", "DATA TYPE\tINFRARED SPECTRUM", "ORIGIN\tsynthetic generator",
            "OWNER\t", "DATE\t26/12/03", "SPECTROMETER/DATA SYSTEM\tsynthetic", "RESOLUTION\t4",
            "DELTAX\t-5", "XUNITS\t1/CM", "YUNITS\tABSORBANCE", "FIRSTX\t1800", "LASTX\t1700",
            f"NPOINTS\t{N}", "FIRSTY\t" + absorbance(1800), "MAXY\t0.8550", "MINY\t0.0500", "XYDATA"]
    f["xydata_metadata_footer.txt"] = text(meta + rows("\t") + ["", "##### Extended Information", "[Comments]"], "\r\n").encode("cp1252")
    f["um_axis.csv"] = text(["Wavelength (um),Absorbance"] + [f"{10000 / x:.6f},{absorbance(x)}" for x in axis(False)]).encode("ascii")
    # ---- currently refused; candidates for importer improvement ----
    unicode_text = text(["Wavenumber\tAbsorbance"] + rows("\t"), "\r\n")
    f["utf16le_bom_unicode_text.txt"] = b"\xff\xfe" + unicode_text.encode("utf-16-le")
    f["utf16be_bom.txt"] = b"\xfe\xff" + unicode_text.encode("utf-16-be")
    f["space_aligned.txt"] = text(["  Wavenumber    Absorbance"] + [f"{x:>10}.0  {absorbance(x):>10}" for x in axis()]).encode("ascii")
    f["quoted_fields.csv"] = text(['"Wavenumber","Absorbance"'] + [f'"{x}.0","{absorbance(x)}"' for x in axis()]).encode("ascii")
    jdx = ["##TITLE=synthetic", "##JCAMP-DX=4.24", "##DATA TYPE=INFRARED SPECTRUM", "##XUNITS=1/CM",
           "##YUNITS=ABSORBANCE", "##FIRSTX=1800", "##LASTX=1700", "##DELTAX=-5", "##XFACTOR=1",
           "##YFACTOR=0.0001", f"##NPOINTS={N}", "##XYDATA=(X++(Y..Y))"]
    ys = [str(round(float(absorbance(x)) * 10000)) for x in axis()]
    jdx += [f"{1800 - 5 * i} " + " ".join(ys[i:i + 7]) for i in range(0, N, 7)] + ["##END="]
    f["jcamp_affn.jdx"] = text(jdx).encode("ascii")
    f["shift_jis_header.txt"] = text(["波数 (cm-1)\t吸光度"] + rows("\t"), "\r\n").encode("shift_jis")
    # ---- malformed; must stay refused ----
    r = rows()
    f["duplicate_axis.csv"] = text(["x,y"] + r[:5] + [r[4]] + r[5:]).encode("ascii")
    f["non_monotonic.csv"] = text(["x,y"] + r[:5] + [r[6], r[5]] + r[7:]).encode("ascii")
    f["nan_cell.csv"] = text(["x,y"] + r[:5] + ["1775.0,NaN"] + r[6:]).encode("ascii")
    f["empty_cell.csv"] = text(["x,y"] + r[:5] + ["1775.0,"] + r[6:]).encode("ascii")
    f["blank_line_inside.csv"] = text(["x,y"] + r[:5] + [""] + r[5:]).encode("ascii")
    f["bare_cr.csv"] = text(["x,y"] + r, "\r").encode("ascii")
    f["mixed_decimal_marks.csv"] = text(["x;y"] + rows(";", ",")[:5] + ["1775.0;0,0750"] + rows(";", ",")[6:]).encode("ascii")
    f["thousands_separator.csv"] = text(["x;y"] + [f"1.{x - 1000:03d},5;{absorbance(x).replace('.', ',')}" for x in axis()]).encode("ascii")
    f["text_in_data.csv"] = text(["x,y"] + r[:5] + ["peak,here"] + r[5:]).encode("ascii")
    f["truncated_row.csv"] = text(["x,y"] + r + ["1695.0"]).encode("ascii")
    f["utf16le_no_bom.txt"] = unicode_text.encode("utf-16-le")
    f["comma_comma.csv"] = text(["x,y"] + rows(",", ",")).encode("ascii")
    return f


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent)
    for name, data in build().items():
        (out / name).write_bytes(data)
    print(f"wrote {len(build())} fixtures to {out}")
