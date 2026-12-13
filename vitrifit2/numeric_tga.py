"""CL-04 observations, CL-14/18 tangents and DTG, CL-27 steps on WB-02 rows."""
from fractions import Fraction

from . import tga_maxdtg_onset as mx, tga_onset_core as core
from .numeric_thermal import _positive
from .observed_crossings import _observed
from .tga_mass_loss_steps import tga_mass_loss_steps
from .tga_workspace import analysis_plot

LABELS = {"mass":"Mass & thresholds", "steps":"Mass-loss steps", "dtg":"Calculated DTG",
          "maxdtg":"DTG tangent", "tangent":"Two-line onset", "supplied":"Supplied DTG"}


def _reference(out, y, unit):
    cfg, rows = out["config"], out["rows"]
    refrow = cfg.get("reference_row")
    if refrow is not None:
        if unit != "mg" or "mass" in cfg or type(refrow) is not int or refrow not in rows:
            raise ValueError("A reference row must be an absolute mass in this selection. Never rebase percentages.")
        ref = y[refrow-rows[0]]
        if ref <= 0:
            raise ValueError("Choose a positive reference mass")
        evidence = {"workbook_row":refrow,"converted":float(ref),"to":"mg"}
    elif "mass" in cfg:
        evidence = _positive(cfg["mass"],"Sample mass")
        ref = Fraction(str(evidence["value"]))*Fraction(str(evidence["factor"]))
    elif unit=="%" or cfg["method"] in ("mass","steps"):
        raise ValueError("Declare the mass defining 100%. Relative mass is never renormalized.")
    else:
        return None
    out["conditions"]["reference_mass"] = evidence
    return ref


def _local(pair, start):
    if not isinstance(pair,list) or len(pair)!=2 or any(type(i) is not int for i in pair):
        raise ValueError("Select both window boundaries")
    return [r-start for r in pair]


def _thresholds(out, t, y, unit, ref, line, metric):
    cfg, rows = out["config"], out["rows"]
    thresholds = cfg.get("thresholds",[])
    if (len(thresholds)>10 or len(set(thresholds))!=len(thresholds)
            or any(type(n) not in (int,float) or not 0<n<100 for n in thresholds)):
        raise ValueError("Use distinct loss thresholds strictly between 0 and 100%")
    basis = ref if unit=="mg" else Fraction(100)
    picked = cfg.get("picked_row")
    if picked is not None:
        if type(picked) is not int or picked not in rows:
            raise ValueError("Click an observation inside the selected window")
        i = picked-rows[0]
        metric("Remaining",100*y[i]/basis,"%")
        metric("At temperature",t[i],"°C")
        metric("Mass at point",ref*y[i]/basis,"mg")
        line("Selected point",[t[i]],[y[i]],unit,"marker",[picked])
    metric("Residual mass",100*y[-1]/basis,"%")
    metric("Final temperature",t[-1],"°C")
    metric("Final mass",ref*y[-1]/basis,"mg")
    line("Residue",[t[-1]],[y[-1]],unit,"marker",[rows[-1]])
    out["thresholds"] = []
    for loss in thresholds:
        title = f"T{loss:g}%"
        target = basis*(100-Fraction(str(loss)))/100
        # The existing crossing helper checks the bracket, contiguity and rebound.
        # Its fraction argument is relative to the first *supplied* observation.
        # Pass target/y[0] so the threshold is always on the declared reference.
        event = {"loss_percent":loss,"target":float(target),"unit":unit}
        if y[0] <= target:
            result = {"status":"already at or below threshold at start"}
        else:
            result = _observed(rows,t,y,target/y[0])
        if result["status"]=="observed_interpolation":
            pair = result["bracket_raw_indices"]
            pos = result["crossing_time_s"]
            exact = y[pair[1]-rows[0]] == target
            event.update(status="on row" if exact else "interpolated",bracket=pair,temperature_c=float(pos))
            metric(title+" · "+event["status"],pos,"°C")
            line(title,[pos],[target],unit,"marker",[pair[1]] if exact else [])
        else:
            event["status"] = result["status"]
            out["warnings"].append(title+" · "+event["status"].replace("_"," "))
        out["thresholds"].append(event)
    out["definition"] = ("Mass remaining is relative to the declared 100%. Residue is the last selected observation "
                         "under the stated atmosphere. Tx is x% loss, linearly interpolated in temperature only "
                         "for an unambiguous in-window crossing (CL-04).")


def _steps(out,t,y,unit,ref,gas,line,metric):
    cfg, rows = out["config"], out["rows"]
    wins = [_local(w,rows[0]) for w in cfg.get("windows",[[rows[0],rows[-1]]])]
    result = tga_mass_loss_steps(t,y,gas,windows=wins,reference_mass_mg=ref,
                                 temperature_unit="C",mass_unit="mg" if unit=="mg" else "percent")
    if not result["valid"]:
        raise ValueError(result["reason"])
    out["construction"] = core.to_jsonable(result)
    for i,step in enumerate(result["steps"],1):
        a,b = step["rows"]
        label = f"Step {i}"
        metric(label+" loss",step["loss_mg"],"mg")
        metric(label+" / reference",step["loss_percent_of_reference"],"%")
        if unit=="%":
            metric(label+" change",y[a]-y[b],"pp")
        line(label,[t[a],t[b]],[y[a],y[b]],unit,"marker",[rows[a],rows[b]])
    metric("Sum / reference",result["summary"]["sum_of_window_losses_percent"],"%")
    out["warnings"].extend(result["warnings"])
    out["definition"] = ("Observed start minus end in each ordered interval. A negative loss is a gain. "
                         "Percentages use the declared mass. pp denotes a difference in percentage points.")


def _derivative(out,t,y,vals,unit,common,gas,line,metric):
    cfg, rows = out["config"], out["rows"]
    method = cfg["method"]
    mode = cfg.get("derivative")
    tol = cfg.get("tolerance")
    if method != "tangent" and (type(tol) not in (int,float) or not 0<=tol<1):
        raise ValueError("Set the peak tie tolerance between 0 inclusive and 1 exclusive")
    out["conditions"].update(smoothing="none", tie_relative_tolerance=tol)
    if method=="supplied" or (method=="dtg" and mode=="time"):
        if method=="supplied":
            if mode not in ("signed","loss_positive"):
                raise ValueError("Declare whether supplied DTG is signed dm/dx or positive loss")
            raw = vals["dtg"]
            rate_unit = out["conversions"]["dtg"]["to"]
            if not rate_unit.startswith(unit+"/"):
                raise ValueError("Supplied DTG must use the same mass basis as the chosen mass column")
            signed = [(i,v if mode=="signed" else -v) for i,v in enumerate(raw)]
            peak,minimum = mx.unique_loss_minimum(signed,core.exact_number(tol))
            name = "Supplied DTG · "+("signed" if mode=="signed" else "loss positive")
            coords = list(range(len(t)))
            out["conditions"].update(smoothing="unknown upstream",source="supplied",sign=mode)
        else:
            if "time" not in vals or len(t)<core.MIN_DTG_WINDOW_POINTS:
                raise ValueError("Time-based DTG requires elapsed time and at least five observations")
            peak,minimum,derivatives = mx._dtg_minimum(vals["time"],y,0,len(t)-1,core.exact_number(tol))
            name, rate_unit = "Calculated dm/dt",unit+"/s"
            raw = [v for i,v in derivatives]
            coords = [i for i,v in derivatives]
            out["conditions"].update(source="calculated",differentiation=core.DTG_DEFINITION_ID,axis="time")
        line(name,[t[i] for i in coords],raw,rate_unit,source=[rows[i] for i in coords])
        line("DTG peak",[t[peak]],[raw[coords.index(peak)]],rate_unit,"marker",[rows[peak]])
        line("Mass at peak",[t[peak]],[y[peak]],unit,"marker",[rows[peak]])
        result = dict(valid=True, peak_row=peak, peak_temperature_c=t[peak], dtg_min=minimum,
                      dtg_unit=rate_unit,definition_id=name,derivatives=list(zip(coords,raw)))
    else:
        if method=="dtg":
            if mode!="temperature":
                raise ValueError("Choose a derivative axis")
            result = core.tga_dtg_three_point(t,y,gas,window_rows=(0,len(t)-1),
                                               tie_relative_tolerance=tol,**common)
        else:
            a = _local(cfg.get("a"),rows[0])
            b = _local(cfg.get("b"),rows[0])
            if method=="tangent":
                result = core.tga_onset_two_window(t,y,gas,baseline_rows=a,loss_rows=b,
                            onset_bounds=core.DEFAULT_POLICY_FOR_NEW_ANALYSES,**common)
            else:
                result = mx.tga_onset_at_max_dtg(t,y,gas,baseline_rows=a,dtg_window_rows=b,
                            tie_relative_tolerance=tol,onset_bounds=mx.DEFAULT_POLICY_FOR_NEW_ANALYSES,**common)
        if not result["valid"]:
            raise ValueError(result["reason"])
        rate_unit = unit+"/°C"
        series, warnings = analysis_plot(result,t,y)
        out["warnings"].extend(warnings)
        for s in series:
            role = "marker" if s["mode"]=="markers" else "signal" if s["axis"]=="dtg" else "baseline"
            line(s["name"],s["x"],s["y"],rate_unit if s["axis"]=="dtg" else unit,role,
                 [rows[i] for i in (s["rows"] or [])])
    out["construction"] = core.to_jsonable(result)
    if "onset_temperature_c" in result:
        metric("Extrapolated onset",result["onset_temperature_c"],"°C")
    if "peak_row" in result:
        p = result["peak_row"]
        if cfg.get("picked_row",rows[p])!=rows[p]:
            raise ValueError(f"Maximum loss rate occurs at row {rows[p]}. Check the selected point.")
        out["peak_row"] = rows[p]
        metric("DTG peak",t[p],"°C")
        metric("Maximum loss rate",-result.get("dtg_min",result.get("dtg_at_peak")),rate_unit)
        if "time" in vals:
            metric("Elapsed time",vals["time"][p],"s")
    out["definition"] = {
        "dtg":"Three-point derivative on the selected axis, without smoothing. Unique interior minimum.",
        "tangent":"Intersection of two fitted lines under the conservative CL-21 bounds policy.",
        "maxdtg":"Baseline intersection with the three-point dm/dT tangent at the unique fastest loss. Onset must follow the baseline and precede the peak.",
        "supplied":"Supplied derivative shown with its recorded sign. Maximum loss rate is reported positive. No derivative was recalculated."
    }[method]


def analyze_tga(out, vals, line, metric):
    cfg, rows = out["config"], out["rows"]
    t, y = vals["t"], vals["mass"]
    unit = out["conversions"]["mass"]["to"]
    method = cfg["method"]
    if cfg["direction"]!="heating" or any(a>=b for a,b in zip(t,t[1:])):
        raise ValueError("Select one strictly increasing heating pass without holds or reversals")
    if any(v<0 for v in y):
        raise ValueError("Mass cannot be negative")
    if "time" in vals:
        clock = vals["time"]
        if clock[0]<0 or any(a>=b for a,b in zip(clock,clock[1:])):
            raise ValueError("Elapsed time must be nonnegative and strictly increasing")
    if not isinstance(cfg.get("gas"),str) or not cfg["gas"].strip():
        raise ValueError("Declare one constant atmosphere for this selection")
    extras = {"mass":{"picked_row","thresholds"},"steps":{"windows"},"dtg":{"picked_row","derivative","tolerance"},
              "maxdtg":{"a","b","picked_row","tolerance"},"tangent":{"a","b"},
              "supplied":{"picked_row","derivative","tolerance"}}
    if set(cfg)-{"columns","method","first","last","direction","gas","mass","reference_row"}-extras[method]:
        raise ValueError("Unexpected settings for this TGA method")
    gas = [cfg["gas"].strip()]*len(t)
    ref = _reference(out,y,unit)
    out.update(label=LABELS[method],construction_index_origin=rows[0])
    out["conditions"].update(atmosphere=gas[0],basis="as supplied" if unit=="%" else "absolute")
    line("Mass remaining",t,y,unit,source=rows)
    if ref is not None:
        if method!="steps" and any(v>(100 if unit=="%" else ref) for v in y):
            out["warnings"].append("Mass exceeds the declared reference. No buoyancy correction or renormalization applied.")
    try:
        if method=="mass":
            _thresholds(out,t,y,unit,ref,line,metric)
        elif method=="steps":
            _steps(out,t,y,unit,ref,gas,line,metric)
        else:
            common = dict(temperature_unit="C",mass_unit="percent" if unit=="%" else "mg",
                          percent_reference_mg=ref if unit=="%" else None)
            _derivative(out,t,y,vals,unit,common,gas,line,metric)
    except core._Refusal as exc:
        raise ValueError(exc.reason) from exc
    if ref is not None:
        metric("Reference",ref,"mg")
    out["warnings"].append("Use one declared atmosphere. No chemical mechanism is assigned.")
