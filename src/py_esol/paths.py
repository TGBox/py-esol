"""Centralized runtime path resolution for development and PyInstaller frozen builds."""

from __future__ import annotations

import sys
from pathlib import Path

# src/py_esol/paths.py -> parents[2] is the repository root
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Installed package directory; holds data/, locale/, assets/ in a wheel install.
PACKAGE_DIR = Path(__file__).resolve().parent


def get_resource_dirs(subdir: str) -> list[Path]:
    """Return candidate resource directories in lookup precedence order.

    Precedence:
      1. Next to the frozen executable (allows drop-in updates without rebuild).
      2. Inside the PyInstaller temporary bundle directory (``sys._MEIPASS``).
      3. Inside the installed package (regular wheel install, see
         ``[tool.hatch.build.targets.wheel.force-include]`` in pyproject.toml).
      4. In the repository root (development / editable install).
    """
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / subdir)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / subdir)
    package_dir = PACKAGE_DIR / subdir
    if package_dir.is_dir():
        dirs.append(package_dir)
    dirs.append(PROJECT_ROOT / subdir)
    return dirs


def get_data_dirs() -> list[Path]:
    """Return candidate directories for ``data/*.json`` lookup tables."""
    return get_resource_dirs("data")


def get_locale_dirs() -> list[Path]:
    """Return candidate directories for ``locale/*.json`` translation catalogs."""
    return get_resource_dirs("locale")


def get_asset_path(filename: str) -> Path:
    """Resolve an asset file path under ``assets/``, preferring frozen overrides."""
    candidates = [d / filename for d in get_resource_dirs("assets")]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0] if candidates else PROJECT_ROOT / "assets" / filename


def get_sources_dir() -> Path:
    """Return the default ``sources/`` directory containing raw master data."""
    return PROJECT_ROOT / "sources"
