"""
A refusal raised while a module is imported (`@flags` above a class with a method) is shown as `run` shows one when
nothing catches it; every other exception goes to the hook that was there.
"""
from pathlib import Path
import sys
from types import TracebackType

import pytest

from kremy import KremyDefinitionError, flags
import kremy._errors.renderer as renderer


@pytest.fixture
def hooked(monkeypatch: pytest.MonkeyPatch) -> list[BaseException]:
    """A fresh hook installed over a recording one; both put back after the test."""
    passed: list[BaseException] = []

    def previous(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
        passed.append(error)

    monkeypatch.setattr(sys, "excepthook", previous)
    monkeypatch.setattr(renderer, "_hooked", False)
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
        f"  at {Path('tests/test_errors_uncaught.py')}:{line}, in _refusal.<locals>.Odd\n"
        )
    assert hooked == []                                # drawn by kremy, not passed on


def test_any_other_exception_goes_to_the_hook_it_replaced(hooked: list[BaseException]) -> None:
    _refusal()                                          # installs the hook
    other = ValueError("not kremy's")
    sys.excepthook(ValueError, other, None)
    assert hooked == [other]


def test_a_refusal_that_knows_no_class_keeps_its_traceback(hooked: list[BaseException]) -> None:
    _refusal()
    refusal = KremyDefinitionError("raised by hand")
    assert refusal.about is None
    sys.excepthook(KremyDefinitionError, refusal, None)
    assert hooked == [refusal]


def test_the_hook_is_installed_once(hooked: list[BaseException]) -> None:
    _refusal()
    first = sys.excepthook
    _refusal()
    assert sys.excepthook is first


def test_the_base_renderer_shows_any_other_exception_as_a_traceback() -> None:
    from kremy._errors.displays import RunContext, TracebackDisplay

    def boom() -> None:
        raise ValueError("mine")

    with pytest.raises(ValueError) as caught:
        boom()
    shown = renderer.error_renderer(caught.value, RunContext(argv = (), program = "app", target = boom))
    assert isinstance(shown, TracebackDisplay)
    assert "ValueError: mine" in shown.render()
