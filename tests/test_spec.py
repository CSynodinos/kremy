"""
`kremy._spec`: what `Main` builds from a function or a method (`PLAN_function_app.md`, M1).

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
import functools

from enforced import Transform
from enforced.data_types import Port, SecretStr

import pytest

from kremy._spec import (
    REQUIRED,
    UNANNOTATED,
    CommandSpec,
    KremyDefinitionError,
    Flag,
    Positional,
    _arg_docs_from_docstring,
    get_function_spec,
    get_method_spec,
    flag_form,
    )


# ── flag_form ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("name", "form"),
    [
        ("n", "-n"),
        ("x", "-x"),
        ("verbose", "--verbose"),
        ("dry_run", "--dry-run"),
        ("no_cache_at_all", "--no-cache-at-all"),
        ("v2", "--v2"),
        ],
    )
def test_flag_form(name: str, form: str) -> None:
    assert flag_form(name) == form


# ── a function: the whole spec ────────────────────────────────────────────────────────────────

def greet(name: str, times: int = 1, /, *extra: str, loud: bool = False, tags: list[str], _cache: dict = {}) -> str:
    """
    Say hello to NAME.

    Args:
        name (str): Who to greet.
        times: How many
            times, on two lines.
        *extra: More names.
        loud: Shout it.
        tags: Labels; repeat to add several.

    Returns:
        str: The greeting.
    """
    return name


def test_function_whole_spec() -> None:
    assert get_function_spec(greet) == CommandSpec(
        command_sequence = (),
        target = greet,
        positionals = (
            Positional(name = "name", annotation = str, default = REQUIRED, doc = "Who to greet."),
            Positional(name = "times", annotation = int, default = 1, doc = "How many times, on two lines."),
            Positional(name = "extra", annotation = str, default = (), variadic = True, doc = "More names."),
            ),
        flags = (
            Flag(
                name = "loud",
                form = "--loud",
                annotation = bool,
                kind = "switch",
                default = False,
                owner = "greet",
                doc = "Shout it.",
                ),
            Flag(
                name = "tags",
                form = "--tags",
                annotation = list[str],
                kind = "list",
                default = REQUIRED,
                owner = "greet",
                doc = "Labels; repeat to add several.",
                ),
            ),
        doc = (
            "Say hello to NAME.\n\nArgs:\n    name (str): Who to greet.\n    times: How many\n        times, on two lines."
            "\n    *extra: More names.\n    loud: Shout it.\n    tags: Labels; repeat to add several.\n\nReturns:\n"
            "    str: The greeting."
            ),
        )


def test_function_with_no_parameters_and_no_doc() -> None:
    def status() -> None: ...

    assert get_function_spec(status) == CommandSpec(command_sequence = (), target = status, positionals = (), flags = (), doc = "")


def test_plain_parameter_is_a_positional() -> None:
    def copy(source: str, target: str) -> None: ...

    spec = get_function_spec(copy)
    assert [p.name for p in spec.positionals] == ["source", "target"]
    assert spec.flags == ()


class Colour(Enum):
    RED = "red"
    BLUE = "blue"


@pytest.mark.parametrize(
    ("annotation", "kind"),
    [
        (bool, "switch"),
        (int, "value"),
        (str, "value"),
        (Literal["json", "toml"], "value"),
        (Colour, "value"),
        (int | None, "value"),
        (list[int], "list"),
        (Annotated[list[int], "a note"], "list"),
        (Annotated[Annotated[list[str], "a"], "b"], "list"),
        (tuple[int, ...], "list"),
        ],
    )
def test_flag_kind(annotation: object, kind: str) -> None:
    def command(*, flag = None) -> None: ...

    command.__annotations__ = {"flag": annotation}
    if annotation is bool:
        command.__kwdefaults__ = {"flag": False}
    (only,) = get_function_spec(command).flags
    assert only.kind == kind
    assert only.annotation == annotation


# ── no annotation: text, untouched (decision 3) ───────────────────────────────────────────────

def test_unannotated_parameters_are_text() -> None:
    def ping(host, /, *, loud = False, count = 3) -> None: ...

    spec = get_function_spec(ping)
    assert spec.positionals == (Positional(name = "host", annotation = UNANNOTATED, default = REQUIRED),)
    #* Never a switch: only exactly bool makes one, so `loud = False` takes a value.
    assert [(f.name, f.annotation, f.kind, f.default) for f in spec.flags] == [
        ("loud", UNANNOTATED, "value", False),
        ("count", UNANNOTATED, "value", 3),
        ]


# ── private names ─────────────────────────────────────────────────────────────────────────────

def test_private_keyword_only_with_a_default_is_left_out() -> None:
    def build(target: str, /, *, _cache: dict = {}, fast: bool = False) -> None: ...

    spec = get_function_spec(build)
    assert [f.name for f in spec.flags] == ["fast"]


# ── what a function may be ────────────────────────────────────────────────────────────────────

def test_async_def_is_a_function() -> None:
    async def ping(host: str, /, *, count: int = 3) -> None: ...

    spec = get_function_spec(ping)
    assert spec.target is ping
    assert [p.name for p in spec.positionals] == ["host"]


def test_wrapped_function_is_read_through_wrapped() -> None:
    @functools.wraps(greet)
    def wrapper(*args: object, **kwargs: object) -> object:
        return greet(*args, **kwargs)  # type: ignore[arg-type]

    spec = get_function_spec(wrapper)
    assert spec.target is wrapper                       # the wrapper is what runs
    assert spec == CommandSpec(
        command_sequence = (),
        target = wrapper,
        positionals = get_function_spec(greet).positionals,
        flags = get_function_spec(greet).flags,
        doc = get_function_spec(greet).doc,
        )


class Deploy:
    """Put a release on the servers."""

    def run(self, tag: str, /, *, dry_run: bool = False) -> None:
        """
        Deploy the release TAG.

        Args:
            tag: The tag of the release to deploy.
            dry_run: Simulate it.
        """


class CallMe:
    def __call__(self, x: str) -> None: ...


def _builtin() -> Callable[..., object]:
    return print


@pytest.mark.parametrize(
    ("given", "message"),
    [
        (
            lambda x: x,
            "Main takes a function written with def or async def, got a lambda: write it as a def, with a name and "
            "annotations",
            ),
        (
            functools.partial(greet, "Ana"),
            "Main takes a function written with def or async def, got a functools.partial: write a def that calls it",
            ),
        (
            print,
            "Main takes a function written with def or async def, got the builtin print: write a def that calls it",
            ),
        (
            Deploy().run,
            "Main takes a function written with def or async def, got a bound method (Deploy().run): write a def that "
            "calls it",
            ),
        (
            CallMe(),
            "Main takes a function written with def or async def, got an object of type CallMe: write a def that "
            "calls it",
            ),
        (
            Deploy,
            "Main takes a function written with def or async def, got the class Deploy: write a def",
            ),
        ],
    ids = ["lambda", "partial", "builtin", "bound method", "callable object", "class"],
    )
def test_not_a_function_is_refused(given: object, message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        get_function_spec(given)  # type: ignore[arg-type]
    assert str(caught.value) == message


# ── a method ──────────────────────────────────────────────────────────────────────────────────

def test_method_whole_spec() -> None:
    assert get_method_spec(Deploy.run, command_sequence = ("deploy", "run")) == CommandSpec(
        command_sequence = ("deploy", "run"),
        target = Deploy.run,
        positionals = (
            Positional(name = "tag", annotation = str, default = REQUIRED, doc = "The tag of the release to deploy."),
            ),
        flags = (
            Flag(
                name = "dry_run",
                form = "--dry-run",
                annotation = bool,
                kind = "switch",
                default = False,
                owner = "Deploy.run",                   # the label a message names it by (2026-12-06; was "run")
                doc = "Simulate it.",
                ),
            ),
        doc = "Deploy the release TAG.\n\nArgs:\n    tag: The tag of the release to deploy.\n    dry_run: Simulate it.",
        )


def test_method_described_twice_is_the_same_and_left_unchanged() -> None:
    import inspect

    before = inspect.signature(Deploy.run)
    first = get_method_spec(Deploy.run, command_sequence = ("deploy", "run"))
    assert get_method_spec(Deploy.run, command_sequence = ("deploy", "run")) == first
    assert inspect.signature(Deploy.run) == before


def test_wrapped_method_drops_self() -> None:
    def deco(f: Callable[..., object]) -> Callable[..., object]:
        @functools.wraps(f)
        def wrapper(*args: object, **kwargs: object) -> object:
            return f(*args, **kwargs)
        return wrapper

    class Group:
        @deco
        def rollback(self, *, steps: int = 1) -> None:
            """Go back STEPS releases."""

    spec = get_method_spec(Group.rollback, command_sequence = ("group", "rollback"))
    assert spec.positionals == ()
    assert [(f.form, f.default) for f in spec.flags] == [("--steps", 1)]
    assert spec.doc == "Go back STEPS releases."


class Odd:
    @staticmethod
    def nothing() -> None: ...

    def keyword_first(*, x: int = 1) -> None: ...  # type: ignore[misc]


@pytest.mark.parametrize(
    ("given", "message"),
    [
        (
            Deploy().run,
            "get_method_spec takes the function in the class (Deploy.run), got a bound method (Deploy().run)",
            ),
        (
            print,
            "get_method_spec takes a function stored in a class, got the builtin print",
            ),
        (
            Odd.nothing,
            "Odd.nothing has no self: a command method takes self first: def nothing(self, ...)",
            ),
        (
            Odd.keyword_first,
            "Odd.keyword_first has no self: a command method takes self first: def keyword_first(self, ...)",
            ),
        ],
    ids = ["bound method", "builtin", "staticmethod without parameters", "keyword-only first"],
    )
def test_not_a_method_is_refused(given: object, message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        get_method_spec(given, command_sequence = ("x",))  # type: ignore[arg-type]
    assert str(caught.value) == message


# ── parameters refused ────────────────────────────────────────────────────────────────────────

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
def switch_none(*, verbose: bool = None) -> None: ...  # type: ignore[assignment]
def switch_zero(*, verbose: bool = 0) -> None: ...  # type: ignore[assignment]


@pytest.mark.parametrize(
    ("fn", "message"),
    [
        (
            kwargs_,
            "kwargs_: **options can't be given on the command line: no command line could name what it takes. Name "
            "each flag as a keyword-only parameter instead (after *)",
            ),
        (
            bool_positional_default,
            "bool_positional_default: force is a bool with a default before /, which can only be a switch, and a "
            "switch is given by name. Move it after the /, or make it keyword-only: *, force: bool = False",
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
        get_function_spec(fn)
    assert str(caught.value) == message


def test_refused_in_a_method_names_the_class() -> None:
    class Status:
        def show(self, *, port: bool = True) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        get_method_spec(Status.show, command_sequence = ("status", "show"))
    assert str(caught.value) == (
        "Status.show: port is a switch, and a switch's default must be False (typing it always sets True): no_port: "
        "bool = False"
        )


def test_first_refusal_in_signature_order() -> None:
    def two_wrongs(force: bool = False, /, **options: str) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        get_function_spec(two_wrongs)
    assert str(caught.value).startswith("two_wrongs: force is a bool with a default before /")


def test_positionals_named_h_and_help_are_accepted() -> None:
    #* Before / and *args, a positional is typed by place only: these are never -h or --help.
    def show(h: int, help: str = "", /, *rest: str) -> None: ...

    spec = get_function_spec(show)
    assert [p.name for p in spec.positionals] == ["h", "help", "rest"]


# ── the docstring's Args: section ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("doc", "docs"),
    [
        ("", {}),
        ("Just a summary.", {}),
        #* the other names of the section (2026-11-29): the help leaves out what is read here
        ("Run it.\n\nArguments:\n    tag: The tag.", {"tag": "The tag."}),
        ("Parameters:\n    n (int): How many.", {"n": "How many."}),
        ("Params:\n    n (int): How many.", {}),
        ("Summary.\n\nArgs:\n    name: Who.\n    times (int): How many.", {"name": "Who.", "times": "How many."}),
        ("Args:\n    times: How many\n        times, on two lines.", {"times": "How many times, on two lines."}),
        ("Args:\n    *args: More.\n    **kwargs: Options.", {"args": "More.", "kwargs": "Options."}),
        ("Args:\n    name: Who.\n\nReturns:\n    str: The greeting.", {"name": "Who."}),
        #* example.py's run: the developer's note after the section is not an entry.
        (
            "Deploy TAG.\n\nArgs:\n    tag: The tag.\n    dry_run: Simulate it.\n\ntag is positional (before /).",
            {"tag": "The tag.", "dry_run": "Simulate it."},
            ),
        #* An indented Args: inside an example is text; the section is the one at the margin.
        (
            "Summary.\n\nExample:\n    Args:\n        param1 (int): The first.\n\nArgs:\n    doc (str): A docstring.",
            {"doc": "A docstring."},
            ),
        ("Example:\n    Args:\n        param1 (int): The first.", {}),
        ],
    ids = [
        "empty",
        "summary only",
        "Arguments:",
        "Parameters:",
        "Params: is no heading",
        "two entries",
        "continued",
        "stars",
        "next section",
        "text after",
        "indented Args: first",
        "indented Args: only",
        ],
    )
def test_arg_docs(doc: str, docs: dict[str, str]) -> None:
    assert _arg_docs_from_docstring(doc) == docs


# ── gaps found on 2026-11-28 ──────────────────────────────────────────────────────────────────

def test_string_annotations_are_resolved() -> None:
    def strings(x: "int", /, *, y: "list[str]" = []) -> None: ...

    spec = get_function_spec(strings)
    assert spec.positionals[0].annotation is int
    assert (spec.flags[0].annotation, spec.flags[0].kind) == (list[str], "list")


def test_flags_after_args_are_keyword_only() -> None:
    def tag(*names: str, loud: bool = False, n: int) -> None: ...

    spec = get_function_spec(tag)
    assert spec.positionals == (Positional(name = "names", annotation = str, default = (), variadic = True),)
    assert [(f.form, f.kind, f.default) for f in spec.flags] == [("--loud", "switch", False), ("-n", "value", REQUIRED)]


def test_typing_list_is_a_list_flag() -> None:
    from typing import List

    def command(*, n: List[int] = []) -> None: ...

    assert get_function_spec(command).flags[0].kind == "list"


def test_list_of_bool_is_a_list_flag() -> None:
    #* Text is read as a bool where no switch could say it: an item of a list (the owner, 2026-11-28).
    def mask(*, bits: list[bool] = []) -> None: ...

    (only,) = get_function_spec(mask).flags
    assert (only.form, only.kind, only.annotation) == ("--bits", "list", list[bool])


def test_unannotated_true_default_is_a_value_flag_not_a_refused_switch() -> None:
    #* Only exactly bool makes a switch (decision 3), so the switch's rule on defaults doesn't apply.
    def command(*, cache = True) -> None: ...

    (only,) = get_function_spec(command).flags
    assert (only.annotation, only.kind, only.default) == (UNANNOTATED, "value", True)


def test_async_method() -> None:
    class Service:
        async def ping(self, host: str, /, *, count: int = 3) -> None: ...

    spec = get_method_spec(Service.ping, command_sequence = ("service", "ping"))
    assert [p.name for p in spec.positionals] == ["host"]
    assert [f.form for f in spec.flags] == ["--count"]


class Maker:
    @classmethod
    def make(cls, name: str) -> None: ...


def test_classmethod_is_named_as_one() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        get_method_spec(Maker.make, command_sequence = ("make",))
    assert str(caught.value) == (
        "get_method_spec takes the function in the class, got the classmethod Maker.make: a command method takes self "
        "first: def make(self, ...)"
        )
    with pytest.raises(KremyDefinitionError) as caught:
        get_function_spec(Maker.make)
    assert str(caught.value) == (
        "Main takes a function written with def or async def, got the classmethod Maker.make: write a def that "
        "calls it"
        )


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
            "kwargs_private: **_options can't be given on the command line: no command line could name what it "
            "takes. Name each flag as a keyword-only parameter instead (after *)",
            ),
        ],
    ids = lambda value: value.__name__ if callable(value) else None,
    )
def test_more_parameters_refused(fn: Callable[..., object], message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        get_function_spec(fn)
    assert str(caught.value) == message


def test_docs_for_names_not_in_the_signature_are_ignored() -> None:
    def command(name: str, /, *, _cache: dict = {}) -> None:
        """
        Args:
            name: Who.
            _cache: Private: not on the command line.
            gone: A parameter that no longer exists.
        """

    spec = get_function_spec(command)
    assert [(p.name, p.doc) for p in spec.positionals] == [("name", "Who.")]
    assert spec.flags == ()


def test_wrapped_function_owner_is_the_original_name() -> None:
    def deco(f: Callable[..., object]) -> Callable[..., object]:
        @functools.wraps(f)
        def wrapper(*args: object, **kwargs: object) -> object:
            return f(*args, **kwargs)
        return wrapper

    @deco
    def ship(*, region: str = "eu") -> None: ...

    (only,) = get_function_spec(ship).flags
    assert only.owner == "ship"


# ── the rest of M1 (the owner, 2026-11-28) ────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("annotation", "kind"),
    [
        (list, "list"),
        (list[int] | None, "list"),
        (Optional[list[str]], "list"),
        (list | None, "list"),
        (Annotated[list[int] | None, "a note"], "list"),
        (Optional[Annotated[list[int], "a note"]], "list"),
        (list[int] | str, "value"),
        (list[int] | str | None, "value"),
        (set[str], "list"),
        (frozenset[int], "list"),
        (set, "list"),
        (frozenset, "list"),
        (tuple, "list"),
        (tuple[str, ...] | None, "list"),
        (Annotated[set[int], "a note"], "list"),
        ],                                          # dict[str, int]: refused since kremy 0.1.2 (A5), no text makes one
    )
def test_list_kinds(annotation: object, kind: str) -> None:
    def command(*, flag = None) -> None: ...

    command.__annotations__ = {"flag": annotation}
    (only,) = get_function_spec(command).flags
    assert only.kind == kind


def test_variadic_bool_is_accepted() -> None:
    #* An item of *args is read from text as a bool: no switch could say it.
    def mask(*bits: bool) -> None: ...

    assert get_function_spec(mask).positionals == (
        Positional(name = "bits", annotation = bool, default = (), variadic = True),
        )


def test_variadic_annotated_bool_is_accepted() -> None:
    def mask(*bits: Annotated[bool, "a note"]) -> None: ...

    assert get_function_spec(mask).positionals[0].variadic


@pytest.mark.parametrize(
    ("name", "form"),
    [
        ("from_", "--from"),
        ("type_", "--type"),
        ("dry_run_", "--dry-run"),
        ("x_", "-x"),
        ],
    )
def test_trailing_underscore_is_dropped(name: str, form: str) -> None:
    assert flag_form(name) == form


def test_trailing_underscore_in_a_spec() -> None:
    def copy(*, from_: str = "", to: str = "") -> None: ...

    assert [(f.name, f.form) for f in get_function_spec(copy).flags] == [("from_", "--from"), ("to", "--to")]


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
        get_function_spec(fn)
    assert str(caught.value) == message


def test_private_names_keep_their_own_rule() -> None:
    #* A leading _ (a dunder too) is never on the command line: __ in it isn't refused.
    def command(*, __cache: dict = {}, _a__b: int = 0) -> None: ...

    assert get_function_spec(command).flags == ()


# ── sets and tuples (the owner, 2026-11-28) ───────────────────────────────────────────────────

def test_typing_names_of_sets_and_tuples_are_repeated() -> None:
    from typing import FrozenSet, Set, Tuple

    def command(*, a: Set[int] = set(), b: FrozenSet[int] = frozenset(), c: Tuple[int, ...] = ()) -> None: ...

    assert [f.kind for f in get_function_spec(command).flags] == ["list", "list", "list"]


def fixed_flag(*, point: tuple[int, int] = (0, 0)) -> None: ...
def fixed_mixed(*, pair: tuple[int, str] | None = None) -> None: ...
def fixed_empty(*, nothing: tuple[()] = ()) -> None: ...
def fixed_positional(point: tuple[int, int], /) -> None: ...
def fixed_annotated(*, point: Annotated[tuple[int, int], "a note"] = (0, 0)) -> None: ...


@pytest.mark.parametrize(
    "fn",
    [fixed_flag, fixed_mixed, fixed_empty, fixed_positional, fixed_annotated],
    ids = lambda value: value.__name__,
    )
def test_fixed_length_tuple_is_refused(fn: Callable[..., object]) -> None:
    name = next(iter(fn.__annotations__))
    with pytest.raises(KremyDefinitionError) as caught:
        get_function_spec(fn)
    assert str(caught.value) == (
        f"{fn.__name__}: {name} is a fixed-length tuple, and each word on the command line is one value. Write "
        "tuple[T, ...] for several of one type, or one parameter per item"
        )


# ── a required bool positional (the owner, 2026-11-29) ────────────────────────────────────────

def test_required_bool_positional_is_accepted() -> None:
    #* A switch is always optional: it can't make the user choose. A required positional can.
    def deploy(tag: str, force: bool, /) -> None: ...
    def plain(force: bool) -> None: ...
    def annotated(force: Annotated[bool, "a note"], /) -> None: ...

    assert get_function_spec(deploy).positionals[1] == Positional(name = "force", annotation = bool, default = REQUIRED)
    assert get_function_spec(plain).positionals[0].annotation is bool
    assert get_function_spec(annotated).positionals[0].name == "force"


# ── a plain bool with a default is a switch (the owner, 2026-11-29) ───────────────────────────

def deploy_plain(tag: str, dry_run: bool = False, replicas: int = 1, *, region: str = "eu") -> None:
    """
    Deploy TAG.

    Args:
        tag: The release.
        dry_run: Simulate it.
        replicas: How many.
    """


def test_plain_bool_with_a_default_is_a_switch_whole_spec() -> None:
    #* No * needed: a plain bool with a default can only be a switch. A positional after it is passed by name.
    spec = get_function_spec(deploy_plain)
    assert spec.positionals == (
        Positional(name = "tag", annotation = str, default = REQUIRED, doc = "The release.", form = "--tag"),
        Positional(
            name = "replicas",
            annotation = int,
            default = 1,
            doc = "How many.",
            by_name = True,
            form = "--replicas",
            ),
        )
    assert spec.flags == (
        Flag(
            name = "dry_run",
            form = "--dry-run",
            annotation = bool,
            kind = "switch",
            default = False,
            owner = "deploy_plain",
            doc = "Simulate it.",
            ),
        Flag(name = "region", form = "--region", annotation = str, kind = "value", default = "eu", owner = "deploy_plain"),
        )


def test_plain_switches_alone_and_one_letter() -> None:
    def tool(verbose: bool = False, q: bool = False) -> None: ...

    spec = get_function_spec(tool)
    assert spec.positionals == ()
    assert [(f.name, f.form, f.kind, f.default) for f in spec.flags] == [
        ("verbose", "--verbose", "switch", False),
        ("q", "-q", "switch", False),
        ]


def test_positionals_before_a_plain_switch_keep_their_place() -> None:
    def copy(source: str, target: str = ".", force: bool = False) -> None: ...

    spec = get_function_spec(copy)
    assert [(p.name, p.by_name) for p in spec.positionals] == [("source", False), ("target", False)]
    assert [f.name for f in spec.flags] == ["force"]


def test_every_positional_after_the_first_plain_switch_is_by_name() -> None:
    def command(a: str, loud: bool = False, b: int = 0, quiet: bool = False, c: str = "") -> None: ...

    spec = get_function_spec(command)
    assert [(p.name, p.by_name) for p in spec.positionals] == [("a", False), ("b", True), ("c", True)]
    assert [f.name for f in spec.flags] == ["loud", "quiet"]


def test_a_plain_switch_in_a_method() -> None:
    class Deploy:
        def run(self, tag: str, dry_run: bool = False) -> None: ...

    spec = get_method_spec(Deploy.run, command_sequence = ("deploy", "run"))
    assert [p.name for p in spec.positionals] == ["tag"]
    assert [(f.form, f.kind, f.owner) for f in spec.flags] == [("--dry-run", "switch", "Deploy.run")]


def test_unannotated_plain_with_false_is_still_an_optional_positional() -> None:
    #* Decision 3: no annotation is text, never a switch; only bool in the annotation makes a plain one a flag.
    def command(name, loud = False) -> None: ...

    spec = get_function_spec(command)
    assert [(p.name, p.annotation, p.default) for p in spec.positionals] == [
        ("name", UNANNOTATED, REQUIRED),
        ("loud", UNANNOTATED, False),
        ]
    assert spec.flags == ()


def test_a_required_plain_bool_stays_a_positional() -> None:
    def deploy(tag: str, force: bool) -> None: ...

    spec = get_function_spec(deploy)
    assert [p.name for p in spec.positionals] == ["tag", "force"]
    assert spec.flags == ()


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
            "parameter before it is given by place. Move it after *rest, where it is keyword-only: def "
            "plain_before_args(..., *rest, loud: bool = False)",
            ),
        (
            plain_switch_only_before_args,
            "plain_switch_only_before_args: loud would be a switch, but it comes before *rest, which Python fills "
            "only once every parameter before it is given by place. Move it after *rest, where it is keyword-only: "
            "def plain_switch_only_before_args(..., *rest, loud: bool = False)",
            ),
        #* the first plain switch is named
        (
            two_plain_before_args,
            "two_plain_before_args: loud would be a switch, but it comes before *rest, which Python fills only once "
            "every parameter before it is given by place. Move it after *rest, where it is keyword-only: def "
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
        get_function_spec(fn)
    assert str(caught.value) == message


def test_a_plain_switch_after_args_is_keyword_only_anyway() -> None:
    #* The fix the message gives: after *rest it is keyword-only, and nothing is passed by name.
    def fixed(name: str, *rest: str, loud: bool = False) -> None: ...

    spec = get_function_spec(fixed)
    assert [(p.name, p.by_name) for p in spec.positionals] == [("name", False), ("rest", False)]
    assert [f.name for f in spec.flags] == ["loud"]


# ── a plain positional is typed by place or by name (2026-11-29) ──────────────────────────────

def test_a_plain_positional_has_a_form_one_before_slash_and_args_have_none() -> None:
    def command(a: str, /, b: str, c_d: int = 1, *rest: str, x: bool = False) -> None: ...

    spec = get_function_spec(command)
    assert [(p.name, p.form) for p in spec.positionals] == [("a", ""), ("b", "-b"), ("c_d", "--c-d"), ("rest", "")]


def test_a_method_positional_has_a_form() -> None:
    class Deploy:
        def run(self, tag: str, from_: str = "", /, *, dry_run: bool = False) -> None: ...
        def check(self, tag: str, from_: str = "") -> None: ...

    assert [p.form for p in get_method_spec(Deploy.run, command_sequence = ("run",)).positionals] == ["", ""]
    assert [p.form for p in get_method_spec(Deploy.check, command_sequence = ("check",)).positionals] == ["--tag", "--from"]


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
        get_function_spec(function)  # type: ignore[arg-type]
    assert str(caught.value) == message


def test_a_positional_by_place_only_shares_no_name_with_flags() -> None:
    #* Before /, a positional is never typed by name: a flag may take the same form.
    def command(type: str, /, *, type_: str = "") -> None: ...

    spec = get_function_spec(command)
    assert ([p.form for p in spec.positionals], [f.form for f in spec.flags]) == ([""], ["--type"])



# ── kremy 0.1.2, A5: a type no text can make is refused when the app is built ────────────────────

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


@pytest.mark.parametrize(("annotation", "said"), [
    (Pos, "p is a Pos, " + _FIX.format("Pos")),
    (dict[str, str], "p is a dict[str, str], " + _FIX.format("dict[str, str]")),
    (dict, "p is a dict, " + _FIX.format("dict")),
    (IPv4Network, "p is an IPv4Network, " + _FIX.format("IPv4Network")),    # "an" before a vowel
    (list[Pos], "p is a Pos (in list[test_spec.Pos]), " + _FIX.format("Pos")),
    (Pos | None, "p is a Pos (in test_spec.Pos | None), " + _FIX.format("Pos")),
    (Annotated[Pos, "a note"], "p is a Pos (in Annotated[test_spec.Pos, 'a note']), " + _FIX.format("Pos")),
    ])
def test_a_type_no_text_makes_is_refused(annotation: object, said: str) -> None:
    namespace: dict[str, object] = {"annotation": annotation}
    exec("def f(p: annotation, /) -> None: ...", namespace)
    with pytest.raises(KremyDefinitionError) as caught:
        get_function_spec(namespace["f"])               # type: ignore[arg-type]
    assert str(caught.value) == f"f: {said}"


@pytest.mark.parametrize("annotation", [
    str, int, float, bytes, Path, timedelta, date, datetime, time, Decimal, Fraction, UUID,
    Literal["a", "b"], Level, Port, SecretStr, Words, Any, object, Sequence[str], Iterable[Path], Sequence,
    list[int], set[str], frozenset[int], tuple[str, ...], list, int | None, int | Pos, Annotated[int, "a note"],
    ])
def test_a_type_read_from_text_is_accepted(annotation: object) -> None:
    namespace: dict[str, object] = {"annotation": annotation}
    exec("def f(*, x: annotation = None) -> None: ...", namespace)
    get_function_spec(namespace["f"])                   # type: ignore[arg-type]


def test_a_class_s_flag_of_no_text_is_refused_and_its_private_state_is_not() -> None:
    from kremy import BaseApp, flag
    from kremy._app import build_app_spec

    class Ok(BaseApp):
        _client: Pos = Pos("x")                     # the app's own state: never typed, never checked

        def go(self) -> None: ...

    class Bad(BaseApp):
        env: dict[str, str] = flag(default_factory = dict)

        def go(self) -> None: ...

    build_app_spec(Ok)
    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(Bad)
    assert str(caught.value) == "Bad: env is a dict[str, str], " + _FIX.format("dict[str, str]")
