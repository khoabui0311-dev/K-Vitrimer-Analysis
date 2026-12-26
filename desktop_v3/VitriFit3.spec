# Windows x64 folder build, run from the repository root: python -m PyInstaller desktop_v3/VitriFit3.spec
from importlib import metadata
from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
ui = root / "vitrifit3/dist"
if not (ui / "index.html").is_file():
    raise RuntimeError("Build the interface first: npm run build:v3")
datas = [(str(ui), "vitrifit3/dist"), (str(root / "LICENSE"), ".")]
for package in ("fastapi", "uvicorn", "pydantic", "numpy", "pandas", "scipy", "matplotlib", "openpyxl", "xlrd", "scikit-learn", "Pillow"):
    datas += copy_metadata(package, recursive=True)
# Redistribution notices of the dependencies and of Python
for dist in metadata.distributions():
    for item in dist.files or []:
        if any(part.lower().startswith(("license", "copying", "notice")) for part in item.parts):
            source = Path(dist.locate_file(item))
            if source.is_file():
                datas.append((str(source), str(Path("third_party_licenses") / dist.metadata["Name"] / item.parent)))
for name in ("LICENSE.txt", "LICENSE_PYTHON.txt"):
    if (Path(sys.base_prefix) / name).is_file():
        datas.append((str(Path(sys.base_prefix) / name), "third_party_licenses/Python"))
# ... and of the interface, whose built file carries no notices
for package in ("react", "react-dom", "scheduler", "plotly.js"):
    datas.append((str(root / "vitrifit2/web/node_modules" / package / "LICENSE"), f"third_party_licenses/{package}"))
# Methods and readers are found by folder name at run time, so PyInstaller has to be told about them.
hiddenimports = collect_submodules("vitrifit3") + collect_submodules("uvicorn") + [
    "openpyxl", "xlrd", "matplotlib.backends.backend_agg", "matplotlib.backends.backend_pdf", "matplotlib.backends.backend_svg"]
a = Analysis([str(root / "desktop_v3/launcher.py")], pathex=[str(root)], binaries=[], datas=datas, hiddenimports=hiddenimports,
             hookspath=[], hooksconfig={"matplotlib": {"backends": ["Agg"]}}, runtime_hooks=[],
             excludes=["pytest", "IPython", "notebook", "PyQt5", "PyQt6", "PySide6", "streamlit", "tkinter"], noarchive=False)
pyz = PYZ(a.pure)
icon = root / "desktop_v2/native/VitriFit.ico"
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="VitriFit3", debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=True, icon=str(icon) if sys.platform == "win32" else None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="VitriFit3")
