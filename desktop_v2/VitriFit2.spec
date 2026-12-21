# Windows x64 onedir build, invoked at repo root.
from pathlib import Path
from importlib import metadata
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

root = Path(SPECPATH).parent
ui = root / "vitrifit2/web/dist"
if not (ui / "index.html").is_file():
    raise RuntimeError("Build React UI first")
datas = [(str(ui), "vitrifit2/web/dist"), (str(root / "LICENSE"), "."),
         (str(root / "vitrifit_dma/static"), "vitrifit_dma/static")]
for package in ("fastapi", "uvicorn", "pydantic", "numpy", "pandas", "scipy",
                "matplotlib", "plotly", "openpyxl", "xlrd", "scikit-learn", "Pillow",
                "python-multipart", "threadpoolctl"):
    datas += copy_metadata(package, recursive=True)
# Preserve redistribution notices for dependencies and Python.
for dist in metadata.distributions():
    for item in dist.files or []:
        if any(part.lower().startswith(("license", "copying", "notice")) for part in item.parts):
            source = Path(dist.locate_file(item))
            if source.is_file():
                datas.append((str(source), str(Path("third_party_licenses") / dist.metadata["Name"] / item.parent)))
import sys
for name in ("LICENSE.txt", "LICENSE_PYTHON.txt"):
    notice = Path(sys.base_prefix) / name
    if notice.is_file():
        datas.append((str(notice), "third_party_licenses/Python"))
hiddenimports = collect_submodules("uvicorn") + [
    "vitrifit2.api", "uvicorn.protocols.http.h11_impl", "uvicorn.loops.asyncio",
    "uvicorn.lifespan.on", "python_multipart", "multipart", "openpyxl", "xlrd",
    "matplotlib.backends.backend_agg", "matplotlib.backends.backend_pdf",
    "matplotlib.backends.backend_svg"]
a = Analysis([str(root / "desktop_v2/launcher.py")], pathex=[str(root)],
             binaries=[], datas=datas, hiddenimports=hiddenimports,
             hookspath=[], hooksconfig={"matplotlib": {"backends": ["Agg"]}},
             runtime_hooks=[], excludes=["pytest", "IPython", "notebook", "PyQt5", "PyQt6", "PySide6", "streamlit"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="VitriFit2",
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="VitriFit2")

