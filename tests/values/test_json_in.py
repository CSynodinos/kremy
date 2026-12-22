"""
`JsonIn[T]`: JSON text typed on a command line, read as a `T` (`dict[str, str]` by default) and held in `.value`; the
pair of `JsonOut[T]`. Text that isn't JSON says where it breaks, a key written twice and `NaN` are refused, and JSON of
another shape than `T` is refused with the place and what was found.
"""
from collections import OrderedDict
from collections.abc import Callable, Container, Hashable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import IntEnum
from numbers import Number
from pathlib import Path
from typing import Annotated, Any, Literal, NotRequired, SupportsInt, TypedDict
import sys

import pytest

from enforced import Check
from enforced.data_types import Email, Port, SecretStr

from kremy import BaseApp, CommandGroup, JsonIn, JsonOut, KremyDefinitionError, Main
from kremy.models import DataSize, FileOrStdin, PositiveInt
from kremy.testing import Runner

if sys.version_info >= (3, 13):
    from typing import ReadOnly
else:
    from typing_extensions import ReadOnly


def labels(data: JsonIn) -> str:
    """Show the labels."""
    return f"{type(data).__name__} {data.value}"


def limits(data: JsonIn[dict[str, int]]) -> str:
    """Show the limits."""
    return f"{type(data).__name__} {sum(data.value.values())}"


def ids(data: JsonIn[list[int]], *, extra: JsonIn[dict[str, list[str]]] | None = None) -> str:
    """Show the ids."""
    return f"{data.value} {extra.value if extra else None}"


def with_default(data: JsonIn = JsonIn('{"env": "prod"}')) -> str:
    """Show the labels."""
    return str(data.value)


def run(function: Any, *words: str) -> tuple[int, str, str]:
    result = Runner(Main(function), program = "app").invoke(list(words))
    return result.exit_code, result.stdout, result.stderr


# ── read ──────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("function", "text", "printed"), [
    (labels, '{"env": "prod", "team": "ops"}', "JsonIn {'env': 'prod', 'team': 'ops'}\n"),
    (labels, "{}", "JsonIn {}\n"),
    (labels, ' {"a": "b"} ', "JsonIn {'a': 'b'}\n"),                    # whitespace around it
    (limits, '{"cpu": 2, "memory": 8}', "JsonIn[dict[str, int]] 10\n"),
    (ids, "[1, 2, 3]", "[1, 2, 3] None\n"),
    ])
def test_json_is_read_as_its_type(function: Any, text: str, printed: str) -> None:
    assert run(function, text) == (0, printed, "")


def test_it_is_a_flag_too() -> None:
    assert run(ids, "[1]", "--extra", '{"a": ["x", "y"]}') == (0, "[1] {'a': ['x', 'y']}\n", "")


def test_a_default_is_kept_as_typed() -> None:
    assert run(with_default) == (0, "{'env': 'prod'}\n", "")
    assert run(with_default, '{"env": "dev"}') == (0, "{'env': 'dev'}\n", "")


def test_a_class_app_takes_it() -> None:
    class Tools(CommandGroup):
        def apply(self, settings: JsonIn[dict[str, int]]) -> str:
            return f"{sum(settings.value.values())}"

    class Host(BaseApp, groups = [Tools]):
        pass

    assert run(Host, "tools", "apply", '{"a": 1, "b": 2}') == (0, "3\n", "")


def test_it_is_made_from_text_outside_a_run() -> None:
    assert JsonIn('{"a": "b"}').value == {"a": "b"}
    assert JsonIn[list[int]]("[1, 2]").value == [1, 2]
    assert JsonIn[dict[str, int]]("{}").value == {}


def test_one_class_for_one_type() -> None:
    assert JsonIn[dict[str, int]] is JsonIn[dict[str, int]]
    assert JsonIn[dict[str, str]] is JsonIn
    assert JsonIn[list[int]] is not JsonIn[list[str]]
    assert (JsonIn.__name__, JsonIn[list[int]].__name__) == ("JsonIn", "JsonIn[list[int]]")


def test_a_file_or_stdin_feeds_it() -> None:
    def load(source: FileOrStdin) -> str:
        return str(JsonIn[dict[str, int]](source.read_text()).value)

    result = Runner(Main(load)).invoke(["-"], stdin = '{"a": 1}')
    assert (result.exit_code, result.stdout) == (0, "{'a': 1}\n")


# ── refused, at the command line ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("function", "text", "reason"), [
    (labels, "{bad", 'Expecting property name enclosed in double quotes at line 1, column 2: write JSON, with double quotes around every key and every text: {"name": "ana"}'),
    (labels, "", 'Expecting value at line 1, column 1: write JSON, with double quotes around every key and every text: {"name": "ana"}'),
    (labels, "{'a': 'b'}", 'Expecting property name enclosed in double quotes at line 1, column 2: write JSON, with double quotes around every key and every text: {"name": "ana"}'),
    (labels, '{"a": "x", "a": "y"}', 'the key "a" is written twice: keep one'),
    (labels, 'NaN', 'NaN is no JSON: write a number, or null'),
    (labels, '{"a": Infinity}', 'Infinity is no JSON: write a number, or null'),
    (labels, "[1]", "$: expected an object, found a list"),
    (labels, '{"a": 1}', '$["a"]: expected text, found a whole number (1): write it in quotes: "1"'),
    (labels, '{"a": true}', '$["a"]: expected text, found true or false (true): write it in quotes: "true"'),
    (labels, '{"a": 1.5}', '$["a"]: expected text, found a number with decimals (1.5): write it in quotes: "1.5"'),
    (labels, '{"a": null}', '$["a"]: expected text, found null'),
    (labels, '{"a": {"b": "c"}}', '$["a"]: expected text, found an object'),
    (limits, '{"a": 1, "b": "x"}', '$["b"]: expected a whole number, found text ("x")'),
    (limits, '{"a": 1.5}', '$["a"]: expected a whole number, found a number with decimals (1.5)'),
    (limits, '{"a": true}', '$["a"]: expected a whole number, found true or false (true)'),
    (limits, '{"a": "5"}', '$["a"]: expected a whole number, found text ("5"): write it without quotes: 5'),
    (limits, '"text"', "$: expected an object, found text (\"text\")"),
    (ids, '{"a": 1}', "$: expected a list, found an object"),
    (ids, '[1, "two"]', '$[1]: expected a whole number, found text ("two")'),
    ])
def test_a_wrong_text_is_refused_with_where_and_why(function: Any, text: str, reason: str) -> None:
    code, out, err = run(function, text)
    assert (code, out) == (2, "")
    #* The display wraps its lines at the terminal's width: put back, the message is the one line it was.
    first = err.split("\nusage:")[0].replace("\n", " ")
    assert first == f'error: <data>: "{text}" is not a JSON text: {reason}'


def test_the_message_is_whole() -> None:
    assert run(limits, '{"a": 1, "b": "x"}') == (2, "", "\n".join([
        'error: <data>: "{"a": 1, "b": "x"}" is not a JSON text: $["b"]: expected a whole',
        'number, found text ("x")',
        "usage: app <data: json>",
        "see: app --help",
        "",
        ]))


def test_as_a_flag_the_message_names_it() -> None:
    assert run(ids, "[1]", "--extra", '{"a": [1]}') == (2, "", "\n".join([
        'error: --extra: "{"a": [1]}" is not a JSON text: $["a"][0]: expected text, found',
        'a whole number (1): write it in quotes: "1"',
        "usage: app <data: json> [--extra <json>]",
        "see: app --help",
        "",
        ]))


@pytest.mark.parametrize(("function", "text", "reason"), [
    # every wrong value is listed, in the order it comes
    (ids, '[1, "x", 3, "y"]', '$[1]: expected a whole number, found text ("x"); $[3]: expected a whole number, found text ("y")'),
    (labels, '{"a": 1, "b": "ok", "c": 2}', '$["a"]: expected text, found a whole number (1): write it in quotes: "1"; $["c"]: expected text, found a whole number (2): write it in quotes: "2"'),
    # a place inside a place
    (JsonIn[dict[str, list[int]]], '{"a": [1, "x"], "b": ["y", 2]}', None),
    ])
def test_every_wrong_value_is_listed(function: Any, text: str, reason: str | None) -> None:
    if reason is None:
        with pytest.raises(ValueError) as caught:
            function(text)
        assert str(caught.value) == (
            '$["a"][1]: expected a whole number, found text ("x"); $["b"][0]: expected a whole number, found text ("y")'
            )
        return
    code, out, err = run(function, text)
    assert (code, out) == (2, "")
    assert err.split("\nusage:")[0].replace("\n", " ") == f'error: <data>: "{text}" is not a JSON text: {reason}'


def test_up_to_five_are_listed_and_the_rest_counted() -> None:
    def said(count: int) -> str:
        with pytest.raises(ValueError) as caught:
            JsonIn[list[int]](str(["x"] * count).replace("'", '"'))
        return str(caught.value)

    five = "; ".join(f'$[{index}]: expected a whole number, found text ("x")' for index in range(5))
    assert said(4) == "; ".join(f'$[{index}]: expected a whole number, found text ("x")' for index in range(4))
    assert said(5) == five                                                  # exactly five: nothing more to say
    assert said(6) == five + "; and 1 more"
    assert said(50) == five + "; and 45 more"


class Limits(TypedDict):
    cpu: int
    share: NotRequired[float]


class Settings(TypedDict):
    limits: Limits


type Tree = dict[str, Tree] | list[Tree] | float
type Rates[T] = dict[str, T]


def limits_of(data: JsonIn[Limits]) -> str:
    """Show the limits."""
    return str(data.value)


def test_a_key_missing_is_a_refusal_never_a_traceback() -> None:
    assert run(limits_of, '{"cpu": 1, "share": 2}') == (0, "{'cpu': 1, 'share': 2.0}\n", "")
    assert run(limits_of, "{}") == (2, "", "\n".join([
        'error: <data>: "{}" is not a JSON text: $: needs the key "cpu"',
        "usage: app <data: json>",
        "see: app --help",
        "",
        ]))


@pytest.mark.parametrize(("kind", "text", "value"), [
    (float, "1", 1.0),
    (list[float], "[1, 2.5, -3]", [1.0, 2.5, -3.0]),
    (dict[str, float], '{"a": 1}', {"a": 1.0}),
    (Mapping[str, float], '{"a": 1}', {"a": 1.0}),
    (float | None, "1", 1.0),
    (Rates[float], '{"a": 1}', {"a": 1.0}),
    (Tree, '[1, {"a": [2]}]', [1.0, {"a": [2.0]}]),
    (dict[str, float] | list[float], "[1]", [1.0]),
    (list[int] | list[float], "[1, 2]", [1, 2]),            # they fit as they are
    (list[int] | list[float], "[1, 2.5]", [1.0, 2.5]),
    (list[int | float], "[1, 2.5]", [1, 2.5]),
    (object, "[1]", [1]),
    ])
def test_a_whole_number_is_a_float_where_one_is_asked_for(kind: Any, text: str, value: object) -> None:
    read = JsonIn[kind](text).value
    assert repr(read) == repr(value)                                        # 1 is not 1.0 here


@pytest.mark.parametrize(("kind", "text", "reason"), [
    (Settings, '{"limits": {}}', '$["limits"]: needs the key "cpu"'),
    (Settings, "{}", '$: needs the key "limits"'),
    (list[float], "[true, 1]", "$[0]: expected a number, found true or false (true)"),
    (dict[str, float] | None, '{"a": 1, "b": "x"}', '$["b"]: expected a number, found text ("x")'),
    (int | None, '"x"', '$: expected a whole number or null, found text ("x")'),
    (Tree, '{"a": ["x"]}', '$["a"][0]: expected an object or a list or a number, found text ("x")'),
    (dict[str, PositiveInt], '{"a": -1}', '$["a"]: expected a positive int (1 or more), found a whole number (-1)'),
    (
        dict[str, PositiveInt],
        '{"a": "5"}',
        '$["a"]: expected a positive int (1 or more), found text ("5"): write it without quotes: 5',
        ),
    (Annotated[int, Check(lambda x: x % 2 == 0)], "3", "$: found a whole number (3): failed check x % 2 == 0"),
    (list[Literal["a", "b"]], '["c"]', '$[0]: expected one of "a" | "b", found text ("c")'),
    (Literal[1], "2", "$: expected 1, found a whole number (2)"),
    (Literal[tuple(range(9))], "30", "$: expected one of 0 | 1 | 2 | 3 | 4 | ... | 8, found a whole number (30)"),
    (dict[Literal["a"], int], '{"b": 1}', '$: expected as a key "a", found text ("b")'),
    (dict[str, dict[str, str]], '{"a": {"[key]": 1}}', (
        '$["a"]["[key]"]: expected text, found a whole number (1): write it in quotes: "1"'
        )),
    (float, '"nan"', '$: expected a number, found text ("nan")'),           # NaN is no JSON without its quotes either
    (float, '"5"', '$: expected a number, found text ("5"): write it without quotes: 5'),
    (float, '"0.5"', '$: expected a number, found text ("0.5"): write it without quotes: 0.5'),
    (int, '"0.5"', '$: expected a whole number, found text ("0.5")'),
    (float, "1e999", "1e999 is too large: write a smaller number"),
    (object, "-1e999", "-1e999 is too large: write a smaller number"),
    (list[float], f"[{10 ** 400}]", f"{10 ** 400} is too large: write a smaller number"),
    (int, "9" * 5000, f"{'9' * 5000} is too large: write a smaller number"),
    (Tree, "[" * 900 + "1" + "]" * 900, "it is nested too deeply: flatten it"),
    ])
def test_what_is_wrong_is_said_without_contradiction(kind: Any, text: str, reason: str) -> None:
    with pytest.raises(ValueError) as caught:
        JsonIn[kind](text)
    assert str(caught.value) == reason


class _Size(IntEnum):
    SMALL = 1


@dataclass
class _Point:
    x: int


class _Placed(TypedDict):
    at: NotRequired[list[_Point]]


class _Chain(TypedDict):
    next: NotRequired["_Chain"]
    at: Path


class _Box[T](TypedDict):
    held: T


type _Nested = dict[str, _Nested] | list[_Nested] | Path | str


@pytest.mark.parametrize(("kind", "message"), [
    (tuple[int, str], (
        "JsonIn[tuple[int, str]]: JSON has no tuple, only lists, so nothing typed could be a tuple[int, str]. Write a "
        "list there: list[...]"
        )),
    (dict[str, set[int]] | None, (
        "JsonIn[dict[str, set[int]] | None]: JSON has no set, only lists, so nothing typed could be a set[int]. Write a "
        "list there: list[...]"
        )),
    (list[dict[int, str]], (
        "JsonIn[list[dict[int, str]]]: a JSON object's keys are text, so nothing typed could be a dict[int, str]. Write "
        "its keys as text: dict[str, str]"
        )),
    (dict[Email, int], (
        "JsonIn[dict[enforced.data_types.Email, int]]: a JSON object's keys are text, so nothing typed could be a "
        "dict[enforced.data_types.Email, int]. Write its keys as text: dict[str, int]"
        )),
    (list[date], (
        "JsonIn[list[datetime.date]]: JSON has no date, and nothing in it is converted. Write str there, and make the "
        "date from it in the command"
        )),
    (datetime | None, (
        "JsonIn[datetime.datetime | None]: JSON has no datetime, and nothing in it is converted. Write str there, and "
        "make the datetime from it in the command"
        )),
    (Email, (
        "JsonIn[Email]: JSON has no Email, and nothing in it is converted. Write str there, and make the Email from it "
        "in the command"
        )),
    (Port, (
        "JsonIn[Port]: JSON has no Port, and nothing in it is converted. Write int there, and make the Port from it in "
        "the command"
        )),
    (DataSize, (
        "JsonIn[DataSize]: JSON has no DataSize, and nothing in it is converted. Write str there, and make the DataSize "
        "from it in the command"
        )),
    (SecretStr, (
        "JsonIn[SecretStr]: JSON has no SecretStr, and nothing in it is converted. Write str | SecretStr there: it is "
        "read as text, and still never shown"
        )),
    (_Size, (
        "JsonIn[_Size]: JSON has no _Size, and nothing in it is converted. Write int there, and make the _Size from it "
        "in the command"
        )),
    (_Point, (
        "JsonIn[_Point]: JSON has no _Point, and nothing in it is converted. Write a TypedDict of its fields there, and "
        "make the _Point from it in the command"
        )),
    (_Placed, (
        "JsonIn[_Placed]: JSON has no _Point, and nothing in it is converted. Write a TypedDict of its fields there, and "
        "make the _Point from it in the command"
        )),
    (OrderedDict[str, int], (
        "JsonIn[collections.OrderedDict[str, int]]: JSON has no OrderedDict, and nothing in it is converted. Write "
        "dict[str, int] there, and make the OrderedDict from it in the command"
        )),
    (Callable[[int], int], (
        "JsonIn[collections.abc.Callable[[int], int]]: JSON has no Callable, and nothing in it is converted. Write what "
        "it is made from there (str, list[...], dict[str, ...]), and make the Callable in the command"
        )),
    (Literal[b"x"], (
        "JsonIn[Literal[b'x']]: JSON has none of the values of Literal[b'x']. Write values it has: Literal[\"...\"]"
        )),
    (_Box[int], (
        f"JsonIn[{__name__}._Box[int]]: {__name__}._Box[int] is a generic TypedDict, which no value can be checked "
        "against. Write a TypedDict with its types in place"
        )),
    (_Chain, (
        "JsonIn[_Chain]: JSON has no Path, and nothing in it is converted. Write str there, and make the Path from it in "
        "the command"
        )),
    ])
def test_a_type_no_json_is_read_as_is_refused(kind: Any, message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        JsonIn[kind]
    assert str(caught.value) == message


@pytest.mark.parametrize(("kind", "text", "value"), [
    (Path | str, '"a"', "a"),                                   # one of a union's is enough
    (list[int] | tuple[int, ...], "[1]", [1]),
    (dict[str, SecretStr | str], '{"a": "b"}', {"a": "b"}),
    (_Nested, '{"a": ["b"]}', {"a": ["b"]}),                    # an alias that holds itself, beside what is no JSON
    (Hashable, "1", 1),
    (Number, "2.5", 2.5),
    (SupportsInt, "1", 1),
    (Container[int], "[1]", [1]),
    (Literal["a", b"x"], '"a"', "a"),
    ], ids = str)
def test_a_type_some_json_is_read_as_is_accepted(kind: Any, text: str, value: object) -> None:
    assert JsonIn[kind](text).value == value


class _Marked(TypedDict):
    ratio: ReadOnly[float]
    count: NotRequired[ReadOnly[int]]


@pytest.mark.skipif(sys.version_info < (3, 13), reason = "enforced doesn't look inside typing_extensions' ReadOnly")
def test_a_read_only_key_is_read_as_its_type() -> None:
    assert repr(JsonIn[_Marked]('{"ratio": 1}').value) == "{'ratio': 1.0}"
    with pytest.raises(ValueError) as caught:
        JsonIn[_Marked]('{"ratio": 1, "count": "2"}')
    assert str(caught.value) == '$["count"]: expected a whole number, found text ("2"): write it without quotes: 2'


# ── drawn: the place bold, what was found red ────────────────────────────────────────────────

_BOLD, _RED, _OFF = "\x1b[1m", "\x1b[31m", "\x1b[0m"


def _terminal(function: Any, text: str) -> str:
    return Runner(Main(function), program = "app").invoke([text], terminal = True, width = 220).stderr


def test_on_a_terminal_each_place_is_bold_and_each_value_found_red() -> None:
    drawn = _terminal(limits, '{"cpu": "x", "memory": 2.5}')
    assert f'{_BOLD}$["cpu"]{_OFF}: expected a whole number, found {_RED}text ("x"){_OFF}' in drawn
    assert f'{_BOLD}$["memory"]{_OFF}: expected a whole number, found {_RED}a number with decimals (2.5){_OFF}' in drawn


def test_on_a_terminal_the_number_left_out_is_red() -> None:
    drawn = _terminal(ids, str(["x"] * 7).replace("'", '"'))
    assert f"; and {_RED}2{_OFF} more" in drawn
    assert drawn.count(_BOLD + "$[") == 5 and drawn.count(_RED + 'text ("x")') == 5


def test_a_fix_and_a_null_are_drawn_too() -> None:
    drawn = _terminal(labels, '{"a": 1, "b": null}')
    assert f'{_BOLD}$["a"]{_OFF}: expected text, found {_RED}a whole number (1){_OFF}: write it in quotes: "1"' in drawn
    assert f'{_BOLD}$["b"]{_OFF}: expected text, found {_RED}null{_OFF}' in drawn


def test_what_is_not_a_shape_problem_has_nothing_marked() -> None:
    drawn = _terminal(labels, "{bad")
    assert _RED not in drawn.split("usage:")[0].replace("\x1b[1;31m", "") and f"{_BOLD}$" not in drawn


def test_in_a_pipe_or_a_log_there_are_no_codes() -> None:
    code, out, err = run(ids, str(["x"] * 7).replace("'", '"'))
    assert "\x1b" not in err and "; and 2 more" in err.replace("\n", " ")


def test_the_marks_are_where_the_parts_are() -> None:
    marks = getattr(JsonIn[list[int]], "__kremy_marks__")('[1, "a", 2.5]')
    reason = '$[1]: expected a whole number, found text ("a"); $[2]: expected a whole number, found a number with decimals (2.5)'
    assert [(reason[start:end], style) for start, end, style in marks] == [
        ("$[1]", "bold"), ('text ("a")', "red"), ("$[2]", "bold"), ("a number with decimals (2.5)", "red"),
        ]
    assert getattr(JsonIn[list[int]], "__kremy_marks__")("[1, 2]") == ()           # nothing wrong
    assert getattr(JsonIn[list[int]], "__kremy_marks__")("[1,") == ()              # not JSON: no shape to mark


def test_the_help_says_json() -> None:
    assert Runner(Main(limits)).invoke("--help").stdout == "\n".join([
        "usage: app <data: json>",
        "",
        "Show the limits.",
        "",
        "Arguments",
        "  <data>, --data  JSON text  (required)",
        "",
        ])


# ── the pair of JsonOut ───────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("annotation", "value"), [
    (dict[str, str], {"env": "prod", "team": "ops"}),
    (dict[str, int], {"cpu": 2, "memory": 8}),
    (list[int], [1, 2, 3]),
    (dict[str, list[str]], {"a": ["x"], "b": []}),
    (dict[str, str], {}),
    (dict[str, str], {"naïve": "café ☕"}),
    ])
def test_what_json_out_prints_json_in_reads_back(annotation: Any, value: Any) -> None:
    printed = str(JsonOut(value))
    assert JsonIn[annotation](printed).value == value
    assert str(JsonOut(JsonIn[annotation](printed))) == printed             # and prints it again as it was


def test_a_command_prints_what_another_reads() -> None:
    def export() -> JsonOut[dict[str, int]]:
        return JsonOut({"a": 1, "b": 2})

    def load(data: JsonIn[dict[str, int]]) -> JsonOut[dict[str, int]]:
        return JsonOut(data.value)

    printed = Runner(Main(export)).invoke("").stdout.strip()
    assert Runner(Main(load)).invoke([printed]).stdout.strip() == printed


def test_any_json_is_read_as_object() -> None:
    assert JsonIn[object]('{"a": [1, {"b": null}], "c": 1.5, "d": true}').value == {
        "a": [1, {"b": None}], "c": 1.5, "d": True,
        }


def test_deep_and_huge_texts_are_refused_not_crashed() -> None:
    def take(data: JsonIn[list[int]]) -> str:
        return "ok"

    code, out, err = run(take, "[" * 100_000)
    assert (code, out) == (2, "") and "is not a JSON text:" in err
    code, out, err = run(take, "[" + "9" * 5_000 + "]")
    assert (code, out) == (2, "") and f"{'9' * 5_000}istoolarge:writeasmallernumberusage:" in "".join(err.split())
    assert run(take, "[1" + ", 1" * 50_000 + "]") == (0, "ok\n", "")


def test_threads_asking_for_one_type_get_one_class() -> None:
    import threading

    made: list[type] = []
    start = threading.Barrier(8)

    def ask() -> None:
        start.wait()
        made.append(JsonIn[dict[str, list[list[int] | None]]])

    threads = [threading.Thread(target = ask) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(made) == 8 and len({id(kind) for kind in made}) == 1


# ── from code ─────────────────────────────────────────────────────────────────────────────────

def test_a_value_that_is_no_text_is_refused_by_enforced() -> None:
    with pytest.raises(TypeError) as caught:
        JsonIn(3)                                                           # type: ignore[arg-type]
    assert str(caught.value) == "JsonIn transformer expects str, got int (Value: 3)"


def test_from_code_a_wrong_text_is_a_value_error_with_the_reason() -> None:
    with pytest.raises(ValueError) as caught:
        JsonIn("{bad")
    assert str(caught.value) == (
        "Expecting property name enclosed in double quotes at line 1, column 2: write JSON, with double quotes around "
        'every key and every text: {"name": "ana"}'
        )
    with pytest.raises(ValueError) as caught:
        JsonIn[list[int]]('["a"]')
    assert str(caught.value) == '$[0]: expected a whole number, found text ("a")'


def test_a_subscript_that_is_no_type_is_refused() -> None:
    with pytest.raises(TypeError) as caught:
        JsonIn[[]]                                                          # type: ignore[misc]
    assert str(caught.value) == "JsonIn[...] takes a type, got []"


def test_a_refused_shape_is_never_the_app_s_bug() -> None:
    #* enforced calls a transform's wrong output the app's bug (a KremyDefinitionError); a wrong text isn't.
    code, out, err = run(limits, '{"a": "x"}')
    assert (code, out) == (2, "") and "KremyDefinitionError" not in err


def test_a_type_variable_gives_the_generic_alias_not_a_class() -> None:
    from typing import TypeVar

    Shape = TypeVar("Shape")
    alias = getattr(JsonIn, "__class_getitem__")(Shape)                     # as in a generic signature, for any generic
    assert not isinstance(alias, type) and getattr(alias, "__args__", None) == (Shape,)


def test_the_wording_is_on_the_class() -> None:
    assert JsonIn.words == ("json", "JSON text") and JsonIn[list[int]].words == ("json", "JSON text")
