"""
What a command returns, printed: nothing for `None`, a `str` as it is, a value kremy words as the help writes it, a
list, tuple, set or generator one item per line (a generator's as it yields), anything else by its own `__str__`. A
value whose text would be its repr is refused: when `Main` builds where the return annotation says so, else when it
is returned (exit 1, as a refusal of the app).
"""
from collections import deque
from collections.abc import Callable, Generator, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Annotated, Literal, NewType
import io
import sys

import pytest

from kremy import BaseApp, CommandGroup, Main
from kremy._printing.returns import check_return_annotation
from kremy._printing.result_lines import printed_lines
from cases.app_cases import app_with, refused
from helpers import refusal


pytestmark = pytest.mark.usefixtures("app_py")


class Pages:
    """What gives its items one by one, with no text of its own."""
    def __iter__(self) -> Iterator[str]:
        return iter(("one", "two"))


class Book(Pages):
    """The same, with its own text."""
    def __str__(self) -> str:
        return "a book"


type NamedLines = Iterator[str]
type Rows = list[list[int]]


def printed(make: Callable[[], object], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    def command() -> object:
        return make()

    code = Main(command)([])
    return code, capsys.readouterr().out


class Colour(Enum):
    RED = "red"


@dataclass
class Report:
    lines: int


class Named:
    def __str__(self) -> str:
        return "a named thing"


@pytest.mark.parametrize(("value", "out"), [
    (None, ""),
    ("as it is", "as it is\n"),
    ("", "\n"),
    (3, "3\n"),                                         # an int is printed, never an exit code
    (0.5, "0.5\n"),
    (True, "True\n"),
    (Path("site/out"), "site/out\n"),
    (Colour.RED, "red\n"),                              # its value, as typed: never Colour.RED
    (timedelta(seconds = 90), "1m30s\n"),               # as the help writes it: never 0:01:30
    (date(2026, 12, 7), "2026-12-07\n"),
    (b"ab", "ab\n"),
    (Decimal("1.50"), "1.50\n"),                        # its own __str__
    (Named(), "a named thing\n"),
    (["a", "b"], "a\nb\n"),                             # one item per line
    (("a", 2, timedelta(minutes = 5)), "a\n2\n5m\n"),
    ({"b", "a"}, "a\nb\n"),                             # a set sorted, the same at every run
    ([], ""),
    ((line for line in ("x", "y")), "x\ny\n"),
    (map(str, [1, 2]), "1\n2\n"),                       # an iterator of any kind, as a generator is
    (iter(["a", "b"]), "a\nb\n"),
    (range(2), "0\n1\n"),                               # what gives its items and has no text of its own
    (deque(["a", "b"]), "a\nb\n"),
    ({"b": 1, "a": 2}.keys(), "b\na\n"),                # in its own order: no set
    (Pages(), "one\ntwo\n"),
    (Book(), "a book\n"),                               # its own __str__ is its text, whatever it holds
    ])
def test_what_is_printed(value: object, out: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert printed(lambda: value, capsys) == (0, out)


def test_a_generator_s_lines_come_as_it_yields(capsys: pytest.CaptureFixture[str]) -> None:
    def steps() -> Iterator[str]:
        yield "built"
        yield "checked"
        raise RuntimeError("the server is down")

    def release() -> Iterator[str]:
        return steps()

    code = Main(release)([])
    out, err = capsys.readouterr()
    assert (code, out) == (1, "built\nchecked\n")           # printed before the failure, not lost with it
    assert err.endswith("RuntimeError: the server is down\n")


_REPR = (
    "which can't be printed: its text would be its repr. Return a str (or something with a __str__ of its own), "
    "format it, or return JsonOut(value) to print it as JSON"
    )


@pytest.mark.parametrize(("value", "message"), [
    (Report(3), f"command returned an object of type Report, {_REPR}"),
    ({"a": 1}, f"command returned an object of type dict, {_REPR}"),
    ([["a"]], "command returned a list holding an object of type list: each item is printed on a line of its own, "
              "and an item that is itself a collection is no line. Format each item as a str, or return "
              "JsonOut(item) for each to print it as JSON"),
    (["a", None], f"command returned a list holding None, {_REPR}"),
    (map(list, ["ab"]), "command returned a map holding an object of type list: each item is printed on a line of its "
                        "own, and an item that is itself a collection is no line. Format each item as a str, or return "
                        "JsonOut(item) for each to print it as JSON"),
    ([range(2)], "command returned a list holding an object of type range: each item is printed on a line of its own, "
                 "and an item that is itself a collection is no line. Format each item as a str, or return "
                 "JsonOut(item) for each to print it as JSON"),
    (memoryview(b"ab"), f"command returned an object of type memoryview, {_REPR}"),
    ])
def test_a_result_that_can_t_be_printed_is_refused_when_returned(
    value: object, message: str, capsys: pytest.CaptureFixture[str],
    ) -> None:
    def command() -> object:
        return value

    code = Main(command)([])
    out, err = capsys.readouterr()
    assert code == 1
    assert err.splitlines()[0] == f"KremyDefinitionError: {message}"
    assert err.splitlines()[1].startswith("  at tests/printing/test_output.py:")


def test_a_return_annotation_that_can_t_be_printed_is_refused_when_main_builds() -> None:
    def counts() -> dict[str, int]: ...
    def report() -> Report: ...
    def grid() -> list[list[str]]: ...
    def rows() -> Iterator[dict[str, int]]: ...

    assert refused(counts) == (
        "counts returns dict[str, int], which can't be printed: its text would be its repr. Return a str (or "
        "something with a __str__ of its own), format it, or return JsonOut(value) to print it as JSON"
        )
    assert refused(report) == (
        "report returns Report, which can't be printed: its text would be its repr. Return a str (or something with "
        "a __str__ of its own), format it, or return JsonOut(value) to print it as JSON"
        )
    assert refused(grid) == (
        "grid returns list[list[str]]: each item is printed on a line of its own, and an item that is itself a "
        "collection is no line. Format each item as a str, or return JsonOut(item) for each to print it as JSON"
        )
    assert refused(rows) == (
        "rows returns collections.abc.Iterator[dict[str, int]], which can't be printed: its text would be its repr. "
        "Return a str (or something with a __str__ of its own), format it, or return JsonOut(value) to print it as JSON"
        )


@pytest.mark.parametrize("annotation", [tuple[str, list[int]], Sequence[deque[int]], Rows, Iterable[Rows] | dict[str, int]])
def test_a_collection_of_collections_is_refused_however_it_is_named(annotation: object) -> None:
    def rows(): ...

    rows.__annotations__["return"] = annotation
    assert "an item that is itself a collection is no line" in refused(rows)


@pytest.mark.parametrize("annotation", [
    dict[str, int] | str, str | dict[str, int],         # a union is refused only when nothing in it can be printed
    Iterable[int], Sequence[str], NamedLines, NamedLines | None, range, deque[int], Pages, Book,
    ], ids = str)
def test_a_return_annotation_that_may_be_printed_builds(annotation: object) -> None:
    def rows(): ...

    rows.__annotations__["return"] = annotation
    Main(rows)


def test_a_return_annotation_that_can_be_printed_builds() -> None:
    def a() -> list[str]: ...
    def b() -> Iterator[Path]: ...
    def c() -> int | None: ...
    def d() -> Generator[str, None, None]: ...
    def e() -> tuple[int, str]: ...
    def f() -> Named: ...
    def g(): ...                                        # no annotation: checked when it returns
    def h() -> object: ...
    async def i() -> Colour: ...

    for command in (a, b, c, d, e, f, g, h, i):
        Main(command)


type Lines = list[list[str]]
type Names = list[str]
UserId = NewType("UserId", int)

_NESTED = (
    "{} returns {}: each item is printed on a line of its own, and an item that is itself a collection is no line. "
    "Format each item as a str, or return JsonOut(item) for each to print it as JSON"
    )


def test_a_return_alias_or_annotated_is_read_through() -> None:
    def lines() -> Lines: ...
    def nested() -> Annotated[list[list[str]], "a note"]: ...
    def counts() -> Annotated[dict[str, int], "a note"]: ...

    assert refused(lines) == _NESTED.format("lines", "Lines")
    assert refused(nested) == _NESTED.format("nested", "Annotated[list[list[str]], 'a note']")
    assert refused(counts) == (
        "counts returns Annotated[dict[str, int], 'a note'], which can't be printed: its text would be its repr. "
        "Return a str (or something with a __str__ of its own), format it, or return JsonOut(value) to print it as JSON"
        )


def test_a_bare_collection_is_printed_and_a_bare_item_collection_is_no_line() -> None:
    def bare() -> list: ...                             # type: ignore[type-arg]
    def grid() -> list[list]: ...                       # type: ignore[type-arg]

    Main(bare)
    assert refused(grid) == _NESTED.format("grid", "list[list]")


def test_a_return_annotation_no_check_can_read_builds() -> None:
    def names() -> Names: ...
    def noted() -> Annotated[list[str], "a note"]: ...
    def choice() -> Literal["a", "b"]: ...
    def user() -> UserId: ...                           # a NewType is no class: left to the check when it returns

    for command in (names, noted, choice, user):
        Main(command)


def test_an_annotation_that_can_t_be_resolved_is_checked_when_it_returns() -> None:
    def later() -> "Nowhere": ...                       # type: ignore[name-defined]  # noqa: F821

    check_return_annotation(later)                                 # nothing to read: no refusal


def test_a_union_is_refused_only_when_none_of_it_can_be_printed(capsys: pytest.CaptureFixture[str]) -> None:
    def maybe(text: bool = False) -> str | dict[str, int]:
        return "fine" if text else {"a": 1}

    def items() -> list[str | dict[str, int]]:
        return ["fine"]

    def counts() -> dict[str, int] | None: ...

    def both() -> dict[str, int] | Report: ...

    cli = Main(maybe)                                   # builds: it may return the str
    assert cli(["--text"]) == 0
    assert capsys.readouterr().out == "fine\n"
    assert cli([]) == 1                                 # the dict, refused when it comes
    assert capsys.readouterr().err.splitlines()[0] == (
        f"KremyDefinitionError: maybe returned an object of type dict, {_REPR}"
        )
    Main(items)
    assert refused(counts) == (                         # None prints nothing: the rest is a dict
        "counts returns dict[str, int] | None, which can't be printed: its text would be its repr. Return a str (or "
        "something with a __str__ of its own), format it, or return JsonOut(value) to print it as JSON"
        )
    assert refused(both) == (
        "both returns dict[str, int] | test_output.Report, which can't be printed: its text would be its repr. Return "
        "a str (or something with a __str__ of its own), format it, or return JsonOut(value) to print it as JSON"
        )


def test_a_class_app_s_command_is_checked_too() -> None:
    class App(BaseApp):
        def counts(self) -> dict[str, int]: ...

    class Fine(BaseApp):
        def check(self) -> str: ...

    class Shelf(CommandGroup[Fine]):
        def shelved(self) -> list[str]: ...

    assert refused(App) == (
        "App.counts returns dict[str, int], which can't be printed: its text would be its repr. Return a str (or "
        "something with a __str__ of its own), format it, or return JsonOut(value) to print it as JSON"
        )
    Main(app_with(Fine, [Shelf]))


def test_a_text_result_is_one_line() -> None:
    assert list(printed_lines("one\ntwo", lambda: None)) == ["one\ntwo"]


class _Flushed(io.StringIO):
    """A pipe that keeps what had been written at each flush."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[str] = []

    def flush(self) -> None:
        self.seen.append(self.getvalue())


def test_a_generator_s_lines_are_flushed_one_by_one_and_a_list_s_are_not(monkeypatch: pytest.MonkeyPatch) -> None:
    def steps() -> Iterator[str]:
        yield "a"
        yield "b"

    def names() -> list[str]:
        return ["a", "b"]

    streamed, whole = _Flushed(), _Flushed()
    monkeypatch.setattr(sys, "stdout", streamed)
    assert Main(steps)([]) == 0
    assert streamed.seen[:2] == ["a\n", "a\nb\n"]
    monkeypatch.setattr(sys, "stdout", whole)
    assert Main(names)([]) == 0
    assert whole.getvalue() == "a\nb\n"
    assert "a\n" not in whole.seen


@pytest.mark.parametrize("annotation", [dict[str, int] | str, str | dict[str, int]])
def test_a_union_that_may_be_printed_is_left_to_what_is_returned(annotation: object) -> None:
    def command() -> None: ...

    command.__annotations__["return"] = annotation
    check_return_annotation(command)


def test_a_tuple_with_a_collection_after_its_first_item_is_refused() -> None:
    def command() -> tuple[str, list[int]]: ...

    assert refusal(lambda: check_return_annotation(command)) == (
        "command returns tuple[str, list[int]]: each item is printed on a line of its own, and an item that is itself a "
        "collection is no line. Format each item as a str, or return JsonOut(item) for each to print it as JSON"
        )
