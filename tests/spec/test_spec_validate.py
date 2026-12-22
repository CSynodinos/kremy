"""
`kremy._spec.validate`: the rules a parameter must pass to be typed on a command line, and what is accepted.
Every refusal's message is asserted whole.
"""
from collections.abc import Callable, Iterable, Sequence
from enum import Enum
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from ipaddress import IPv4Network
from pathlib import Path
from typing import Annotated, Any, Literal, Optional
from uuid import UUID

from enforced import Transform
from enforced.data_types import Port, SecretStr

import pytest

from kremy._spec import KremyDefinitionError, Positional, build_function_spec, build_method_spec


def kwargs_(name: str, /, **options: str) -> None: ...
def bool_positional_default(force: bool = False, /) -> None: ...
def bool_plain_default(force: bool = True) -> None: ...
def optional_bool_positional(force: bool | None = None, /) -> None: ...
def private_positional(name: str, _cache: dict = {}, /) -> None: ...
def private_variadic(*_rest: str) -> None: ...
def private_no_default(*, _client: object) -> None: ...
def help_flag(*, help: str = "") -> None: ...
def h_flag(*, h: int = 0) -> None: ...
def bool_or_none(*, verbose: bool | None = None) -> None: ...
def optional_bool(*, verbose: Optional[bool] = None) -> None: ...
def bool_annotated(*, verbose: Annotated[bool, "a note"] = False) -> None: ...
def switch_no_default(*, verbose: bool) -> None: ...
def switch_true(*, cache: bool = True) -> None: ...
def switch_no_true(*, no_cache: bool = True) -> None: ...
def switch_only_no(*, no_: bool = True) -> None: ...
def switch_none(*, verbose: bool = None) -> None: ...  # type: ignore[assignment]
def switch_zero(*, verbose: bool = 0) -> None: ...  # type: ignore[assignment]


@pytest.mark.parametrize(
    ("fn", "message"),
    [
        (
            kwargs_,
            "kwargs_: **options can't be typed on the command line: no command line could name what it takes. Name "
            "each flag as a keyword-only parameter instead (after *)",
            ),
        (
            bool_positional_default,
            "bool_positional_default: force is a bool with a default before /, which can only be a switch, and a "
            "switch is typed by name. Move it after the /, or make it keyword-only: *, force: bool = False",
            ),
        (
            bool_plain_default,
            #* plain, with a default: a switch (2026-11-29), so a default of True is refused as for any switch
            "bool_plain_default: force is a switch, and a switch's default must be False (typing it always sets "
            "True): no_force: bool = False",
            ),
        (
            optional_bool_positional,
            "optional_bool_positional: force mixes bool with other types, and each word is read as one type. Write "
            "force: bool",
            ),
        (
            private_positional,
            "private_positional: _cache is positional, and a private name is never read from the command line. Make "
            "it keyword-only (after *): *, _cache = ...",
            ),
        (
            private_variadic,
            "private_variadic: *_rest is private, and a private name is never read from the command line. Remove it, "
            "or name it rest",
            ),
        (
            private_no_default,
            "private_no_default: _client has no default, and a private name is never read from the command line. "
            "Give it one: _client = ...",
            ),
        (
            help_flag,
            "help_flag: help would be typed --help, which kremy keeps for the help. Rename it",
            ),
        (
            h_flag,
            "h_flag: h would be typed -h, which kremy keeps for the help. Rename it",
            ),
        (
            bool_or_none,
            "bool_or_none: verbose mixes bool with other types, and a switch has two states: typed or not. Write "
            "verbose: bool = False",
            ),
        (
            optional_bool,
            "optional_bool: verbose mixes bool with other types, and a switch has two states: typed or not. Write "
            "verbose: bool = False",
            ),
        (
            bool_annotated,
            "bool_annotated: verbose wraps bool in Annotated, and only exactly bool makes a switch. Write verbose: "
            "bool = False",
            ),
        (
            switch_no_default,
            "switch_no_default: verbose is a switch and has no default. Write verbose: bool = False",
            ),
        (
            switch_true,
            "switch_true: cache is a switch, and a switch's default must be False (typing it always sets True): "
            "no_cache: bool = False",
            ),
        (
            switch_no_true,
            "switch_no_true: no_cache is a switch, and a switch's default must be False (typing it always sets True): "
            "cache: bool = False",
            ),
        (
            switch_only_no,                                 # nothing is left once its no_ is taken off
            "switch_only_no: no_ is a switch, and a switch's default must be False (typing it always sets True): "
            "no_no_: bool = False",
            ),
        (
            switch_none,
            "switch_none: verbose is a switch, and a switch's default must be False (typing it always sets True). "
            "Write verbose: bool = False",
            ),
        (
            switch_zero,
            "switch_zero: verbose is a switch, and a switch's default must be False (typing it always sets True). "
            "Write verbose: bool = False",
            ),
        ],
    ids = lambda value: value.__name__ if callable(value) else None,
    )
def test_parameter_is_refused(fn: Callable[..., object], message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(fn)
    assert str(caught.value) == message


def test_refused_in_a_method_names_the_class() -> None:
    class Status:
        def show(self, *, port: bool = True) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        build_method_spec(Status.show, path = ("status", "show"))
    assert str(caught.value) == (
        "Status.show: port is a switch, and a switch's default must be False (typing it always sets True): no_port: "
        "bool = False"
        )


def test_first_refusal_in_signature_order() -> None:
    def two_wrongs(force: bool = False, /, **options: str) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(two_wrongs)
    assert str(caught.value).startswith("two_wrongs: force is a bool with a default before /")


def test_positionals_named_h_and_help_are_accepted() -> None:
    #* Before / and *args, a positional is typed by place only: these are never -h or --help.
    def show(h: int, help: str = "", /, *rest: str) -> None: ...

    spec = build_function_spec(show)
    assert [p.name for p in spec.positionals] == ["h", "help", "rest"]


def optional_annotated_bool(*, v: Optional[Annotated[bool, "a note"]] = None) -> None: ...
def private_bare_variadic(*_: str) -> None: ...
def private_positional_no_default(_token: str, /) -> None: ...
def kwargs_private(**_options: str) -> None: ...


@pytest.mark.parametrize(
    ("fn", "message"),
    [
        (
            optional_annotated_bool,
            "optional_annotated_bool: v mixes bool with other types, and a switch has two states: typed or not. "
            "Write v: bool = False",
            ),
        (
            private_bare_variadic,
            "private_bare_variadic: *_ is private, and a private name is never read from the command line. Remove "
            "it, or name it args",
            ),
        (
            private_positional_no_default,
            "private_positional_no_default: _token is positional, and a private name is never read from the command "
            "line. Make it keyword-only (after *): *, _token = ...",
            ),
        #* **kwargs is refused before its name is read as private.
        (
            kwargs_private,
            "kwargs_private: **_options can't be typed on the command line: no command line could name what it "
            "takes. Name each flag as a keyword-only parameter instead (after *)",
            ),
        ],
    ids = lambda value: value.__name__ if callable(value) else None,
    )
def test_more_parameters_refused(fn: Callable[..., object], message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(fn)
    assert str(caught.value) == message


def test_variadic_bool_is_accepted() -> None:
    #* An item of *args is read from text as a bool: no switch could say it.
    def mask(*bits: bool) -> None: ...

    assert build_function_spec(mask).positionals == (
        Positional(name = "bits", annotation = bool, default = (), variadic = True),
        )


def test_variadic_annotated_bool_is_accepted() -> None:
    def mask(*bits: Annotated[bool, "a note"]) -> None: ...

    assert build_function_spec(mask).positionals[0].variadic


def variadic_bool_union(*bits: bool | None) -> None: ...
def double_flag(*, dry__run: bool = False) -> None: ...
def double_positional(source__path: str, /) -> None: ...
def double_variadic(*more__names: str) -> None: ...
def triple_flag(*, a___b: int = 0) -> None: ...
def trailing_clash(*, type: str = "", type_: str = "") -> None: ...
def trailing_one_letter_clash(*, x: int = 0, x_: int = 0) -> None: ...
def help_by_trailing(*, help_: str = "") -> None: ...
def h_by_trailing(*, h_: int = 0) -> None: ...
def not_imported(x: "Nowhere", /) -> None: ...  # type: ignore[name-defined]  # noqa: F821


@pytest.mark.parametrize(
    ("fn", "message"),
    [
        (
            variadic_bool_union,
            "variadic_bool_union: *bits mixes bool with other types, and each word is read as one type. Write "
            "*bits: bool",
            ),
        (
            double_flag,
            "double_flag: dry__run has a double underscore. Use one: dry_run",
            ),
        (
            double_positional,
            "double_positional: source__path has a double underscore. Use one: source_path",
            ),
        (
            double_variadic,
            "double_variadic: more__names has a double underscore. Use one: more_names",
            ),
        (
            triple_flag,
            "triple_flag: a___b has a double underscore. Use one: a_b",
            ),
        (
            trailing_clash,
            "trailing_clash: type and type_ would both be typed --type. Rename one of them",
            ),
        (
            trailing_one_letter_clash,
            "trailing_one_letter_clash: x and x_ would both be typed -x. Rename one of them",
            ),
        (
            help_by_trailing,
            "help_by_trailing: help_ would be typed --help, which kremy keeps for the help. Rename it",
            ),
        (
            h_by_trailing,
            "h_by_trailing: h_ would be typed -h, which kremy keeps for the help. Rename it",
            ),
        (
            not_imported,
            "not_imported: an annotation can't be resolved: name 'Nowhere' is not defined. Import it where "
            "not_imported is defined",
            ),
        ],
    ids = lambda value: value.__name__ if callable(value) else None,
    )
def test_rest_of_m1_refused(fn: Callable[..., object], message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(fn)
    assert str(caught.value) == message


def test_private_names_keep_their_own_rule() -> None:
    #* A leading _ (a dunder too) is never on the command line: __ in it isn't refused.
    def command(*, __cache: dict = {}, _a__b: int = 0) -> None: ...

    assert build_function_spec(command).flags == ()


def fixed_flag(*, point: tuple[int, int] = (0, 0)) -> None: ...
def fixed_mixed(*, pair: tuple[int, str] | None = None) -> None: ...
def fixed_empty(*, nothing: tuple[()] = ()) -> None: ...
def fixed_args(*point: tuple[int, int]) -> None: ...
def fixed_annotated(*, point: Annotated[tuple[int, int], "a note"] = (0, 0)) -> None: ...


@pytest.mark.parametrize(
    "fn",
    [fixed_flag, fixed_mixed, fixed_empty, fixed_args, fixed_annotated],
    ids = lambda value: value.__name__,
    )
def test_fixed_length_tuple_is_refused(fn: Callable[..., object]) -> None:
    name = next(iter(fn.__annotations__))
    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(fn)
    assert str(caught.value) == (
        f"{fn.__name__}: {name} is a fixed-length tuple, and each word on the command line is one value. Write "
        "tuple[T, ...] for several of one type, or one parameter per item"
        )


def plain_true(cache: bool = True) -> None: ...
def plain_no_true(no_cache: bool = True) -> None: ...
def plain_none(verbose: bool = None) -> None: ...  # type: ignore[assignment]
def plain_or_none(verbose: bool | None = None) -> None: ...
def plain_annotated(verbose: Annotated[bool, "a note"] = False) -> None: ...
def plain_help(help: bool = False) -> None: ...
def plain_h(h: bool = False) -> None: ...
def plain_before_args(name: str, loud: bool = False, *rest: str) -> None: ...
def plain_switch_only_before_args(loud: bool = False, *rest: str) -> None: ...
def two_plain_before_args(loud: bool = False, quiet: bool = False, *rest: str) -> None: ...
def plain_clash(type: bool = False, *, type_: bool = False) -> None: ...
def plain_private(_debug: bool = False) -> None: ...
def plain_double(dry__run: bool = False) -> None: ...


@pytest.mark.parametrize(
    ("fn", "message"),
    [
        (
            plain_true,
            "plain_true: cache is a switch, and a switch's default must be False (typing it always sets True): "
            "no_cache: bool = False",
            ),
        (
            plain_no_true,
            "plain_no_true: no_cache is a switch, and a switch's default must be False (typing it always sets True): "
            "cache: bool = False",
            ),
        (
            plain_none,
            "plain_none: verbose is a switch, and a switch's default must be False (typing it always sets True). "
            "Write verbose: bool = False",
            ),
        (
            plain_or_none,
            "plain_or_none: verbose mixes bool with other types, and a switch has two states: typed or not. Write "
            "verbose: bool = False",
            ),
        (
            plain_annotated,
            "plain_annotated: verbose wraps bool in Annotated, and only exactly bool makes a switch. Write verbose: "
            "bool = False",
            ),
        (
            plain_help,
            "plain_help: help would be typed --help, which kremy keeps for the help. Rename it",
            ),
        (
            plain_h,
            "plain_h: h would be typed -h, which kremy keeps for the help. Rename it",
            ),
        (
            plain_before_args,
            "plain_before_args: loud would be a switch, but it comes before *rest, which Python fills only once every "
            "parameter before it is typed by place. Move it after *rest, where it is keyword-only: def "
            "plain_before_args(..., *rest, loud: bool = False)",
            ),
        (
            plain_switch_only_before_args,
            "plain_switch_only_before_args: loud would be a switch, but it comes before *rest, which Python fills "
            "only once every parameter before it is typed by place. Move it after *rest, where it is keyword-only: "
            "def plain_switch_only_before_args(..., *rest, loud: bool = False)",
            ),
        #* the first plain switch is named
        (
            two_plain_before_args,
            "two_plain_before_args: loud would be a switch, but it comes before *rest, which Python fills only once "
            "every parameter before it is typed by place. Move it after *rest, where it is keyword-only: def "
            "two_plain_before_args(..., *rest, loud: bool = False)",
            ),
        (
            plain_clash,
            "plain_clash: type and type_ would both be typed --type. Rename one of them",
            ),
        #* private: the positional's rule, as before (a private name is never on the command line)
        (
            plain_private,
            "plain_private: _debug is positional, and a private name is never read from the command line. Make it "
            "keyword-only (after *): *, _debug = ...",
            ),
        (
            plain_double,
            "plain_double: dry__run has a double underscore. Use one: dry_run",
            ),
        ],
    ids = lambda value: value.__name__ if callable(value) else None,
    )
def test_plain_switch_refused(fn: Callable[..., object], message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(fn)
    assert str(caught.value) == message


@pytest.mark.parametrize(
    ("source", "message"),
    [
        (
            "def named_help(help: str) -> None: ...",
            "named_help: help would be typed --help, which kremy keeps for the help. Rename it, or put it before / to "
            "type it by place only",
            ),
        (
            "def named_h(name: str, h: int = 0) -> None: ...",
            "named_h: h would be typed -h, which kremy keeps for the help. Rename it, or put it before / to type it "
            "by place only",
            ),
        (
            "def clash(type: str, *, type_: str = '') -> None: ...",
            "clash: type and type_ would both be typed --type. Rename one of them",
            ),
        (
            "def clash_positionals(x: str, x_: str = '') -> None: ...",
            "clash_positionals: x and x_ would both be typed -x. Rename one of them",
            ),
        (
            "def clash_switch(n: int, n_: bool = False) -> None: ...",
            "clash_switch: n and n_ would both be typed -n. Rename one of them",
            ),
        ],
    )
def test_a_positional_typed_by_name_is_refused_where_a_flag_would_be(source: str, message: str) -> None:
    namespace: dict[str, object] = {}
    exec(source, namespace)
    function = next(value for key, value in namespace.items() if key != "__builtins__")
    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(function)  # type: ignore[arg-type]
    assert str(caught.value) == message


def test_a_positional_by_place_only_shares_no_name_with_flags() -> None:
    #* Before /, a positional is never typed by name: a flag may take the same form.
    def command(type: str, /, *, type_: str = "") -> None: ...

    spec = build_function_spec(command)
    assert ([p.form for p in spec.positionals], [f.form for f in spec.flags]) == ([""], ["--type"])


class Level(Enum):
    LOW = 1
    HIGH = 2


class Pos:
    def __init__(self, s: str) -> None:
        self.s = s


class Words(Transform[str, list[str]]):
    """Words split on commas."""

    @classmethod
    def transform(cls, raw: str) -> list[str]:
        return raw.split(",")


_FIX = (
    "which no command line can type: no text is read as one. Make it a Transform[str, {0}] that builds one from the "
    "text, or give it a type read from text (text, a number, a path, a date, a duration, an Enum, a Literal)"
    )


_DICT_POSITIONAL = (
    "p is a dict, and only a flag is typed as KEY=VALUE pairs: a positional is one word each. Make it a flag: *, p: "
    "dict[str, str]"
    )


@pytest.mark.parametrize(("annotation", "said"), [
    (Pos, "p is a Pos, " + _FIX.format("Pos")),
    (dict[str, str], _DICT_POSITIONAL),
    (dict, _DICT_POSITIONAL),
    (IPv4Network, "p is an IPv4Network, " + _FIX.format("IPv4Network")),    # "an" before a vowel
    (list[Pos], "p is a Pos (in list[test_spec_validate.Pos]), " + _FIX.format("Pos")),
    (Pos | None, "p is a Pos (in test_spec_validate.Pos | None), " + _FIX.format("Pos")),
    (Annotated[Pos, "a note"], "p is a Pos (in Annotated[test_spec_validate.Pos, 'a note']), " + _FIX.format("Pos")),
    ])
def test_a_type_no_text_makes_is_refused(annotation: object, said: str) -> None:
    namespace: dict[str, object] = {"annotation": annotation}
    exec("def f(p: annotation, /) -> None: ...", namespace)
    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(namespace["f"])               # type: ignore[arg-type]
    assert str(caught.value) == f"f: {said}"


@pytest.mark.parametrize("annotation", [
    str, int, float, bytes, Path, timedelta, date, datetime, time, Decimal, Fraction, UUID,
    Literal["a", "b"], Level, Port, SecretStr, Words, Any, object, Sequence[str], Iterable[Path], Sequence,
    list[int], set[str], frozenset[int], tuple[str, ...], list, int | None, int | Pos, Annotated[int, "a note"],
    ])
def test_a_type_read_from_text_is_accepted(annotation: object) -> None:
    namespace: dict[str, object] = {"annotation": annotation}
    exec("def f(*, x: annotation = None) -> None: ...", namespace)
    build_function_spec(namespace["f"])                   # type: ignore[arg-type]


def test_a_class_s_flag_of_no_text_is_refused_and_its_private_state_is_not() -> None:
    from kremy import BaseApp, flag
    from kremy._app import build_app_spec

    class Ok(BaseApp):
        _client: Pos = Pos("x")                     # the app's own state: never typed, never checked

        def go(self) -> None: ...

    class Bad(BaseApp):
        env: Pos = flag(default_factory = lambda: Pos("x"))

        def go(self) -> None: ...

    build_app_spec(Ok)
    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(Bad)
    assert str(caught.value) == "Bad: env is a Pos, " + _FIX.format("Pos")
