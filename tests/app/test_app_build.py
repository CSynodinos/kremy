"""
`kremy._app`: the spec `Main` builds of a class app, `Main`'s list resolved in order, the names of each set.

Each kind's rules: `app/test_app_members.py`; the parent and every flag unique along a path: `app/test_app_checks.py`.
"""
from typing import Any

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, CommandGroup, Main, flag
from kremy._app import build_app_spec
from kremy._spec import REQUIRED, CommandSpec, GroupSpec
from cases.app_cases import App, Deploy, Status, Clean, refused, app_with


class Build(CommandGroup[App], name = "make"):
    """Build things."""

    def site(self, target: str = "site", /, *, fast: bool = False) -> None: ...


def test_the_tree() -> None:
    spec = build_app_spec(app_with(App, [Deploy, Status, Clean, Build]))
    assert list(spec.children) == ["version", "deploy", "status", "clean", "make"]
    assert spec.private_methods == frozenset({"_helper"})
    assert spec.doc == "Deploy and watch."
    assert [flag.form for flag in spec.flags] == ["--verbose"]
    deploy = spec.children["deploy"]
    assert isinstance(deploy, GroupSpec)
    assert (deploy.path, list(deploy.children), deploy.private_methods) == (
        ("deploy",), ["run", "rollback"], frozenset({"_notify"}),
        )
    assert [(flag.form, flag.declared_by, flag.default) for flag in deploy.flags] == [
        ("--region", "Deploy", "eu"), ("--token", "Deploy", REQUIRED), ("--verbose", "App", False),
        ]


def test_a_command_holds_every_flag_of_its_path_its_own_first() -> None:
    app = app_with(App, [Deploy])
    spec = build_app_spec(app)
    run = spec.node(("deploy", "run"))
    assert isinstance(run, CommandSpec)
    assert run.path == ("deploy", "run")
    assert [(flag.form, flag.declared_by, flag.layer_class) for flag in run.flags] == [
        ("--dry-run", "Deploy.run", None), ("--region", "Deploy", Deploy), ("--token", "Deploy", Deploy),
        ("--verbose", "App", app),
        ]
    assert [layer.cls for layer in run.layers] == [app, Deploy]


def test_names_by_the_flags_rules() -> None:
    class Deployall(CommandGroup[App]):
        def deploy_all(self) -> None: ...

        def import_(self) -> None: ...

    class DeployAll(CommandGroup[App], name = "ship_it"):
        def x(self) -> None: ...

    spec = build_app_spec(app_with(App, [Deployall, DeployAll]))
    assert list(spec.children) == ["version", "deployall", "ship-it"]
    group = spec.children["deployall"]
    assert isinstance(group, GroupSpec)
    assert list(group.children) == ["deploy-all", "import"]


def test_the_doc_is_the_class_own_never_dataclass_s() -> None:
    class Plain(CommandGroup[App]):
        region: str = "eu"

        def go(self) -> None: ...

    assert build_app_spec(app_with(App, [Plain])).children["plain"].doc == ""


def test_main_without_a_list() -> None:
    assert list(build_app_spec(App).children) == ["version"]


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
        "App's groups, item 1: Other is a BaseApp, and an app is what Main is given, never a group: Main(Other), "
        "or remove it from here"
        )
    assert refused(App, [Deploy, Plain]) == (
        "App's groups, item 2: the class Plain is no CommandGroup: derive it from one (class Plain(CommandGroup)), or "
        "remove it from here"
        )
    assert refused(App, [3]) == (
        "App's groups, item 1 is an object of type int: give a CommandGroup, or a function that returns one"
        )
    assert refused(App, [make]) == (
        "App's groups, item 1: make() returned an object of type int, which is no CommandGroup: return a CommandGroup "
        "class"
        )
    assert refused(App, [boom]) == "App's groups, item 1: boom() raised ValueError: no token"


def test_a_factory_is_called_once_with_the_app_class_existing() -> None:
    calls: list[type] = []

    def make_deploy() -> type:
        calls.append(App)                           # the app class exists when the factory runs
        return Deploy

    spec = build_app_spec(app_with(App, [make_deploy, Build]))
    assert calls == [App]
    assert list(spec.children) == ["version", "deploy", "make"]


def test_a_factory_s_class_is_checked_as_any() -> None:
    class Broken(CommandGroup[App]):
        def __call__(self) -> None: ...

    assert refused(App, [lambda: Broken]) == (
        "Broken has __call__, and a group is never run itself: every command is a method. Name it as one "
        "(def run(self, ...))"
        )


def test_main_refuses_a_group_as_the_app() -> None:
    assert refused(Deploy) == (
        "Main(Deploy): Deploy is a group, which goes under an app: list it in the app's groups = [...] (class "
        "App(BaseApp, groups = [Deploy])), and give Main the app"
        )


def test_two_apps_in_one_run() -> None:
    class Other(BaseApp):
        def hello(self) -> str:
            return "hi"

    first, second = Main(app_with(App, [Deploy])), Main(Other)
    assert (first(["version"]), second(["hello"])) == (0, 0)


def test_a_name_taken_twice() -> None:
    class Twin(CommandGroup[App], name = "deploy"):
        def go(self) -> None: ...

    class VersionGroup(CommandGroup[App], name = "version"):
        def go(self) -> None: ...

    class Twice(CommandGroup[App]):
        def go(self) -> None: ...

        def go_(self) -> None: ...

    note = "Rename one of them (a group takes name = ...)"
    assert refused(App, [Deploy, Twin]) == f"App: the command deploy is both the group Deploy and the group Twin. {note}"
    assert refused(App, [VersionGroup]) == f"App: the command version is both App.version and the group VersionGroup. {note}"
    assert refused(App, [Twice]) == f"Twice: the command go is both Twice.go and Twice.go_. {note}"


@pytest.mark.parametrize(("given", "shown"), [(Deploy, "the class Deploy"), ("x", "an object of type str"), (3, "an object of type int")])
def test_groups_that_is_no_list_is_refused(given: Any, shown: str) -> None:
    import types

    def check(self: object) -> None: ...

    odd = types.new_class("Odd", (BaseApp,), {"groups": given}, lambda ns: ns.update(check = check))
    assert refused(odd) == f"Odd: groups = {shown} must list the groups under it: class Odd(BaseApp, groups = [Deploy])"


def test_an_item_of_the_app_s_groups_is_refused_with_its_place() -> None:
    assert refused(App, ["x"]) == (
        "App's groups, item 1 is an object of type str: give a CommandGroup, or a function that returns one"
        )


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


def test_an_app_s_groups_are_inherited_unless_it_lists_its_own() -> None:
    class Ship(CommandGroup):
        def go(self) -> None: ...

    class Watch(CommandGroup):
        def go(self) -> None: ...

    class Base(BaseApp, groups = [Ship]):
        def check(self) -> None: ...

    class Same(Base):
        pass

    class Own(Base, groups = [Watch]):
        pass

    assert list(build_app_spec(Same).children) == ["check", "ship"]
    assert list(build_app_spec(Own).children) == ["check", "watch"]
