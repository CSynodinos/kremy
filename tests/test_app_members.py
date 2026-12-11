"""
`kremy._app.members`: each kind's rules (app, group, command): its members, its flags, mixins, a member named like a
builtin.
"""
from collections.abc import Callable
from dataclasses import dataclass, field

import sys

import pytest

from kremy import BaseApp, Command, CommandGroup, KremyDefinitionError, Main, flag
from kremy._app import build_app_spec
from kremy._spec import CommandSpec, GroupSpec
from app_cases import App, Deploy, refused


def _app_with(**members: object) -> type:
    def check(self: object) -> None: ...

    return type("A", (BaseApp,), {"check": check, **members})


def _group_with(**members: object) -> type:
    import types

    def run(self: object) -> None: ...

    return types.new_class("G", (CommandGroup[App],), {}, lambda ns: ns.update(run = run, **members))


def test_call_on_an_app_or_a_group() -> None:
    assert refused(_app_with(__call__ = lambda self: None)) == (
        "A has __call__, and an app is never run itself. Name the command as a method (def run(self, ...)), or "
        "make A a Command"
        )
    assert refused(App, [_group_with(__call__ = lambda self: None)]) == (
        "G has __call__, and a group is never run itself. Name the command as a method (def run(self, ...)), or "
        "make G a Command"
        )


def test_a_command_class_is_one_command() -> None:
    class B(Command[App]):
        def __call__(self) -> None: ...

        def render(self) -> None: ...

    class NoCall(Command[App]):
        pass

    assert refused(App, [B]) == (
        "B.render is a public method, and a Command is one command: its __call__. Make it private (_render), or "
        "make B a CommandGroup"
        )
    assert refused(App, [NoCall]) == "NoCall has no __call__, and a Command is run by it: def __call__(self, ...)"


def test_a_command_takes_its_inputs_in_call() -> None:
    #* Read as a function's: a keyword-only flag, a plain switch, a value flag; private state and steps allowed.
    class Pipeline(Command[App]):
        _seen: list[str] = field(default_factory = list[str])

        def __call__(self, tag: str, loud: bool = False, *, level: int = 3) -> None:
            self._step(tag)

        def _step(self, tag: str) -> None:
            self._seen.append(tag)

    pipeline = build_app_spec(App, [Pipeline]).commands["pipeline"]
    assert isinstance(pipeline, CommandSpec)
    assert [p.name for p in pipeline.positionals] == ["tag"]
    assert [(flag.form, flag.kind) for flag in pipeline.flags] == [("--loud", "switch"), ("--level", "value"), ("--verbose", "switch")]


@dataclass(kw_only = True)
class Retries:
    retries: int = flag(default = 0)


class Timeouts:
    timeout: int = flag(default = 5)


def test_a_command_takes_no_attribute() -> None:
    class Jobs(Command[App]):
        jobs: int = flag(default = 1)

        def __call__(self) -> None: ...

    class Target(Command[App]):
        target: str = flag()

        def __call__(self) -> None: ...

    class Plain(Command[App]):
        level = 3

        def __call__(self) -> None: ...

    class Mixed(Retries, Command[App]):
        def __call__(self) -> None: ...

    class Unmade(Timeouts, Command[App]):
        def __call__(self) -> None: ...

    assert refused(App, [Jobs]) == (
        "Jobs.jobs is an attribute, and a Command takes its inputs in __call__: def __call__(self, ..., *, jobs: int = "
        "1). Or make it private (_jobs)"
        )
    assert refused(App, [Target]) == (
        "Target.target is an attribute, and a Command takes its inputs in __call__: def __call__(self, ..., *, "
        "target: str). Or make it private (_target)"
        )
    assert refused(App, [Plain]) == (
        "Plain.level is an attribute, and a Command takes its inputs in __call__: def __call__(self, ..., *, level: "
        "int = 3). Or make it private (_level)"
        )
    #* A mixin of flags, a dataclass or not: refused, about the mixin, which belongs on the app or a group.
    for command, mixin, name, typed in ((Mixed, Retries, "retries", ": int = 0"), (Unmade, Timeouts, "timeout", ": int = 5")):
        with pytest.raises(KremyDefinitionError) as caught:
            build_app_spec(App, [command])
        assert str(caught.value) == (
            f"{command.__name__}.{name} is a flag of {mixin.__name__}, and a Command takes no flags as attributes: its "
            f"inputs are __call__'s parameters (def __call__(self, ..., *, {name}{typed})). Mix {mixin.__name__} into "
            "the app or a group instead"
            )
        assert caught.value.about is mixin


def test_a_command_s_doc_is_its_class_s() -> None:
    class Documented(Command[App]):
        def __call__(self, tag: str, /) -> None:
            """Deploy it."""

    class Typo(Command[App]):
        """
        Deploy.

        Args:
            tga: The release.
        """

        def __call__(self, tag: str, /) -> None: ...

    assert refused(App, [Documented]) == (
        "Documented.__call__ has a docstring, and a Command's doc is its class's: move it there (its Args: describe "
        "__call__'s parameters)"
        )
    assert refused(App, [Typo]) == (
        "Typo: its docstring's Args: names tga, and __call__ has no such parameter. Fix the name, or remove the entry"
        )


def test_no_commands() -> None:
    class Empty(CommandGroup[App]):
        def _private(self) -> None: ...

    class Lonely(BaseApp):
        verbose: bool = False

    assert refused(App, [Empty]) == "Empty has no commands: a group holds at least one (a public method, or a class in commands = [...])"
    assert refused(Lonely) == (
        "Lonely has no commands: give it a public method, or put a group or a Command in Main's list"
        )


@pytest.mark.parametrize(("make", "message"), [
    (lambda: _app_with(kremy = lambda self: None), "A.kremy: kremy is the library's (self.kremy.root is the app); rename it"),
    (lambda: _group_with(__annotations__ = {"kremy": str}, kremy = "x"),
     "G.kremy: kremy is the library's (self.kremy.root is the app); rename it"),
    (lambda: _group_with(region = "eu"),
     "G.region has no annotation, and a flag must say its type: region: str = 'eu' (or _region, if it is no flag)"),
    (lambda: _group_with(make = staticmethod(lambda: None)),
     "G.make is a staticmethod, and a command takes self first: def make(self, ...). Or make it private (_make)"),
    (lambda: _group_with(make = classmethod(lambda cls: None)),
     "G.make is a classmethod, and a command takes self first: def make(self, ...). Or make it private (_make)"),
    (lambda: _group_with(url = property(lambda self: "x")),
     "G.url is a property, which the command line can neither run nor type. Make it private (_url), or a method"),
    (lambda: _app_with(Inner = Deploy),
     "A.Inner is a class inside A: define it beside A, and list it in Main's list"),
    (lambda: _app_with(deploy__all = lambda self: None),
     "A.deploy__all has a double underscore. Use one: deploy_all"),
    ], ids = [
    "kremy-method", "kremy-flag", "unannotated", "staticmethod", "classmethod", "property", "nested", "double-under",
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

    assert list(build_app_spec(App, [Helpers]).commands["helpers"].commands) == ["go"]     # type: ignore[union-attr]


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
    import types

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
    spec = build_app_spec(Mixed, [Ship, Save])
    ship = spec.commands["ship"]
    assert isinstance(ship, GroupSpec)
    assert (list(spec.commands), list(ship.commands)) == (["check", "ping", "ship", "save"], ["check", "run"])
    assert [(flag.name, flag.doc) for flag in ship.commands["run"].flags] == [("retries", "How often to retry.")]
    cli = Main(Mixed, [Ship, Save])
    for argv, out in ((["check"], "Mixed healthy"), (["ship", "check"], "Ship healthy"),
                      (["ship", "run", "--retries", "2"], "ship in 3"), (["save", "now"], "save in 1")):
        assert (cli(argv), capsys.readouterr().out) == (0, f"{out}\n"), argv
    assert cli(["ship", "run", "--retries", "many"]) == 2
    assert capsys.readouterr().err.splitlines()[0] == 'error: --retries: "many" is not an int'


def test_a_flag_mixin_that_is_no_dataclass_is_refused_at_its_line() -> None:
    class Plain:
        retries: int = flag(default = 0)

    class Ship(Plain, CommandGroup[Mixed]):
        def run(self) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(Mixed, [Ship])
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
        build_app_spec(Both, [Ship])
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
        Main(Store, [Stock])
    assert str(caught.value).startswith("Stock.type is named like Python's type, so in Stock's body type is this")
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
def test_another_type_error_in_an_annotation_is_left_as_it_is() -> None:
    class Shop(BaseApp):
        def open(self) -> str:
            return "open"

        def stock(self, *, count: "int" | None = None) -> str:     # pyright: ignore[reportGeneralTypeIssues]
            return "stock"

    with pytest.raises(TypeError, match = "unsupported operand"):
        Main(Shop)
