# -*- mode: python ; coding: utf-8 -*-
#
# Authoritative PyInstaller build specification for py-esol:
#
#   uv run pyinstaller py-esol.spec --noconfirm --clean
#
# Output: dist/py-esol.exe — standalone Windows GUI executable (no Python
# installation required, windowed mode without a console window).
#
# Architecture note: the GUI launches its tools (validate, convert, generate-auf,
# merge-ehe, generate-correction, check-auf) in separate child processes using
# build_subcommand_argv(). When frozen, sys.executable points to py-esol.exe itself,
# and src/py_esol/cli/dispatcher.py inspects sys.argv[1] to invoke the embedded
# CLI subcommand module instead of opening another GUI window.

a = Analysis(
    ['src/py_esol/app_entry.py'],
    pathex=['src'],
    binaries=[],
    # Bundle lookup tables and templates. At runtime, paths.py checks next to the
    # executable first (data/<name>.json, locale/de.json, assets/<name>) before
    # falling back to the bundled copy in sys._MEIPASS, enabling drop-in updates
    # without rebuilding the EXE.
    datas=[
        ('data/codelisten.json', 'data'),
        # German translation catalog (inverted i18n: English is built into code).
        ('locale/de.json', 'locale'),
        # Item descriptions from GKV-Heilmittelpreisstammdatei (python -m py_esol.tools.import_hmp)
        ('data/heilmittelpreise.json', 'data'),
        # Item descriptions from Heilmittelkatalog, BG/UV, and Gebührenverzeichnis
        # für Heilpraktiker (python -m py_esol.tools.import_remedy_catalog)
        ('data/heilmittelkatalog.json', 'data'),
        # Payer IK directory: insurer name, address, data acceptance point
        # (python -m py_esol.tools.import_payers)
        ('data/kostentraeger.json', 'data'),
        # Diagnosis groups and ICD prescription needs from KBV master data
        # (python -m py_esol.tools.import_kbv_master_data)
        ('data/diagnosegruppen.json', 'data'),
        ('data/verordnungsbedarf.json', 'data'),
        # 15-minute time-interval service codes read by VKZ 02 quantity-diff mode
        ('data/zeitintervall_positionen.json', 'data'),
        # Virtual Muster 13 prescription sheet templates and field coordinates.
        # Kept under explicit verification in tests/test_spec_bundle.py so missing
        # assets cannot silently degrade to a blank surface inside the EXE.
        ('assets/Muster13_1280x1280.jpg', 'assets'),      # Front page template
        ('assets/Muster13_2_1280x1280.jpg', 'assets'),    # Back page template
        ('assets/muster13_coords.json', 'assets'),        # Calibrated field boxes
        # Intentionally excluded dev-only aids:
        #   assets/muster13_feld_nummerierung.jpg, assets/muster13_grid_overlay.jpg
        #   assets/BegleitzettelBsp.pdf
    ],
    # All project imports are static; reportlab (cover sheet PDF) and Pillow
    # (Muster 13 renderer) are handled by pyinstaller-hooks-contrib.
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Exclude test, build, lint, and typecheck tooling from the release binary.
    excludes=['pytest', '_pytest', 'PyInstaller', 'ruff', 'mypy'],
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
    name='py-esol',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # Disable UPX: minimal size benefit (~21 MB), slower builds, and frequent
    # false-positive antivirus flags on Windows endpoints.
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/py-esol.ico',
)
