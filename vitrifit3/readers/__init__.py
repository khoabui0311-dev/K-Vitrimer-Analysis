"""Instrument files that are no text table and no Excel workbook. One module per format, found by itself.

A module exports `SUFFIXES`, such as (".tri",), and `read(name, data) -> [{"sheet": str, "cells": list[list[str]], "notes": list[str]}]`.
Cells are text as `numeric_dataset.read_sheet` gives it: every row has the same length, numbers keep full precision, nothing is
converted. Names and units that the file states go in the rows above the data. A file it does not understand raises ValueError.
"""
from __future__ import annotations

from importlib import import_module
from pathlib import PurePath
from pkgutil import iter_modules

READERS = {}
for _module in sorted(m.name for m in iter_modules(__path__)):
    _found = import_module(f"{__name__}.{_module}")
    READERS.update({suffix: _found.read for suffix in _found.SUFFIXES})


def reader_for(name: str):
    return READERS.get(PurePath(name).suffix.lower())
