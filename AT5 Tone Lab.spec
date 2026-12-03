# -*- mode: python ; coding: utf-8 -*-
# Build:  python -m PyInstaller --noconfirm --distpath . --workpath build "AT5 Tone Lab.spec"
# The .exe lands in this folder, next to tonelab_config.json and data\, which it reads at run time.

a = Analysis(
    ["at5_tone_lab.py"],
    pathex=[],
    binaries=[],
    datas=[("tonelab.ico", ".")],                 # the window icon, read at run time
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=["numpy", "scipy", "torch", "torchaudio", "matplotlib", "PIL"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="AT5 Tone Lab",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon="tonelab.ico",
)
