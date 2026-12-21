"""Units declared by CSV column headers (CL-50 P2-4 contract).

Only *declared* units count: a trailing bracket ``(unit)`` / ``[unit]`` or an underscore
suffix ``_unit``. Matching is case-sensitive (``mPa`` is not ``MPa``) and longest-first
(``freq_kHz`` is kHz, ``extension_mm`` is mm). Nothing is guessed from column names:
an undeclared header returns None and never implies a unit.
"""
from __future__ import annotations

import re

UNITS = {"Hz": "Hz", "kHz": "kHz", "rad/s": "rad/s", "rad_s": "rad/s",
         "Pa": "Pa", "kPa": "kPa", "MPa": "MPa", "GPa": "GPa", "mPa": "mPa",
         "N": "N", "kN": "kN", "mm": "mm", "m": "m",
         "%": "%", "pct": "%", "fraction": "fraction", "-": "fraction", "mm/mm": "fraction"}
_BRACKET = re.compile(r"[(\[]\s*([^)\]]+?)\s*[)\]]\s*$")


def declared_unit(header):
    """Return the unit a header declares, or None when it declares none."""
    text = str(header).strip()
    match = _BRACKET.search(text)
    if match:
        return UNITS.get(match.group(1))
    for token in sorted(UNITS, key=len, reverse=True):
        if text.endswith("_" + token):
            return UNITS[token]
    return None


def check_declared(header, chosen, quantity):
    """Refuse a declared header unit that contradicts the unit chosen for that column."""
    found = declared_unit(header)
    if found is not None and found != chosen:
        raise ValueError(f"Column '{header}' declares {found} but the chosen {quantity} unit is {chosen}; "
                         "choose the unit the file was exported in.")
    return found
