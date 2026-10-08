# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for Personal AI Desktop Assistant (M11).

Builds a self-contained Windows directory distribution (onedir mode)
with all native C-extensions, ONNX runtime DLLs, PortAudio binaries,
and application assets.
"""

import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None

repo_root = Path(SPECPATH).parent.resolve()

# Collect extra data files
datas = [
    (str(repo_root / "assets"), "assets"),
    (str(repo_root / "models" / "hey_addy_phase1c3_candidate.onnx"), "models"),
    (str(repo_root / "models" / "hey_addy.onnx"), "models"),
    (str(repo_root / "models" / "README.md"), "models"),
]

# Collect dynamic libraries and hidden imports for complex native packages
binaries = []
binaries += collect_dynamic_libs("sounddevice")
binaries += collect_dynamic_libs("onnxruntime")

hidden_imports = [
    # System Tray
    "pystray._win32",
    # COM interface & Windows Audio
    "comtypes",
    "comtypes.stream",
    "pycaw",
    "pycaw.pycaw",
    # Audio & ML engines
    "sounddevice",
    "openwakeword",
    "onnxruntime",
    # Screen capture & Image
    "mss",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageTk",
    "PIL.BmpImagePlugin",
    "PIL.PngImagePlugin",
    "PIL.IcoImagePlugin",
    # Core framework
    "structlog",
    "pydantic",
    "pydantic_settings",
    "dotenv",
    "psutil",
    "httpx",
    "tkinter",
    "sqlite3",
]

a = Analysis(
    [str(repo_root / "src" / "main.py")],
    pathex=[str(repo_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "pytest_asyncio",
        "unittest",
        "setuptools",
        "pip",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(
    a.pure,
    a.zipped_data,
    cipher=block_cipher,
)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PersonalAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # Windowed GUI application
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(repo_root / "assets" / "icons" / "app.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="PersonalAI",
)
