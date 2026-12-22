"""
`kremy.testing.plugin_runner`: a plugin tested under an app with nothing installed, checked as `Main` checks an
installed one; and `Runner.disabled_plugins`, the plugins the app disabled, with their reasons.
"""
from typing import Any, Protocol

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, KremyDefinitionError, Main, flag
from kremy.plugins import PluginCommand, PluginGroup
from kremy.testing import DisabledPlugin, Runner, plugin_runner


class Shop(BaseApp):
    """Run the shop."""
    verbose: bool = flag(default = False, doc = "Print every step.")

    def status(self) -> str:
        """Show what is running."""
        return "up"


class Verbose(Protocol):
    verbose: bool


class Ping(PluginCommand[Verbose]):
    """Answer."""

    def __call__(self, *, twice: bool = False) -> str:
        return "pong" * (2 if twice else 1) + (" (verbose)" if self.kremy.root.verbose else "")


class Cache(PluginGroup[Verbose]):
    """The cache."""

    def clear(self) -> str:
        """Empty it."""
        return "cleared"


def make_cache() -> type:
    return Cache


# ── a plugin runs ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("argv", "printed"), [
    ("ping", "pong\n"),
    ("ping --twice --verbose", "pongpong (verbose)\n"),
    ("--verbose ping", "pong (verbose)\n"),
    ("cache clear", "cleared\n"),
    ("status", "up\n"),                                 # the app's own commands too
    ])
def test_each_plugin_runs_under_the_app(argv: str, printed: str) -> None:
    result = plugin_runner(Shop, [Ping, Cache]).invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, printed, "")


def test_a_factory_is_called_as_an_entry_point_s() -> None:
    assert plugin_runner(Shop, [make_cache]).invoke("cache clear").stdout == "cleared\n"


def test_the_help_lists_them_under_plugins() -> None:
    assert plugin_runner(Shop, [Ping, Cache]).invoke("--help").stdout == "\n".join([
        "usage: app <command> [--verbose]",
        "",
        "Run the shop.",
        "",
        "Commands",
        "  status    Show what is running.",
        "",
        "Plugins",
        "  ping     Answer.",
        "  cache    The cache.",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "",
        ])


def test_none_is_broken_when_every_plugin_loads() -> None:
    assert plugin_runner(Shop, [Ping, Cache]).disabled_plugins == ()


def test_main_s_options_are_passed_on() -> None:
    class Quiet(BaseApp):
        def status(self) -> str:
            return "up"

    class Hello(PluginCommand[Quiet]):
        def __call__(self) -> str:
            return "hello"

    runner = plugin_runner(Quiet, [Hello], version = "1.0", verbosity = True, program = "shop")
    assert runner.invoke("--version").stdout == "shop 1.0\n"
    assert runner.invoke("hello -v").stdout == "hello\n"


def test_the_depth_is_passed_on() -> None:
    assert plugin_runner(Shop, [Cache], depth = 1).disabled_plugins == (DisabledPlugin(
        name = "cache",
        distribution = "",
        reason = "Cache.clear is 2 levels below Shop (cache clear); the limit is 1: flatten it, or set Main(Shop, depth = 2)",
        ),)


# ── a plugin disabled, seen by the test ───────────────────────────────────────────────────────

def test_a_broken_plugin_is_in_broken_with_its_reason() -> None:
    class Odd(PluginCommand[Verbose], name = "odd-one"):
        pass

    runner = plugin_runner(Shop, [Ping, ("weird", Odd)])
    assert runner.disabled_plugins == (DisabledPlugin(
        name = "odd-one",
        distribution = "",
        reason = "Odd has no __call__, and a PluginCommand is run by it: def __call__(self, ...)",
        ),)
    assert runner.invoke("ping").stdout == "pong\n"     # the others still run
    result = runner.invoke("odd-one")
    assert (result.exit_code, result.stderr) == (2, "\n".join([
        'error: plugin "weird" is disabled: Odd has no __call__, and a PluginCommand is',
        "run by it: def __call__(self, ...)",
        "usage: app <command> [--verbose]",
        "see: app --help",
        "",
        ]))


def test_the_entry_point_name_is_the_class_s_without_one() -> None:
    class Plain:
        pass

    assert plugin_runner(Shop, [Plain]).disabled_plugins == (DisabledPlugin(
        name = "plain",
        distribution = "",
        reason = "the class Plain is no PluginGroup or PluginCommand: derive it from one (class Plain(PluginGroup)), or "
            "remove it from here",
        ),)


def test_a_plugin_the_app_s_names_clash_with_is_broken() -> None:
    class Status(PluginCommand[Verbose]):
        def __call__(self) -> str:
            return "mine"

    runner = plugin_runner(Shop, [Status])
    assert [plugin.name for plugin in runner.disabled_plugins] == ["status"]
    assert runner.invoke("status").stdout == "up\n"     # the app's command keeps its name


def test_an_app_with_no_plugins_has_none_broken() -> None:
    assert Runner(Main(Shop)).disabled_plugins == ()


def test_a_function_app_has_none_broken() -> None:
    def greet(name: str) -> str:
        return f"Hello {name}"

    assert Runner(Main(greet)).disabled_plugins == ()


# ── refused ───────────────────────────────────────────────────────────────────────────────────

def test_the_app_s_own_fault_is_raised_not_disabled() -> None:
    class Bare(BaseApp):
        pass

    with pytest.raises(KremyDefinitionError):
        plugin_runner(Bare, [])


@pytest.mark.parametrize(("arguments", "parameter"), [
    ({"app": "Shop", "plugins": [Ping]}, "app"),
    ({"app": Shop, "plugins": Ping}, "plugins"),
    ({"app": Shop, "plugins": [3]}, "plugins"),
    ({"app": Shop, "plugins": [Ping], "verbosity": "yes"}, "verbosity"),
    ({"app": Shop, "plugins": [Ping], "strict": 1}, "strict"),
    ])
def test_a_wrong_argument_is_refused_by_enforced(arguments: dict[str, Any], parameter: str) -> None:
    with pytest.raises(InvalidDataError) as caught:
        plugin_runner(**arguments)
    assert f"parameter {parameter}" in str(caught.value)
