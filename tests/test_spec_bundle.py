"""
Guard over py-esol.spec: everything read from disk at runtime must be
bundled in the EXE.

Background: the template images for the virtual prescription sheet were
missing from the spec. Running from the source tree hides this because
assets/ is always found there — in the packaged EXE, however, the Muster 13
window showed a blank page with data positioned correctly. The renderer checks
with os.path.exists() and silently falls back to a blank surface when the
template is missing.

This exact combination — silent fallback plus bug only in the packaged
build — must never be able to slip in unnoticed again.
"""

import ast
import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SPEC = PROJECT_ROOT / "py-esol.spec"

# Files read by the program at runtime. Every one must appear in the spec.
RUNTIME_FILES = [
    "data/codelisten.json",
    "data/heilmittelpreise.json",
    "data/heilmittelkatalog.json",
    "data/kostentraeger.json",
    "data/diagnosegruppen.json",
    "data/verordnungsbedarf.json",
    "data/zeitintervall_positionen.json",
    "locale/de.json",
    "assets/Muster13_1280x1280.jpg",
    "assets/muster13_coords.json",
]

# Files deliberately NOT bundled — development aids only.
DEV_ONLY_FILES = [
    "assets/muster13_feld_nummerierung.jpg",
    "assets/muster13_grid_overlay.jpg",
    "assets/BegleitzettelBsp.pdf",
]


def _spec_datas() -> list:
    """
    Read the datas list from py-esol.spec.

    The spec is not a regular Python file (Analysis, EXE, and PYZ are provided
    at runtime by PyInstaller), so it is parsed with AST rather than executed.
    """
    tree = ast.parse(SPEC.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not (isinstance(node.func, ast.Name) and node.func.id == "Analysis"):
            continue
        for arg in node.keywords:
            if arg.arg == "datas":
                return ast.literal_eval(arg.value)
    raise AssertionError("No Analysis(datas=[...]) found in py-esol.spec")


def test_spec_is_readable():
    assert SPEC.is_file(), "py-esol.spec missing — CI build cannot create an EXE without it"
    datas = _spec_datas()
    assert datas, "datas is empty — no table would be bundled in the EXE"
    for entry in datas:
        assert isinstance(entry, tuple) and len(entry) == 2, entry


@pytest.mark.parametrize("rel_path", RUNTIME_FILES)
def test_runtime_file_is_in_spec(rel_path):
    sources = {s.replace("\\", "/") for s, _ in _spec_datas()}
    assert rel_path in sources, (
        f"{rel_path} is read at runtime but missing from py-esol.spec. "
        f"It will be missing from the EXE — and because the code silently "
        f"falls back, this would only surface for end users."
    )


@pytest.mark.parametrize("rel_path", RUNTIME_FILES)
def test_runtime_file_exists_in_project(rel_path):
    """Whatever the spec promises must exist — otherwise the build fails."""
    assert (PROJECT_ROOT / rel_path).is_file(), (
        f"{rel_path} is listed in py-esol.spec, but missing from the project. "
        f"The PyInstaller run will fail."
    )


@pytest.mark.parametrize("rel_path", DEV_ONLY_FILES)
def test_dev_only_files_stay_excluded(rel_path):
    """
    Calibration aids and reference templates do not belong in the distribution.
    If one of them is needed, it is being read at runtime — move it to
    RUNTIME_FILES and update this test.
    """
    sources = {s.replace("\\", "/") for s, _ in _spec_datas()}
    assert rel_path not in sources, f"{rel_path} is a development aid and bloats the EXE"


def test_every_spec_file_has_target_directory():
    """
    The second value of each entry is the target directory inside the EXE.
    If '.' is used, the file lands in the root directory and lookup paths in
    code_lists.py or muster13_preview.py will not find it.
    """
    for source, target in _spec_datas():
        expected = source.replace("\\", "/").split("/")[0]
        assert target == expected, (
            f"{source} goes to '{target}' — expected '{expected}', "
            f"because the code looks for it there"
        )


def test_pillow_is_declared():
    """
    Pillow draws the prescription sheet. For a long time it only came along as
    a dependency of reportlab; if dropped there, muster13_preview.py breaks on
    import.
    """
    text = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'"pillow[><=~]', text, re.IGNORECASE), (
        "pillow missing from dependencies in pyproject.toml"
    )


def test_all_asset_paths_in_code_are_covered():
    """
    Search source code for asset accesses and verify every file read that way
    is either bundled or explicitly listed as a dev-only aid. This catches any
    newly added template without anyone having to remember this test.
    """
    join_pattern = re.compile(r'"assets"\s*,\s*"([^"]+)"')
    helper_pattern = re.compile(r'get_asset_path\(\s*"([^"]+)"\s*\)')
    found = set()
    for path in (PROJECT_ROOT / "src" / "py_esol").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        found.update(join_pattern.findall(text))
        found.update(helper_pattern.findall(text))

    assert found, "no assets accesses found — is the renderer still there?"

    sources = {s.replace("\\", "/") for s, _ in _spec_datas()}
    known = sources | set(DEV_ONLY_FILES)
    for filename in sorted(found):
        assert f"assets/{filename}" in known, (
            f"assets/{filename} is read in code, but is neither in py-esol.spec "
            f"nor listed as a development aid"
        )
