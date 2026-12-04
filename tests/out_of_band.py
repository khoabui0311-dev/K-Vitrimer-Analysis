"""Test-only helper: simulate a row written by an earlier version, or edited outside VitriFit.

Since CL-62B (CL-51 G4) SQLite refuses UPDATE/DELETE on measurement files and saved analyses.
Tests that need a legacy-shaped or tampered row (to check that such rows are read verbatim or
detected) must therefore step outside the application, as an older library or an external tool
would: the triggers are dropped for the edit and re-installed straight after. No product code
uses this.
"""
from contextlib import contextmanager

from vitrifit2.record_immutability import install


@contextmanager
def edited_outside_the_app(db, table):
    for op in ("update", "delete"):
        db.execute(f"DROP TRIGGER IF EXISTS {table}_no_{op}")
    try:
        yield db
    finally:
        install(db, table)
