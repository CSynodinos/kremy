"""
`PluginCommand`: one command another package adds to an app, run by its `__call__`. Its inputs are `__call__`'s
parameters, its doc the class's docstring (whose `Args:` describe them), its root typed by its generic; it comes from an
entry point only, never from a `groups = [...]`.
"""
from dataclasses import field
from typing import Any, Protocol
import functools
import types

import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag, flags, hide, hide_flags
from kremy._app import Plugin, build_app_spec
from kremy.plugins import PluginCommand, PluginGroup
from kremy.testing import Runner
import kremy._app.installed_plugins as plugins_module
from helpers import outcome, refusal


made: list[str] = []


class Verbose(Protocol):
    verbose: bool


class Notify(PluginCommand[Verbose]):
    """
    Send a message to the team.

    Args:
        text: The message.
        channel: Where to send it.
    """

    _sent: list[str] = field(default_factory = list[str])

    def __enter__(self) -> None:
        made.append("enter Notify")

    def __exit__(self, *exc: object) -> None:
        made.append("leave Notify")

    def __call__(self, text: str, /, *, channel: str = "#ops") -> str:
        self._send(f"{text} to {channel}")
        return " ".join(self._sent) + (" (verbose)" if self.kremy.root.verbose else "")

    def _send(self, line: str) -> None:                 # a step of its own: private
        self._sent.append(line)


class Deploy(CommandGroup):
    def run(self) -> str:
        return "ran"


class Shop(BaseApp, groups = [Deploy], plugins = "shop"):
    verbose: bool = flag(default = False, doc = "Print every step.")


def _shop(monkeypatch: pytest.MonkeyPatch, *loaded: object) -> Runner:
    found = [Plugin(name = f"p{index}", distribution = f"shop_p{index}", loaded = item) for index, item in enumerate(loaded)]
    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: found)
    return Runner(Main(Shop), program = "shop")


def _reason(loaded: object) -> str:
    """Why the plugin is disabled."""
    spec = build_app_spec(Shop, plugins = [Plugin(name = "p", distribution = "shop_p", loaded = loaded)])
    assert len(spec.disabled_plugins) == 1, spec.disabled_plugins
    return spec.disabled_plugins[0].reason


# ── it runs ───────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("argv", "printed"), [
    ("notify hi", "hi to #ops\n"),
    ("notify hi --channel dev --verbose", "hi to dev (verbose)\n"),
    ("--verbose notify hi", "hi to #ops (verbose)\n"),
    ])
def test_a_plugin_command_runs_its_call(monkeypatch: pytest.MonkeyPatch, argv: str, printed: str) -> None:
    assert outcome(_shop(monkeypatch, Notify), argv) == (0, printed, "")


def test_it_is_entered_around_its_call(monkeypatch: pytest.MonkeyPatch) -> None:
    made.clear()
    assert _shop(monkeypatch, Notify).invoke("notify hi").exit_code == 0
    assert made == ["enter Notify", "leave Notify"]


def test_its_help_is_the_class_s_docstring_with_its_args(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _shop(monkeypatch, Notify).invoke("notify --help").stdout == "\n".join([
        "usage: shop notify <text: text> [--channel <text>] [--verbose]",
        "",
        "Send a message to the team.",
        "",
        "Arguments",
        "  <text>  text  The message. (required)",
        "",
        "Flags",
        "  --channel  text  Where to send it. (default: #ops)",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "",
        ])


def test_the_app_s_help_lists_it_under_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _shop(monkeypatch, Notify).invoke("--help").stdout
    assert "Plugins\n  notify    Send a message to the team.\n" in out


def test_a_factory_may_return_one(monkeypatch: pytest.MonkeyPatch) -> None:
    def make() -> type:
        return Notify

    assert _shop(monkeypatch, make).invoke("notify hi").stdout == "hi to #ops\n"


def test_a_hidden_plugin_command_is_typed_and_never_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    @hide
    class Peek(PluginCommand[Verbose]):
        def __call__(self) -> str:
            return "peeked"

    cli = _shop(monkeypatch, Peek)
    assert cli.invoke("peek").stdout == "peeked\n"
    assert "peek" not in cli.invoke("--help").stdout


def test_its_flags_may_be_hidden_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    @hide_flags("dump")
    class Report(PluginCommand[Verbose]):
        def __call__(self, *, dump: bool = False) -> str:
            return f"dump {dump}"

    cli = _shop(monkeypatch, Report)
    assert cli.invoke("report --dump").stdout == "dump True\n"
    assert "--dump" not in cli.invoke("report --help").stdout


# ── refused, with the fix ─────────────────────────────────────────────────────────────────────

def test_a_post_init_is_refused_its_own_or_a_mixin_s() -> None:
    #* It runs before __call__ is given its inputs: a check of them, or set-up, belongs at the top of __call__.
    class Early(PluginCommand[Verbose]):
        def __post_init__(self) -> None: ...

        def __call__(self) -> None: ...

    class Setup:
        def __post_init__(self) -> None: ...

    class Mixed(Setup, PluginCommand[Verbose]):
        def __call__(self) -> None: ...

    assert _reason(Early) == (
        "Early.__post_init__ runs before __call__ is given its inputs, and a PluginCommand is run by its __call__ "
        "alone: move it to the top of __call__"
        )
    assert _reason(Mixed) == (
        "Mixed's Setup.__post_init__ runs before __call__ is given its inputs, and a PluginCommand is run by its "
        "__call__ alone: move it to the top of __call__"
        )


def test_a_docstring_on_call_is_refused() -> None:
    class Odd(PluginCommand[Verbose]):
        def __call__(self) -> None:
            """Do it."""

    assert _reason(Odd) == (
        "Odd.__call__ has a docstring, and a PluginCommand's doc is its class's: move it there (its Args: describe "
        "__call__'s parameters)"
        )


def test_an_args_entry_that_names_no_parameter_is_refused() -> None:
    class Odd(PluginCommand[Verbose]):
        """
        Do it.

        Args:
            tga: The tag.
        """

        def __call__(self, tag: str, /) -> None: ...

    assert _reason(Odd) == (
        "Odd: its docstring's Args: names tga, and __call__ has no such parameter. Fix the name, or remove the entry"
        )


def test_an_attribute_is_refused_with_the_parameter_it_becomes() -> None:
    class Odd(PluginCommand[Verbose]):
        jobs: int = 3

        def __call__(self) -> None: ...

    assert _reason(Odd) == (
        "Odd.jobs is an attribute, and a PluginCommand takes its inputs in __call__: def __call__(self, ..., *, "
        "jobs: int = 3). Or make it private (_jobs)"
        )


@pytest.mark.parametrize("call", [functools.partial(print), staticmethod(print)], ids = ["partial", "staticmethod"])
def test_a_call_that_is_no_plain_method_is_refused(call: object) -> None:
    odd = types.new_class("Odd", (PluginCommand[Verbose],), {}, lambda namespace: namespace.update(__call__ = call))
    assert _reason(odd) == (
        "Odd.__call__ is no plain method, and a PluginCommand is run by it: def __call__(self, ...)"
        )


def test_a_mixin_of_flags_is_refused() -> None:
    @flags
    class Retries:
        retries: int = flag(default = 0)

    class Odd(Retries, PluginCommand[Verbose]):
        def __call__(self) -> None: ...

    assert _reason(Odd) == (
        "Odd.retries is a flag of Retries, and a PluginCommand takes no flags as attributes: its inputs are __call__'s "
        "parameters (def __call__(self, ..., *, retries: int = 0)). Or make Odd a PluginGroup, which takes them"
        )


def test_a_public_method_is_refused() -> None:
    class Odd(PluginCommand[Verbose]):
        def __call__(self) -> None: ...

        def render(self) -> None: ...

    assert _reason(Odd) == (
        "Odd.render is a public method, and a PluginCommand is one command, its __call__. Make it private (_render), "
        "or make Odd a PluginGroup"
        )


def test_one_without_call_is_refused() -> None:
    class Odd(PluginCommand[Verbose]):
        pass

    assert _reason(Odd) == "Odd has no __call__, and a PluginCommand is run by it: def __call__(self, ...)"


def test_hide_on_call_is_refused_for_hide_on_the_class() -> None:
    class Odd(PluginCommand[Verbose]):
        @hide
        def __call__(self) -> None: ...

    assert _reason(Odd) == (
        "Odd.__call__ is marked @hide, and a PluginCommand is hidden as a whole: put @hide on class Odd"
        )


def test_a_root_the_app_doesn_t_fit_is_refused() -> None:
    class Needs(Protocol):
        token: str

    class Odd(PluginCommand[Needs]):
        def __call__(self) -> None: ...

    assert _reason(Odd) == "Odd's generic names Needs as its app, which needs token: Shop doesn't have it"


def test_a_class_keyword_other_than_name_is_refused() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        types.new_class("X", (PluginCommand[Any],), {"groups": []})
    assert str(caught.value) == "X: groups is not a class keyword of PluginCommand; it takes name = ..."


@pytest.mark.parametrize("plugin", [PluginCommand, PluginGroup])
def test_a_plugin_class_in_groups_is_refused(plugin: type) -> None:
    def go(self: object) -> None: ...

    def call(self: object) -> None: ...

    member = {"__call__": call} if plugin is PluginCommand else {"go": go}
    odd = types.new_class("Odd", (plugin,), {}, lambda namespace: namespace.update(member))
    app = types.new_class("App", (BaseApp,), {"groups": [odd]}, lambda namespace: namespace.update(check = go))
    assert refusal(lambda: Main(app)) == (
        f"App's groups, item 1: Odd is a {plugin.__name__}, which an app gets from its package's entry point, never "
        "from groups = [...]: remove it from here, or make it a CommandGroup"
        )


def test_a_factory_that_returns_no_plugin_is_refused() -> None:
    def make() -> str:
        return "notify"

    assert _reason(make) == (
        "make() returned an object of type str, which is no PluginGroup or PluginCommand: return a PluginGroup or "
        "PluginCommand class"
        )


def test_a_disabled_plugin_is_found_by_its_command_word(monkeypatch: pytest.MonkeyPatch) -> None:
    class Odd(PluginCommand[Verbose], name = "odd-one"):
        pass

    cli = _shop(monkeypatch, Odd)               # its entry point is p0, its command word odd-one
    assert outcome(cli, "odd-one") == (2, "", "\n".join([
        'error: plugin "p0" (shop_p0) is disabled: Odd has no __call__, and a',
        "PluginCommand is run by it: def __call__(self, ...). If it is not yours, update",
        "or uninstall shop_p0",
        "usage: shop <command> [--verbose]",
        "see: shop --help",
        "",
        ]))
    assert "odd-one (shop_p0)" in cli.invoke("--help").stdout


def test_a_class_that_is_no_plugin_is_refused() -> None:
    class Plain:
        pass

    assert _reason(Plain) == (
        "the class Plain is no PluginGroup or PluginCommand: derive it from one (class Plain(PluginGroup)), or remove "
        "it from here"
        )


def test_a_disabled_hidden_plugin_is_listed_only_by_help_all(monkeypatch: pytest.MonkeyPatch) -> None:
    @hide
    class Secret(PluginCommand[Verbose]):
        pass

    cli = _shop(monkeypatch, Secret)
    assert "secret" not in cli.invoke("--help").stdout
    assert cli.invoke("--help-all").stdout.partition("Plugins\n")[2] == (
        "  secret (shop_p0)    disabled: Secret has no __call__, and a PluginCommand is\n"
        "                      run by it: def __call__(self, ...) (hidden)\n"
        "\n"
        "Global flags\n"
        "  --verbose    Print every step.\n"
        "\n"
        "(hidden) marks what the help leaves out without --help-all.\n"
        )


def test_a_plugin_disabled_for_a_taken_name_is_listed_by_its_entry_point(monkeypatch: pytest.MonkeyPatch) -> None:
    class Deploy(PluginCommand[Verbose]):                   # the app has a group deploy
        def __call__(self) -> None: ...

    cli = _shop(monkeypatch, Deploy)
    out = cli.invoke("--help").stdout
    assert "p0 (shop_p0)" in out and "deploy (shop_p0)" not in out
    assert cli.invoke("deploy run").stdout == "ran\n"


def test_a_flag_of_a_mixin_that_is_no_dataclass_is_refused_as_a_parameter_to_write() -> None:
    class Retries:
        retries: int = flag(default = 0)

    class Odd(Retries, PluginCommand[Verbose]):
        def __call__(self) -> None: ...

    assert _reason(Odd) == (
        "Odd.retries is a flag of Retries, and a PluginCommand takes no flags as attributes: its inputs are __call__'s "
        "parameters (def __call__(self, ..., *, retries: int = 0)). Or make Odd a PluginGroup, which takes them"
        )


def test_a_class_inside_a_plugin_command_is_refused() -> None:
    class Odd(PluginCommand[Verbose]):
        class Inner(CommandGroup):
            def go(self) -> None: ...

        def __call__(self) -> None: ...

    assert _reason(Odd) == (
        "Odd.Inner is a class inside Odd, and a PluginCommand holds nothing: define it beside Odd, in a package of its "
        "own if it is a plugin too"
        )


def test_an_attribute_whose_annotation_can_t_be_resolved_is_still_refused() -> None:
    class Odd(PluginCommand[Verbose]):
        jobs: "Missing" = 3                             # type: ignore[name-defined]  # noqa: F821

        def __call__(self) -> None: ...

    assert _reason(Odd) == (
        "Odd.jobs is an attribute, and a PluginCommand takes its inputs in __call__: def __call__(self, ..., *, jobs = 3). "
        "Or make it private (_jobs)"
        )


def test_an_attribute_without_an_annotation_is_refused() -> None:
    class Odd(PluginCommand[Verbose]):
        jobs = 3

        def __call__(self) -> None: ...

    assert _reason(Odd) == (
        "Odd.jobs is an attribute, and a PluginCommand takes its inputs in __call__: def __call__(self, ..., *, jobs: int = 3). "
        "Or make it private (_jobs)"
        )
