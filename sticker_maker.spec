# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Sticker Maker — optimized for size."""

a = Analysis(
    ['sticker_maker.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Unused stdlib
        'unittest', 'test', 'xmlrpc', 'pydoc',
        'doctest', 'difflib', 'ftplib', 'imaplib',
        # Unused scipy (if it got pulled in)
        'scipy',
        # Unused PIL plugins
        'PIL.ImageQt',
        # Unused numpy extras
        'numpy.testing', 'numpy.f2py', 'numpy.distutils',
        # Other
        'matplotlib', 'pandas', 'IPython', 'notebook',
        'setuptools', 'pkg_resources',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='sticker-maker',
    debug=False,
    bootloader_ignore_signals=False,
    strip=True,
    upx=False,
    console=False,
)
