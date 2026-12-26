"""Write dist/package-manifest.json: what the owner preview installer was built from and which files it holds.

    python desktop_v2/package_manifest.py dist
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = "VitriFit_2.1_OwnerPreview_Setup_x64.exe"
PINS = ["can_relax/vendor/pins.json", "vitrifit2/vendor/pins.json", "vitrifit2/rheology_vendor/pins.json"]


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest(dist, root=ROOT):
    setup, bundle = dist / SETUP, dist / "VitriFit2"
    stated = (dist / (SETUP + ".sha256")).read_text("ascii").split()[0]
    if sha256(setup) != stated:
        raise SystemExit("The installer does not match its .sha256 file")
    files = [{"path": p.relative_to(bundle).as_posix(), "bytes": p.stat().st_size, "sha256": sha256(p)}
             for p in sorted(bundle.rglob("*"), key=lambda p: p.relative_to(bundle).as_posix()) if p.is_file()]  # the same order on every system
    if not {"VitriFit2.exe", "desktop/VitriFit2Desktop.exe"} <= {f["path"] for f in files}:
        raise SystemExit("The bundle is not the VitriFit 2 app")
    version = re.search(r'APP_VERSION="([^"]+)"', (root / "vitrifit2/web/src/buildInfo.ts").read_text("utf-8"))[1]
    return {
        "product": "VitriFit 2.1 Owner Preview", "version": version, "status": "restricted owner testing, not a release",
        "source_commit": (dist / "source-commit.txt").read_text("utf-8-sig").strip(),
        "installer": {"name": SETUP, "bytes": setup.stat().st_size, "sha256": stated},
        "library_pins": {p: json.loads((root / p).read_text("utf-8")) for p in PINS},
        "bundle_files": files,
    }


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    result = manifest(folder)
    (folder / "package-manifest.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", "utf-8")
    print(f"{result['product']} {result['version']} from {result['source_commit']}: {len(result['bundle_files'])} files")
    print(f"{result['installer']['name']} {result['installer']['bytes']} bytes SHA-256 {result['installer']['sha256']}")
