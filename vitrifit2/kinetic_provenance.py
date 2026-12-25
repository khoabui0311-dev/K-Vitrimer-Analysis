"""Bind a publication panel to a specific server-side kinetic result."""
from .arrhenius_policy import MEAN_POLICY
from .comparison import compare_records
from .kinetic_rules import with_settings
from .qualification import choice_differs, figure_choice


def check_report(report, run_ids, spec):
    """Reject mismatched selections instead of silently fitting a different line."""
    model = spec.get("kinetic_model", "Arrhenius")
    if not isinstance(report, dict) or report.get("mode") != "kinetics":
        raise ValueError("No pinned regression. Calculate and save a kinetic comparison first.")
    eligibility = report["eligibility"]
    selected = eligibility["included_run_ids"] + [r["run_id"] for r in eligibility["excluded"]]
    if (sorted(run_ids) != sorted(selected) or report["kinetic_model"] != model
            or report["windows_c"] != (spec.get("windows") or {})
            or (model == "Arrhenius" and report["arrhenius_policy"] != spec.get("arrhenius_policy", MEAN_POLICY))):
        raise ValueError("Publication selection, model, policy or windows differ from the pinned regression")
    if choice_differs(report, spec.get("exploratory_run_ids")):
        raise ValueError("The choice of unqualified fits differs from the pinned regression")
    return report


def saved_report(store, run_ids, spec):
    """Resolve references supplied by the editor. Never accept numerical results from a client."""
    if spec.get("comparison_id"):
        session = store.get_comparison(spec["comparison_id"])
        settings = session["settings"]
        if session["mode"] != "kinetics" or session["run_ids"] != run_ids:
            raise ValueError("Select the original runs of the pinned regression")
        report = settings.get("project_report", settings.get("workbook_report"))
    elif spec.get("source_figure_id"):
        key = spec["source_figure_id"]
        index = spec.get("source_panel")
        if index is None:
            source = store.get_figure(key)
            saved = source["composition"]
            original = source["run_ids"]
        else:
            panels = store.get_figure_composition(key)["design"]["panels"]
            if type(index) is not int or not 0 <= index < len(panels):
                raise ValueError("Unknown source panel")
            saved = panels[index]
            original = saved["run_ids"]
        if original != run_ids:
            raise ValueError("Select the original runs of the saved figure")
        report = saved.get("kinetic_report")
    else:
        return None
    return check_report(report, run_ids, spec)


def publication_report(store, runs, spec):
    """Explicit new analysis on selected revisions, or exact replay of a frozen report."""
    ids = [r["id"] for r in runs]
    # Only internally normalized or persisted designs carry kinetic_report.
    if "kinetic_report" in spec:
        return check_report(spec["kinetic_report"], ids, spec)
    pinned = saved_report(store, ids, spec)
    if pinned is not None:
        return pinned
    # A new independent panel can deliberately select historical fit revisions.
    # Its sources are immutable, unlike an interactive comparison's live curves.
    records = [{**r, "results": r["analysis"]["results"]} for r in runs]
    if store is not None:
        records = with_settings(store, records)
    return compare_records(records, "kinetics", historical_figure=True, kinetic_model=spec.get("kinetic_model", "Arrhenius"),
                           windows=spec.get("windows"), arrhenius_policy=spec.get("arrhenius_policy", MEAN_POLICY),
                           exploratory=figure_choice({"exploratory_run_ids": [], **spec}, records))
