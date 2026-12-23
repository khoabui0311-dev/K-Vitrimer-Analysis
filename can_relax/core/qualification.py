"""Wording and labels for results that use relaxation times nobody has qualified."""
UNQUALIFIED, NOT_FLAGGED = "unqualified", "not_flagged"
SHORT_NOTE = "Exploratory: unqualified τ"
NOTE = ("Exploratory: uses relaxation times from unresolved or unverified two-mode fits, chosen by the researcher. "
        "Not a qualified result.")


PLACES = {"lower right": (.97, .03, "right"),    # ln(tau) rises with 1/T, so this corner is free
          "lower left": (.03, .03, "left"),      # relaxation and shift factors fall
          "beside": (1.02, 0, "left")}           # bars fill the axes and a title sits above


def label_axes(ax, place="lower right"):
    """Mark the artwork itself, so that the label survives export and hidden legends."""
    x, y, align = PLACES[place]
    ax.text(x, y, SHORT_NOTE, transform=ax.transAxes, fontsize=7, color="#9a3412", va="bottom", ha=align, zorder=10,
            rotation=90 if place == "beside" else 0)
