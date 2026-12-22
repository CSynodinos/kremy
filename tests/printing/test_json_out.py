"""
`JsonOut[T]`: a command's result printed as one line of JSON by `enforced.to_json`, the same on a terminal and in a
pipe; a list or a generator of them is JSON Lines. What JSON can't hold is refused where the app made it, exit 1.
"""
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
import inspect
import json

import pytest
from enforced.data_types import Port, SecretStr

from kremy import BaseApp, CommandGroup, JsonOut, KremyDefinitionError, Main
from kremy.testing import Runner, plain_text
from cases.app_cases import app_with


class Colour(Enum):
    RED = "red"


@dataclass
class Order:
    id: int
    total: object


def _printed(value: object, **options: bool) -> str:
    def command() -> JsonOut[object]:
        return JsonOut(value, **options)

    result = Runner(Main(command)).invoke([])
    assert (result.exit_code, result.stderr) == (0, "")
    return result.stdout


# ── what it writes ───────────────────────────────────────────────────────────

@pytest.mark.parametrize(("value", "line"), [
    ({"write-docs": 2, "fix-ci": 3}, '{"write-docs": 2, "fix-ci": 3}'),
    (Order(1, 2.5), '{"id": 1, "total": 2.5}'),
    ([1, 2], "[1, 2]"),                                             # one line, an array: never a line per item
    ({"nested": {"a": [1, {"b": None}]}}, '{"nested": {"a": [1, {"b": null}]}}'),
    ({"port": Port(8080)}, '{"port": 8080}'),                       # a TypeModel as its value
    ({"colour": Colour.RED}, '{"colour": "red"}'),
    ({"day": date(2026, 12, 9), "at": datetime(2026, 12, 9, 9, 30)},
     '{"day": "2026-12-09", "at": "2026-12-09T09:30:00"}'),
    ({"file": Path("data/in.csv")}, '{"file": %s}' % json.dumps(str(Path("data/in.csv")))),    # the platform's form
    ({"name": "Ελένη ü"}, '{"name": "Ελένη ü"}'),                     # non-ASCII kept as it is
    ("text", '"text"'),
    (None, "null"),
    ])
def test_one_line_of_json(value: object, line: str) -> None:
    assert _printed(value) == f"{line}\n"


def test_a_secret_is_always_masked() -> None:
    login = {"user": "ana", "password": SecretStr("s3cret")}
    assert _printed(login) == '{"user": "ana", "password": "**********"}\n'


def test_a_secret_is_revealed_only_by_the_app_unwrapping_it() -> None:
    password = SecretStr("s3cret")
    assert _printed({"user": "ana", "password": password.get_secret_value()}) == '{"user": "ana", "password": "s3cret"}\n'


def test_its_value_text_and_repr() -> None:
    data = {"a": 1}
    out = JsonOut(data)
    assert (out.value is data, str(out), repr(out)) == (True, '{"a": 1}', 'JsonOut({"a": 1})')


def test_equal_when_it_writes_the_same_text() -> None:
    login = {"password": SecretStr("s3cret")}
    assert JsonOut({"a": 1, "b": [2]}) == JsonOut({"a": 1, "b": [2]})
    assert JsonOut({"a": 1}) != JsonOut({"a": 2})
    assert JsonOut({"a": 1, "b": 2}) != JsonOut({"b": 2, "a": 1})          # another order is another line printed
    assert JsonOut(login) != JsonOut({"password": "s3cret"})
    assert JsonOut([1]) != [1]                                              # only another JsonOut
    assert len({JsonOut({"a": 1}), JsonOut({"a": 1}), JsonOut({"a": 2})}) == 2


def test_the_same_text_on_a_terminal() -> None:
    def command() -> JsonOut[dict[str, int]]:
        return JsonOut({"a": 1})

    result = Runner(Main(command)).invoke([], terminal = True)
    assert result.stdout == '{"a": 1}\n'                            # no colour, no pretty printing


def test_a_list_of_them_is_json_lines() -> None:
    def command() -> list[JsonOut[dict[str, int]]]:
        return [JsonOut({"n": 1}), JsonOut({"n": 2})]

    assert Runner(Main(command)).invoke([]).stdout == '{"n": 1}\n{"n": 2}\n'


def test_a_generator_of_them_is_json_lines_as_it_yields() -> None:
    def command() -> Iterator[JsonOut[Order]]:
        for number in (1, 2):
            yield JsonOut(Order(number, number * 1.5))

    assert Runner(Main(command)).invoke([]).stdout == '{"id": 1, "total": 1.5}\n{"id": 2, "total": 3.0}\n'


def test_a_class_app_s_command() -> None:
    class Shop(BaseApp):
        pass

    class Stock(CommandGroup[Shop]):
        def stats(self) -> JsonOut[dict[str, int]]:
            return JsonOut({"apples": 3})

    assert Runner(Main(app_with(Shop, [Stock]))).invoke("stock stats").stdout == '{"apples": 3}\n'


@pytest.mark.parametrize("annotation", [
    "JsonOut[dict[str, int]]", "JsonOut", "Iterator[JsonOut[Order]]", "list[JsonOut[dict[str, int]]]",
    "JsonOut[Order] | None",
    ])
def test_its_return_annotations_build(annotation: str) -> None:
    namespace: dict[str, object] = {"JsonOut": JsonOut, "Iterator": Iterator, "Order": Order}
    exec(f"def command() -> {annotation}: ...", namespace)
    Main(namespace["command"])                                      # type: ignore[arg-type]


# ── what JSON can't hold: the app's bug, at its line ─────────────────────────

_CONVERT = "Convert it first: text, a number, a bool, None, a list, a dict, or a dataclass of these"


@pytest.mark.parametrize(("value", "message"), [
    (timedelta(minutes = 5), f"JsonOut can't write the value: a timedelta has no JSON form. {_CONVERT}"),
    ({"raw": b"ab"}, f"JsonOut can't write raw: a bytes has no JSON form. {_CONVERT}"),
    ([Order(1, 2), Order(2, timedelta(1))], f"JsonOut can't write [1].total: a timedelta has no JSON form. {_CONVERT}"),
    ({"my key": [b"x"]}, f"JsonOut can't write my key[0]: a bytes has no JSON form. {_CONVERT}"),
    #* a key with ": " in it, and a value whose repr has one: the place is the value's own
    ({"a: b": [b"x: y"]}, f"JsonOut can't write a: b[0]: a bytes has no JSON form. {_CONVERT}"),
    ({"a": Order(1, {"b: c": b"d: e"})}, f"JsonOut can't write a.total.b: c: a bytes has no JSON form. {_CONVERT}"),
    ({"n": float("nan")}, "JsonOut can't write the value: Out of range float values are not JSON compliant: nan (NaN "
                          "and the infinities are no JSON). Write None or text in its place"),
    ])
def test_what_json_can_t_hold_is_refused_where_it_is_made(value: object, message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        JsonOut(value)
    assert str(caught.value) == message


@pytest.mark.parametrize(("value", "where"), [
    ({(1, 2): "x"}, "the value"),
    ({"counts": {(1, 2): 3}}, "counts"),
    ({"a: b": {(1, 2): 3}}, "a: b"),
    ({"a: b": {("c: d", 2): 3}}, "a: b"),
    ])
def test_a_key_that_isn_t_text_is_refused(value: object, where: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        JsonOut(value)
    assert str(caught.value) == (
        f"JsonOut can't write {where}: a key is text or a number, and this one is a tuple. Make it text"
        )


def test_a_value_inside_itself_is_refused() -> None:
    loop: list[object] = []
    loop.append(loop)
    with pytest.raises(KremyDefinitionError) as caught:
        JsonOut(loop)
    assert str(caught.value) == (
        "JsonOut can't write the value: the value contains itself at [0]. Write a copy without the loop"
        )


def test_the_refusal_points_at_the_app_s_line() -> None:
    def stats() -> JsonOut[dict[str, object]]:
        return JsonOut({"wait": timedelta(1)})

    line = inspect.getsourcelines(stats)[1] + 1
    result = Runner(Main(stats)).invoke([], env = {"KREMY_DEBUG": None})
    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr == (
        f"KremyDefinitionError: JsonOut can't write wait: a timedelta has no JSON form. {_CONVERT}\n"
        f"  at tests/printing/test_json_out.py:{line}, in "
        "test_the_refusal_points_at_the_app_s_line.<locals>.stats\n"
        )


def test_a_generator_s_lines_before_a_refusal_are_kept() -> None:
    def orders() -> Iterator[JsonOut[Order]]:
        yield JsonOut(Order(1, 2.5))
        yield JsonOut(Order(2, timedelta(1)))
        yield JsonOut(Order(3, 1.0))

    result = Runner(Main(orders)).invoke([], env = {"KREMY_DEBUG": None})
    assert (result.exit_code, result.stdout) == (1, '{"id": 1, "total": 2.5}\n')
    assert result.stderr.splitlines()[0] == (
        f"KremyDefinitionError: JsonOut can't write total: a timedelta has no JSON form. {_CONVERT}"
        )
    assert ", in test_a_generator_s_lines_before_a_refusal_are_kept.<locals>.orders" in result.stderr


def test_with_debug_the_refusal_s_traceback() -> None:
    def stats() -> JsonOut[timedelta]:
        return JsonOut(timedelta(1))

    stderr = plain_text(Runner(Main(stats)).invoke([], env = {"KREMY_DEBUG": "1"}).stderr)
    assert "Traceback (most recent call last):" in stderr
    assert "return JsonOut(timedelta(1))" in stderr


def test_there_is_no_reveal_secrets() -> None:
    with pytest.raises(TypeError):
        JsonOut({"a": 1}, reveal_secrets = True)                    # type: ignore[call-arg]


# ── a dict returned bare stays refused, its fix naming JsonOut ───────────────

def test_a_bare_dict_s_fix_names_json_out() -> None:
    def counts() -> dict[str, int]: ...

    with pytest.raises(KremyDefinitionError) as caught:
        Main(counts)
    assert str(caught.value) == (
        "counts returns dict[str, int], which can't be printed: its text would be its repr. Return a str (or "
        "something with a __str__ of its own), format it, or return JsonOut(value) to print it as JSON"
        )
