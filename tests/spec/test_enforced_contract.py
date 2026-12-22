"""
What kremy reads of enforced, held here: each kind of problem in `InvalidDataError.errors()` kremy words, with the
keys it reads (`type`, `loc`, `input`, `msg`, `ctx`'s `expected` and `reason`), `Transform.wrong_output` as
`TextTransform` uses it, and `to_json`'s text and refusals as `JsonOut` reads them. A change in enforced fails here,
by name, instead of making kremy's messages vaguer.
"""
from datetime import timedelta
from typing import Any

import pytest
from enforced import InvalidDataError, Transform, to_json, validate, with_options
from enforced.data_types import Port, SecretStr


_VALUES = with_options(coerce = True, deep = True)                 # what kremy reads a value typed with


class Duration(Transform[str, int]):
    @classmethod
    def transform(cls, raw: str) -> int:
        raise ValueError("not a duration: write it as 30s")


def count(*, n: int) -> None: ...
def port(*, p: Port) -> None: ...
def sizes(*, n: list[int]) -> None: ...
def wait(*, d: Duration) -> None: ...
def placed(n: int, /) -> None: ...
def defaulted(*, n: int = "many") -> None: ...                     # type: ignore[assignment]


def _problems(
    target: Any, record: dict[str, Any], *, args: list[object] | None = None, **kwargs: object,
    ) -> list[dict[str, Any]]:
    with pytest.raises(InvalidDataError) as caught:
        _VALUES.validate_record({"object_name": target, "record": record, "args": args or [], "kwargs": kwargs})
    return caught.value.errors()                                    # type: ignore[return-value]


def _read(problem: dict[str, Any]) -> dict[str, Any]:
    """What kremy reads of a problem: its kind, where, what was typed, and the context's expected and reason."""
    context = problem.get("ctx") or {}
    return {
        "type": problem["type"],
        "loc": problem["loc"],
        "input": problem.get("input"),
        "expected": context.get("expected"),
        "reason": context.get("reason"),
        }


@pytest.mark.parametrize(("target", "record", "args", "kwargs", "read"), [
    (count, {"n": int}, [], {"n": "two"},
     {"type": "type", "loc": ["n"], "input": "two", "expected": "int", "reason": None}),
    (placed, {"n": int}, ["two"], {},
     {"type": "type", "loc": ["n"], "input": "two", "expected": "int", "reason": None}),
    (sizes, {"n": list[int]}, [], {"n": ["1", "x"]},                # an item: its index after the name
     {"type": "type", "loc": ["n", 1], "input": "x", "expected": "int", "reason": None}),
    (port, {"p": Port}, [], {"p": "70000"},
     {"type": "invalid", "loc": ["p"], "input": "70000", "expected": "Port",
      "reason": "must be between 1 and 65535"}),
    (wait, {"d": Duration}, [], {"d": "x"},                         # a transform's ValueError: its reason
     {"type": "invalid", "loc": ["d"], "input": "x", "expected": "Duration",
      "reason": "not a duration: write it as 30s"}),
    (count, {"n": int}, [], {},
     {"type": "missing", "loc": ["n"], "input": None, "expected": "int", "reason": None}),
    ])
def test_a_value_s_problem(
    target: Any, record: dict[str, Any], args: list[object], kwargs: dict[str, object], read: dict[str, Any],
    ) -> None:
    [problem] = _problems(target, record, args = args, **kwargs)
    assert _read(problem) == read
    assert isinstance(problem["msg"], str) and problem["msg"]


def test_every_problem_of_a_call_at_once() -> None:
    def two(*, n: int, p: Port) -> None: ...

    problems = _problems(two, {"n": int, "p": Port}, n = "x", p = "0")
    assert [_read(problem)["loc"] for problem in problems] == [["n"], ["p"]]


def test_a_default_its_annotation_refuses() -> None:
    #* kremy's KremyDefinitionError: the default is the developer's; its text is enforced's msg.
    [problem] = _problems(defaulted, {"n": int})
    assert (problem["type"], problem["loc"]) == ("default", ["n"])
    assert problem["msg"] == "expected type: 'int', got type 'str'"


def test_a_problem_of_the_call_itself_names_no_parameter() -> None:
    #* kremy re-raises it whole, as its own bug: no value typed is wrong.
    [problem] = _problems(count, {"n": int}, args = ["1"], n = "1")
    assert problem["loc"] == []


def test_the_options_parse_text_and_items() -> None:
    assert _VALUES.validate_record({"object_name": sizes, "record": {"n": list[int]}, "kwargs": {"n": ["1", "2"]}}) == (
        (), {"n": [1, 2]},
        )


# ── Transform.wrong_output ───────────────────────────────────────────────────

class _Broken(Exception):
    pass


class Halves(Transform[str, list[float]]):
    seen: list[tuple[object, ...]] = []

    @classmethod
    def transform(cls, raw: str) -> list[float]:
        return [raw]                                                # type: ignore[list-item]

    @classmethod
    def wrong_output(cls, raw: str, out: object, expected: str) -> BaseException:
        cls.seen.append((raw, out, expected))
        return _Broken(f"{cls.__name__} broke")


def test_wrong_output_is_given_the_word_what_came_back_and_out_as_text() -> None:
    Halves.seen.clear()
    with pytest.raises(_Broken, match = "^Halves broke$"):
        Halves("x")
    assert Halves.seen == [("x", ["x"], "list[float]")]


def test_what_wrong_output_returns_passes_every_conversion() -> None:
    #* Never taken for a value's refusal, even through a list's conversion: the class's bug, raised as it is.
    @validate(deep = True)
    def take(values: list[Halves]) -> None: ...

    with pytest.raises(_Broken):
        take(["x"])                                                 # type: ignore[list-item]


def test_wrong_output_is_not_called_for_what_converts() -> None:
    class Whole(Transform[str, float]):
        @classmethod
        def transform(cls, raw: str) -> float:
            return int(raw)

        @classmethod
        def wrong_output(cls, raw: str, out: object, expected: str) -> BaseException:
            raise AssertionError("called")

    held = Whole("10").value
    assert (held, type(held)) == (10.0, float)


# ── to_json's refusals, as JsonOut reads them ────────────────────────────────

@pytest.mark.parametrize(("value", "start"), [
    ([{"total": timedelta(1)}], "to_json: a timedelta can't be written as JSON at [0].total: "),
    (b"ab", "to_json: a bytes can't be written as JSON: "),
    ({"counts": {(1, 2): 3}}, "to_json: a key must be text or a number, got a tuple at counts: "),
    ])
def test_to_json_names_a_type_it_can_t_write_and_where(value: object, start: str) -> None:
    #* JsonOut reads what and where from this start, and leaves out the repr after it.
    with pytest.raises(TypeError) as caught:
        to_json(value)
    assert str(caught.value).startswith(start)


def test_to_json_refuses_nan_and_a_loop_with_a_value_error() -> None:
    loop: list[object] = []
    loop.append(loop)
    with pytest.raises(ValueError) as nan:
        to_json(float("nan"))
    with pytest.raises(ValueError) as looped:
        to_json(loop)
    assert str(nan.value).startswith("to_json: ")
    assert str(looped.value) == "to_json: the value contains itself at [0]"


def test_to_json_writes_one_line_and_masks_a_secret() -> None:
    assert to_json({"a": [1, 2], "s": SecretStr("x"), "ü": "é"}) == '{"a": [1, 2], "s": "**********", "ü": "é"}'
    assert to_json({"s": SecretStr("x")}, reveal_secrets = True) == '{"s": "x"}'
