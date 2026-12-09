"""
Putting a class app together: each kind's rules, `Main`'s list and its factories, the parents, the names, every flag
unique along every path. Every refusal asserted whole.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import sys

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, Command, CommandGroup, KremyDefinitionError, Main, flag
from kremy._app import build_app_spec
from kremy._spec import REQUIRED, CommandSpec, GroupSpec


class App(BaseApp):
    """Deploy and watch."""
    _version: str = "1.0.0"
    verbose: bool = flag(default = False, doc = "Print every step.")

    def version(self) -> str:
        """Print the version."""
        return self._version

    def _helper(self) -> None: ...


class Deploy(CommandGroup[App]):
    """Put a release on the servers."""
    region: str = flag(default = "eu", doc = "Where to.")
    token: str = flag(doc = "The token.")

    def run(self, tag: str, /, *, dry_run: bool = False) -> None:
        """Deploy the release."""

    def rollback_(self) -> None: ...

    def _notify(self) -> None: ...


class Status(CommandGroup["App"]):                  # the parent as text: resolved when Main builds
    force: bool = False

    def show(self, *services: str) -> None: ...


class Clean(CommandGroup[App]):
    force: bool = False                             # a sibling's flag of the same name: never typed in one place

    def all(self) -> None: ...


class Build(Command[App], name = "make"):
    """
    Build the site.

    Args:
        target: Where the site is written.
        fast: Skip the images.
    """

    def __call__(self, target: str = "site", /, *, fast: bool = False) -> None: ...


def refused(app: type, items: list[Any] | None = None) -> str:
    with pytest.raises(KremyDefinitionError) as caught:
        Main(app, items)                                            # type: ignore[arg-type]
    return str(caught.value)


# ── the spec Main builds ─────────────────────────────────────────────────────────────────────

def test_the_tree() -> None:
    spec = build_app_spec(App, [Deploy, Status, Clean, Build])
    assert list(spec.commands) == ["version", "deploy", "status", "clean", "make"]
    assert spec.private == frozenset({"_helper"})
    assert spec.doc == "Deploy and watch."
    assert [flag.form for flag in spec.flags] == ["--verbose"]
    deploy = spec.commands["deploy"]
    assert isinstance(deploy, GroupSpec)
    assert (deploy.command_sequence, list(deploy.commands), deploy.private) == (
        ("deploy",), ["run", "rollback"], frozenset({"_notify"}),
        )
    assert [(flag.form, flag.owner, flag.default) for flag in deploy.flags] == [
        ("--region", "Deploy", "eu"), ("--token", "Deploy", REQUIRED), ("--verbose", "App", False),
        ]


def test_a_command_holds_every_flag_of_its_path_its_own_first() -> None:
    spec = build_app_spec(App, [Deploy])
    run = spec.node(("deploy", "run"))
    assert isinstance(run, CommandSpec)
    assert run.command_sequence == ("deploy", "run")
    assert [(flag.form, flag.owner, flag.of_class) for flag in run.flags] == [
        ("--dry-run", "Deploy.run", None), ("--region", "Deploy", Deploy), ("--token", "Deploy", Deploy),
        ("--verbose", "App", App),
        ]
    assert [layer.cls for layer in run.layers] == [App, Deploy]


def test_a_command_class() -> None:
    make = build_app_spec(App, [Build]).commands["make"]
    assert isinstance(make, CommandSpec)
    assert [p.name for p in make.positionals] == ["target"]
    #* Its flags are __call__'s (of no class), then the app's.
    assert [(flag.form, flag.of_class) for flag in make.flags] == [("--fast", None), ("--verbose", App)]
    #* Every doc from the class's docstring: its Args: describe __call__'s parameters.
    assert (make.positionals[0].doc, make.flags[0].doc) == ("Where the site is written.", "Skip the images.")
    assert make.doc.startswith("Build the site.")


def test_names_by_the_flags_rules() -> None:
    class Deployall(CommandGroup[App]):
        def deploy_all(self) -> None: ...

        def import_(self) -> None: ...

    class DeployAll(CommandGroup[App], name = "ship_it"):
        def x(self) -> None: ...

    spec = build_app_spec(App, [Deployall, DeployAll])
    assert list(spec.commands) == ["version", "deployall", "ship-it"]
    group = spec.commands["deployall"]
    assert isinstance(group, GroupSpec)
    assert list(group.commands) == ["deploy-all", "import"]


def test_the_doc_is_the_class_own_never_dataclass_s() -> None:
    class Plain(CommandGroup[App]):
        region: str = "eu"

        def go(self) -> None: ...

    assert build_app_spec(App, [Plain]).commands["plain"].doc == ""


def test_main_without_a_list() -> None:
    assert list(build_app_spec(App).commands) == ["version"]


# ── each kind's rules ────────────────────────────────────────────────────────────────────────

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

    assert refused(App, [Empty]) == "Empty has no commands: a group holds at least one (a public method)"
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
     "A.Inner is a class inside A, and nothing goes below a group. Put Inner in Main's list"),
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


# ── Main's list: resolved in order, a factory called once ────────────────────────────────────

def test_an_item_refused() -> None:
    class Other(BaseApp):
        def check(self) -> None: ...

    class Plain:
        pass

    def make() -> object:
        return 3

    def boom() -> type:
        raise ValueError("no token")

    assert refused(App, [Other]) == (
        "Main's list, item 1: Other is a BaseApp, and the app is Main's first argument. The list takes groups and "
        "Command classes"
        )
    assert refused(App, [Deploy, Plain]) == "Main's list, item 2: the class Plain is neither a CommandGroup nor a Command"
    assert refused(App, [3]) == (
        "Main's list, item 1 is an object of type int: give a CommandGroup or Command class, or a function that "
        "returns one"
        )
    assert refused(App, [make]) == (
        "Main's list, item 1: make() returned an object of type int, which is neither a CommandGroup nor a Command "
        "class"
        )
    assert refused(App, [boom]) == "Main's list, item 1: boom() raised ValueError: no token"


def test_a_factory_is_called_once_with_the_app_class_existing() -> None:
    calls: list[type] = []

    def make_deploy() -> type:
        calls.append(App)                           # the app class exists when the factory runs
        return Deploy

    spec = build_app_spec(App, [make_deploy, Build])
    assert calls == [App]
    assert list(spec.commands) == ["version", "deploy", "make"]


def test_a_factory_s_class_is_checked_as_any() -> None:
    class Broken(CommandGroup[App]):
        def __call__(self) -> None: ...

    assert refused(App, [lambda: Broken]).startswith("Broken has __call__")


def test_main_refuses_a_group_or_command_as_the_app() -> None:
    assert refused(Deploy) == (
        "Main(Deploy): Deploy is a group, which goes in Main's list, under an app: Main(App, [Deploy])"
        )
    assert refused(Build) == (
        "Main(Build): Build is a Command class, which goes in Main's list, under an app: Main(App, [Build])"
        )


def test_two_apps_in_one_run() -> None:
    class Other(BaseApp):
        def hello(self) -> str:
            return "hi"

    first, second = Main(App, [Deploy]), Main(Other)
    assert (first(["version"]), second(["hello"])) == (0, 0)


# ── names, one set each ──────────────────────────────────────────────────────────────────────

def test_a_name_taken_twice() -> None:
    class Twin(CommandGroup[App], name = "deploy"):
        def go(self) -> None: ...

    class VersionGroup(CommandGroup[App], name = "version"):
        def go(self) -> None: ...

    class Twice(CommandGroup[App]):
        def go(self) -> None: ...

        def go_(self) -> None: ...

    note = "Rename one of them (a group or a Command class takes name = ...)"
    assert refused(App, [Deploy, Twin]) == f"App: the command deploy is both the group Deploy and the group Twin. {note}"
    assert refused(App, [VersionGroup]) == f"App: the command version is both App.version and the group VersionGroup. {note}"
    assert refused(App, [Twice]) == f"Twice: the command go is both Twice.go and Twice.go_. {note}"


# ── the parent ───────────────────────────────────────────────────────────────────────────────

class Like(Protocol):
    verbose: bool


@runtime_checkable
class RuntimeLike(Protocol):
    verbose: bool


class Needs(Protocol):
    verbose: bool
    config: str
    token: str


def test_the_parent_checked_against_the_app() -> None:
    class Other(BaseApp):
        def check(self) -> None: ...

    class Bare(CommandGroup):                       # type: ignore[type-arg]
        def go(self) -> None: ...

    class Elsewhere(CommandGroup[Other]):
        def go(self) -> None: ...

    class Lost(CommandGroup["Nope"]):              # type: ignore[name-defined]  # noqa: F821
        def go(self) -> None: ...

    class Missing(Command[Needs]):                  # type: ignore[type-var]
        def __call__(self) -> None: ...

    assert refused(App, [Bare]) == "Bare names no parent: class Bare(CommandGroup[App])"
    assert refused(App, [Elsewhere]) == (
        "Elsewhere's parent is Other, and the app is App: class Elsewhere(CommandGroup[App])"
        )
    assert refused(App, [Lost]) == "Lost's parent Nope can't be found where Lost is defined. Import it there"
    assert refused(App, [Missing]) == "Missing's parent Needs needs config and token, which App doesn't have"


def test_a_parent_the_app_fits() -> None:
    class Sub(App):
        pass

    class Fits(CommandGroup[RuntimeLike]):          # type: ignore[type-var]
        def go(self) -> None: ...

    class Plain(CommandGroup[Like]):                # a plain Protocol: its members are read, no isinstance
        def go(self) -> None: ...

    assert list(build_app_spec(App, [Status, Fits, Plain]).commands) == ["version", "status", "fits", "plain"]
    assert "deploy" in build_app_spec(Sub, [Deploy]).commands               # an app derived from the parent


# ── every flag unique along every path ───────────────────────────────────────────────────────

def test_a_clash_along_a_path_names_both_owners() -> None:
    class Loud(CommandGroup[App]):
        verbose: bool = False

        def go(self) -> None: ...

    class Region(CommandGroup[App]):
        region: str = "eu"

        def go(self, *, region: str = "us") -> None: ...

    class Named(CommandGroup[App]):
        def go(self, verbose: str) -> None: ...

    class Fast(Command[App]):
        def __call__(self, *, verbose: bool = False) -> None: ...

    assert refused(App, [Loud]) == "--verbose is declared by App and by Loud. Rename one of them"
    assert refused(App, [Region]) == "--region is declared by Region and by Region.go. Rename one of them"
    assert refused(App, [Named]) == "--verbose is declared by App and by Named.go. Rename one of them"
    assert refused(App, [Fast]) == "--verbose is declared by App and by Fast.__call__. Rename one of them"


def test_siblings_may_share_a_flag() -> None:
    assert list(build_app_spec(App, [Status, Clean]).commands) == ["version", "status", "clean"]


def test_a_flag_spelled_with_a_dash_clashes_too() -> None:
    class Spelled(CommandGroup[App]):
        def go(self, *, verbose_: bool = False) -> None: ...

    assert refused(App, [Spelled]) == "--verbose is declared by App and by Spelled.go. Rename one of them"


# ── found by the code review (2026-12-06) ────────────────────────────────────────────────────

def test_a_private_factory_never_runs_when_main_builds() -> None:
    from dataclasses import field

    made: list[str] = []

    class Client:
        def __init__(self) -> None:
            made.append("connected")

    class WithClient(BaseApp):
        _client: Client = field(default_factory = Client)

        def check(self) -> None: ...

    cli = Main(WithClient)
    assert made == []
    assert cli(["check"]) == 0
    assert made == ["connected"]                    # made with the object, when a command runs


def test_a_clash_between_two_classes_of_one_name() -> None:
    class Twin(CommandGroup[App]):
        verbose: bool = False

        def go(self) -> None: ...

    Twin.__name__ = "App"
    assert refused(App, [Twin]) == "--verbose is declared by App and by App. Rename one of them"


def test_a_bad_default_points_at_its_class() -> None:
    class Bad(CommandGroup[App]):
        port: int = "x"                             # type: ignore[assignment]

        def go(self) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        Main(App, [Bad])
    assert caught.value.about is Bad


# ── mixins: methods from any class, flags from a dataclass (examples/command_groups/mixins.py) ───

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
        "@dataclass(kw_only = True) above class Plain"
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


# ── a member named like a builtin ──────────────────────────────────────────────────────────────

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


# ── what code passes in: enforced checks the list, kremy the classes in it ─────────────────────

@pytest.mark.parametrize("commands", [Deploy, (Deploy,), "x", 3])
def test_a_list_of_commands_that_is_no_list_is_refused_by_enforced(commands: Any) -> None:
    with pytest.raises(InvalidDataError) as caught:
        Main(App, commands)
    assert "commands" in str(caught.value) and "Main._check_commands" in str(caught.value)


def test_a_group_class_for_the_app_or_a_wrong_item_is_still_kremy_s_to_refuse() -> None:
    assert refused(App, ["x"]).startswith("Main's list, item 1 is an object of type str: give a CommandGroup")   # type: ignore[list-item]


@pytest.mark.parametrize(("name", "shown"), [
    (3, "an object of type int"),
    (["x"], "an object of type list"),
    (True, "an object of type bool"),
    ])
def test_a_name_that_is_no_text_is_refused(name: object, shown: str) -> None:
    import types

    def run(self: object) -> None: ...

    group = types.new_class("G", (CommandGroup[App],), {"name": name}, lambda ns: ns.update(run = run))
    assert refused(App, [group]) == f'G: name = {shown} must be the command as typed, in text: name = "make"'
