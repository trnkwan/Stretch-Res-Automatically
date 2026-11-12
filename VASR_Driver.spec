# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

music_publish = Path(SPECPATH) / 'music-overlay' / 'publish-vasr'
music_files = [(str(path), 'music-overlay') for path in music_publish.iterdir()
               if path.suffix.lower() in {'.exe', '.dll', '.json'}]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('vasr_icon.ico', '.'), ('assets/agents/cards', 'assets/agents/cards')] + music_files,
    hiddenimports=[],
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
    a.binaries,
    a.datas,
    [],
    name='VASR_Driver',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,
    icon=['vasr_icon.ico'],
)
