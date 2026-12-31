"""The analysis file: one JSON file that holds everything needed to continue, on any computer.

It keeps the source files byte for byte with their SHA-256, what the researcher confirmed about each curve, the
settings, the results with the engine that calculated them, and the figure settings. The digests find damage and careless edits. They
are no signature.

Opening a file shows the results as they were saved. It checks them against the sources first: the measured data and the selections are
built again from the bytes, and a result that is plain arithmetic of the same engine version (cycle strains, blocking force, tensile and
hold values) is worked out again and compared. A difference refuses the file. No fit is made again, and nothing saved is replaced.

`kind` names the technique. Each package in `methods` owns one kind and its `analysis` object; the frame (sources,
figure settings, digest) is the same for all.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from pydantic import ValidationError

from . import __version__
from .common import Source, digest
from .methods import METHODS

FORMAT, SCHEMA, SUFFIX = "vitrifit-analysis", 1, ".vitrifit"
MAX_BYTES = 200 * 1024 * 1024
PARTS = {"app": (dict, "the version that saved it"), "saved_at": (str, "the time of saving"), "sources": (dict, "the part with the source files"),
         "analysis": (dict, "the analysis"), "figure": (dict, "the part with the figure settings")}


def _digest(doc):
    return digest({k: v for k, v in doc.items() if k != "digest"})


def _check(doc):
    method = METHODS.get(doc.get("kind")) if isinstance(doc.get("kind"), str) else None
    if not method:
        raise ValueError(f"This analysis is of a kind this version cannot open ({str(doc.get('kind'))[:40]}). Use a newer VitriFit.")
    if set(doc) - {*PARTS, "format", "schema", "kind", "digest"}:
        raise ValueError("The analysis file has unknown parts")
    for part, (kind, name) in PARTS.items():
        if not isinstance(doc.get(part), kind):
            raise ValueError(f"The analysis file is damaged: {name} {'is missing' if part not in doc else 'cannot be read'}")
    try:
        sources = {sha: Source(**s) for sha, s in doc["sources"].items()}
        for sha, s in sources.items():
            if hashlib.sha256(s.data()).hexdigest() != sha:
                raise ValueError(f"The stored copy of {s.name} is damaged")
        return method.check(method.analysis(**doc["analysis"]), sources)
    except ValidationError as exc:
        where = " / ".join(map(str, exc.errors()[0]["loc"]))
        raise ValueError(f"The analysis file is damaged ({where})") from None
    except (KeyError, TypeError, AttributeError):
        raise ValueError("The analysis file is damaged") from None


def save(doc: dict) -> bytes:
    """Checked file contents. What cannot be opened again is not written."""
    out = {"format": FORMAT, "schema": SCHEMA, "kind": doc.get("kind"), "app": {"name": "VitriFit", "version": __version__},
           "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "sources": doc.get("sources"), "analysis": doc.get("analysis"), "figure": doc.get("figure", {})}
    _check(out)
    out["digest"] = _digest(out)
    data = json.dumps(out, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(data) > MAX_BYTES:
        raise ValueError("This analysis is above the 200 MB limit. Split it into two.")
    return data


def _refuse(value):
    raise ValueError(f"{value} is not a number")


def open_file(data: bytes) -> dict:
    """The saved analysis with notes. Numbers are shown as saved; nothing is fitted again."""
    if len(data) > MAX_BYTES:
        raise ValueError("This file is above the 200 MB limit")
    try:
        doc = json.loads(data.decode("utf-8"), parse_constant=_refuse)
    except (UnicodeDecodeError, ValueError, RecursionError):
        doc = None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError(f"This is not a VitriFit analysis file ({SUFFIX})")
    if type(doc.get("schema")) is not int or doc["schema"] > SCHEMA:
        raise ValueError("This analysis was saved by a newer version of VitriFit. Open it with that version.")
    if doc.get("digest") != _digest(doc):
        raise ValueError("This analysis file is damaged or was edited outside VitriFit. Use another copy.")
    other_engine = _check(doc)
    upgrade = METHODS[doc["kind"]].upgrade
    analysis = upgrade(doc["analysis"]) if upgrade else doc["analysis"]
    notes = ["These results were calculated by another version of the fit engine. They are shown as saved. "
             "Fit again to use the current version."] if other_engine else []
    return {**{k: doc[k] for k in ("kind", "sources", "figure", "saved_at", "app")}, "analysis": analysis, "notes": notes}
