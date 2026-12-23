"""
`kremy._app.members`: each kind's rules (app, group): its members, its flags, mixins, a member named like a
builtin.
"""
from collections.abc import Callable
from dataclasses import dataclass

import sys
import types

import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag
from kremy._app import build_app_spec
from kremy._spec import GroupSpec
from cases.app_cases import App, Deploy, app_with, refused
from helpers import refusal


def _app_with(**members: object) -> type:
    def check(self: object) -> None: ...

    return type("A", (BaseApp,), {"check": check, **members})


def _group_with(**members: object) -> type:
    def run(self: object) -> None: ...

    return types.new_class("G", (CommandGroup[App],), {}, lambda ns: ns.update(run = run, **members))


def test_call_on_an_app_or_a_group() -> None:
    assert refused(_app_with(__call__ = lambda self: None)) == (
        "A has __call__, and an app is never run itself: every command is a method. Name it as one "
        "(def run(self, ...))"
        )
    assert refused(App, [_group_with(__call__ = lambda self: None)]) == (
        "G has __call__, and a group is never run itself: every command is a method. Name it as one "
        "(def run(self, ...))"
        )


def test_no_commands() -> None:
    class Empty(CommandGroup[App]):
        def _private(self) -> None: ...

    class Lonely(BaseApp):
        verbose: bool = False

    assert refused(App, [Empty]) == "Empty has no commands: a group holds at least one (a public method, or a group in groups = [...])"
    assert refused(Lonely) == (
        "Lonely has no commands: give it a public method, or list a group in its groups = [...]"
        )


@pytest.mark.parametrize(("make", "message"), [
    (lambda: _app_with(kremy = lambda self: None), "A.kremy: kremy is the library's (self.kremy.root is the app); rename it"),
    (lambda: _group_with(__annotations__ = {"kremy": str}, kremy = "x"),
     "G.kremy: kremy is the library's (self.kremy.root is the app); rename it"),
    (lambda: _group_with(region = "eu"),
     "G.region has no annotation, and a flag must say its type: region: str = 'eu' (or _region, if it is no flag)"),
    (lambda: _group_with(make = classmethod(lambda cls: None)),
     "G.make is a classmethod, and a command runs on the objects kremy makes, with their flags: def make(self, ...), "
     "a staticmethod, or private (_make)"),
    (lambda: _group_with(url = property(lambda self: "x")),
     "G.url is a property, which the command line can neither run nor type. Make it private (_url), or a method"),
    (lambda: _app_with(Inner = Deploy),
     "A.Inner is a class inside A: define it beside A, and list it in A's groups = [...]"),
    (lambda: _group_with(Other = type("Other", (BaseApp,), {"go": lambda self: None})),
     "G.Other is an app inside G, and an app is never inside another class: define it beside G, and run it with "
     "Main(Other)"),
    (lambda: _app_with(deploy__all = lambda self: None),
     "A.deploy__all has a double underscore. Use one: deploy_all"),
    ], ids = [
    "kremy-method", "kremy-flag", "unannotated", "classmethod", "property", "nested", "nested-app", "double-under",
    ])
def test_a_member_refused(make: Callable[[], type], message: str) -> None:
    built = make()
    app, items = (built, None) if issubclass(built, BaseApp) else (App, [built])
    assert refused(app, items) == message


def test_private_helpers_and_nested_classes_that_are_no_command_are_welcome() -> None:
    from enum import Enum

    class Helpers(CommandGroup[App]):
        class Region(Enum):                         # a nested class that is no group: the app's own
            EU = "eu"

        def go(self) -> None: ...

        @staticmethod
        def _make() -> None: ...

        @property
        def _url(self) -> str:
            return ""

    helpers = build_app_spec(app_with(App, [Helpers])).children["helpers"]
    assert list(helpers.children) == ["go"]             # type: ignore[union-attr]


@pytest.mark.parametrize(("annotations", "values", "message"), [
    ({"cache": bool}, {"cache": True},
     "A: cache is a switch, and a switch's default must be False (typing it always sets True): no_cache: bool = False"),
    ({"_client": object}, {},
     "A: _client has no default, and a private name is never read from the command line. Give it one: _client = ..."),
    ({"dry__run": bool}, {"dry__run": False}, "A: dry__run has a double underscore. Use one: dry_run"),
    ({"type": str, "type_": str}, {"type": "", "type_": ""}, "A: type and type_ would both be typed --type. Rename one of them"),
    ({"h": bool}, {"h": False}, "A: h would be typed -h, which kremy keeps for the help. Rename it"),
    ({"x": "Missing"}, {"x": 1}, "A: an annotation can't be resolved: name 'Missing' is not defined. Import it where A is defined"),
    ({"port": int}, {"port": "x"},
     "A: the default of port doesn't fit its annotation: expected type: 'int', got type 'str'. Fix the default"),
    ], ids = ["switch-true", "private-required", "double-under", "same-form", "help", "unresolved", "bad-default"])
def test_a_flag_refused(annotations: dict[str, object], values: dict[str, object], message: str) -> None:
    assert refused(_app_with(__annotations__ = annotations, **values)) == message


def test_a_flag_that_is_also_a_method() -> None:
    class Twice(CommandGroup[App]):
        region: str = "eu"                          # pyright: ignore

        def region(self) -> None: ...               # pyright: ignore

    assert refused(App, [Twice]) == "Twice.region is both a flag and a method. Rename one of them"


@pytest.mark.parametrize(("name", "message"), [
    ("x y", 'G: name = "x y" can\'t be typed as one command: use letters, digits, - and _, starting with a letter or a digit'),
    ("_x", 'G: name = "_x" can\'t be typed as one command: use letters, digits, - and _, starting with a letter or a digit'),
    ("-x", 'G: name = "-x" can\'t be typed as one command: use letters, digits, - and _, starting with a letter or a digit'),
    ("a__b", 'G: name = "a__b" has a double underscore. Use one'),
    ])
def test_a_name_refused(name: str, message: str) -> None:
    def run(self: object) -> None: ...

    group = types.new_class("G", (CommandGroup[App],), {"name": name}, lambda ns: ns.update(run = run))
    assert refused(App, [group]) == message


class _Health:
    def check(self) -> str:
        """Check the service."""
        return f"{type(self).__name__} healthy"


@dataclass(kw_only = True)
class _Retries:
    retries: int = flag(default = 0, doc = "How often to retry.")

    def _attempts(self) -> int:                     # private: never a command
        return 1 + self.retries


class Mixed(_Health, BaseApp):
    def ping(self) -> str:
        return "pong"


class Ship(_Retries, _Health, CommandGroup[Mixed]):
    def run(self) -> str:
        return f"ship in {self._attempts()}"


class Save(_Retries, CommandGroup[Mixed]):
    def now(self) -> str:
        return f"save in {self._attempts()}"


def test_a_mixin_s_methods_and_flags(capsys: pytest.CaptureFixture[str]) -> None:
    spec = build_app_spec(app_with(Mixed, [Ship, Save]))
    ship = spec.children["ship"]
    assert isinstance(ship, GroupSpec)
    assert (list(spec.children), list(ship.children)) == (["check", "ping", "ship", "save"], ["check", "run"])
    assert [(flag.name, flag.doc) for flag in ship.children["run"].flags] == [("retries", "How often to retry.")]
    cli = Main(app_with(Mixed, [Ship, Save]))
    for argv, out in ((["check"], "Mixed healthy"), (["ship", "check"], "Ship healthy"),
                      (["ship", "run", "--retries", "2"], "ship in 3"), (["save", "now"], "save in 1")):
        assert (cli(argv), capsys.readouterr().out) == (0, f"{out}\n"), argv
    assert cli(["ship", "run", "--retries", "many"]) == 2
    assert capsys.readouterr().err.splitlines() == [
        'error: --retries: "many" is not an int',
        "usage: app ship run [--retries <int>]",
        "see: app ship run --help",
        ]


def test_a_flag_mixin_that_is_no_dataclass_is_refused_at_its_line() -> None:
    class Plain:
        retries: int = flag(default = 0)

    class Ship(Plain, CommandGroup[Mixed]):
        def run(self) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(app_with(Mixed, [Ship]))
    assert str(caught.value) == (
        "Ship.retries is a flag of Plain, a mixin that isn't a dataclass, so Ship can't take its flags. Write "
        "@flags above class Plain"
        )
    assert caught.value.about is Plain


def test_a_flag_mixed_into_the_app_and_a_group_clashes() -> None:
    class Both(_Retries, BaseApp):
        def ping(self) -> None: ...

    class Ship(_Retries, CommandGroup[Both]):
        def run(self) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(app_with(Both, [Ship]))
    assert str(caught.value) == "--retries is declared by Both and by Ship. Rename one of them"


@pytest.mark.skipif(sys.version_info < (3, 14), reason = "before 3.14 Python raises it when the class is made")
def test_a_member_shadowing_a_builtin_its_annotations_use_is_refused() -> None:
    class Shelf(BaseApp):
        def list(self) -> list[str]:
            return []

    class Store(BaseApp):
        def check(self) -> str:
            return "ok"

    class Stock(CommandGroup[Store]):
        @classmethod
        def type(cls) -> str:
            return "stock"

        def low(self, *, kinds: type[int] = int) -> str:   # pyright: ignore[reportGeneralTypeIssues]   (on purpose)
            return "low"

    assert refused(Shelf) == (
        "Shelf.list is named like Python's list, so in Shelf's body list is this member, and an annotation such as "
        "list[str] can't use the builtin. Name it list_: it is still typed list"
        )
    with pytest.raises(KremyDefinitionError) as caught:
        Main(app_with(Store, [Stock]))
    assert str(caught.value) == (
        "Stock.type is named like Python's type, so in Stock's body type is this member, and an annotation such as "
        "type[str] can't use the builtin. Name it type_: it is still typed type"
        )
    assert caught.value.about is Stock


def test_a_member_named_like_a_builtin_its_annotations_don_t_use_builds(capsys: pytest.CaptureFixture[str]) -> None:
    class Shelf(BaseApp):
        def list(self) -> str:
            return "a, b"

    class Renamed(BaseApp):
        def list_(self) -> list[str]:
            return ["a", "b"]

    assert Main(Shelf)(["list"]) == 0
    assert Main(Renamed)(["list"]) == 0
    assert capsys.readouterr().out == "a, b\na\nb\n"


@pytest.mark.skipif(sys.version_info < (3, 14), reason = "annotations are evaluated when the class is made before 3.14")
def test_another_type_error_in_an_annotation_is_refused_by_its_command() -> None:
    class Shop(BaseApp):
        def open(self) -> str:
            return "open"

        def stock(self, *, count: "int" | None = None) -> str:     # pyright: ignore[reportGeneralTypeIssues]
            return "stock"

    assert refused(Shop) == (
        "Shop.stock: an annotation can't be read: TypeError: unsupported operand type(s) for |: 'str' and 'NoneType'. "
        "Write a type there"
        )


@pytest.mark.skipif(sys.version_info < (3, 14), reason = "annotations are evaluated when made before 3.14")
def test_a_name_an_annotation_can_t_find_is_refused_by_its_command() -> None:
    #* Unquoted, so from 3.14 reading the signature evaluates it: still kremy's refusal, never a bare NameError.
    def solo(*, count: Missing = 1) -> None: ...            # pyright: ignore[reportUndefinedVariable]   (on purpose)

    class Shop(BaseApp):
        def stock(self, *, count: Missing = 1) -> None: ...     # pyright: ignore[reportUndefinedVariable]

        @staticmethod
        def ping(*, count: Missing = 1) -> None: ...            # pyright: ignore[reportUndefinedVariable]

    class Shelf(BaseApp):                                   # a member named like a builtin: read first
        def list(self, *, count: Missing = 1) -> None: ...      # pyright: ignore[reportUndefinedVariable]

    assert refusal(lambda: Main(solo)) == (
        "solo: an annotation can't be resolved: name 'Missing' is not defined. Import it where solo is defined"
        )
    assert refused(Shop) == (
        "Shop.stock: an annotation can't be resolved: name 'Missing' is not defined. Import it where Shop.stock is "
        "defined"
        )
    del Shop.stock                                          # the static one next
    assert refused(Shop) == (
        "Shop.ping: an annotation can't be resolved: name 'Missing' is not defined. Import it where Shop.ping is "
        "defined"
        )
    assert refused(Shelf) == (
        "Shelf.list: an annotation can't be resolved: name 'Missing' is not defined. Import it where Shelf.list is "
        "defined"
        )
