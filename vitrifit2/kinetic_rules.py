"""Which saved fits may share one Arrhenius/VFT line. One rule set for every place that calculates one.

The rules read recorded fit settings. They never change a relaxation time or a regression, and they
apply to new calculations only: a saved regression is reopened as it was, with these findings as notes.
"""
from __future__ import annotations

from collections import defaultdict
import json

MIXED_PLATEAU = "Select a consistent plateau policy for this series"
REPEATED_DATASET = "Use only one fit per workbook dataset, including earlier revisions"


def with_settings(store, records):
    """Add the recorded plateau settings and workbook identity to runs read from the library."""
    from .numeric_dataset import TABLE
    out = []
    for record in records:
        config = (record.get("analysis") or store.get_analysis(record["id"]))["config"]
        fields = {"plateau_mode": config.get("plateau_mode"), "fixed_plateau_mpa": config.get("fixed_plateau_mpa")}
        dataset = config.get("dataset_id")
        if dataset:
            with store._db() as db:
                row = db.execute(f"SELECT dataset_json FROM {TABLE} WHERE id=?", (dataset,)).fetchone()
            # Later saves of one sheet are new datasets with the same workbook identity.
            workbook = (json.loads(row["dataset_json"]).get("workbook") or {}).get("id") if row else None
            fields["dataset_key"] = workbook or dataset
        out.append({**record, **fields})
    return out


def findings(records):
    """Return ({sample_id: [reason to refuse]}, {sample_id: [note]})."""
    groups = defaultdict(list)
    for record in records:
        groups[record["sample_id"]].append(record)
    refused, notes = defaultdict(list), defaultdict(list)
    for sample, group in groups.items():
        modes = {r.get("plateau_mode") for r in group}
        known = modes - {None}
        if len(known) > 1:
            refused[sample].append(MIXED_PLATEAU)
        elif known and None in modes:
            notes[sample].append("Some fits do not record a plateau policy")
        fixed = {r.get("fixed_plateau_mpa") for r in group if r.get("plateau_mode") == "Fixed"}
        if len(fixed) > 1:
            listed = ", ".join("not recorded" if v is None else f"{v:g}" for v in sorted(fixed, key=lambda v: (v is None, v or 0)))
            notes[sample].append(f"Fixed plateau values differ between these fits ({listed} MPa); "
                                 "this can change the apparent activation energy")
        keys = [k for r in group if (k := r.get("workbook_id") or r.get("dataset_key"))]
        if len(keys) != len(set(keys)):
            refused[sample].append(REPEATED_DATASET)
    return refused, notes


def check_series(records):
    """Refuse a new line that breaks a rule. Return the notes per sample."""
    refused, notes = findings(records)
    for reasons in refused.values():
        # The repeated sheet is the more specific problem.
        raise ValueError(REPEATED_DATASET if REPEATED_DATASET in reasons else reasons[0])
    return notes


def saved_notes(store, run_ids):
    """What a new calculation would refuse or mention about an already saved selection. Nothing is rewritten."""
    catalog = {r["id"]: r for r in store.list_analysis_runs()}
    refused, notes = findings(with_settings(store, [catalog[r] for r in run_ids if r in catalog]))
    names = {r["sample_id"]: r["sample_name"] for r in catalog.values()}
    text = {MIXED_PLATEAU: "Fits with different plateau policies share this line",
            REPEATED_DATASET: "One workbook dataset is used more than once in this line"}
    return ([f"{names[s]}: {text[r]}. A new calculation refuses this selection." for s, rs in refused.items() for r in rs]
            + [f"{names[s]}: {n}." for s, ns in notes.items() for n in ns])
