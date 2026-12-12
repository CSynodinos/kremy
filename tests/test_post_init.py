"""
`__post_init__` on the app, a group or a plugin: the dataclass hook, run once each object's flags are set, with
`self.kremy` already given (the app, the group above), so it can check flags against each other or work out state the
commands share. An object made outside a run is as any dataclass.
"""
from typing import Any, Self

import pytest

from kremy import BaseApp, CommandGroup, Fail, Main, UsageError, flag
from kremy.plugins import PluginCommand, PluginGroup
from kremy.testing import Runner, plugin_runner


made: list[str] = []


class Canary(CommandGroup["Shop", Any]):
    """A part of the servers first."""
    percent: int = flag(default = 10, doc = "How much of the traffic.")

    def __post_init__(self) -> None:
        made.append("Canary")
        if self.percent > 50:
            raise UsageError(f"--percent {self.percent} is no canary: give 50 or less")
        self.plan = f"{self.percent}% in {self.kremy.find(Deploy).region} by {self.kremy.root.user}"

    def start(self) -> str:
        """Start it."""
        return self.plan


class Deploy(CommandGroup["Shop"], groups = [Canary]):
    """Put a release on the servers."""
    region: str = flag(default = "eu", doc = "Where to deploy.")

    def __post_init__(self) -> None:
        made.append("Deploy")
        self.where = f"{self.region} for {self.kremy.root.user}"

    def __enter__(self) -> Self:
        made.append("enter Deploy")
        return self

    def __exit__(self, *exc: object) -> None:
        made.append("leave Deploy")

    def run(self) -> str:
        """Deploy."""
        return self.where

    @staticmethod
    def ping() -> str:
        """Ping."""
        return "pong"


class Shop(BaseApp, groups = [Deploy]):
    """Ship the shop."""
    user: str = flag(default = "ana", doc = "Who ships.")

    def __post_init__(self) -> None:
        made.append("Shop")
        if self.user == "root":
            raise Fail("refusing to ship as root: give --user")
        self.greeting = f"hi {self.kremy.root.user}"

    def status(self) -> str:
        """Say hi."""
        return self.greeting


runner = Runner(Main(Shop), program = "shop")


def _run(argv: str) -> tuple[int, str, str]:
    made.clear()
    result = runner.invoke(argv)
    return result.exit_code, result.stdout, result.stderr


@pytest.mark.parametrize(("argv", "printed"), [
    ("status", "hi ana\n"),
    ("--user bo status", "hi bo\n"),
    ("deploy run --region us --user bo", "us for bo\n"),
    ("deploy canary start --percent 20 --region us", "20% in us by ana\n"),     # find() and root reach it
    ])
def test_it_sees_its_flags_and_self_kremy(argv: str, printed: str) -> None:
    assert _run(argv) == (0, printed, "")


def test_each_runs_as_its_object_is_made_the_app_first_before_it_is_entered() -> None:
    assert _run("deploy canary start")[0] == 0
    assert made == ["Shop", "Deploy", "enter Deploy", "Canary", "leave Deploy"]


def test_a_staticmethod_s_path_runs_them_too() -> None:
    assert _run("deploy ping") == (0, "pong\n", "")
    assert made == ["Shop", "Deploy", "enter Deploy", "leave Deploy"]


def test_a_usage_error_from_it_is_the_command_line_s() -> None:
    assert _run("deploy canary start --percent 80") == (2, "", "\n".join([
        "error: --percent 80 is no canary: give 50 or less",
        "usage: shop deploy canary start [flags]",
        "see: shop deploy canary start --help",
        "",
        ]))


def test_fail_from_it_is_the_app_s() -> None:
    assert _run("--user root status") == (1, "", "error: refusing to ship as root: give --user\n")


def test_help_makes_nothing_so_runs_none() -> None:
    assert _run("deploy --help")[0] == 0
    assert made == []


def test_an_object_made_outside_a_run_has_no_self_kremy_in_it() -> None:
    #* Its __post_init__ runs, as any dataclass's; one that reaches self.kremy says why it isn't there.
    with pytest.raises(AttributeError) as caught:
        Shop(user = "cy")
    assert str(caught.value) == "Shop.kremy is set by kremy when a command runs, and this Shop was made outside one"


class Ping(PluginCommand[Shop]):
    """Answer."""

    def __post_init__(self) -> None:
        self.who = self.kremy.root.user

    def __call__(self) -> str:
        return f"pong {self.who}"


class Cache(PluginGroup[Shop]):
    """The cache."""

    def __post_init__(self) -> None:
        self.owner = self.kremy.root.user

    def clear(self) -> str:
        """Empty it."""
        return f"cleared for {self.owner}"


@pytest.mark.parametrize(("argv", "printed"), [
    ("ping --user bo", "pong bo\n"),
    ("cache clear", "cleared for ana\n"),
    ])
def test_a_plugin_s_runs_too(argv: str, printed: str) -> None:
    runner = plugin_runner(Shop, [Ping, Cache])
    assert runner.broken_plugs == ()
    result = runner.invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, printed, "")


built: list[str] = []


def test_a_class_with_a_new_of_its_own_keeps_it() -> None:
    class Counted(BaseApp):
        def __new__(cls, *args: object, **kwargs: object) -> Self:
            built.append(cls.__name__)
            return super().__new__(cls)

        def go(self) -> str:
            return f"built {len(built)}"

    built.clear()
    assert Runner(Main(Counted)).invoke("go").stdout == "built 1\n"
