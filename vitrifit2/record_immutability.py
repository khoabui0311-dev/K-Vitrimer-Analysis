"""CL-62B (CL-51 G4): database-level immutability of measurement files and saved analyses.

Raw measurement files (``v2_measurement_files``) and saved measurement analyses
(``v2_measurement_analyses``) were append-only by application convention only. These
additive triggers make SQLite itself refuse UPDATE and DELETE, as already done for
thermal workspace analyses. No table, column or row is changed. New results are always
new rows, so no legitimate workflow updates or deletes these rows.
"""

_TRIGGERS = {
    "v2_measurement_files": ("v2_measurement_files", "measurement files are immutable"),
    "v2_measurement_analyses": ("v2_measurement_analyses", "saved analyses are immutable"),
}


def trigger_sql(table: str) -> str:
    name, message = _TRIGGERS[table]
    return f"""
    CREATE TRIGGER IF NOT EXISTS {name}_no_update BEFORE UPDATE ON {table}
        BEGIN SELECT RAISE(ABORT, '{message}'); END;
    CREATE TRIGGER IF NOT EXISTS {name}_no_delete BEFORE DELETE ON {table}
        BEGIN SELECT RAISE(ABORT, '{message}'); END;
    """


TRIGGER_NAMES = tuple(f"{t}_no_{op}" for t in _TRIGGERS for op in ("update", "delete"))


def install(db, table: str) -> None:
    """Create the two triggers for ``table`` on an open connection (one statement per call)."""
    for statement in trigger_sql(table).split("END;"):
        if statement.strip():
            db.execute(statement + "END;")
