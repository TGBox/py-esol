import os
import sys

import pytest

# Force English before importing py_esol modules that evaluate tr() at import time
os.environ.setdefault("PYESOL_LANG", "en")

from py_esol.parser.segment_tokenizer import SegmentTokenizer


@pytest.fixture
def tokenizer():
    """Provide a SegmentTokenizer instance for all test functions."""
    return SegmentTokenizer()


# ---------------------------------------------------------------------------
# Neutralize modal dialogs during tests
#
# A messagebox or filedialog call blocks the test run until someone clicks.
# Locally that is just annoying; in CI the job times out. The following
# fixture therefore replaces all tkinter dialog functions with stubs that
# immediately return a neutral value and record the call.
# ---------------------------------------------------------------------------

# Module name -> {function name: stub return value}
_DIALOG_RETURN_VALUES = {
    "tkinter.messagebox": {
        "showinfo": "ok",
        "showwarning": "ok",
        "showerror": "ok",
        "askquestion": "yes",
        "askyesno": True,
        "askokcancel": True,
        "askyesnocancel": True,
        "askretrycancel": False,
    },
    "tkinter.filedialog": {
        "askopenfilename": "",
        "askopenfilenames": (),
        "asksaveasfilename": "",
        "askdirectory": "",
        "askopenfile": None,
        "askopenfiles": (),
        "asksaveasfile": None,
    },
    "tkinter.simpledialog": {
        "askstring": None,
        "askinteger": None,
        "askfloat": None,
    },
}


class DialogLog(list):
    """
    List of dialog calls intercepted during a test.
    Entries: (full function name, args, kwargs).
    """

    def names(self):
        return [entry[0] for entry in self]

    def was_called(self, name: str) -> bool:
        """Return True if a dialog whose name contains 'name' was called."""
        return any(name in entry[0] for entry in self)


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "real_dialogs: Do not replace tkinter dialog functions with stubs "
        "(the test must then ensure nothing blocks).",
    )


# ---------------------------------------------------------------------------
# Clear code-lists cache between tests
#
# code_lists.py keeps loaded JSON files in memory. A test that redirects via
# a PY_ESOL_* environment variable to a file under tmp_path populates that
# cache. monkeypatch cleans up the variable afterwards, but not the cache —
# the next test would then see data from a deleted directory. Such order-
# dependent bugs are hard to diagnose, so we reload before and after each test.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def default_test_language(monkeypatch):
    """Ensure deterministic English output and suppress first-run tutorial in tests."""
    from py_esol import i18n

    monkeypatch.setenv("PYESOL_LANG", "en")
    monkeypatch.setenv("PYESOL_SKIP_TUTORIAL", "1")
    old = i18n._language
    i18n._language = None
    yield
    i18n._language = old


@pytest.fixture(autouse=True)
def fresh_code_lists():
    from py_esol.core import code_lists

    code_lists.reload()
    yield
    code_lists.reload()


@pytest.fixture(autouse=True)
def dialog_log(request, monkeypatch):
    """
    Automatically replace all tkinter dialog functions with non-blocking
    stubs. A test that wants to inspect the log requests this fixture by name:

        def test_x(dialog_log):
            ...
            assert dialog_log.was_called("showinfo")

    With @pytest.mark.real_dialogs tkinter remains untouched.
    """
    log = DialogLog()

    if request.node.get_closest_marker("real_dialogs"):
        return log

    for module_name, functions in _DIALOG_RETURN_VALUES.items():
        try:
            __import__(module_name)
            module = sys.modules[module_name]
        except Exception:
            # No tkinter available (e.g. headless Linux without python3-tk):
            # no dialog can block then either.
            continue

        for func_name, return_value in functions.items():
            if not hasattr(module, func_name):
                continue

            def stub(*args, _n=f"{module_name}.{func_name}", _r=return_value, **kwargs):
                log.append((_n, args, kwargs))
                return _r

            monkeypatch.setattr(module, func_name, stub, raising=False)

    return log
