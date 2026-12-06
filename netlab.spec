# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir spec for Netlab desktop (Windows x64).

Build from the repository root:
    python -m PyInstaller --clean --noconfirm netlab.spec

Output: dist/netlab/netlab.exe plus dist/netlab/_internal/.
The spec is self-contained: version and icon are derived from the source tree,
so it does not need a generated version file checked in.
"""
from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).resolve()


def _read_version() -> str:
    text = (ROOT / "netlab" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    if not match:
        raise SystemExit("netlab/__init__.py does not define __version__")
    return match.group(1)


VERSION = _read_version()


def _version_tuple(version: str) -> tuple[int, int, int, int]:
    numbers = [int(part) for part in re.findall(r"\d+", version)[:4]]
    return tuple((numbers + [0, 0, 0, 0])[:4])  # type: ignore[return-value]


def _write_version_info(version: str) -> str:
    """Create the PyInstaller VSVersionInfo resource from the single version source."""
    four = _version_tuple(version)
    target = ROOT / "build" / "packaging" / "netlab_version_info.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={four!r},
    prodvers={four!r},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'Netlab'),
        StringStruct('FileDescription', 'Netlab Desktop'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', 'netlab'),
        StringStruct('OriginalFilename', 'netlab.exe'),
        StringStruct('ProductName', 'Netlab'),
        StringStruct('ProductVersion', '{version}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""",
        encoding="utf-8",
    )
    return str(target)


def _collect_tree(
    source: Path,
    destination: str,
    exclude_dirs: set[str] | None = None,
    exclude_files: tuple[str, ...] = (),
) -> list[tuple[str, str]]:
    """Collect a source tree as PyInstaller datas, skipping build-only content."""
    source = source.resolve()
    if not source.is_dir():
        raise SystemExit(f"required packaging source directory is missing: {source}")
    excluded_dirs = exclude_dirs or set()
    entries: list[tuple[str, str]] = []
    for base, dirs, files in os.walk(source):
        dirs[:] = sorted(
            name
            for name in dirs
            if name not in excluded_dirs and not name.startswith(".")
        )
        for filename in sorted(files):
            if any(fnmatch.fnmatch(filename, pattern) for pattern in exclude_files):
                continue
            full = Path(base) / filename
            relative = full.relative_to(source)
            target_dir = destination if relative.parent == Path(".") else f"{destination}/{relative.parent.as_posix()}"
            entries.append((str(full), target_dir))
    return entries


datas: list[tuple[str, str]] = []
binaries: list[tuple[str, str]] = []
hiddenimports: list[str] = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.http.httptools_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.protocols.websockets.wsproto_impl",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "clr_loader",
    "pythonnet",
]

# Frontend: the wheel puts it at netlab/static; the frozen server resolves that
# path through Path(__file__).parent / "static" when no NETLAB_FRONTEND_DIR is set.
datas += _collect_tree(
    ROOT / "frontend",
    "netlab/static",
    exclude_dirs={"node_modules", "scripts", "tests", "e2e", "tools", "__pycache__", "dist"},
    exclude_files=("*.ts", "*.map", "*.test.*", "*.spec.*", "package-lock.json"),
)

# Extension plugins are loaded from disk. netlab.plugins.manager resolves
# package_root/extensions/plugins first and falls back to netlab/_bundled;
# netlab.plotkit_bridge hard-codes the former. Ship both layouts so the frozen
# app matches source runs and keeps the wheel-like bundled fallback.
_extensions_dirs = {"__pycache__", ".pytest_cache"}
_extensions_files = ("*.pyc", "*.pyo")
datas += _collect_tree(
    ROOT / "extensions",
    "extensions",
    exclude_dirs=_extensions_dirs,
    exclude_files=_extensions_files,
)
datas += _collect_tree(
    ROOT / "extensions",
    "netlab/_bundled/extensions",
    exclude_dirs=_extensions_dirs,
    exclude_files=_extensions_files,
)

# Package data that is not auto-detected by the import graph.
datas += collect_data_files(
    "netlab",
    includes=[
        "core/compute/symbols/*.json",
        "docs/**/*.md",
        "docs/**/*.html",
    ],
    excludes=["**/__pycache__/**", "**/*.pyc"],
)

# PlotKit is imported dynamically by netlab.plotkit_bridge, so its root module
# alone must be listed; its static imports pull the required renderer stack.
# Do not collect_all("plotkit"): that would drag in optional desktop/contrib
# modules and, in a developer Anaconda environment, most of Jupyter/pandas/bokeh.
datas += collect_data_files("plotkit", excludes=["**/__pycache__/**", "**/*.pyc"])
binaries += collect_dynamic_libs("plotkit")
hiddenimports += ["plotkit"]

# pywebview selects its Windows backend at runtime; bundle only Windows backends.
datas += collect_data_files("webview", excludes=["**/__pycache__/**", "**/*.pyc"])
binaries += collect_dynamic_libs("webview")
hiddenimports += ["webview", "webview.platforms.edgechromium", "webview.platforms.winforms"]

# pythonnet ships its CLR loader binaries; the hook is small and well-behaved.
pythonnet_datas, pythonnet_binaries, pythonnet_hidden = collect_all("pythonnet")
datas += pythonnet_datas
binaries += pythonnet_binaries
hiddenimports += pythonnet_hidden

hiddenimports += collect_submodules(
    "netlab",
    filter=lambda name: not name.startswith("netlab.tests"),
)

version_file = _write_version_info(VERSION)
icon_file = ROOT / "tools" / "packaging" / "netlab.ico"

a = Analysis(
    [str(ROOT / "tools" / "packaging" / "netlab_entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "netlab.tests",
        # Desktop app uses pywebview + EdgeChromium, never a Qt binding.
        "PyQt5",
        "PyQt6",
        "PySide2",
        "PySide6",
        "qtpy",
        # PlotKit's inline sink probes IPython but catches ImportError; the
        # desktop app never needs Jupyter. Without these excludes a dev
        # Anaconda environment drags in the whole Jupyter/data-science stack.
        "IPython",
        "jupyter",
        "jupyter_client",
        "jupyter_core",
        "nbformat",
        "nbconvert",
        "ipykernel",
        "ipywidgets",
        "pytest",
        "dask",
        "distributed",
        "pandas",
        "pyarrow",
        "boto3",
        "botocore",
        "sqlalchemy",
        "tables",
        "h5py",
        "bokeh",
        "openpyxl",
        "lxml",
        # Optional PlotKit 3D backend and VTK's own optional stack: Netlab
        # desktop renders 2D with matplotlib; shipping VTK would add hundreds
        # of megabytes for a feature the desktop app never selects.
        "pyvista",
        "vtk",
        "vtkmodules",
        "imageio",
        "sphinx",
        "docutils",
        "jsonschema",
        "jsonschema_specifications",
        "cryptography",
        "numba",
        "llvmlite",
        "tkinter",
        "zmq",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="netlab",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=version_file,
    icon=str(icon_file) if icon_file.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="netlab",
)
