"""Restore a verified VitriFit backup into a NEW library directory (CL-55).

Contract (docs/v2/proposals/CL54_BETA_PREPARATION.md §3):
1. The archive is fully verified (verify_backup_bytes) before anything is written.
2. The target must be an absolute path that does not exist or is an empty directory,
   and must not be, contain, or lie inside the current library.
3. Files are written into a temporary sibling directory, every raw blob is re-hashed
   and the database is integrity-checked from disk, then the directory is renamed
   into place. On any failure the temporary directory is removed.
4. The database and raw files are copied byte-for-byte; nothing is migrated,
   merged or reinterpreted. The running app keeps using the current library.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sqlite3
import uuid
from pathlib import Path
from zipfile import ZipFile

from .backup_verify import verify_backup_bytes


class RestoreConflict(Exception):
    """The target would overwrite or overlap an existing library (HTTP 409)."""


def _overlaps(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def _check_target(target_dir: str, current_root: Path) -> Path:
    if not isinstance(target_dir, str) or not target_dir.strip():
        raise ValueError("target_dir is required")
    raw = Path(target_dir.strip())
    if not raw.is_absolute():
        raise ValueError("target_dir must be an absolute path")
    target = raw.resolve()
    if _overlaps(target, Path(current_root).resolve()):
        raise RestoreConflict("Restore target overlaps the current library; restore never overwrites a library")
    if target.exists():
        if not target.is_dir() or any(target.iterdir()):
            raise RestoreConflict("Restore target exists and is not an empty directory; nothing was written")
    if not target.parent.is_dir():
        raise ValueError("Parent directory of target_dir does not exist")
    return target


def restore_backup_bytes(payload: bytes, target_dir: str, current_root: Path) -> dict:
    # Target checks are cheap and refuse before parsing; verification still precedes any write.
    target = _check_target(target_dir, current_root)
    report = verify_backup_bytes(payload)            # raises ValueError on any damage; nothing written yet
    staging = target.parent / f".{target.name}.restore-{uuid.uuid4().hex}"
    try:
        staging.mkdir()
        (staging / "raw_blobs").mkdir()
        with ZipFile(io.BytesIO(payload)) as archive:
            hashes = json.loads(archive.read("manifest.json"))["original_file_hashes"]
            for digest in hashes:                    # names come from the verified manifest, never from ZIP paths
                (staging / "raw_blobs" / digest).write_bytes(archive.read("raw_blobs/" + digest))
            (staging / "vitrifit.sqlite3").write_bytes(archive.read("vitrifit.sqlite3"))
        for digest in hashes:
            if hashlib.sha256((staging / "raw_blobs" / digest).read_bytes()).hexdigest() != digest:
                raise ValueError("Raw file changed while writing: " + digest)
        db = sqlite3.connect(f"file:{staging / 'vitrifit.sqlite3'}?mode=ro", uri=True)
        try:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Restored database failed integrity check")
        finally:
            db.close()
        if target.exists():                          # an empty directory, checked above
            target.rmdir()
        os.rename(staging, target)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {"status": "restored", "verified_before_restore": True, "target_dir": str(target),
            "format": report["format"], "raw_blob_count": report["raw_blob_count"],
            "numeric_dataset_count": report["numeric_dataset_count"],
            "studio_project_count": report["studio_project_count"],
            "database_integrity": "ok",
            "note": "The running app still uses the current library. To open the restored library, "
                    "restart VitriFit with VITRIFIT2_DATA_DIR set to target_dir."}
