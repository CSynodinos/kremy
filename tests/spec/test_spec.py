"""
`kremy._spec`: what `Main` builds from a function or a method.

Whole specs of functions and methods, plain switches, positionals typed by name, what is read through `__wrapped__`.
The rules a parameter passes: `spec/test_spec_validate.py`; what an annotation is, a name's form, a docstring's `Args:`:
`spec/test_spec_kinds.py`.
"""
from collections.abc import Callable
from typing import Annotated
import functools

import pytest

from kremy._spec import (
    REQUIRED,
    UNANNOTATED,
    CommandSpec,
    KremyDefinitionError,
    Flag,
    Positional,
    build_function_spec,
    build_method_spec,
    )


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
    assert build_function_spec(greet) == CommandSpec(
        path = (),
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
                declared_by = "greet",
                doc = "Shout it.",
                ),
            Flag(
                name = "tags",
                form = "--tags",
                annotation = list[str],
                kind = "list",
                default = REQUIRED,
                declared_by = "greet",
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

    spec = build_function_spec(status)
    assert spec == CommandSpec(path = (), target = status, positionals = (), flags = (), doc = "")


def test_plain_parameter_is_a_positional() -> None:
    def copy(source: str, target: str) -> None: ...

    spec = build_function_spec(copy)
    assert [p.name for p in spec.positionals] == ["source", "target"]
    assert spec.flags == ()


def test_unannotated_parameters_are_text() -> None:
    def ping(host, /, *, loud = False, count = 3) -> None: ...

    spec = build_function_spec(ping)
    assert spec.positionals == (Positional(name = "host", annotation = UNANNOTATED, default = REQUIRED),)
    #* Never a switch: only exactly bool makes one, so `loud = False` takes a value.
    assert [(f.name, f.annotation, f.kind, f.default) for f in spec.flags] == [
        ("loud", UNANNOTATED, "value", False),
        ("count", UNANNOTATED, "value", 3),
        ]


def test_private_keyword_only_with_a_default_is_left_out() -> None:
    def build(target: str, /, *, _cache: dict = {}, fast: bool = False) -> None: ...

    spec = build_function_spec(build)
    assert [f.name for f in spec.flags] == ["fast"]


def test_async_def_is_a_function() -> None:
    async def ping(host: str, /, *, count: int = 3) -> None: ...

    spec = build_function_spec(ping)
    assert spec.target is ping
    assert [p.name for p in spec.positionals] == ["host"]


def test_wrapped_function_is_read_through_wrapped() -> None:
    @functools.wraps(greet)
    def wrapper(*args: object, **kwargs: object) -> object:
        return greet(*args, **kwargs)  # type: ignore[arg-type]

    spec = build_function_spec(wrapper)
    assert spec.target is wrapper                       # the wrapper is what runs
    assert spec == CommandSpec(
        path = (),
        target = wrapper,
        positionals = build_function_spec(greet).positionals,
        flags = build_function_spec(greet).flags,
        doc = build_function_spec(greet).doc,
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
        build_function_spec(given)  # type: ignore[arg-type]
    assert str(caught.value) == message


def test_method_whole_spec() -> None:
    assert build_method_spec(Deploy.run, path = ("deploy", "run")) == CommandSpec(
        path = ("deploy", "run"),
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
                declared_by = "Deploy.run",                   # the label a message names it by (2026-12-06; was "run")
                doc = "Simulate it.",
                ),
            ),
        doc = "Deploy the release TAG.\n\nArgs:\n    tag: The tag of the release to deploy.\n    dry_run: Simulate it.",
        )


def test_method_described_twice_is_the_same_and_left_unchanged() -> None:
    import inspect

    before = inspect.signature(Deploy.run)
    first = build_method_spec(Deploy.run, path = ("deploy", "run"))
    assert build_method_spec(Deploy.run, path = ("deploy", "run")) == first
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

    spec = build_method_spec(Group.rollback, path = ("group", "rollback"))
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
            "build_method_spec takes the function in the class (Deploy.run), got a bound method (Deploy().run)",
            ),
        (
            print,
            "build_method_spec takes a function stored in a class, got the builtin print",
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
        build_method_spec(given, path = ("x",))  # type: ignore[arg-type]
    assert str(caught.value) == message


def test_string_annotations_are_resolved() -> None:
    def strings(x: "int", /, *, y: "list[str]" = []) -> None: ...

    spec = build_function_spec(strings)
    assert spec.positionals[0].annotation is int
    assert (spec.flags[0].annotation, spec.flags[0].kind) == (list[str], "list")


def test_flags_after_args_are_keyword_only() -> None:
    def tag(*names: str, loud: bool = False, n: int) -> None: ...

    spec = build_function_spec(tag)
    assert spec.positionals == (Positional(name = "names", annotation = str, default = (), variadic = True),)
    assert [(f.form, f.kind, f.default) for f in spec.flags] == [("--loud", "switch", False), ("-n", "value", REQUIRED)]


def test_unannotated_true_default_is_a_value_flag_not_a_refused_switch() -> None:
    #* Only exactly bool makes a switch, so the switch's rule on defaults doesn't apply.
    def command(*, cache = True) -> None: ...

    (only,) = build_function_spec(command).flags
    assert (only.annotation, only.kind, only.default) == (UNANNOTATED, "value", True)


def test_async_method() -> None:
    class Service:
        async def ping(self, host: str, /, *, count: int = 3) -> None: ...

    spec = build_method_spec(Service.ping, path = ("service", "ping"))
    assert [p.name for p in spec.positionals] == ["host"]
    assert [f.form for f in spec.flags] == ["--count"]


class Maker:
    @classmethod
    def make(cls, name: str) -> None: ...


def test_classmethod_is_named_as_one() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        build_method_spec(Maker.make, path = ("make",))
    assert str(caught.value) == (
        "build_method_spec takes the function in the class, got the classmethod Maker.make: a command method takes "
        "self first: def make(self, ...)"
        )
    with pytest.raises(KremyDefinitionError) as caught:
        build_function_spec(Maker.make)
    assert str(caught.value) == (
        "Main takes a function written with def or async def, got the classmethod Maker.make: write a def that "
        "calls it"
        )


def test_docs_for_names_not_in_the_signature_are_ignored() -> None:
    def command(name: str, /, *, _cache: dict = {}) -> None:
        """
        Args:
            name: Who.
            _cache: Private: not on the command line.
            gone: A parameter that no longer exists.
        """

    spec = build_function_spec(command)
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

    (only,) = build_function_spec(ship).flags
    assert only.declared_by == "ship"


def test_trailing_underscore_in_a_spec() -> None:
    def copy(*, from_: str = "", to: str = "") -> None: ...

    assert [(f.name, f.form) for f in build_function_spec(copy).flags] == [("from_", "--from"), ("to", "--to")]


def test_required_bool_positional_is_accepted() -> None:
    #* A switch is always optional: it can't make the user choose. A required positional can.
    def deploy(tag: str, force: bool, /) -> None: ...
    def plain(force: bool) -> None: ...
    def annotated(force: Annotated[bool, "a note"], /) -> None: ...

    force = build_function_spec(deploy).positionals[1]
    assert force == Positional(name = "force", annotation = bool, default = REQUIRED)
    assert build_function_spec(plain).positionals[0].annotation is bool
    assert build_function_spec(annotated).positionals[0].name == "force"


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
    spec = build_function_spec(deploy_plain)
    assert spec.positionals == (
        Positional(name = "tag", annotation = str, default = REQUIRED, doc = "The release.", form = "--tag"),
        Positional(
            name = "replicas",
            annotation = int,
            default = 1,
            doc = "How many.",
            passed_by_keyword = True,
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
            declared_by = "deploy_plain",
            doc = "Simulate it.",
            ),
        Flag(
            name = "region",
            form = "--region",
            annotation = str,
            kind = "value",
            default = "eu",
            declared_by = "deploy_plain",
            ),
        )


def test_plain_switches_alone_and_one_letter() -> None:
    def tool(verbose: bool = False, q: bool = False) -> None: ...

    spec = build_function_spec(tool)
    assert spec.positionals == ()
    assert [(f.name, f.form, f.kind, f.default) for f in spec.flags] == [
        ("verbose", "--verbose", "switch", False),
        ("q", "-q", "switch", False),
        ]


def test_positionals_before_a_plain_switch_keep_their_place() -> None:
    def copy(source: str, target: str = ".", force: bool = False) -> None: ...

    spec = build_function_spec(copy)
    assert [(p.name, p.passed_by_keyword) for p in spec.positionals] == [("source", False), ("target", False)]
    assert [f.name for f in spec.flags] == ["force"]


def test_every_positional_after_the_first_plain_switch_is_by_name() -> None:
    def command(a: str, loud: bool = False, b: int = 0, quiet: bool = False, c: str = "") -> None: ...

    spec = build_function_spec(command)
    assert [(p.name, p.passed_by_keyword) for p in spec.positionals] == [("a", False), ("b", True), ("c", True)]
    assert [f.name for f in spec.flags] == ["loud", "quiet"]


def test_a_plain_switch_in_a_method() -> None:
    class Deploy:
        def run(self, tag: str, dry_run: bool = False) -> None: ...

    spec = build_method_spec(Deploy.run, path = ("deploy", "run"))
    assert [p.name for p in spec.positionals] == ["tag"]
    assert [(f.form, f.kind, f.declared_by) for f in spec.flags] == [("--dry-run", "switch", "Deploy.run")]


def test_unannotated_plain_with_false_is_still_an_optional_positional() -> None:
    #* No annotation is text, never a switch; only bool in the annotation makes a plain one a flag.
    def command(name, loud = False) -> None: ...

    spec = build_function_spec(command)
    assert [(p.name, p.annotation, p.default) for p in spec.positionals] == [
        ("name", UNANNOTATED, REQUIRED),
        ("loud", UNANNOTATED, False),
        ]
    assert spec.flags == ()


def test_a_required_plain_bool_stays_a_positional() -> None:
    def deploy(tag: str, force: bool) -> None: ...

    spec = build_function_spec(deploy)
    assert [p.name for p in spec.positionals] == ["tag", "force"]
    assert spec.flags == ()


def test_a_plain_switch_after_args_is_keyword_only_anyway() -> None:
    #* The fix the message gives: after *rest it is keyword-only, and nothing is passed by name.
    def fixed(name: str, *rest: str, loud: bool = False) -> None: ...

    spec = build_function_spec(fixed)
    assert [(p.name, p.passed_by_keyword) for p in spec.positionals] == [("name", False), ("rest", False)]
    assert [f.name for f in spec.flags] == ["loud"]


def test_a_plain_positional_has_a_form_one_before_slash_and_args_have_none() -> None:
    def command(a: str, /, b: str, c_d: int = 1, *rest: str, x: bool = False) -> None: ...

    spec = build_function_spec(command)
    assert [(p.name, p.form) for p in spec.positionals] == [("a", ""), ("b", "-b"), ("c_d", "--c-d"), ("rest", "")]


def test_a_method_positional_has_a_form() -> None:
    class Deploy:
        def run(self, tag: str, from_: str = "", /, *, dry_run: bool = False) -> None: ...
        def check(self, tag: str, from_: str = "") -> None: ...

    assert [p.form for p in build_method_spec(Deploy.run, path = ("run",)).positionals] == ["", ""]
    assert [p.form for p in build_method_spec(Deploy.check, path = ("check",)).positionals] == ["--tag", "--from"]
