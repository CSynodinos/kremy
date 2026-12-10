"""
`kremy._values.bind`: from what was typed, as text, to the arguments a command is called with.

The valid side: each kind of annotation converted from text. The other side: which `ValueProblem`s each wrong line
gives, by their parts (their wording is `test_errors_values.py`'s). enforced is used as installed.
"""
from collections.abc import Callable
from datetime import date, timedelta
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal, Optional
from types import SimpleNamespace

import pytest
from enforced import InvalidDataError, Transform
from enforced.data_types import Port, SecretStr

from kremy._values.bind import BoundCall, ValueProblem, ValueProblems, bind_parameters
from kremy._scan import scan_commandspec
from kremy._spec import CommandSpec, KremyDefinitionError, get_function_spec, get_method_spec


def bind(fn: Callable[..., object], argv: list[str]) -> BoundCall:
    spec = get_function_spec(fn)
    return bind_parameters(spec, scan_commandspec(spec, argv))


def problems(fn: Callable[..., object], argv: list[str]) -> list[tuple[str, int | None, str, str | None, str]]:
    """The problems a line gives, as (typed_as, item, kind, text, expected)."""
    spec = get_function_spec(fn)
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scan_commandspec(spec, argv))
    assert caught.value.spec is spec
    return [(p.typed_as, p.item, p.kind, p.text, p.expected) for p in caught.value.problems]


class Colour(Enum):
    RED = "red"
    BLUE = "blue"


class Seconds(Transform[int, int]):
    @classmethod
    def transform(cls, raw: int) -> int:
        return raw * 1000


# ── the valid side: each kind of annotation from text ─────────────────────────────────────────

@pytest.mark.parametrize(
    ("annotation", "text", "value"),
    [
        (int, "42", 42),
        (int, "-3", -3),
        (float, "2.5", 2.5),
        (float, "-1e3", -1000.0),
        (str, "hello", "hello"),
        (str, "", ""),
        (Port, "8080", Port(8080)),
        (Literal["json", "toml"], "toml", "toml"),
        (Colour, "blue", Colour.BLUE),
        (Path, "/tmp/x", Path("/tmp/x")),
        (timedelta, "1h30m", timedelta(hours = 1, minutes = 30)),
        (date, "2026-11-28", date(2026, 11, 28)),
        (int | None, "7", 7),
        (Annotated[int, "a note"], "5", 5),
        ],
    )
def test_a_value_flag_from_text(annotation: object, text: str, value: object) -> None:
    def command(*, x) -> None: ...

    command.__annotations__ = {"x": annotation}
    assert bind(command, [f"-x={text}"]) == BoundCall(args = (), kwargs = {"x": value})


def test_a_positional_from_text() -> None:
    def command(n: int, ratio: float = 1.0, /) -> None: ...

    assert bind(command, ["3", "0.5"]) == BoundCall(args = (3, 0.5), kwargs = {})


def test_optional_positional_not_typed_is_left_to_the_default() -> None:
    def command(n: int, ratio: float = 1.0, /) -> None: ...

    assert bind(command, ["3"]) == BoundCall(args = (3,), kwargs = {})


def test_switches() -> None:
    def command(*, loud: bool = False, quiet: bool = False) -> None: ...

    assert bind(command, ["--loud"]) == BoundCall(args = (), kwargs = {"loud": True})


def test_flags_not_typed_are_left_to_the_defaults() -> None:
    #* Python applies the defaults when the command is called: nothing is passed for them.
    def command(*, steps: int = 1, region: str = "eu", tags: list[str] = []) -> None: ...

    assert bind(command, []) == BoundCall(args = (), kwargs = {})


def test_unannotated_is_text_untouched() -> None:
    #* No annotation: never checked or converted, its default passed as written.
    def ping(host, /, *, count = 3, loud = False) -> None: ...

    assert bind(ping, ["example.org", "--count", "007", "--loud", "yes"]) == BoundCall(
        args = ("example.org",),
        kwargs = {"count": "007", "loud": "yes"},
        )


def test_secret_is_kept_secret() -> None:
    def login(*, token: SecretStr) -> None: ...

    bound = bind(login, ["--token", "hunter2"])
    token = bound.kwargs["token"]
    assert isinstance(token, SecretStr)
    assert "hunter2" not in repr(token)


def test_transform_gives_the_instance() -> None:
    #* The command gets the instance and reads .value itself.
    def wait(*, timeout: Seconds) -> None: ...

    (timeout,) = bind(wait, ["--timeout", "5"]).kwargs.values()
    assert isinstance(timeout, Seconds)
    assert timeout.value == 5000


# ── repeated flags and *args ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("annotation", "value"),
    [
        (list[int], [1, 2, 2]),
        (set[int], {1, 2}),
        (frozenset[int], frozenset({1, 2})),
        (tuple[int, ...], (1, 2, 2)),
        (list[int] | None, [1, 2, 2]),
        (Optional[set[int]], {1, 2}),
        (Annotated[list[int], "a note"], [1, 2, 2]),
        #* a bare one is a collection of text, its items as typed
        (list, ["1", "2", "2"]),
        (tuple, ("1", "2", "2")),
        ],
    )
def test_a_repeated_flag(annotation: object, value: object) -> None:
    def command(*, n) -> None: ...

    command.__annotations__ = {"n": annotation}
    assert bind(command, ["-n", "1", "-n=2", "-n", "2"]).kwargs == {"n": value}


def test_list_or_none_not_typed_is_left_to_the_default() -> None:
    def command(*, n: list[int] | None = None) -> None: ...

    assert bind(command, []) == BoundCall(args = (), kwargs = {})


_EIGHT_SPELLINGS = ["yes", "no", "on", "off", "true", "false", "1", "0"]
_THEIR_VALUES = [True, False, True, False, True, False, True, False]


def test_list_of_bool_in_eight_spellings() -> None:
    def mask(*, bit: list[bool] = []) -> None: ...

    argv = [word for spelling in _EIGHT_SPELLINGS for word in ("--bit", spelling)]
    assert bind(mask, argv).kwargs == {"bit": _THEIR_VALUES}


def test_variadic_bool_in_eight_spellings() -> None:
    def mask(*bits: bool) -> None: ...

    assert bind(mask, _EIGHT_SPELLINGS) == BoundCall(args = tuple(_THEIR_VALUES), kwargs = {})


def test_variadic_ints_after_fixed_positionals() -> None:
    def total(label: str, /, *numbers: int) -> None: ...

    assert bind(total, ["sum", "1", "-2", "3"]) == BoundCall(args = ("sum", 1, -2, 3), kwargs = {})


# ── the call: bound arguments call the command; the check never calls it ─────────────────────

def test_bound_call_calls_the_function() -> None:
    def greet(name: str, times: int = 1, /, *, loud: bool = False) -> str:
        return " ".join([f"HELLO {name.upper()}!" if loud else f"Hello {name}"] * times)

    bound = bind(greet, ["Ana", "2", "--loud"])
    assert greet(*bound.args, **bound.kwargs) == "HELLO ANA! HELLO ANA!"


def test_binding_never_calls_the_command() -> None:
    calls: list[object] = []

    def record(n: int, /) -> None:
        calls.append(n)

    bind(record, ["5"])
    assert calls == []


def test_method_without_self() -> None:
    class Deploy:
        region = "eu"

        def rollback(self, *, steps: int = 1) -> str:
            return f"rolled {self.region} back by {steps}"

        def run(self, tag: str, /, *, dry_run: bool = False) -> str:
            return f"{tag} {dry_run}"

    spec = get_method_spec(Deploy.run, command_sequence = ("deploy", "run"))
    bound = bind_parameters(spec, scan_commandspec(spec, ["v1", "--dry-run"]))
    assert bound == BoundCall(args = ("v1",), kwargs = {"dry_run": True})
    assert Deploy.run(Deploy(), *bound.args, **bound.kwargs) == "v1 True"

    spec = get_method_spec(Deploy.rollback, command_sequence = ("deploy", "rollback"))
    bound = bind_parameters(spec, scan_commandspec(spec, ["--steps", "2"]))
    assert bound == BoundCall(args = (), kwargs = {"steps": 2})
    assert Deploy.rollback(Deploy(), *bound.args, **bound.kwargs) == "rolled eu back by 2"


def test_method_problems_are_named_without_self() -> None:
    class Deploy:
        def rollback(self, *, steps: int = 1) -> None: ...

    spec = get_method_spec(Deploy.rollback, command_sequence = ("deploy", "rollback"))
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scan_commandspec(spec, ["--steps", "two"]))
    assert [(p.typed_as, p.kind, p.text) for p in caught.value.problems] == [("--steps", "type", "two")]


# ── which problems a wrong line gives ─────────────────────────────────────────────────────────

def test_a_flag_and_a_positional() -> None:
    def command(n: int, /, *, steps: int = 1) -> None: ...

    assert problems(command, ["x", "--steps", "two"]) == [
        ("<n>", None, "type", "x", "int"),
        ("--steps", None, "type", "two", "int"),
        ]


def test_invalid_value_of_a_type_model() -> None:
    def command(*, port: Port = Port(80)) -> None: ...

    assert problems(command, ["--port", "99999"]) == [("--port", None, "invalid", "99999", "Port")]


@pytest.mark.parametrize(
    ("annotation", "text", "kind", "expected"),
    [
        (Literal["json", "toml"], "yaml", "type", "Literal['json', 'toml']"),
        (Colour, "green", "type", "Colour"),
        (timedelta, "soon", "invalid", "timedelta"),
        (date, "tomorrow", "type", "date"),
        (float, "abc", "type", "float"),
        (Seconds, "x", "type", "Seconds"),
        ],
    )
def test_problem_kinds(annotation: object, text: str, kind: str, expected: str) -> None:
    def command(*, x) -> None: ...

    command.__annotations__ = {"x": annotation}
    ((typed_as, item, got_kind, got_text, got_expected),) = problems(command, ["-x", text])
    assert (typed_as, item, got_kind, got_text) == ("-x", None, kind, text)
    assert got_expected                                 # enforced names it: the help's wording rewrites it
    assert expected in got_expected or got_expected in expected


def test_items_of_a_list_flag() -> None:
    def command(*, n: list[int] = []) -> None: ...

    assert problems(command, ["-n", "1", "-n", "x", "-n", "2", "-n", "y"]) == [
        ("-n", 1, "type", "x", "int"),
        ("-n", 3, "type", "y", "int"),
        ]


@pytest.mark.parametrize("annotation", [set[int], frozenset[int], tuple[int, ...]])
def test_items_of_a_set_or_tuple_flag(annotation: object) -> None:
    #* enforced>=0.2.1: the failing item, not the container.
    def command(*, n) -> None: ...

    command.__annotations__ = {"n": annotation}
    assert problems(command, ["-n", "1", "-n", "x"]) == [("-n", 1, "type", "x", "int")]


def test_items_of_variadic_are_counted_among_its_words() -> None:
    def total(label: str, /, *numbers: int) -> None: ...

    assert problems(total, ["sum", "1", "x", "2", "y"]) == [
        ("<numbers>", 1, "type", "x", "int"),
        ("<numbers>", 3, "type", "y", "int"),
        ]


def test_list_of_bool_refuses_a_ninth_spelling() -> None:
    def mask(*, bit: list[bool] = []) -> None: ...

    assert problems(mask, ["--bit", "yes", "--bit", "maybe"]) == [("--bit", 1, "type", "maybe", "bool")]


def test_required_flags_not_given() -> None:
    def deploy(*, token: str, region: str = "eu", tags: list[str]) -> None: ...

    assert problems(deploy, []) == [
        ("--token", None, "missing", None, "str"),
        ("--tags", None, "missing", None, "list[str]"),
        ]


def test_every_problem_at_once_in_parameter_order() -> None:
    #* enforced's order isn't relied on: kremy sorts by the signature, then by item.
    def command(a: int, b: int = 0, /, *rest: int, x: int = 0, tags: list[int] = [], token: str) -> None: ...

    assert problems(command, ["--tags", "q", "-x", "w", "e", "r", "1", "t", "--tags", "y"]) == [
        ("<a>", None, "type", "e", "int"),
        ("<b>", None, "type", "r", "int"),
        ("<rest>", 1, "type", "t", "int"),
        ("-x", None, "type", "w", "int"),
        ("--tags", 0, "type", "q", "int"),
        ("--tags", 1, "type", "y", "int"),
        ("--token", None, "missing", None, "str"),
        ]


def test_secret_text_is_never_kept() -> None:
    #* A secret is never echoed back, whatever was wrong with it.
    def login(*, token: Optional[Annotated[SecretStr, "a note"]] = None, n: int = 0) -> None: ...

    spec = get_function_spec(login)
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scan_commandspec(spec, ["-n", "x"]))
    assert [(p.typed_as, p.text) for p in caught.value.problems] == [("-n", "x")]

    from kremy._values.bind import is_secret
    assert is_secret(SecretStr)
    assert is_secret(SecretStr | None)
    assert is_secret(Optional[Annotated[SecretStr, "a note"]])
    assert is_secret(list[SecretStr])
    assert not is_secret(str)


def test_the_reason_is_kept_whole() -> None:
    def command(*, steps: int = 1) -> None: ...

    spec = get_function_spec(command)
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scan_commandspec(spec, ["--steps", "two"]))
    (problem,) = caught.value.problems
    assert problem == ValueProblem(
        name = "steps",
        typed_as = "--steps",
        item = None,
        kind = "type",
        text = "two",
        expected = "int",
        reason = "expected type: 'int', got type 'str'",
        )
    assert str(caught.value) == "--steps: expected type: 'int', got type 'str'"


# ── a default its annotation refuses is the developer's mistake ───────────────────────────────

def test_bad_default_is_a_definition_error() -> None:
    def command(*, n: int = "many") -> None: ...  # type: ignore[assignment]

    with pytest.raises(KremyDefinitionError) as caught:
        bind(command, [])
    assert str(caught.value) == (
        "command: the default of n doesn't fit its annotation: expected type: 'int', got type 'str'. Fix the default"
        )


def test_bad_default_wins_over_the_values_typed() -> None:
    #* enforced checks the defaults first and stops there: a value problem can't be reported past a bad default.
    def command(*, n: int = "many", m: int = 0) -> None: ...  # type: ignore[assignment]

    with pytest.raises(KremyDefinitionError):
        bind(command, ["-m", "x"])


def test_a_problem_about_the_call_itself_is_not_a_value_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    #* A problem with no parameter in its loc can't come from a value typed: it is kremy's bug, raised whole.
    import kremy._values.bind as bind_module

    def broken(record_spec: dict[str, Any]) -> tuple[tuple[object, ...], dict[str, object]]:
        error = InvalidDataError("something about the call")
        monkeypatch.setattr(error, "errors", lambda: [{"type": "binding", "loc": [], "msg": "can't bind"}])
        raise error

    monkeypatch.setattr(bind_module, "_DeepLaxValidator", SimpleNamespace(validate_record = broken))

    def command(n: int, /) -> None: ...

    with pytest.raises(InvalidDataError, match = "something about the call"):
        bind(command, ["1"])


def test_spec_kept_on_the_problems() -> None:
    def command(*, n: int = 0) -> None: ...

    spec: CommandSpec = get_function_spec(command)
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scan_commandspec(spec, ["-n", "x"]))
    assert caught.value.spec is spec


def _at_least_eight(text: object) -> bool:
    return len(text) >= 8  # type: ignore[arg-type]


def test_a_failing_secret_is_never_echoed() -> None:
    #* enforced's problem holds the raw secret as its input: kremy keeps no text for it, and no message shows it.
    def login(*, token: Annotated[SecretStr, _at_least_eight], user: Annotated[str, _at_least_eight]) -> None: ...

    spec = get_function_spec(login)
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scan_commandspec(spec, ["--token", "hunter2", "--user", "ana"]))
    assert [(p.typed_as, p.kind, p.text) for p in caught.value.problems] == [
        ("--token", "invalid", None),
        ("--user", "invalid", "ana"),
        ]
    assert "hunter2" not in str(caught.value)
    assert all("hunter2" not in repr(problem) for problem in caught.value.problems)


# ── what the review found untested (2026-11-28) ───────────────────────────────────────────────

def test_wrapped_function_binds_through_the_wrapper() -> None:
    import functools

    def deco(f: Callable[..., object]) -> Callable[..., object]:
        @functools.wraps(f)
        def wrapper(*args: object, **kwargs: object) -> object:
            return f(*args, **kwargs)
        return wrapper

    @deco
    def greet(name: str, times: int = 1, /, *, loud: bool = False) -> tuple[str, int, bool]:
        return (name, times, loud)

    bound = bind(greet, ["Ana", "2", "--loud"])
    assert bound == BoundCall(args = ("Ana", 2), kwargs = {"loud": True})
    assert greet(*bound.args, **bound.kwargs) == ("Ana", 2, True)
    assert problems(greet, ["Ana", "x"]) == [("<times>", None, "type", "x", "int")]


def test_async_def_binds_as_a_def() -> None:
    #* Binding never calls it, so nothing is awaited here: running it is Main's (asyncio.run).
    async def ping(host: str, /, *, count: int = 3) -> None: ...

    assert bind(ping, ["example.org", "--count", "5"]) == BoundCall(args = ("example.org",), kwargs = {"count": 5})
    assert problems(ping, ["h", "--count", "z"]) == [("--count", None, "type", "z", "int")]


def test_unannotated_variadic_is_text() -> None:
    def echo(*words) -> None: ...

    assert bind(echo, ["1", "-2", "x"]) == BoundCall(args = ("1", "-2", "x"), kwargs = {})


def test_bad_default_of_a_positional() -> None:
    def command(n: int = "many", /) -> None: ...  # type: ignore[assignment]

    with pytest.raises(KremyDefinitionError) as caught:
        bind(command, [])
    assert str(caught.value) == (
        "command: the default of n doesn't fit its annotation: expected type: 'int', got type 'str'. Fix the default"
        )


def test_bad_default_of_a_method_names_its_class() -> None:
    class Status:
        def show(self, *, port: int = "http") -> None: ...  # type: ignore[assignment]

    spec = get_method_spec(Status.show, command_sequence = ("status", "show"))
    with pytest.raises(KremyDefinitionError) as caught:
        bind_parameters(spec, scan_commandspec(spec, []))
    assert str(caught.value) == (
        "Status.show: the default of port doesn't fit its annotation: expected type: 'int', got type 'str'. Fix "
        "the default"
        )


def test_private_parameters_are_left_to_their_defaults() -> None:
    #* A private name is never on the command line nor in the record: its default isn't checked, and never passed.
    def command(n: int, /, *, _cache: dict = None, verbose: bool = False) -> None: ...  # type: ignore[assignment]

    assert bind(command, ["3"]) == BoundCall(args = (3,), kwargs = {})


def test_a_method_with_a_variadic() -> None:
    class Status:
        def show(self, *services: str, port: int = 8080) -> tuple[tuple[str, ...], int]:
            return (services, port)

    spec = get_method_spec(Status.show, command_sequence = ("status", "show"))
    bound = bind_parameters(spec, scan_commandspec(spec, ["web", "api", "--port", "1"]))
    assert bound == BoundCall(args = ("web", "api"), kwargs = {"port": 1})
    assert Status().show(*bound.args, **bound.kwargs) == (("web", "api"), 1)
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scan_commandspec(spec, ["web", "--port", "x"]))
    assert [(p.typed_as, p.text) for p in caught.value.problems] == [("--port", "x")]


def test_a_method_with_nothing_typed() -> None:
    class Deploy:
        def check(self) -> str:
            return "ok"

    spec = get_method_spec(Deploy.check, command_sequence = ("check",))
    bound = bind_parameters(spec, scan_commandspec(spec, []))
    assert bound == BoundCall(args = (), kwargs = {})
    assert Deploy().check(*bound.args, **bound.kwargs) == "ok"


def test_a_required_bool_positional_in_eight_spellings() -> None:
    def deploy(force: bool, /) -> None: ...

    for spelling, value in zip(_EIGHT_SPELLINGS, _THEIR_VALUES):
        assert bind(deploy, [spelling]) == BoundCall(args = (value,), kwargs = {})
    assert problems(deploy, ["maybe"]) == [("<force>", None, "type", "maybe", "bool")]


# ── a plain bool with a default is a switch: what comes after it is passed by name (2026-11-29) ─

def test_a_positional_after_a_plain_switch_is_passed_by_name() -> None:
    def deploy(tag: str, dry_run: bool = False, replicas: int = 1) -> tuple[str, bool, int]:
        return (tag, dry_run, replicas)

    bound = bind(deploy, ["v1", "3", "--dry-run"])
    assert bound == BoundCall(args = ("v1",), kwargs = {"replicas": 3, "dry_run": True})
    #* by place, 3 would have gone to dry_run
    assert deploy(*bound.args, **bound.kwargs) == ("v1", True, 3)


def test_a_positional_after_a_plain_switch_not_typed_keeps_its_default() -> None:
    def deploy(tag: str, dry_run: bool = False, replicas: int = 1) -> tuple[str, bool, int]:
        return (tag, dry_run, replicas)

    bound = bind(deploy, ["v1"])
    assert bound == BoundCall(args = ("v1",), kwargs = {})
    assert deploy(*bound.args, **bound.kwargs) == ("v1", False, 1)


def test_a_problem_after_a_plain_switch_is_named_as_the_positional() -> None:
    def deploy(tag: str, dry_run: bool = False, replicas: int = 1) -> None: ...

    assert problems(deploy, ["v1", "many"]) == [("<replicas>", None, "type", "many", "int")]


def test_a_plain_switch_first_is_not_taken_for_self() -> None:
    #* Its first parameter is a flag, not a missing positional: no stand-in for self is given.
    def command(verbose: bool = False, n: int = 0) -> tuple[bool, int]:
        return (verbose, n)

    bound = bind(command, ["5", "--verbose"])
    assert bound == BoundCall(args = (), kwargs = {"n": 5, "verbose": True})
    assert command(*bound.args, **bound.kwargs) == (True, 5)


def test_a_plain_switch_in_a_method() -> None:
    class Deploy:
        def run(self, tag: str, dry_run: bool = False, replicas: int = 1) -> tuple[str, bool, int]:
            return (tag, dry_run, replicas)

    spec = get_method_spec(Deploy.run, command_sequence = ("deploy", "run"))
    bound = bind_parameters(spec, scan_commandspec(spec, ["v1", "--dry-run", "2"]))
    assert bound == BoundCall(args = ("v1",), kwargs = {"replicas": 2, "dry_run": True})
    assert Deploy.run(Deploy(), *bound.args, **bound.kwargs) == ("v1", True, 2)


def test_several_positionals_after_plain_switches() -> None:
    def command(a: str, loud: bool = False, b: int = 0, quiet: bool = False, c: str = "") -> tuple[object, ...]:
        return (a, loud, b, quiet, c)

    bound = bind(command, ["x", "2", "y", "--quiet"])
    assert command(*bound.args, **bound.kwargs) == ("x", False, 2, True, "y")


# ── a plain positional is typed by place or by name (2026-11-29) ──────────────────────────────

def test_positionals_typed_by_name_are_given_by_place_when_they_can_be() -> None:
    def greet(name: str, times: int = 1) -> tuple[str, int]:
        return (name, times)

    for argv in (["--name", "Ana", "--times", "3"], ["--times", "3", "--name", "Ana"], ["Ana", "--times", "3"]):
        bound = bind(greet, argv)
        assert bound == BoundCall(args = ("Ana", 3), kwargs = {}), argv
        assert greet(*bound.args, **bound.kwargs) == ("Ana", 3)


def test_the_words_by_place_fill_what_wasnt_named() -> None:
    def greet(name: str, times: int = 1) -> tuple[str, int]:
        return (name, times)

    bound = bind(greet, ["--name", "Ana", "3"])
    assert bound == BoundCall(args = ("Ana", 3), kwargs = {})


def test_after_a_default_left_out_the_rest_is_given_by_name() -> None:
    def command(a: int, b: int = 1, c: int = 2) -> tuple[int, int, int]:
        return (a, b, c)

    bound = bind(command, ["5", "-c", "3"])
    assert bound == BoundCall(args = (5,), kwargs = {"c": 3})
    assert command(*bound.args, **bound.kwargs) == (5, 1, 3)


def test_one_before_slash_by_place_and_one_after_by_name() -> None:
    def command(a: int = 0, /, b: int = 1) -> tuple[int, int]:
        return (a, b)

    bound = bind(command, ["-b", "4"])
    assert bound == BoundCall(args = (), kwargs = {"b": 4})
    assert command(*bound.args, **bound.kwargs) == (0, 4)


def test_one_named_before_args_is_given_by_place() -> None:
    #* Python fills *args only once every parameter before it is given by place: kremy builds the call that way.
    def copy(src: str, *rest: str) -> tuple[str, tuple[str, ...]]:
        return (src, rest)

    bound = bind(copy, ["--src", "a", "b", "c"])
    assert bound == BoundCall(args = ("a", "b", "c"), kwargs = {})
    assert copy(*bound.args, **bound.kwargs) == ("a", ("b", "c"))


def test_after_a_plain_switch_a_positional_named_is_given_by_name() -> None:
    def deploy(tag: str, dry_run: bool = False, replicas: int = 1) -> tuple[str, bool, int]:
        return (tag, dry_run, replicas)

    bound = bind(deploy, ["--replicas", "3", "--tag", "v1"])
    assert bound == BoundCall(args = ("v1",), kwargs = {"replicas": 3})
    assert deploy(*bound.args, **bound.kwargs) == ("v1", False, 3)


def test_a_problem_is_named_as_it_was_typed() -> None:
    def greet(name: str, times: int = 1) -> None: ...

    assert problems(greet, ["Ana", "--times", "x"]) == [("--times", None, "type", "x", "int")]
    assert problems(greet, ["Ana", "x"]) == [("<times>", None, "type", "x", "int")]


def test_a_required_bool_positional_typed_by_name() -> None:
    def deploy(force: bool) -> bool:
        return force

    assert bind(deploy, ["--force", "yes"]) == BoundCall(args = (True,), kwargs = {})
    assert problems(deploy, ["--force", "maybe"]) == [("--force", None, "type", "maybe", "bool")]


def test_a_method_positional_typed_by_name() -> None:
    class Deploy:
        def run(self, tag: str, replicas: int = 1) -> tuple[str, int]:
            return (tag, replicas)

    spec = get_method_spec(Deploy.run, command_sequence = ("run",))
    bound = bind_parameters(spec, scan_commandspec(spec, ["--replicas", "2", "v1"]))
    assert bound == BoundCall(args = ("v1", 2), kwargs = {})
    assert Deploy().run(*bound.args, **bound.kwargs) == ("v1", 2)
