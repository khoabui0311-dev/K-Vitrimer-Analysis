"""Wording and labels for results that use relaxation times nobody has qualified."""
UNQUALIFIED, NOT_FLAGGED = "unqualified", "not_flagged"
SHORT_NOTE = "Exploratory: unqualified τ"
NOTE = ("Exploratory: uses relaxation times from unresolved or unverified two-mode fits, chosen by the researcher. "
        "Not a qualified result.")


def label_axes(ax):
    """Mark the artwork itself, so that the label survives export and hidden legends."""
    ax.text(.02, .02, SHORT_NOTE, transform=ax.transAxes, fontsize=7, color="#9a3412", va="bottom", ha="left", zorder=10)
