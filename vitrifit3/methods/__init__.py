"""One package per method. The package name is the `kind` in the analysis file, and the package exports `METHOD`.

A package that lies here is found by itself, so adding a method changes no shared file. See docs/v3/METHODS.md.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import import_module
from pkgutil import iter_modules
from typing import Any

from fastapi import APIRouter


@dataclass(frozen=True)
class Method:
    analysis: type  # strict model of the `analysis` part of the file
    check: Callable[[Any, dict], bool]  # (analysis, sources by SHA-256): refuses damaged results; True if another engine version made them
    figure: type  # figure settings, a subclass of figures.Style
    panels: Callable[[Any, Any], tuple[list[dict], list[str]]]  # (analysis, figure settings) -> (plot snapshots, caption notes)
    router: APIRouter  # own requests, served below /api/<kind>/
    tables: dict[str, Callable[[Any, dict], str]] = field(default_factory=dict)  # name -> CSV text of (analysis, source names)
    info: dict[str, Any] = field(default_factory=dict)  # constants for the interface
    # What was measured, before anything is confirmed or calculated. These read the source files of the request, by SHA-256.
    measured: dict[str, Callable[[Any, Any, dict], tuple[list[dict], list[str]]]] = field(default_factory=dict)  # plot -> panels of (analysis, figure settings, sources)
    measured_tables: dict[str, Callable[[Any, dict, dict], str]] = field(default_factory=dict)  # name -> CSV text of (analysis, source names, sources)
    # Fills in settings that an older file lacks, on opening, after the file was checked as saved. It changes no value and no result.
    upgrade: Callable[[dict], dict] | None = None


METHODS: dict[str, Method] = {}
for _module in sorted(m.name for m in iter_modules(__path__)):
    METHODS[_module] = import_module(f"{__name__}.{_module}").METHOD
