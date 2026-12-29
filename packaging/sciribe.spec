# PyInstaller spec for the installed app (PLAN.md Phase 12): one folder, no console,
# Python's UTF-8 mode. Before it: the components built (npm run build), Tectonic in
# build/tectonic/ and its cache seeded in build/tectonic-cache/ (seed_tectonic_cache.py).
#
#     pyinstaller --noconfirm packaging/sciribe.spec

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_submodules,
    copy_metadata,
)

ROOT = Path(SPECPATH).parent  # noqa: F821 - given by PyInstaller
VERSION = "0.1.1"
MAC = sys.platform == "darwin"
WIN = sys.platform.startswith("win")

# Sciribe's own files: everything but the sources the components are built from.
SKIP_DIRS = {"node_modules", "src", "__pycache__"}
SKIP_FILES = {".DS_Store", "package.json", "package-lock.json", "vite.config.js",
              "fonts.config.js"}
datas = []
for path in (ROOT / "sciribe").rglob("*"):
    rel = path.relative_to(ROOT)
    if (
        path.is_file()
        and path.suffix not in (".py", ".pyc")
        and not SKIP_DIRS.intersection(rel.parts)
        and path.name not in SKIP_FILES
    ):
        datas.append((str(path), str(rel.parent)))
datas.append((str(ROOT / "THIRD_PARTY_NOTICES.md"), "sciribe/assets"))
binaries = []
hiddenimports = collect_submodules("sciribe")

def _not_hooks(name: str) -> bool:  # pywebview's own PyInstaller hooks import PyInstaller
    return "__pyinstaller" not in name


for package in ("nicegui", "webview", "pypdfium2", "pypdfium2_raw", "latex2mathml", "pybtex"):
    d, b, h = collect_all(package, filter_submodules=_not_hooks)
    datas += d
    binaries += b
    hiddenimports += h
for package in ("docx", "matplotlib", "certifi", "latexcodec", "tzdata", "docutils"):
    datas += collect_data_files(package)
for package in ("keyring", "pybtex", "nicegui", "pywebview", "fastapi", "uvicorn"):
    datas += copy_metadata(package)
hiddenimports += collect_submodules("uvicorn") + collect_submodules("keyring.backends")
if WIN:  # pywebview's Edge window through pythonnet (Python.Runtime.dll and its loader)
    for package in ("pythonnet", "clr_loader"):
        d, b, h = collect_all(package, filter_submodules=_not_hooks)
        datas += d
        binaries += b
        hiddenimports += h
    hiddenimports += ["clr", "win32ctypes.core", "win32ctypes.core.ctypes"]

# Tectonic and the TeX files the built-in templates need.
build = Path(os.environ.get("SCIRIBE_BUILD", ROOT / "build"))  # another for the Intel Mac
tectonic = build / "tectonic" / ("tectonic.exe" if WIN else "tectonic")
binaries.append((str(tectonic), "." if WIN else "bin"))
datas.append((str(build / "tectonic-cache"), "tectonic-cache"))

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["PyInstaller", "tkinter", "pytest", "IPython", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi"],
    noarchive=False,
    # python-docx opens its templates as docx/parts/../templates/…: its folders must
    # exist on disk (macOS doesn't resolve .. through a missing folder).
    module_collection_mode={"docx": "pyz+py"},
)
pyz = PYZ(a.pure)  # noqa: F821
icon = str(ROOT / "packaging" / "icons" / ("sciribe.icns" if MAC else "sciribe.ico"))
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [("X utf8_mode=1", None, "OPTION")],
    exclude_binaries=True,
    name="Sciribe",
    console=False,
    icon=icon,
    upx=False,
    argv_emulation=False,
    version=str(ROOT / "packaging" / "windows" / "version.txt") if WIN else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Sciribe", upx=False)  # noqa: F821
if MAC:
    app = BUNDLE(  # noqa: F821
        coll,
        name="Sciribe.app",
        icon=icon,
        bundle_identifier="org.sciribe.app",
        version=VERSION,
        info_plist={
            "CFBundleName": "Sciribe",
            "CFBundleDisplayName": "Sciribe",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "Copyright (c) 2026 Quantile AS",
            "LSApplicationCategoryType": "public.app-category.productivity",
        },
    )
