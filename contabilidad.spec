# -*- mode: python ; coding: utf-8 -*-
"""Especificación PyInstaller para generar dist/ContabilidadPCGE/ContabilidadPCGE.exe."""

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)

datas = [
    ("app.py", "."),
    (".streamlit/config.toml", ".streamlit"),
    ("data/pcge_catalogo.json", "data"),
    ("data/seed_operaciones.json", "data"),
    ("src/contabilidad/db/schema.sql", "contabilidad/db"),
    ("assets/icono.ico", "assets"),
    ("assets/icono.png", "assets"),
]

datas += collect_data_files("streamlit")
datas += collect_data_files("altair")
datas += collect_data_files("pydeck")
datas += collect_data_files("webview")
datas += collect_data_files("pythonnet")
datas += collect_data_files("clr_loader")

for pkg in (
    "streamlit",
    "altair",
    "pydantic",
    "scikit-learn",
    "openpyxl",
    "joblib",
    "pandas",
    "pyarrow",
    "reportlab",
    "pywebview",
    "pythonnet",
    "clr_loader",
):
    datas += copy_metadata(pkg)

binaries = []
binaries += collect_dynamic_libs("pyarrow")
binaries += collect_dynamic_libs("scipy")
binaries += collect_dynamic_libs("sklearn")
binaries += collect_dynamic_libs("pythonnet")
binaries += collect_dynamic_libs("clr_loader")
binaries += collect_dynamic_libs("webview")

hiddenimports = []
hiddenimports += collect_submodules("contabilidad")
hiddenimports += collect_submodules("streamlit")
hiddenimports += collect_submodules("reportlab")
hiddenimports += collect_submodules("webview")
hiddenimports += collect_submodules("clr_loader")
hiddenimports += collect_submodules("pythonnet")
hiddenimports += collect_submodules("sklearn.linear_model")
hiddenimports += collect_submodules("sklearn.feature_extraction")
hiddenimports += collect_submodules("sklearn.metrics")
hiddenimports += collect_submodules("sklearn.utils")
hiddenimports += [
    "scipy.special._cdflib",
    "openpyxl.cell._writer",
    "bottle",
    "proxy_tools",
    "cffi",
]

a = Analysis(
    ["launcher_exe.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ContabilidadPCGE",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon="assets/icono.ico",
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ContabilidadPCGE",
)
