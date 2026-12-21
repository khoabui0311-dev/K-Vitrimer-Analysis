"""Publication figure templates, exact-size exports and ACS preflight."""
import io

import pytest
from PIL import Image

from vitrifit_dma import engine, figures, synthetic


@pytest.fixture(scope="module")
def samples():
    out = []
    for i, ta in enumerate((105.0, 110.0)):
        d = synthetic.ramp(step=1.0, tm=ta - 10, peaks=((ta, 1.0, 9.0),), base=0.01)
        tr = engine.build_trace(sample_id=f"S{i}", label=f"Film {i}", row_ids=[f"r{j}" for j in range(len(d["temperature_c"]))],
                                temperature=d["temperature_c"].tolist(), storage=d["storage_mpa"].tolist(),
                                loss=d["loss_mpa"].tolist())
        an = engine.analyze(tr, {"peaks": [{"label": "Tα", "t_low": ta - 25, "t_high": ta + 25}],
                                 "rubbery_modulus": {"mode": "window", "t_low": 160, "t_high": 190}})
        out.append({"sample_id": tr["sample_id"], "label": tr["label"], "trace": tr, "analysis": an})
    return out


@pytest.mark.parametrize("template", list(figures.TEMPLATES))
def test_png_export_has_exact_physical_size_and_passes_acs(samples, template):
    fmt = {"template": template, "width_mm": 82.55, "height_mm": 70.0, "dpi": 300}
    data, mime, checks = figures.export(samples, fmt, "png")
    im = Image.open(io.BytesIO(data))
    assert mime == "image/png" and im.mode == "RGB"
    assert abs(im.size[0] - round(82.55 / 25.4 * 300)) <= 1 and abs(im.size[1] - round(70 / 25.4 * 300)) <= 1
    status = {c["rule"]: c["status"] for c in checks}
    assert status["column_width"] == "PASS" and status["checklist_width"] == "PASS"
    assert status["live_text_size"] == "PASS" and status["effective_dpi"] == "PASS"


def test_tiff_is_rgb_lzw_600_dpi(samples):
    data, mime, _ = figures.export(samples, {"template": "F2", "height_mm": 100}, "tiff")
    im = Image.open(io.BytesIO(data))
    assert mime == "image/tiff" and im.mode == "RGB" and im.info["compression"] == "tiff_lzw"
    assert round(im.info["dpi"][0]) == 600


def test_vector_exports_keep_text_and_size(samples):
    svg, _, _ = figures.export(samples, {"template": "F1"}, "svg")
    text = svg.decode("utf-8")
    assert 'width="234' in text  # 82.55 mm = 234.0 pt
    assert "tan δ" in text  # svg.fonttype none: text stays editable
    pdf, _, _ = figures.export(samples, {"template": "F1"}, "pdf")
    assert pdf.startswith(b"%PDF") and b"/FontFile2" in pdf  # TrueType fonts embedded (fonttype 42)


def test_small_fonts_and_thin_lines_fail_preflight_but_still_export(samples):
    data, _, checks = figures.export(samples, {"template": "F1", "font_pt": 4, "line_width_pt": 0.3,
                                               "axis_line_width_pt": 0.3}, "png")
    status = {c["rule"]: c["status"] for c in checks}
    assert status["live_text_size"] == "FAIL" and status["live_line_width"] == "FAIL" and data


def test_double_column_width(samples):
    _, _, checks = figures.export(samples, {"template": "F2", "width_mm": 177.8, "height_mm": 90}, "png")
    assert {c["rule"]: c["status"] for c in checks}["checklist_width"] == "PASS"


def test_format_validation_refuses_unknown_or_bad_settings():
    with pytest.raises(figures.FigureError, match="Unknown format"):
        figures.validate_format({"colour": "#000"})
    with pytest.raises(figures.FigureError):
        figures.validate_format({"y_limits": [10, 1]})
    with pytest.raises(figures.FigureError):
        figures.validate_format({"y_scale": "log", "y_limits": [0, 10]})
    f = figures.validate_format({"modulus_unit": "GPa", "colors": {"S0": "#123456"}})
    assert f["modulus_unit"] == "GPa" and f["font_pt"] == 8.0


def test_advanced_settings_are_applied(samples):
    fig, f = figures.render(samples, {"template": "F1", "font_pt": 9, "y_scale": "linear", "x_limits": [50, 150],
                                      "y2_limits": [0, 1.2], "x_label": "T (°C)", "legend_show": False})
    ax = fig.axes[0]
    assert ax.get_yscale() == "linear" and tuple(ax.get_xlim()) == (50, 150)
    assert ax.get_xlabel() == "T (°C)" and ax.get_legend() is None
    assert tuple(fig.axes[1].get_ylim()) == (0, 1.2)
    import matplotlib.pyplot as plt
    plt.close(fig)


def test_plotted_data_csv_matches_display_units(samples):
    text = figures.plotted_data_csv(samples, {"modulus_unit": "MPa"})
    lines = text.splitlines()
    assert lines[0].startswith("sample_id,label,source_row_id,temperature_c,storage_MPa")
    first = lines[1].split(",")
    assert first[2] == "r0" and float(first[4]) == pytest.approx(samples[0]["trace"]["storage_pa"][0] / 1e6)


def test_summary_groups_only_when_requested(samples):
    rows, groups = figures.summary_table(samples)
    assert [r["t_alpha"]["value"] for r in rows] == [105.0, 110.0] and groups == []
    rows, groups = figures.summary_table(samples, [{"name": "All", "members": ["S0", "S1"]}])
    assert groups[0]["t_alpha"]["mean"] == 107.5 and groups[0]["t_alpha"]["n"] == 2
