"""Additive publication composition for frozen analysis and advanced sessions.

Keep the old single-figure exporter untouched. Reuse its journal dimensions,
Matplotlib conventions, kinetic renderer and shared file serializer. The new
composer uses measured markers (no hidden interpolation across excluded rows).
"""
from __future__ import annotations

import math
from collections import Counter
from threading import RLock

import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import matplotlib.ticker as ticker
import numpy as np

from vitrifit_dma.vendor.kpa_pub_figure import size_inches
from vitrifit_dma.vendor.kpa_journal_preflight import preflight
from can_relax.gui.exporting import MIME_TYPES, figure_bytes
from can_relax.version import VERSION
from can_relax.io.analysis_report import plain
from .snapshot_panel import marked_points, prepare_snapshot, apply_axis, DASHES, MARKERS, _factor
from .mechanical_panel import draw_statistics
from . import generic_panel
from . import figure_annotations, figure_edit, figure_export, figure_layout, figure_shared, figure_text
from .arrhenius_policy import MEAN_POLICY, LEGACY_POLICY
from .material_publication import MATERIAL_KINDS, load_material_source, material_panel
from .kinetic_provenance import publication_report
from .advanced_relaxation import tts_unqualified
from .qualification import label_axes, unqualified_runs
from .publication_export import (_physical_size, _style_axes, _kinetics,
                                 _validated_number, V1_PALETTE, DOUBLE_COLUMN)

KINDS = ("relaxation", "kinetics", "tts", "shift_factors", "spectrum", "reconstruction") + MATERIAL_KINDS
FIT_KINDS = ("relaxation", "kinetics")
MAX_POINTS = 100_000
_RENDER_LOCK = RLock()


def normalize_design(design, *, template=False):
    """Validate structure and freeze explicit rendering defaults."""
    panels = design.get("panels", [])
    columns = design.get("columns", 2)
    if (not isinstance(panels, list) or not 1 <= len(panels) <= 6
            or type(columns) is not int or not 1 <= columns <= min(3, len(panels))):
        raise ValueError("Choose 1–6 panels and 1–3 columns (no more columns than panels)")
    rows = math.ceil(len(panels)/columns)
    allowed_style = {"pub_preset","pub_w","pub_h","pub_relfont_family",
                     "pub_rel_lbl_sz","pub_rel_num_sz","pub_rel_ms","pub_rel_lw",
                     "pub_rellegfont","pub_colorspace","pub_rel_mirror"}
    style = {
        "pub_preset": DOUBLE_COLUMN, "pub_w":17., "pub_h":14., "pub_relfont_family": "DejaVu Sans",
        "pub_rel_lbl_sz": 9, "pub_rel_num_sz": 8, "pub_rel_ms": 3,
        "pub_rel_lw": 1.2, "pub_rellegfont": 7, "pub_colorspace": "RGB",
        **{k:v for k,v in design.get("style", {}).items() if k in allowed_style},
    }
    snapshots = any(p.get("kind") == "snapshot" for p in panels)
    if snapshots:
        if template:
            raise ValueError("Use a style preset to reuse the appearance of transferred plots without their data")
        if not all(p.get("kind") == "snapshot" for p in panels):
            raise ValueError("Keep frozen plots separate from panels calculated on demand")
        source_style = design.get("style", {})
        style.update(pub_dpi=source_style.get("pub_dpi", 300),
                     pub_transparent=bool(source_style.get("pub_transparent", False)))
        # Records who set the page size. Older designs without it stay unchanged.
        if "pub_size_mode" in source_style:
            if source_style["pub_size_mode"] not in ("auto", "chosen"):
                raise ValueError("Page size must be automatic or chosen")
            style["pub_size_mode"] = source_style["pub_size_mode"]
        if style["pub_dpi"] not in (300, 600, 1200):
            raise ValueError("Choose 300, 600 or 1200 DPI")
        style.update(figure_layout.style_options(source_style))
        if style["pub_relfont_family"] not in figure_text.FAMILIES:
            raise ValueError("Choose a supported font")
        try:
            mpl.font_manager.findfont(mpl.font_manager.FontProperties(family=style["pub_relfont_family"]), fallback_to_default=False)
        except ValueError as exc:
            raise ValueError("Font unavailable on this system. Choose an installed font.") from exc
    else:
        # Optional spacing, panel letters and text mode. Older calculated figures record none of them.
        style.update(figure_layout.style_options(design.get("style", {})))
    if not isinstance(style["pub_relfont_family"], str) or not style["pub_relfont_family"].strip():
        raise ValueError("Choose a valid font family")
    for key, default, low, high in (
        ("pub_rel_lbl_sz",9,4,30), ("pub_rel_num_sz",8,4,30),
        ("pub_rel_ms",3,1,15), ("pub_rel_lw",1.2,.5,6), ("pub_rellegfont",7,4,16)):
        try:
            style[key] = _validated_number(style,key,default,low,high)
        except (TypeError, OverflowError) as exc:
            raise ValueError(f"Invalid publication setting {key}") from exc
    if style["pub_colorspace"] not in ("RGB", "CMYK (for Print/Publication)", "CMYK"):
        raise ValueError("Choose RGB or CMYK output")
    try:
        width, height = _physical_size(style)
    except (TypeError, OverflowError) as exc:
        raise ValueError("Invalid publication dimensions") from exc
    if template:
        # A portable layout carries only bounded settings, never raw arbitrary
        # preset values (even dimensions ignored by fixed-size presets).
        try:
            style["pub_w"] = _validated_number(style,"pub_w",17,1,40)
            style["pub_h"] = _validated_number(style,"pub_h",14,1,40)
        except (TypeError, OverflowError) as exc:
            raise ValueError("Invalid publication dimensions") from exc
        if "pub_rel_mirror" in style:
            style["pub_rel_mirror"]=bool(style["pub_rel_mirror"])
    if width/columns < 5 or height/rows < 4.5:
        raise ValueError("Each panel needs at least 50 × 45 mm; enlarge the figure or reduce panels/columns")
    normalized = []
    for panel in panels:
        kind = panel.get("kind")
        run_ids, session_ids = panel.get("run_ids", []), panel.get("session_ids", [])
        measurement_ids = panel.get("measurement_analysis_ids", [])
        if template:
            # Never copy sample/analysis/temperature-window identities.
            run_ids, session_ids, measurement_ids = [], [], []
        if kind == "snapshot":
            if run_ids or session_ids or measurement_ids or not isinstance(panel.get("snapshot"), dict):
                raise ValueError("Use only the references in the plot snapshot")
            normalized.append({"kind":kind, "snapshot":panel["snapshot"], "legend":bool(panel.get("legend",True)),
                               **figure_edit.legend_place(panel), **figure_edit.panel_title(panel)})
            if panel.get("annotations"):
                axes = panel["snapshot"].get("axes")
                if not isinstance(axes, dict) or not all(isinstance(axes.get(k), dict) and "unit" in axes[k] for k in ("x", "y1")):
                    raise ValueError("Missing plot snapshot")
                normalized[-1]["annotations"] = figure_annotations.normalize(panel["annotations"], axes)
            continue
        if kind not in KINDS:
            raise ValueError("Unknown panel kind")
        ids = run_ids if kind in FIT_KINDS else measurement_ids if kind in MATERIAL_KINDS else session_ids
        unused = (bool(session_ids or measurement_ids) if kind in FIT_KINDS else
                  bool(run_ids or session_ids) if kind in MATERIAL_KINDS else bool(run_ids or measurement_ids))
        limit = 40 if kind in FIT_KINDS else 20 if kind in MATERIAL_KINDS else 6
        if (unused or not isinstance(ids, list) or not (0 if template else 1) <= len(ids) <= limit
                or any(not isinstance(i, str) or not i for i in ids)
                or len(ids) != len(set(ids))):
            raise ValueError(f"{kind}: choose 1–{limit} distinct sources of the correct kind")
        scale = panel.get("xscale", "auto")
        if scale not in ("auto", "linear", "log"):
            raise ValueError("Unknown time-axis scale")
        if kind in MATERIAL_KINDS and scale not in ("auto","linear"):
            raise ValueError("Material panels use measured temperature or strain on a linear X axis")
        if kind in ("kinetics", "shift_factors") and scale != "auto":
            raise ValueError("Kinetics and shift-factor panels use their own linear axes")
        if kind == "spectrum" and scale not in ("auto", "log"):
            raise ValueError("Spectrum panels require log relaxation time")
        modulus = panel.get("modulus", "observed")
        if modulus not in ("observed", "absolute"):
            raise ValueError("Choose observed-reference or absolute modulus")
        policy = panel.get("arrhenius_policy", MEAN_POLICY)
        model = panel.get("kinetic_model", "Arrhenius")
        if model not in ("Arrhenius", "VFT") or policy not in (MEAN_POLICY, LEGACY_POLICY):
            raise ValueError("Unknown kinetic model or Arrhenius policy")
        place = figure_edit.legend_place(panel)
        yscale = panel.get("material_yscale","auto")
        if yscale not in ("auto","linear","log"):
            raise ValueError("Unknown material Y axis scale")
        unit = panel.get("time_unit", "s")
        if unit not in ("s", "min", "h"):
            raise ValueError("Select seconds, minutes or hours")
        normalized.append({"kind": kind, "run_ids": run_ids, "session_ids": session_ids,
                           "time_unit": unit,
                           "measurement_analysis_ids":measurement_ids,"material_yscale":yscale,
                           "xscale": scale, "modulus": modulus,
                           "legend": bool(panel.get("legend", True)), **place,
                           "kinetic_model": model, "arrhenius_policy": policy,
                           "windows": {} if template else panel.get("windows", {})})
        if kind == "kinetics" and not template and panel.get("exploratory_run_ids"):
            normalized[-1]["exploratory_run_ids"] = list(panel["exploratory_run_ids"])
        if not template:
            normalized[-1].update(figure_edit.normalize_look(panel, ids), **figure_edit.panel_title(panel))
            if panel.get("annotations"):
                # Calculated panels state their units when they are drawn. Each annotation brings its own.
                normalized[-1]["annotations"] = figure_annotations.normalize(panel["annotations"], {"x": {"unit": None}, "y1": {"unit": None}})
        if kind == "kinetics" and not template:
            for field in ("comparison_id", "source_figure_id", "source_panel", "kinetic_report"):
                if panel.get(field) is not None:
                    normalized[-1][field] = panel[field]
    return {"schema": "v2-publication-composition-1", "columns": columns, "panels": normalized,
            "style": style}


def _pinned(store, run_id):
    r = store.get_analysis_context(run_id)
    rev = store.get_curve_revision(r["curve_id"],r["revision_id"])
    t = np.asarray(rev["time_s"], dtype=float)[rev["mask"]]
    g = np.asarray(rev["modulus_mpa"], dtype=float)[rev["mask"]]
    if (len(t) < 2 or np.any(np.diff(t) <= 0) or not np.all(np.isfinite(t))
            or not np.all(np.isfinite(g)) or np.any(g <= 0)):
        raise ValueError("Publication source requires positive modulus and increasing retained time")
    return {**r, "analysis": r, "time_s": t, "modulus_mpa": g}


def _sample_labels(sources):
    """Keep identically named materials from different projects distinguishable."""
    identities = {}
    for src in sources:
        identities.setdefault(src["sample_name"],set()).add(src["sample_id"])
    return [s["sample_name"] if len(identities[s["sample_name"]])==1 else
            f"{s['sample_name']} ({s['sample_id'][:6]})" for s in sources]


def _labels(sources, *, temperatures=True):
    """Disambiguate same-temperature replicates without pooling."""
    names = _sample_labels(sources)
    if temperatures:
        names = [f"{n} · {s['temperature_c']:g} °C" for n,s in zip(names,sources)]
    counts = Counter(names)
    seen = Counter()
    result = []
    for n in names:
        seen[n] += 1
        result.append(n if counts[n] == 1 else f"{n} (#{seen[n]})")
    return result


def _series(ax, x, y, label, idx, style, *, line=False, trace=None):
    if trace is not None:
        # Validated snapshot gaps are intentional. Never connect missing values.
        measured = trace["role"] == "measured"
        line, = ax.plot(x, y, color=trace["color"], linestyle=DASHES[trace["dash"]],
                markerfacecolor="none" if measured or trace["role"] == "means" else trace["color"],
                alpha=.68 if measured else 1.,
                marker=MARKERS[trace["marker"]], markersize=float(trace["size"]),
                linewidth=float(trace["width"]), label=label, markevery=marked_points(x, y, trace.get("markEvery")),
                markeredgewidth=float(trace["width"]) if trace["marker"] == "cross" and "sent_sha256" in trace["pin"] else .5)
        if "fill" in trace:
            line.set_markerfacecolor("none" if trace["fill"] == "open" else trace["color"])
        line.curve = idx  # place in the curve list, for clicking on the preview
        return
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if x.ndim != 1 or x.shape != y.shape or not len(x) or not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        raise ValueError("Panel contains invalid measured or model observations")
    color = V1_PALETTE[idx % len(V1_PALETTE)]
    marker = ("o", "s", "^", "D", "v", "P", "X")[idx % 7]
    ax.plot(x,y, "-" if line else marker, color=color, label=label,
            markersize=_validated_number(style,"pub_rel_ms",3,1,15),
            linewidth=_validated_number(style,"pub_rel_lw",1.2,.5,6),
            alpha=.9)


def _time_axis(ax, xs, requested):
    has_zero = any(np.any(np.asarray(x) <= 0) for x in xs)
    if requested == "log" and has_zero:
        raise ValueError("Log time would hide zero-time measurements. Choose Auto or Linear.")
    scale = "linear" if requested == "linear" or has_zero else "log"
    ax.set_xscale(scale)
    ax.xaxis.set_minor_locator(ticker.LogLocator(base=10,subs=(2,3,4,5,6,7,8,9))
                               if scale=="log" else ticker.AutoMinorLocator())


def _advanced_compatibility(kind, sessions):
    reports = [s["report"] for s in sessions]
    if kind in ("tts","shift_factors"):
        if any(s["kind"]!="tts" for s in sessions):
            raise ValueError("TTS and shift factors require saved TTS sessions")
        if any(r.get("schema")!="v2-tts-1" for r in reports):
            raise ValueError("Unsupported saved TTS schema")
        signatures = {(r["settings"]["reference_temperature_c"],r["sources"][0]["tau_definition"],
                       r["sources"][0]["plateau_mode"],r["settings"]["normalization"])
                      for r in reports}
        if len(signatures)!=1:
            raise ValueError("Overlay TTS sessions only with identical reference temperature, tau definition, plateau policy and normalization; use separate panels otherwise")
    else:
        if any(s["kind"]!="spectrum" for s in sessions):
            raise ValueError("Spectrum panels require saved spectrum sessions")
        if any(r.get("schema")!="v2-spectrum-1" for r in reports):
            raise ValueError("Unsupported saved spectrum schema")
        if len(reports)>1:
            if len({r["sources"][0]["temperature_c"] for r in reports})!=1:
                raise ValueError("Overlay spectra at the same measured temperature; use separate panels otherwise")
            if kind=="spectrum":
                base=reports[0]
                if any(r["settings"]!=base["settings"] or not np.array_equal(r["tau_s"],base["tau_s"])
                       for r in reports[1:]):
                    raise ValueError("Discrete weights require identical tau grid, alpha, solver and tail policy; use separate panels otherwise")
    return reports


def _prepare(store, design):
    """Resolve only selected sources once, bound artist count before rendering."""
    run_cache, session_cache, measurement_cache, unit_cache = {}, {}, {}, {}
    prepared, provenance = [], []
    points = 0
    for i,panel in enumerate(design["panels"]):
        kind=panel["kind"]
        if kind == "snapshot":
            data, metadata, size = prepare_snapshot(panel["snapshot"], i, MAX_POINTS-points)
            points += size
            if store is not None:
                from .unit_evidence import figure_notices
                generic = panel["snapshot"]["kind"] == generic_panel.KIND
                curves = [item["trace"] for item in data["items"]] if generic else [t for t, *_ in data]
                metadata["unit_evidence"], notices = figure_notices(store, curves, unit_cache)
                metadata["disclosures"] += notices[:4] + ([f"{len(notices)-4} more source(s) without a verified "
                                                            "frequency unit."] if len(notices) > 4 else [])
            provenance.append(metadata)
            prepared.append(data)
        elif kind in FIT_KINDS:
            runs=[]
            for rid in panel["run_ids"]:
                if rid not in run_cache:
                    run_cache[rid]=_pinned(store,rid)
                runs.append(run_cache[rid])
            if len({r["curve_id"] for r in runs})!=len(runs):
                raise ValueError("Select one saved fit per measured curve in a panel")
            points+=sum(len(r["time_s"]) if kind=="relaxation" else 1 for r in runs)
            sources=[{k:r[k] for k in ("id","curve_id","revision_id","sample_id","sample_name","project_name",
                      "temperature_c","source_curve_id","original_filename","model","tau_definition")} for r in runs]
            provenance.append({"panel":chr(97+i),"kind":kind,"sources":sources,
                               "run_ids":panel["run_ids"],"session_ids":[]})
            if kind == "kinetics":
                panel["kinetic_report"] = publication_report(store, runs, panel)
                for field in ("source_figure_id", "source_panel"):
                    panel.pop(field, None)
                provenance[-1]["comparison_id"] = panel.get("comparison_id")
            prepared.append(runs)
        elif kind in MATERIAL_KINDS:
            selected=[]
            for aid in panel["measurement_analysis_ids"]:
                if aid not in measurement_cache:
                    measurement_cache[aid]=load_material_source(store,aid)
                selected.append(measurement_cache[aid])
            data=material_panel(kind,selected,panel["material_yscale"])
            points+=sum(len(x) for x in data["xs"])
            provenance.append({"panel":chr(97+i),"kind":kind,
                "sources":[{k:v for k,v in src.items() if k!="results"} for src in selected],
                "run_ids":[],"session_ids":[],"measurement_analysis_ids":panel["measurement_analysis_ids"],
                "conversions":data["conversions"],"limitations":data["limitations"]})
            prepared.append((selected,data))
        else:
            sessions=[]
            for sid in panel["session_ids"]:
                if sid not in session_cache:
                    session_cache[sid]=store.get_advanced_relaxation(sid)
                sessions.append(session_cache[sid])
            reports=_advanced_compatibility(kind,sessions)
            for r in reports:
                if kind=="tts":
                    points+=sum(len(c["time_s"]) for c in r["curves"])
                elif kind=="shift_factors":
                    points+=len(r["curves"])
                elif kind=="spectrum":
                    points+=len(r["tau_s"])
                else:
                    points+=2*len(r["time_s"])
            sources=[s for r in reports for s in r["sources"]]
            provenance.append({"panel":chr(97+i),"kind":kind,"sources":sources,
                               "run_ids":[s["run_id"] for s in sources],"session_ids":panel["session_ids"],
                               "limitations":list(dict.fromkeys(v for r in reports for v in r["limitations"]))})
            prepared.append(sessions)
        if points>MAX_POINTS:
            raise ValueError(f"Composition exceeds {MAX_POINTS:,} plotted observations; use fewer sources/panels")
    return prepared, provenance


def _draw(ax,panel,sources,style):
    kind=panel["kind"]
    if kind == "snapshot":
        axes = panel["snapshot"]["axes"]
        kinetics = panel["snapshot"].get("kinetics")
        if kinetics and unqualified_runs(kinetics["report"]):
            label_axes(ax)
        right = None
        if panel["snapshot"]["kind"] == generic_panel.KIND:
            return generic_panel.draw(ax, panel["snapshot"], sources, style, style["panel_letter"], _series, _style_axes)
        if panel["snapshot"]["kind"] == "Statistics":
            draw_statistics(ax, panel["snapshot"], sources, _factor, style)
            apply_axis(ax, "y", axes["y1"])
            ax.set_xlabel(axes["x"]["title"], parse_math=False)
            return None
        if any(t["axis"] == "y2" for t, _, _ in sources):
            right = ax.twinx()
            props = _style_axes(right, style, "relaxation")
            right.patch.set_visible(False)
            right.tick_params(axis="y", which="both", left=False, right=True)
            ax.tick_params(axis="y", which="both", right=False)
        places = {id(t): i for i, t in enumerate(panel["snapshot"]["traces"])}
        for i, (trace, x, y) in enumerate(sources):
            i = places.get(id(trace), i)
            target = ax if trace["axis"] == "y1" else right
            _series(target, x, y, trace["label"] if trace.get("inLegend", True) else "_nolegend_", i, style, trace=trace)
        apply_axis(ax, "x", axes["x"])
        if any(t["axis"] == "y1" for t, _, _ in sources):
            apply_axis(ax, "y", axes["y1"])
        else:
            ax.yaxis.set_visible(False)
        if right is not None:
            apply_axis(right, "y", axes["y2"])
            right.yaxis.label.set_fontproperties(mpl.font_manager.FontProperties(**props))
        return None
    if kind in MATERIAL_KINDS:
        selected,data=sources
        names=_labels(selected,temperatures=False)
        names=[f"{name} · {src['window']['direction']}" if "workspace_analysis_id" in src else name
               for name,src in zip(names,selected)]
        for i,(x,y,label) in enumerate(zip(data["xs"],data["ys"],names)):
            _series(ax,x,y,label,i,style)
        ax.set_xlabel(data["xlabel"]); ax.set_ylabel(data["ylabel"])
        ax.set_yscale(data["yscale"])
        ax.yaxis.set_minor_locator(ticker.LogLocator(base=10,subs=(2,3,4,5,6,7,8,9))
                                   if data["yscale"]=="log" else ticker.AutoMinorLocator())
        return None
    if kind=="kinetics":
        # Use the same authoritative renderer and exact policy. No new fit method.
        display_sources = [{**s,"sample_name":name} for s,name in zip(sources,_sample_labels(sources))]
        result = _kinetics(ax,display_sources,style,panel["kinetic_model"],panel["windows"],panel["arrhenius_policy"],
                           report=panel["kinetic_report"])
        label = panel["kinetic_model"]
        if label=="Arrhenius":
            label += " · mean ln(τ) per T" if panel["arrhenius_policy"]==MEAN_POLICY else " · all observations"
        ax.set_title(label,fontsize=_validated_number(style,"pub_rel_num_sz",8,4,30),loc="right")
        return result
    unit = panel["time_unit"]
    factor = {"s": 1, "min": 60, "h": 3600}[unit]
    if kind=="relaxation":
        xs=[]
        for i,(r,label) in enumerate(zip(sources,_labels(sources))):
            t,g=r["time_s"]/factor,r["modulus_mpa"]
            y=g/g[0] if panel["modulus"]=="observed" else g
            xs.append(t)
            _series(ax,t,y,label,i,style)
        _time_axis(ax,xs,panel["xscale"])
        ax.set_xlabel(f"Elapsed time ({unit})")
        ax.set_ylabel(r"$G(t)/G_{\mathrm{ref}}$" if panel["modulus"]=="observed" else "Modulus (MPa)")
    elif kind in ("tts","shift_factors"):
        reports=[s["report"] for s in sources]
        if any(tts_unqualified(r) for r in reports):
            label_axes(ax, "lower left")
        xs=[]
        i=0
        names=_labels([item for r in reports for item in r["sources"]])
        group_names=_labels([r["sources"][0] for r in reports],temperatures=False)
        for s,r,group_name in zip(sources,reports,group_names):
            if kind=="tts":
                for c in r["curves"]:
                    x=np.asarray(c["shifted_time_s"])/factor; xs.append(x)
                    _series(ax,x,c["modulus"],names[i],i,style)
                    i+=1
            else:
                _series(ax,[c["temperature_c"] for c in r["curves"]],
                        [c["log10_shift_factor"] for c in r["curves"]],
                        group_name,i,style)
                i+=1
        ref=reports[0]["settings"]["reference_temperature_c"]
        if kind=="tts":
            _time_axis(ax,xs,panel["xscale"])
            ax.set_xlabel(rf"Reduced time, $t/a_T$ ({unit})")
            ax.set_ylabel(r"$G(t)/G_{\mathrm{ref}}$" if reports[0]["settings"]["normalization"]=="observed" else "Modulus (MPa)")
        else:
            ax.set_xlabel("Temperature (°C)")
            ax.set_ylabel(r"$\log_{10}(a_T)$")
        # Explicit reference and candidate qualifier survive exports without a legend.
        ax.set_title(f"{'TTS candidate' if kind=='tts' else 'Fit-derived shifts'} · {ref:g} °C ref.",
                     fontsize=_validated_number(style,"pub_rel_num_sz",8,4,30),loc="right")
    else:
        xs=[]
        names=_labels([s["report"]["sources"][0] for s in sources])
        outside=False
        for i,(s,label) in enumerate(zip(sources,names)):
            r=s["report"]
            if kind=="spectrum":
                t=np.asarray(r["tau_s"])/factor; w=np.asarray(r["modal_weights_mpa"])
                inside=np.asarray(r["within_observed_time_window"],dtype=bool)
                if np.any(inside):
                    _series(ax,t[inside],w[inside],label,i,style)
                if np.any(~inside):
                    ax.plot(t[~inside],w[~inside],"x",color=V1_PALETTE[i%len(V1_PALETTE)],
                            markersize=_validated_number(style,"pub_rel_ms",3,1,15),
                            label="_nolegend_")
                    outside=True
                xs.append(t)
                ax.set_xlabel(rf"Relaxation time, $\tau$ ({unit})")
                ax.set_ylabel("Discrete modal weight (MPa)")
            else:
                t=np.asarray(r["time_s"])/factor;xs.append(t)
                _series(ax,t,r["observed_mpa"],label+" (measured)",i,style)
                cfg=r["settings"]
                solver_note = ", NNLS" if cfg.get("solver") == "scipy_nnls_augmented_v1" else ""
                recon_label=f"{label} (α={cfg['alpha']:g}, n={cfg['modes']}, tail {'on' if cfg['subtract_tail'] else 'off'}{solver_note})"
                # A marker-only reconstruction respects retained gaps.
                ax.plot(t,r["reconstructed_mpa"],"+",color=V1_PALETTE[i%len(V1_PALETTE)],
                        label=recon_label,markersize=_validated_number(style,"pub_rel_ms",3,1,15))
                ax.set_xlabel(f"Elapsed time ({unit})")
                ax.set_ylabel("Modulus (MPa)")
        _time_axis(ax,xs,panel["xscale"])
        if kind=="reconstruction":
            ax.set_title("Spectrum reconstruction",fontsize=_validated_number(style,"pub_rel_num_sz",8,4,30),loc="right")
        if kind=="spectrum":
            if outside:
                ax.plot([],[],"x",color="#777777",label="Outside time window",
                        markersize=_validated_number(style,"pub_rel_ms",3,1,15))
            settings=sources[0]["report"]["settings"]
            ax.set_title(f"α={settings['alpha']:g} · {settings['modes']} bins",
                         fontsize=_validated_number(style,"pub_rel_num_sz",8,4,30),loc="right")
    return None


def render_composition(store, design, fmt="png", dpi=300, *, preview=False, preview_checks=None, studio=None):
    """Return serialized artwork plus manifest; no saved data are mutated."""
    requested, design = design, normalize_design(design)
    if fmt not in MIME_TYPES or type(dpi) is not int or dpi not in (300,600,1200):
        raise ValueError("Choose a supported figure format and 300, 600 or 1200 DPI")
    panels, provenance=_prepare(store,design)
    style=design["style"]
    width,height=_physical_size(style)
    if (preview or style["pub_colorspace"].startswith("CMYK") or fmt not in ("pdf","svg")) and width/2.54*height/2.54*dpi*dpi>40_000_000:
        raise ValueError("Export exceeds 40 megapixels. Reduce figure dimensions or DPI.")
    frozen = design["panels"][0]["kind"] == "snapshot"
    relaxation = any(p["kind"] in ("relaxation", "kinetics", "tts", "shift_factors", "spectrum", "reconstruction")
                     or p.get("snapshot", {}).get("kind") in ("relaxation", "Arrhenius", "VFT")
                     for p in design["panels"])
    dimensions = size_inches(width*10, height*10) if relaxation else (width/2.54, height/2.54)
    transparent = style.get("pub_transparent", False)
    if transparent and (fmt not in ("svg","png","pdf") or style["pub_colorspace"] != "RGB"):
        raise ValueError("Choose RGB PNG, SVG or PDF for transparent output")
    columns=design["columns"]; rows=math.ceil(len(panels)/columns)
    scientific = style.get("pub_text_mode") == "scientific"
    with _RENDER_LOCK, mpl.rc_context({**figure_text.settings(style["pub_relfont_family"], scientific),
            "svg.fonttype":"path" if style.get("pub_svg_outlines") else "none","pdf.fonttype":42, "savefig.transparent":transparent,
            "text.usetex":False, **({"path.simplify":False} if style.get("pub_all_vertices") and not preview else {})}):
        fig=Figure(figsize=dimensions,facecolor="white",layout="constrained")
        FigureCanvasAgg(fig)
        rheology = frozen and any(t["role"] == "rheology" for panel in design["panels"]
                                  for t in panel["snapshot"]["traces"])
        if rheology:
            from vitrifit_dma.vendor import kpa_pub_figure
            fig.set_size_inches(*kpa_pub_figure.size_inches(width * 10, height * 10))
        axes=fig.subplots(rows,columns,squeeze=False).ravel()
        figure_layout.space(fig, style, columns, rows)
        shared = []  # entries of a legend for the whole figure
        twins, info = [], []  # info: unit, scale and title of the axes of each panel
        for i,(panel,src,ax) in enumerate(zip(design["panels"],panels,axes)):
            ps={**style,"pub_relleg":panel["legend"],"pub_kinleg":False,
                "pub_kinfont_family":style["pub_relfont_family"],
                "pub_kin_lbl_sz":style["pub_rel_lbl_sz"],"pub_kin_num_sz":style["pub_rel_num_sz"],
                "pub_kin_ms":style["pub_rel_ms"],"pub_kin_lw":style["pub_rel_lw"],
                "pub_kinlegfont":style["pub_rellegfont"],"pl_1":"","pl_2":""}
            # Clear inherited v1 custom axis limits for new independent panels.
            ps["pub_kin_cust_lims"]=False
            ps.update(panel_mm=width*10/columns, panel_letter=chr(97+i))
            labels=_style_axes(ax,ps,"kinetics" if panel["kind"]=="kinetics" else "relaxation")
            before = len(fig.axes)
            eligibility=_draw(ax,panel,src,ps)
            # Additional Y axes by name. Only plots of workbook columns have more than one.
            generic = frozen and panel["snapshot"]["kind"] == generic_panel.KIND
            twin = eligibility if generic else {"y2": fig.axes[-1]} if len(fig.axes)>before else {}
            if generic:
                eligibility = None
            twins.append(twin)
            if eligibility is not None:
                provenance[i]["eligibility"]=eligibility
            if frozen:
                axes_info = panel["snapshot"]["axes"]
                typed = {}
            else:
                axes_info = figure_edit.calculated_axes(panel, src, ax)
                typed, look_notes = figure_edit.apply_look(ax, panel, axes_info)
                own_ids = panel["run_ids"] or panel["measurement_analysis_ids"] or panel["session_ids"]
                look_notes = figure_edit.unused_look(requested["panels"][i], own_ids) + look_notes
                if look_notes:
                    provenance[i].setdefault("disclosures", []).extend(look_notes)
            info.append(axes_info)
            if panel["legend"]:
                handles, names = ax.get_legend_handles_labels()
                for other in twin.values():
                    extra, extra_names = other.get_legend_handles_labels()
                    handles.extend(extra)
                    names.extend(extra_names)
                if generic:
                    handles, names = generic_panel.legend_order(handles, names)
                if panel["kind"]=="kinetics":
                    names=[n.replace("\nMean ln(τ) per T","").replace("\nAll observations (legacy)","") for n in names]
                if "pub_shared_legend" in style:
                    shared.extend({"name": typed.get(id(h), n), "handle": h, "panel": chr(97+i), "typed": frozen or id(h) in typed}
                                  for h, n in zip(handles, names))
                elif handles:
                    legend = ax.legend(handles,names,fontsize=style["pub_rellegfont"],frameon=False,
                                       handletextpad=.4,columnspacing=.6,**figure_edit.legend_options(panel))
                    if frozen:
                        for label in legend.get_texts():
                            label.set_parse_math(False)
                    else:
                        figure_edit.label_legend(legend, handles, typed, scientific)
            if not frozen or len(panels)>1:
                ax.set_title(figure_layout.panel_letter(style,i),loc="left",
                             fontweight="bold" if style.get("pub_panel_bold",True) else "normal",
                             fontsize=style.get("pub_panel_sz") or _validated_number(style,"pub_rel_lbl_sz",9,4,30))
            figure_shared.panel_title(ax, panel, style)
            ax.xaxis.label.set_fontproperties(mpl.font_manager.FontProperties(**labels))
            ax.yaxis.label.set_fontproperties(mpl.font_manager.FontProperties(**labels))
            figure_layout.finish(ax, twin, style, frozen)
            figure_shared.ticks(ax, twin, style, generic_panel.category_axis(panel.get("snapshot", {})))
            if frozen or panel.get("annotations"):
                outside = figure_annotations.draw(ax, twin, panel, axes_info, _factor, scientific, chr(97+i))
                if frozen or outside:
                    provenance[i].setdefault("disclosures", []).extend(outside)
                if panel.get("annotations"):
                    provenance[i]["annotations"] = panel["annotations"]
        for ax in axes[len(panels):]:
            ax.set_visible(False)
        # The artwork leaves the app without its notices, so a frequency scale the source contradicts or cannot
        # establish is marked on it.
        from .unit_evidence import AMBIGUOUS, FREQUENCY_UNITS
        doubted, scale = [], False
        for p in provenance:
            for e in p.get("unit_evidence", []):
                if e["status"] == "contradictory" and e["original_header"]:
                    doubted.append(f"({p['panel']}) '{e['original_header'][:30]}'")
                elif AMBIGUOUS in e["message"]:
                    doubted.append(f"({p['panel']}) several possible columns")
                else:
                    continue
                scale = scale or e["unit"] in FREQUENCY_UNITS
        foot = 0.
        if doubted:
            note = fig.supxlabel(("Frequency scale" if scale else "Source unit") + " not verified. Source header: "
                          + ", ".join(list(dict.fromkeys(doubted))[:2]), fontsize=6, wrap=True)
            note.set_parse_math(False)
            foot = figure_shared.reserve_note(fig, note, style)
        common = figure_shared.draw_legend(fig, shared, style, foot) if shared else None
        placed = [(i, (ax, twin, axes_info)) for i, (ax, twin, axes_info, panel) in enumerate(zip(axes, twins, info, design["panels"]))
                  if frozen and panel["snapshot"]["kind"] == generic_panel.KIND]
        generic_panel.separate(fig, [p for _, p in placed])
        figure_shared.exact_plot_areas(fig, list(zip(axes, twins)), style)
        if rheology:
            from .rheology_snapshot import publication_advisory
            advisory = publication_advisory(fig, width)
        else:
            fig.canvas.draw()
        text_notes = figure_layout.glyphs(fig, style, final=not preview)
        for i, parts in placed:
            if design["panels"][i]["legend_position"] == "best":
                generic_panel.free_legend(fig, *parts[:2])
        renderer=fig.canvas.get_renderer()
        for i, parts in placed:
            provenance[i]["disclosures"].extend(generic_panel.collisions(fig, *parts))
            for other in parts[1].values():
                reach = other.get_tightbbox(renderer)
                if reach.x0 < -1 or reach.x1 > fig.bbox.width+1:
                    raise ValueError("The Y axes do not fit on the page. Enlarge the figure, reduce the font or the distance of an axis.")
        # Reject collapsed or clipped layout instead of exporting unreadable art.
        for ax,panel in zip(axes[:len(panels)],design["panels"]):
            box=ax.get_window_extent(renderer)
            tight=ax.get_tightbbox(renderer)
            legend=ax.get_legend()
            if legend is not None:
                legend_box=legend.get_window_extent(renderer)
                if (legend_box.width>box.width+1
                        or (panel["legend_position"] not in ("below", "custom") and legend_box.height>box.height)
                        or (panel["legend_position"]=="below" and legend_box.overlaps(ax.xaxis.label.get_window_extent(renderer)))):
                    raise ValueError("Panel legend does not fit. Reduce legend font, enlarge figure, reposition/hide legend or split sources into separate panels.")
            if (box.width<fig.dpi*.65 or box.height<fig.dpi*.55 or tight.x0 < -1
                    or tight.y0 < -1 or tight.x1 > fig.bbox.width+1 or tight.y1 > fig.bbox.height+1):
                raise ValueError("Panel layout is too crowded. Enlarge figure, reduce font/legend or use fewer panels.")
            if common is not None and common.get_window_extent(renderer).overlaps(tight):
                raise ValueError("The shared legend does not fit. Enlarge the figure, reduce the legend font or place it elsewhere.")
        fig.set_layout_engine(None)
        if scientific:
            figure_text.refuse_dummies(figure_layout.drawn_texts(fig))
        if text_notes:
            provenance[0].setdefault("disclosures", []).extend(text_notes)
        if studio is not None:
            studio.update(geometry=figure_layout.geometry(fig, axes, twins, design["panels"], info),
                          checks=figure_layout.preflight(fig, design, info, width*10, height*10, text_notes)
                                 + figure_export.export_checks(fig, list(zip(axes, twins)), design))
        if relaxation and preview and preview_checks is not None:
            # One illustrative manuscript profile, separate from the design.
            # Only inspect the live figure. The preview raster has screen DPI.
            column = "single" if width <= 8.5 else "double"
            preview_checks.update(column=column, checks=preflight(
                fig, "acs-ami", column, stage="manuscript"))
        if frozen and not preview and fmt in ("png", "tiff", "jpg", "jpeg"):
            # Round physical dimensions to the nearest pixel instead of truncating.
            pixels = np.rint(fig.get_size_inches()*dpi)
            fig.set_size_inches(np.nextafter(pixels/dpi, np.inf))
        content=figure_bytes(fig,fmt,dpi=200 if studio is not None else 110 if frozen and preview else dpi,colorspace="RGB" if preview else style["pub_colorspace"])
        if scientific and fmt == "svg" and not preview:
            content = figure_export.readable_text(content)
        # Detach twins before clearing shared logarithmic axes. Otherwise Matplotlib
        # tries to reset one side of the still-linked X axis to a zero lower limit.
        if frozen:
            for twin in fig.axes[len(axes):]:
                twin.remove()
        fig.clear()
    manifest=plain({"schema":"v2-publication-composition-provenance-1",
                    "software_version":VERSION,"matplotlib_version":mpl.__version__,
                    "panels":provenance,"run_ids":sorted({r for p in provenance for r in p["run_ids"]}),
                    "session_ids":sorted({s for p in provenance for s in p["session_ids"]}),
                    "measurement_analysis_ids":sorted({a for p in provenance for a in p.get("measurement_analysis_ids",[])})})
    if rheology:
        manifest["publication_preflight"] = advisory
    return content,MIME_TYPES[fmt],design,manifest
