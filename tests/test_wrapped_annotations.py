"""
A command line reads an annotation past what it is wrapped in: an alias of a list, of a `bool` or of a `dict`, a generic
alias, a `NewType`, an abstract collection. What can never be typed, however it is named, is refused when `Main` builds,
and what the refusal says to write is itself accepted.
"""
from collections.abc import Callable, Iterable, Iterator, Mapping, MutableSet, Reversible, Sequence, Set as AbstractSet
from datetime import date
from enum import Enum, IntEnum
from pathlib import Path
from typing import Annotated, Any, Literal, NewType

import pytest

import kremy
from kremy import BaseApp, KremyDefinitionError, Main, flag
from kremy.models import ExistingFile, Port, PositiveInt
from kremy.testing import Runner


type Tags = list[str]
type Counts = list[int]
type Many[T] = list[T]
type Pair = tuple[int, int]
type Loud = bool
type Noted = Annotated[bool, "a note"]
type Limits = dict[str, int]
type Tree = list[Tree] | str
type Existing = ExistingFile
type Positive = PositiveInt
Ids = NewType("Ids", list[int])
Quiet = NewType("Quiet", bool)
Count = NewType("Count", int)


class Color(Enum):
    RED = "red"
    BLUE = "blue"


class Level(IntEnum):
    LOW = 1


class Shape(Enum):
    SQUARE = (1, 1)


def _function(annotation: Any, signature: str, default: Any = None) -> Callable[..., object]:
    namespace: dict[str, Any] = {"A": annotation, "default": default}
    exec(f"def go({signature}) -> str:\n    return repr(x)", namespace)
    return namespace["go"]


def _outcome(fn: Callable[..., object], line: str) -> tuple[int, str, str]:
    result = Runner(Main(fn), program = "app").invoke(line, width = 200)
    return result.exit_code, result.stdout, result.stderr


@pytest.mark.parametrize(("annotation", "default", "line", "value"), [
    (Tags, (), "-x a -x b", ["a", "b"]),
    (Tags | None, None, "-x ab", ["ab"]),
    (Annotated[Counts, "a note"], (), "-x 1", [1]),
    (Many[int], (), "-x 1 -x 2", [1, 2]),
    (Ids, [], "-x 5", [5]),
    (Loud, False, "-x", True),
    (Loud, False, "", False),
    (Quiet, False, "-x", True),
    (Limits, {}, "-x cpu=2", {"cpu": 2}),
    (Count, 0, "-x5", 5),                               # read as an int, so its digits may be glued
    #* An abstract collection: repeated as a list is, each item read by its type.
    (Sequence[str], (), "-x abc", ["abc"]),
    (Sequence, (), "-x a", ["a"]),
    (Iterable[int], (), "-x 1 -x 2", [1, 2]),
    (Reversible[int], (), "-x 1", [1]),
    (Sequence[int] | None, None, "-x 1", [1]),
    (AbstractSet[int], frozenset(), "-x 1 -x 1", {1}),
    (MutableSet[Path], None, "-x a", {Path("a")}),
    #* Its default is given as it is, of whatever class, when it isn't typed; and never refused when it is.
    (Sequence[int], range(3), "", range(3)),
    (Sequence[int], range(3), "-x 1", [1]),
    (Iterable[int], range(3), "-x 1", [1]),
    (AbstractSet[int], frozenset({7}), "", frozenset({7})),
    (Literal[1, 2], 1, "-x 2", 2),
    (Literal[True, "auto"], "auto", "-x True", True),
    ], ids = str)
def test_a_flag_is_read_past_its_wrappers(annotation: Any, default: Any, line: str, value: object) -> None:
    #* A `None` default says nothing here: the annotation may not take it, so the flag is then required.
    signature = "*, x: A" if default is None and line else "*, x: A = default"
    assert _outcome(_function(annotation, signature, default), line) == (0, f"{value!r}\n", "")


def test_a_class_s_flags_are_read_past_their_wrappers() -> None:
    class App(BaseApp):
        tags: Tags = flag(default_factory = list)
        ports: Sequence[int] = ()
        loud: Loud = False

        def go(self) -> str:
            return repr((self.tags, self.ports, self.loud))

    runner = Runner(Main(App), program = "app")
    assert runner.invoke("go").stdout == "([], (), False)\n"
    assert runner.invoke("go --tags a --ports 1 --ports 2 --loud").stdout == "(['a'], [1, 2], True)\n"


@pytest.mark.parametrize(("annotation", "line", "problem"), [
    (Iterable[int], "-x 1 -x a", '-x (the second): "a" is not an int'),
    (Many[int], "-x a", '-x (the first): "a" is not an int'),
    (Existing, "-x /no/such", '-x: "/no/such" is not an existing file: there is no such file'),
    (Positive, "-x -1", '-x: "-1" is not a positive int (1 or more)'),
    (Loud, "-x=1", "-x is a switch: typing it sets it, so it takes no value"),
    ], ids = str)
def test_a_wrong_value_is_worded_past_the_wrappers(annotation: Any, line: str, problem: str) -> None:
    signature = "*, x: A = False" if annotation is Loud else "*, x: A"
    code, _, stderr = _outcome(_function(annotation, signature), line)
    assert (code, stderr.splitlines()[0]) == (2, f"error: {problem}")


@pytest.mark.parametrize(("annotation", "usage", "row"), [
    (Sequence[int], "-x <int>...", "repeatable int"),
    (Iterable[Literal["a", "b"]], "-x <a|b>...", "repeatable a | b"),
    (Sequence, "-x <text>...", "repeatable text"),
    (Many[Port], "-x <port>...", "repeatable a port (1-65535)"),
    (Ids, "-x <int>...", "repeatable int"),
    (Limits, "-x <KEY=int>...", "repeatable KEY=int"),
    ], ids = str)
def test_the_help_words_a_flag_past_its_wrappers(annotation: Any, usage: str, row: str) -> None:
    assert _outcome(_function(annotation, "*, x: A"), "--help") == (
        0, f"usage: app {usage}\n\nFlags\n  -x  {row}  (required)\n", "",
        )


_NESTED = "and an item typed on a command line is one value, never a collection. Take it as JSON: "


@pytest.mark.parametrize(("annotation", "signature", "message", "fix"), [
    (Pair, "*, x: A = (1, 2)",
     "x is a fixed-length tuple, and each word on the command line is one value. Write tuple[T, ...] for several of "
     "one type, or one parameter per item", None),
    (Noted, "*, x: A = False",
     "x wraps bool in Annotated, and only exactly bool makes a switch. Write x: bool = False", None),
    (Loud, "*, x: A = True",
     "x is a switch, and a switch's default must be False (typing it always sets True): no_x: bool = False", None),
    (list[list[int]], "*, x: A = ()",
     f"each item of x is a list[int], {_NESTED}x: JsonIn[list[list[int]]]", "JsonIn[list[list[int]]]"),
    (list[list[int]], "x: A",
     f"each item of x is a list[int], {_NESTED}x: JsonIn[list[list[int]]]", "JsonIn[list[list[int]]]"),
    (list[int], "*x: A",
     f"each item of x is a list[int], {_NESTED}x: JsonIn[list[list[int]]]", "JsonIn[list[list[int]]]"),
    (set[tuple[int, str]], "x: A",
     f"each item of x is a tuple[int, str], {_NESTED}x: JsonIn[list[list[int | str]]]", "JsonIn[list[list[int | str]]]"),
    (tuple[Tags, float], "x: A",
     f"each item of x is a list[str], {_NESTED}x: JsonIn[list[list[str] | float]]", "JsonIn[list[list[str] | float]]"),
    (list[dict[str, Port]], "*, x: A",
     f"each item of x is a dict[str, kremy.models.Port], {_NESTED}x: JsonIn[list[dict[str, int]]]",
     "JsonIn[list[dict[str, int]]]"),
    (list[list[Any]] | None, "*, x: A = None",
     f"each item of x is a list[Any], {_NESTED}x: JsonIn[list[list[object]]]", "JsonIn[list[list[object]]]"),
    (list[list], "x: A",
     f"each item of x is a list, {_NESTED}x: JsonIn[list[list[str]]]", "JsonIn[list[list[str]]]"),
    (list[int] | set[int], "*, x: A = ()",
     "x is one of several collections (list[int] | set[int]), and nothing typed says which. Write one of them: x: "
     "list[int]", "list[int]"),
    (Tree, "*, x: A",
     "x is a Tree, a type that names itself, and each word on the command line is one value. Take it as JSON: x: "
     "JsonIn[Tree]", "JsonIn[Tree]"),
    (Tree, "*x: A",
     "x is a Tree, a type that names itself, and each word on the command line is one value. Take it as JSON: x: "
     "JsonIn[list[Tree]]", "JsonIn[list[Tree]]"),
    (Literal[Color.RED], "*, x: A",
     "x has Color.RED in a Literal, and no text is read as an Enum member there. Use the Enum itself, Color, or the "
     "member's value: Literal['red']", "Literal['red']"),
    (Literal["a", Level.LOW] | None, "x: A",
     "x has Level.LOW in a Literal, and no text is read as an Enum member there. Use the Enum itself, Level, or the "
     "member's value: Literal[1]", "Literal[1]"),
    (Literal[Shape.SQUARE], "x: A",
     "x has Shape.SQUARE in a Literal, and no text is read as an Enum member there. Give it a value of text or a "
     "number, and use the Enum itself: Shape", None),
    (list[Literal[b"x"]], "x: A",
     "x has b'x' in a Literal, and no text is read as bytes there. Write it as text: Literal['x']", "Literal['x']"),
    (Iterator[int], "x: A",
     "x is a collections.abc.Iterator[int], which no command line can type: no text is read as one. Make it a "
     "Transform[str, collections.abc.Iterator[int]] that builds one from the text, or give it a type read from text "
     "(text, a number, a path, a date, a duration, an Enum, a Literal)", None),
    (dict[str, tuple[int, str]], "*, x: A",
     "x's values are tuple[int, str], and KEY=VALUE has one value per key. Use dict[str, str]", "dict[str, str]"),
    (dict[str, Counts], "*, x: A",
     "x's values are Counts, and KEY=VALUE has one value per key. Use dict[str, int]", "dict[str, int]"),
    (Mapping[str, int], "*, x: A",
     "x is a collections.abc.Mapping[str, int], and only a dict is typed on a command line, as KEY=VALUE pairs. Write "
     "x: dict[str, int], after *", "dict[str, int]"),
    (Mapping[str, list[date]], "*, x: A",
     "x is a collections.abc.Mapping[str, list[datetime.date]], and only a dict is typed on a command line, as "
     "KEY=VALUE pairs. Write x: dict[str, datetime.date], after *", "dict[str, date]"),
    (Mapping[str, Color.__class__], "*, x: A",
     "x is a collections.abc.Mapping[str, enum.EnumType], and only a dict is typed on a command line, as KEY=VALUE "
     "pairs. Write x: dict[str, str], after *", "dict[str, str]"),
    (dict[str, int], "x: A",
     "x is a dict, and only a flag is typed as KEY=VALUE pairs: a positional is one word each. Make it a flag: *, x: "
     "dict[str, int]", "dict[str, int]"),
    (dict[int, list[int]], "*, x: A",
     "x's keys are text, as typed on a command line. Write dict[str, int]", "dict[str, int]"),
    (dict[str, list[list[int]]], "*, x: A",
     "x's values are list[list[int]], and KEY=VALUE has one value per key. Use dict[str, int]", "dict[str, int]"),
    ], ids = str)
def test_what_can_never_be_typed_is_refused(annotation: Any, signature: str, message: str, fix: str | None) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        Main(_function(annotation, signature))
    assert str(caught.value) == f"go: {message}"
    if fix is not None:
        Main(_function(eval(fix, {**globals(), "JsonIn": kremy.JsonIn}), "*, x: A"))        # accepted as written


@pytest.mark.parametrize("annotation", [list[int] | str, int | list[list[int]], Literal["a", None], list[Any]], ids = str)
def test_what_can_be_typed_one_way_at_least_is_accepted(annotation: Any) -> None:
    Main(_function(annotation, "*, x: A"))
