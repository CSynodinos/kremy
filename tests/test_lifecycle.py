"""
`__enter__`/`__exit__` (and `__aenter__`/`__aexit__`) on any layer of a class app: each object is entered as it is
made, the app first, and left in reverse once what the command returned is printed. `--help`, `--version` and a
wrong command line never make, so never enter, anything. Half a pair is refused when `Main` builds.
"""
from collections.abc import Iterator
from typing import Self
import sys

import pytest

from kremy import BaseApp, Command, CommandGroup, Fail, KremyDefinitionError, Main, flag


events: list[str] = []


@pytest.fixture(autouse = True)
def _program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["app.py"])
    monkeypatch.delenv("KREMY_DEBUG", raising = False)
    events.clear()


class Traced:
    """A context manager that records when it is entered and left, and what it was left with."""

    def __enter__(self) -> Self:
        events.append(f"enter {type(self).__name__}")
        return self

    def __exit__(self, kind: type[BaseException] | None, *rest: object) -> bool:
        events.append(f"exit {type(self).__name__}" + (f" ({kind.__name__})" if kind else ""))
        return getattr(self, "_swallow", False)


class App(Traced, BaseApp):
    verbose: bool = flag(default = False)


class Db(Traced, CommandGroup[App]):
    url: str = flag(default = "sqlite://")

    def __enter__(self) -> Self:
        events.append(f"enter Db (verbose={self.kremy.root.verbose})")     # the app is there, and entered
        return self

    def query(self) -> str:
        events.append("query")
        return "rows"

    def broken(self) -> None:
        raise RuntimeError("lost the connection")

    def refuse(self) -> None:
        raise Fail("no such table")

    def stream(self) -> Iterator[str]:
        for row in ("a", "b"):
            events.append(f"yield {row}")
            yield row


class Build(Traced, Command[App]):
    def __call__(self) -> str:
        events.append("build")
        return "built"


cli = Main(App, [Db, Build], version = "1.0")


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = cli(argv)
    out, err = capsys.readouterr()
    return code, out, err


def test_entered_app_first_and_left_in_reverse(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["--verbose", "db", "query"], capsys) == (0, "rows\n", "")
    assert events == ["enter App", "enter Db (verbose=True)", "query", "exit Db", "exit App"]
    events.clear()
    assert run(["build"], capsys) == (0, "built\n", "")
    assert events == ["enter App", "enter Build", "build", "exit Build", "exit App"]


def test_an_exception_passes_through_every_exit(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(["db", "broken"], capsys)
    assert (code, out) == (1, "")
    assert err.endswith("RuntimeError: lost the connection\n")
    assert events == ["enter App", "enter Db (verbose=False)", "exit Db (RuntimeError)", "exit App (RuntimeError)"]
    events.clear()
    assert run(["db", "refuse"], capsys) == (1, "", "error: no such table\n")
    assert events[-2:] == ["exit Db (Fail)", "exit App (Fail)"]


def test_an_exit_that_returns_true_swallows_it(capsys: pytest.CaptureFixture[str]) -> None:
    class Quiet(Traced, BaseApp):
        _swallow: bool = True

        def broken(self) -> None:
            raise RuntimeError("never seen")

    assert (Main(Quiet)(["broken"]), capsys.readouterr()) == (0, ("", ""))
    assert events == ["enter Quiet", "exit Quiet (RuntimeError)"]


def test_a_generator_is_printed_before_anything_is_left(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["db", "stream"], capsys) == (0, "a\nb\n", "")
    assert events == ["enter App", "enter Db (verbose=False)", "yield a", "yield b", "exit Db", "exit App"]


@pytest.mark.parametrize("argv", [["--help"], ["db", "--help"], ["--version"], ["db", "qeury"], ["db", "query", "x"]])
def test_help_version_and_a_wrong_line_enter_nothing(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    run(argv, capsys)
    assert events == []


def test_the_async_pair_in_one_event_loop(capsys: pytest.CaptureFixture[str]) -> None:
    class Pool(CommandGroup[App]):
        async def __aenter__(self) -> Self:
            events.append("aenter Pool")
            return self

        async def __aexit__(self, *exc: object) -> None:
            events.append("aexit Pool")

        async def fetch(self) -> str:
            events.append("fetch")
            return "fetched"

        def count(self) -> int:
            events.append("count")
            return 2

    pooled = Main(App, [Pool])
    assert (pooled(["pool", "fetch"]), capsys.readouterr().out) == (0, "fetched\n")
    assert events == ["enter App", "aenter Pool", "fetch", "aexit Pool", "exit App"]
    events.clear()
    assert (pooled(["pool", "count"]), capsys.readouterr().out) == (0, "2\n")      # a def, run in the same loop
    assert events == ["enter App", "aenter Pool", "count", "aexit Pool", "exit App"]


def test_half_a_pair_is_refused_when_main_builds() -> None:
    class Opens(BaseApp):
        def __enter__(self) -> Self:
            return self

        def check(self) -> None: ...

    class Closes(CommandGroup[App]):
        async def __aexit__(self, *exc: object) -> None: ...

        def go(self) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        Main(Opens)
    assert str(caught.value) == (
        "Opens has __enter__ but no __exit__: kremy enters an object it makes, and leaves it when the command ends. "
        "Write def __exit__(self, *exc: object) -> None"
        )
    with pytest.raises(KremyDefinitionError) as caught:
        Main(App, [Closes])
    assert str(caught.value) == (
        "Closes has __aexit__ but no __aenter__: kremy enters an object it makes, and leaves it when the command "
        "ends. Write async def __aenter__(self) -> Self"
        )
