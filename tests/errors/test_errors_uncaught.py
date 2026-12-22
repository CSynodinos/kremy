"""
A refusal raised while a module is imported (`@flags` above a class with a method) is shown as `run` shows one when
nothing catches it; every other exception goes to the hook that was there.
"""
import pickle
import sys
from pathlib import Path
from types import TracebackType

import pytest

from kremy import KremyDefinitionError, Main, flags
from kremy._errors import choose_display
from helpers import fresh_python


@pytest.fixture
def hooked(monkeypatch: pytest.MonkeyPatch) -> list[BaseException]:
    """A fresh hook installed over a recording one; both put back after the test."""
    passed: list[BaseException] = []

    def previous(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
        passed.append(error)

    monkeypatch.setattr(sys, "excepthook", previous)
    monkeypatch.setattr(choose_display, "_excepthook_installed", False)
    return passed


def _refusal() -> KremyDefinitionError:
    with pytest.raises(KremyDefinitionError) as caught:
        @flags
        class Odd:
            def go(self) -> None: ...
    return caught.value


def test_an_uncaught_refusal_is_shown_as_kremy_shows_one(hooked: list[BaseException], capsys: pytest.CaptureFixture[str]) -> None:
    error = _refusal()
    sys.excepthook(type(error), error, error.__traceback__)
    shown = capsys.readouterr().err
    line = _refusal.__code__.co_firstlineno + 2         # `@flags`, above `class Odd`
    assert shown == (
        "KremyDefinitionError: Odd has a method, go(): a @flags class holds flags only. Put the method in a plain class "
        "and mix both in\n"
        f"  at tests/errors/test_errors_uncaught.py:{line}, in _refusal.<locals>.Odd\n"
        )
    assert hooked == []                                # drawn by kremy, not passed on


def test_any_other_exception_goes_to_the_hook_it_replaced(hooked: list[BaseException]) -> None:
    _refusal()                                          # installs the hook
    other = ValueError("not kremy's")
    sys.excepthook(ValueError, other, None)
    assert hooked == [other]


def test_a_refusal_with_no_place_keeps_its_traceback(hooked: list[BaseException], capsys: pytest.CaptureFixture[str]) -> None:
    _refusal()                                          # installs the hook
    bare = KremyDefinitionError("raised far from any class")
    sys.excepthook(KremyDefinitionError, bare, None)
    assert hooked == [bare]
    assert capsys.readouterr().err == ""


class Coded(KremyDefinitionError):
    """An app's own, which never calls KremyDefinitionError's __init__."""
    def __init__(self, code: int) -> None:
        self.code = code

    def __str__(self) -> str:
        return f"code {self.code}"


class About(KremyDefinitionError):
    """An app's own, always about one class."""
    about = Coded


@pytest.mark.parametrize(("error", "message", "place"), [
    (Coded(3), "code 3", "in go"),
    (About("no"), "no", "in Coded"),
    ])
def test_an_app_s_own_refusal_is_shown_as_kremy_s(
    error: KremyDefinitionError,
    message: str,
    place: str,
    capsys: pytest.CaptureFixture[str],
    ) -> None:
    def go() -> None:
        raise error

    #* The function that raised it, or the class it is about.
    line = go.__code__.co_firstlineno if place == "in go" else Coded.__init__.__code__.co_firstlineno - 2
    where = place.removeprefix("in ").replace("go", go.__qualname__)
    assert Main(go)([]) == 1
    assert capsys.readouterr().err == (
        f"KremyDefinitionError: {message}\n  at tests/errors/test_errors_uncaught.py:{line}, in {where}\n"
        )
    copied = pickle.loads(pickle.dumps(error))
    assert (type(copied), str(copied), copied.about, copied.at) == (type(error), message, error.about, error.at)


#* From 3.15 Python says whose annotation it evaluates (`go.__annotate__`), so the place names the function.
_NAMES_THE_FUNCTION = sys.version_info >= (3, 15)


@pytest.mark.parametrize(("source", "place", "message"), [
    (
        'class App(BaseApp):\n    v: bool = flag(default = False,  short = "vv")',
        "app.py:6, in App",
        'flag(short = "vv"): a short name is one letter, typed with one dash: short = "v"',
        ),
    (
        'def go(*, h: Annotated[bool, flag(short = "h")] = False): ...\nMain(go)',
        f"app.py:5, in {'go' if _NAMES_THE_FUNCTION else '<module>'}",
        'flag(short = "h"): -h is kremy\'s, for the help. Choose another letter',
        ),
    (
        "class App(BaseApp):\n    v: list[int] = flag(default = [], default_factory = list)",
        "app.py:6, in App",
        "flag() takes a default or a default_factory, not both. Give one of them",
        ),
    (
        'class Deploy(CommandGroup, nme = "x"):\n    def go(self): ...',
        "app.py:5, in Deploy",
        "Deploy: nme is not a class keyword of CommandGroup; it takes name = ... and groups = [...]",
        ),
    (
        "class App(BaseApp):\n    @hide\n    @property\n    def url(self): ...",
        "app.py:6, in App",
        "@hide is above a property, which is no command: a command is a method, def name(self, ...), or a staticmethod",
        ),
    (
        '@hide("trace")\nclass Deploy(CommandGroup): ...',
        "app.py:5, in <module>",
        '@hide takes no names: it hides the group or method it decorates. To hide flags write @hide_flags("trace")',
        ),
    (
        "@hide_flags()\nclass Deploy(CommandGroup): ...",
        "app.py:5, in <module>",
        '@hide_flags takes the names of the flags to hide: @hide_flags("trace")',
        ),
    (
        "@flags\ndef go(): ...",
        None,                                           # the decorator's line or the def's, by Python's version
        "@flags goes above a class: @flags above class Retries",
        ),
    (
        "def go(x: JsonIn[Path]): ...\nMain(go)",
        f"app.py:5, in {'go' if _NAMES_THE_FUNCTION else '<module>'}",
        "JsonIn[Path]: JSON has no Path, and nothing in it is converted. Write str there, and make the Path from it in "
        "the command",
        ),
    (
        "class App(BaseApp):\n    def go(self, x: JsonIn[Path]): ...\nMain(App)",
        f"app.py:6, in {'App.go' if _NAMES_THE_FUNCTION else 'App'}",
        "JsonIn[Path]: JSON has no Path, and nothing in it is converted. Write str there, and make the Path from it in "
        "the command",
        ),
    ], ids = ["short", "short-h", "two-defaults", "keyword", "hide-property", "hide-names", "no-names", "flags-def", "json-in",
    "json-in-method"])
def test_every_refusal_met_at_import_is_shown_alike(tmp_path: Path, source: str, place: str | None, message: str) -> None:
    (tmp_path / "app.py").write_text(
        "from typing import Annotated\n"
        "from pathlib import Path\n"
        "from kremy import BaseApp, CommandGroup, JsonIn, Main, flag, flags, hide, hide_flags\n"
        "\n"
        f"{source}\n",
        encoding = "utf-8",
        )
    ran = fresh_python("app.py", cwd = tmp_path)
    first, second = ran.stderr.splitlines()
    assert (ran.returncode, first) == (1, f"KremyDefinitionError: {message}")
    assert second.startswith("  at app.py:") if place is None else second == f"  at {place}"


def test_the_hook_is_installed_once(hooked: list[BaseException]) -> None:
    _refusal()
    first = sys.excepthook
    _refusal()
    assert sys.excepthook is first


def test_the_base_renderer_shows_any_other_exception_as_a_traceback() -> None:
    from kremy._errors import RunContext, TracebackDisplay

    def boom() -> None:
        raise ValueError("mine")

    with pytest.raises(ValueError) as caught:
        boom()
    shown = choose_display.display_for(caught.value, RunContext(argv = (), program = "app", target = boom))
    assert isinstance(shown, TracebackDisplay)
    assert "ValueError: mine" in shown.render()
