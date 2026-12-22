"""
`kremy._app.checks`: a class's generic checked against the app; every flag unique along every path.
"""
from dataclasses import field
from typing import Protocol, runtime_checkable

import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main
from kremy._app import build_app_spec
from cases.app_cases import App, Deploy, Status, Clean, refused, app_with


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

    class Elsewhere(CommandGroup[Other]):
        def go(self) -> None: ...

    class Lost(CommandGroup["Nope"]):              # type: ignore[name-defined]  # noqa: F821
        def go(self) -> None: ...

    class Missing(CommandGroup[Needs]):             # type: ignore[type-var]
        def go(self) -> None: ...

    assert refused(App, [Elsewhere]) == (
        "Elsewhere's generic names Other as its app, and the app is App: class Elsewhere(CommandGroup[App])"
        )
    assert refused(App, [Lost]) == (
        "Lost's generic names Nope, which can't be found where Lost is defined. Import it there"
        )
    assert refused(App, [Missing]) == (
        "Missing's generic names Needs as its app, which needs config and token: App doesn't have them"
        )


def test_a_class_with_no_generic_goes_where_it_is_listed() -> None:
    class Bare(CommandGroup):
        def go(self) -> None: ...

    assert list(build_app_spec(app_with(App, [Bare])).commands)[-1] == "bare"


def test_protocol_itself_is_no_parent() -> None:
    #* typing.Protocol names no member: it is refused as a class the app isn't, on every Python.
    class Vague(CommandGroup[Protocol]):            # type: ignore[type-var]
        def go(self) -> None: ...

    assert refused(App, [Vague]) == (
        "Vague's generic names Protocol as its app, and the app is App: class Vague(CommandGroup[App])"
        )


def test_a_parent_the_app_fits() -> None:
    class Sub(App):
        pass

    class Fits(CommandGroup[RuntimeLike]):          # type: ignore[type-var]
        def go(self) -> None: ...

    class Plain(CommandGroup[Like]):                # a plain Protocol: its members are read, no isinstance
        def go(self) -> None: ...

    assert list(build_app_spec(app_with(App, [Status, Fits, Plain])).commands) == ["version", "status", "fits", "plain"]
    assert "deploy" in build_app_spec(app_with(Sub, [Deploy])).commands               # an app derived from the parent


def test_a_clash_along_a_path_names_both_owners() -> None:
    class Loud(CommandGroup[App]):
        verbose: bool = False

        def go(self) -> None: ...

    class Region(CommandGroup[App]):
        region: str = "eu"

        def go(self, *, region: str = "us") -> None: ...

    class Named(CommandGroup[App]):
        def go(self, verbose: str) -> None: ...

    assert refused(App, [Loud]) == "--verbose is declared by App and by Loud. Rename one of them"
    assert refused(App, [Region]) == "--region is declared by Region and by Region.go. Rename one of them"
    assert refused(App, [Named]) == "--verbose is declared by App and by Named.go. Rename one of them"


def test_siblings_may_share_a_flag() -> None:
    assert list(build_app_spec(app_with(App, [Status, Clean])).commands) == ["version", "status", "clean"]


def test_a_flag_spelled_with_a_dash_clashes_too() -> None:
    class Spelled(CommandGroup[App]):
        def go(self, *, verbose_: bool = False) -> None: ...

    assert refused(App, [Spelled]) == "--verbose is declared by App and by Spelled.go. Rename one of them"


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
        Main(app_with(App, [Bad]))
    assert caught.value.about is Bad


def test_a_root_that_is_no_class_is_refused() -> None:
    from typing import Literal

    class Odd(CommandGroup[Literal["app"]]):        # type: ignore[type-var]
        def go(self) -> None: ...

    assert refused(App, [Odd]) == (
        "Odd's generic names typing.Literal['app'] as its app, which is no class: class Odd(CommandGroup[App])"
        )
