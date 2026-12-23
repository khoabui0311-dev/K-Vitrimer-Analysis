"""Label results that use relaxation times nobody has qualified.

The researcher chooses the fits. Unresolved or unverified two-mode times are left out
by default. When they are chosen, every result, saved record and export says so.
"""
from can_relax.core.kinetic_inputs import LEGACY_MODES_UNVERIFIED, MODES_UNRESOLVED, unqualified_reason
from can_relax.core.qualification import NOTE, NOT_FLAGGED, SHORT_NOTE, UNQUALIFIED, label_axes  # noqa: F401


def unqualified_runs(report):
    """Reason per included run. Older reports are labelled on reading and never rewritten."""
    eligibility = report.get("eligibility") or {}
    if "unqualified" in eligibility:
        return {item["run_id"]: item["reason"] for item in eligibility["unqualified"]}
    if str(report.get("tau_definition", "")).startswith("fit:Dual_KWW:"):
        return dict.fromkeys(eligibility.get("included_run_ids", ()), LEGACY_MODES_UNVERIFIED)
    return {}


def labelled_eligibility(report):
    """Eligibility for display. An older report gets its label in a copy, never in the record."""
    eligibility = report["eligibility"]
    if "unqualified" in eligibility:
        return eligibility
    return {**eligibility, "unqualified": [{"run_id": key, "reason": reason} for key, reason in unqualified_runs(report).items()]}


def choice_differs(report, chosen):
    """True when named runs disagree with a saved regression. None makes no claim."""
    if chosen is None:
        return False
    left_out = {r["run_id"] for r in report["eligibility"]["excluded"]
                if r["reason"] in (MODES_UNRESOLVED, LEGACY_MODES_UNVERIFIED)}
    return not set(unqualified_runs(report)) <= set(chosen) or bool(left_out & set(chosen))


def status(run_ids, unqualified):
    """NOT_FLAGGED means no recorded reason. It does not mean validated."""
    return UNQUALIFIED if any(key in unqualified for key in run_ids) else NOT_FLAGGED


def sample_status(sample, unqualified):
    return status([row["run_id"] for row in sample["observations"]], unqualified)


def saved_choice(settings):
    """Runs the researcher included in a saved comparison, including older saved regressions."""
    report = settings.get("workbook_report") or settings.get("project_report")
    if report:
        return list(unqualified_runs(report))
    return list(settings.get("exploratory_run_ids") or [])


def figure_choice(composition, runs):
    """Figures saved before this choice existed keep drawing their selection, with the label."""
    chosen = composition.get("exploratory_run_ids")
    if chosen is None:
        return [r["id"] for r in runs if unqualified_reason(r)]
    return list(chosen)

