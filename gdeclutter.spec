import os
import sys
import certifi
from PyInstaller.utils.hooks import collect_data_files

if sys.platform.startswith('win'):
    icon_path = 'assets/icon.ico'
elif sys.platform == 'darwin':
    icon_path = 'assets/icon.icns'
else:
    icon_path = None

target_arch = os.environ.get('PYINSTALLER_TARGET_ARCH', None)

block_cipher = None

a = Analysis(
    ['src/gdeclutter/__main__.py'],
    pathex=['src'],
    binaries=[],
    datas=[
        ('src/gdeclutter/tui/*.tcss', 'gdeclutter/tui'),
        (certifi.where(), 'certifi'),
    ] + collect_data_files('tldextract'),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter',
        'PyQt5',
        'PySide2',
        'matplotlib',
        'pytest',
        'IPython'
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='gdeclutter',
    icon=icon_path,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=target_arch,
    codesign_identity=None,
    entitlements_file=None,
)