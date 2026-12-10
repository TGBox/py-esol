"""py-esol: Validation, analysis, conversion, and correction toolkit for § 302 SGB V ESOL files."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("py-esol")
except PackageNotFoundError:
    __version__ = "1.2.0"

__all__ = ["__version__"]
