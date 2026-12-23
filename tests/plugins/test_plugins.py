"""
Plugins: loaded through one function, a `CommandGroup` (or a factory of one), checked as the
app's own groups are, named by their distribution in every message and in the help. Most tests give the plugins to
`build_app_spec` directly; those further down read them through `entry_points`, patched.
"""
from importlib.metadata import EntryPoint
from pathlib import Path
import sys

import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag
from kremy._drawing import drawing_console
from kremy._help.help_display import _STYLE_GROUP
from kremy.plugins import PluginCommand, PluginGroup
from kremy.testing import Runner
from kremy._app import Plugin, build_app_spec
from kremy._help import build_help_display
from kremy._spec import GroupSpec
import kremy._app.installed_plugins as plugins_module
from kremy._app.installed_plugins import load_plugins
from cases.app_cases import app_with
from helpers import outcome, refusal


class App(BaseApp):
    """The app."""
    verbose: bool = flag(default = False, doc = "Print every step.")

    def version(self) -> str:
        """Print the version."""
        return "1"


class Deploy(CommandGroup[App]):
    """Put a release on the servers."""

    def run(self) -> None:
        """Deploy."""


class Cache(PluginGroup[App]):
    """Manage the cache."""
    size: int = flag(default = 10, doc = "How big.")

    def clear(self) -> None:
        """Empty it."""

    def stats(self) -> None:
        """Show its numbers."""


class Notify(PluginCommand[App]):
    """
    Send a message.

    Args:
        text: The message.
    """

    def __call__(self, text: str, /) -> None: ...


def plugin(loaded: object, name: str = "cache", distribution: str = "mycli_cache") -> Plugin:
    return Plugin(name = name, distribution = distribution, loaded = loaded)


def refused(*found: Plugin, items: list[object] | None = None) -> str:
    """Why the plugin was disabled (the app is built, never refused for a plugin's fault)."""
    broken = build_app_spec(app_with(App, items or [Deploy]), plugins = found).disabled_plugins
    assert [plugin.name for plugin in broken] == [plugin.name for plugin in found]
    return broken[0].reason


# ── a plugin is a group, after the app's groups ──────────────────────────────────────────────

def test_two_plugins_after_the_app_s_groups() -> None:
    spec = build_app_spec(app_with(App, [Deploy]), plugins = [plugin(Cache), plugin(Notify, "notify", "mycli_notify")])
    assert list(spec.children) == ["version", "deploy", "cache", "notify"]
    assert spec.plugins == {"cache": "mycli_cache", "notify": "mycli_notify"}
    cache = spec.children["cache"]
    assert isinstance(cache, GroupSpec)
    assert list(cache.children) == ["clear", "stats"]


def test_a_plugin_disabled_by_a_check_of_main_s_leaves_its_class_free() -> None:
    def refuse_first(name: str, node: object) -> None:
        checked.append(name)
        if len(checked) == 1:
            raise KremyDefinitionError("refused")

    checked: list[str] = []
    spec = build_app_spec(App, plugins = [plugin(Cache, "first"), plugin(Cache, "second")], check = refuse_first)
    assert ([broken.reason for broken in spec.disabled_plugins], list(spec.plugins)) == (["refused"], ["cache"])


def test_a_factory_plugin_is_called_once() -> None:
    calls: list[int] = []

    def make() -> type:
        calls.append(1)
        return Cache

    assert "cache" in build_app_spec(App, plugins = [plugin(make)]).children
    assert calls == [1]


def _styled(text: str, style: str, *, width: int) -> str:
    """The escape codes rich writes for text in a style, in the colour system the help draws with here."""
    from io import StringIO
    from typing import Literal, cast

    from rich.console import Console
    from rich.text import Text

    console, _, _ = drawing_console(width, True, stderr = False)
    system = cast("Literal['standard', '256', 'truecolor', 'windows'] | None", console.color_system)
    printed = StringIO()
    Console(file = printed, force_terminal = True, color_system = system, width = width).print(
        Text(text, style = style), end = ""
        )
    return printed.getvalue()


def test_the_help_lists_plugins_in_a_box_of_their_own() -> None:
    #* A Plugins table after Commands, in place of a mark on each row.
    spec = build_app_spec(app_with(App, [Deploy]), plugins = [plugin(Cache), plugin(Notify, "notify", "mycli_notify")])
    shown = build_help_display(spec, program = "mycli")
    assert [(row.name, row.doc) for row in shown.commands] == [
        ("version", "Print the version."), ("deploy", "Put a release on the servers."),
        ]
    assert [(row.name, row.doc, row.from_plugin) for row in shown.plugins] == [
        ("cache", "Manage the cache.", True), ("notify", "Send a message.", True),
        ]
    assert shown.render(width = 80, colour = False) == (
        "usage: mycli <command> [--verbose]\n"
        "\n"
        "The app.\n"
        "\n"
        "Commands\n"
        "  version    Print the version.\n"
        "  deploy     Put a release on the servers.\n"
        "\n"
        "Plugins\n"
        "  cache     Manage the cache.\n"
        "  notify    Send a message.\n"
        "\n"
        "Global flags\n"
        "  --verbose    Print every step.\n"
        )
    #* On a terminal, a box titled Plugins, a group's name in the group's style: the escape codes rich writes for it
    #* in the colour system the help draws with (8 colours here, 256 on a terminal), so the test is the same on each.
    coloured = shown.render(width = 80, colour = True)
    assert "Plugins" in coloured
    opened, _, _ = _styled("cache", _STYLE_GROUP, width = 80).partition("cache")
    assert opened + "cache " in coloured                # padded to the column, inside the style


def test_an_app_without_plugins_has_no_plugins_box() -> None:
    shown = build_help_display(build_app_spec(app_with(App, [Deploy])), program = "mycli")
    assert shown.plugins == () and "Plugins" not in shown.render(width = 80, colour = False)


# ── refused, naming the plugin and its distribution ──────────────────────────────────────────

def test_a_plugin_refused() -> None:
    class Loud(PluginGroup[App]):
        verbose: bool = False

        def go(self) -> None: ...

    class InGroup(PluginGroup[Deploy]):            # type: ignore[type-var]  # a plugin can't enter a group
        def go(self) -> None: ...

    class Runnable(PluginGroup[App]):
        def __call__(self) -> None: ...

    class Taken(PluginGroup[App], name = "deploy"):    # the command's name is its class's, never the entry point's
        def go(self) -> None: ...

    def boom() -> type:
        raise RuntimeError("no config")

    assert refused(plugin(Loud)) == '--verbose is declared by App and by plugin "cache" (mycli_cache). Rename one of them'
    assert refused(plugin(Taken, "ship", "other")) == (
        'App: the command deploy is both the group Deploy and plugin "ship" (other). Rename one of them (a group '
        "takes name = ...)"
        )
    assert refused(plugin(InGroup)) == (
        "InGroup's generic names Deploy as its app, and the app is App: class InGroup(PluginGroup[App])"
        )
    assert refused(plugin(Runnable)) == (
        "Runnable has __call__, and a group is never run itself: every command is a method. Name it as one "
        "(def run(self, ...))"
        )
    assert refused(plugin(3)) == "it is an object of type int: give a PluginGroup or PluginCommand class, or a function that returns one"
    assert refused(plugin(boom)) == "boom() raised RuntimeError: no config"
    assert refused(plugin(App)) == (
        "App is a BaseApp, and an app is what Main is given, never a group: Main(App), or remove it from here"
        )


def test_a_plugin_with_no_known_distribution() -> None:
    assert refused(plugin(3, distribution = "")) == (
        "it is an object of type int: give a PluginGroup or PluginCommand class, or a function that returns one"
        )


# ── load_plugins: the one function that loads them ───────────────────────────────────────────

class _Dist:
    name, version = "mycli_cache", "0.3.1"


def test_load_plugins_reads_the_group_sorted_by_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "shop_plugins.py").write_text(
        "from kremy import CommandGroup\n"
        "class Hello(CommandGroup['object']):\n"
        "    def go(self) -> None: ...\n"
        "def make() -> type:\n"
        "    return Hello\n"
        )
    monkeypatch.syspath_prepend(str(tmp_path))
    found = [
        EntryPoint(name = "made", value = "shop_plugins:make", group = "mycli.plugins"),
        EntryPoint(name = "hello", value = "shop_plugins:Hello", group = "mycli.plugins"),
        ]                                               # in the order the environment gave them: not the one used
    asked: list[str] = []

    def entry_points(*, group: str) -> list[EntryPoint]:
        asked.append(group)
        return found

    monkeypatch.setattr(plugins_module, "entry_points", entry_points)
    loaded = load_plugins("mycli.plugins")
    assert asked == ["mycli.plugins"]
    assert [(p.name, p.distribution, getattr(p.loaded, "__name__", "")) for p in loaded] == [
        ("hello", "", "Hello"), ("made", "", "make"),
        ]
    sys.modules.pop("shop_plugins", None)


def test_a_plugin_that_fails_to_import(monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken:
        name, value, dist = "cache", "mycli_cache.cli:Cache", _Dist()

        def load(self) -> object:
            raise ModuleNotFoundError("No module named 'redis'")

    monkeypatch.setattr(plugins_module, "entry_points", lambda *, group: [Broken()])
    (found,) = load_plugins("mycli.plugins")
    assert (found.name, found.loaded, found.load_error) == (
        "cache",
        None,
        'plugin "cache" (mycli_cache 0.3.1) can\'t be loaded (mycli_cache.cli:Cache): ModuleNotFoundError: No module named '
        "'redis'. Fix it, or uninstall its distribution",
        )
    assert build_app_spec(App, plugins = [found]).disabled_plugins[0].reason == (
        "it can't be loaded (mycli_cache.cli:Cache): ModuleNotFoundError: No module named 'redis'. Fix it, or "
        "uninstall its distribution"
        )


def test_a_plugin_that_ends_the_program_as_it_is_imported(monkeypatch: pytest.MonkeyPatch) -> None:
    class Leaving:
        name, value, dist = "cache", "mycli_cache.cli:Cache", _Dist()

        def load(self) -> object:
            raise SystemExit("needs redis")

    monkeypatch.setattr(plugins_module, "entry_points", lambda *, group: [Leaving()])
    assert build_app_spec(App, plugins = load_plugins("mycli.plugins")).disabled_plugins[0].reason == (
        "it can't be loaded (mycli_cache.cli:Cache): SystemExit: needs redis. Fix it, or uninstall its distribution"
        )


# ── the app names its plugins, by its name alone ──────────────────────────────────────────────

def test_the_app_names_its_group(monkeypatch: pytest.MonkeyPatch) -> None:
    class Named(BaseApp, plugins = "mycli"):
        def version(self) -> None: ...

    class Derived(Named):
        pass

    asked: list[str] = []

    def entry_points(*, group: str) -> list[object]:
        asked.append(group)
        return []

    monkeypatch.setattr(plugins_module, "entry_points", entry_points)
    build_app_spec(Named)
    build_app_spec(Derived)                         # a class derived from the app keeps its plugins
    assert asked == ["mycli.plugins", "mycli.plugins"]


def test_an_app_that_names_none_reads_no_entry_point(monkeypatch: pytest.MonkeyPatch) -> None:
    def entry_points(*, group: str) -> list[object]:
        raise AssertionError("read")

    monkeypatch.setattr(plugins_module, "entry_points", entry_points)
    assert "version" in build_app_spec(App).children


def test_the_plugins_found_are_added_after_the_app_s_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    class Named(App, plugins = "mycli"):
        pass

    asked: list[str] = []

    def load(group: str) -> list[Plugin]:
        asked.append(group)
        return [plugin(Cache)]

    monkeypatch.setattr(plugins_module, "load_plugins", load)
    spec = build_app_spec(app_with(Named, [Deploy]))
    assert (asked, list(spec.children), spec.plugins) == (
        ["mycli.plugins"], ["version", "deploy", "cache"], {"cache": "mycli_cache"},
        )


@pytest.mark.parametrize("given", ["", "my cli", "mycli.", ".mycli", "1cli", 3])
def test_a_plugins_name_refused(given: object) -> None:
    import types

    app = types.new_class("Odd", (BaseApp,), {"plugins": given}, lambda ns: ns.update(go = lambda self: None))
    shown = f'"{given}"' if isinstance(given, str) else "an object of type int"
    assert refusal(lambda: build_app_spec(app)) == (
        f'Odd: plugins = {shown} must name the app, as its plugins name it in their entry points: plugins = "mycli" '
        "reads the group mycli.plugins"
        )


def test_a_disabled_plugin_is_named_with_its_version() -> None:
    spec = build_app_spec(
        App, plugins = [Plugin(name = "cache", distribution = "mycli_cache", loaded = 3, version = "0.3.1")],
        )
    assert spec.disabled_plugins[0].label == 'plugin "cache" (mycli_cache 0.3.1)'
    assert spec.disabled_plugins[0].distribution == "mycli_cache"


# ── a refusal points at the class it is about ─────────────────────────────────────────────────

def test_a_refusal_carries_its_class() -> None:
    class Loud(CommandGroup[App]):
        verbose: bool = False

        def go(self) -> None: ...

    class Runnable(CommandGroup[App]):
        def __call__(self) -> None: ...

    class Empty(BaseApp):
        pass

    for app, items, about in ((App, [Loud], Loud), (App, [Runnable], Runnable), (Empty, [], Empty), (App, [3], App)):
        made = app_with(app, items)
        with pytest.raises(KremyDefinitionError) as caught:
            build_app_spec(made, plugins = ())
        assert caught.value.about is (made if about is app else about)       # the app's fault: the app made


def test_the_display_points_at_that_class_s_line() -> None:
    import inspect
    from kremy._errors import RefusalDisplay, RunContext, display_for

    class Runnable(CommandGroup[App]):
        def __call__(self) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(app_with(App, [Runnable]), plugins = ())
    display = display_for(caught.value, RunContext(argv = (), program = "mycli", target = App))
    assert isinstance(display, RefusalDisplay)
    line = inspect.getsourcelines(Runnable)[1]
    assert display.place.endswith(f"tests/plugins/test_plugins.py:{line}, in test_the_display_points_at_that_class_s_line.<locals>.Runnable")


# ── a broken plugin is disabled whole, and the app goes on ────────────────────────────────────

class Loud(PluginGroup[App]):
    verbose: bool = False

    def go(self) -> None: ...


class Named(App, plugins = "mycli"):
    pass


class Plain(BaseApp, plugins = "mycli"):
    def version(self) -> str:
        return "1"


def _app(
    monkeypatch: pytest.MonkeyPatch,
    *found: Plugin,
    verbosity: bool = False,
    version: str | None = None,
    ) -> Runner:
    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: list(found))
    #* An app with no flag of its own, so that kremy's verbosity flag is free.
    app = Plain if verbosity else Named
    made = app if verbosity else app_with(app, [Deploy])
    return Runner(Main(made, verbosity = verbosity, version = version), program = "app")


def test_the_app_runs_without_a_broken_plugin(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _app(monkeypatch, plugin(Loud, "loud", "mycli_loud"), plugin(Cache))
    assert cli.invoke("version").stdout == "1\n"
    assert cli.invoke("cache clear").exit_code == 0


def test_running_a_broken_plugin_is_refused_with_why_and_the_fix(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _app(monkeypatch, plugin(Loud, "loud", "mycli_loud"))
    result = cli.invoke("loud go")
    assert (result.exit_code, result.stdout) == (2, "")
    assert " ".join(result.stderr.split("usage:")[0].split()) == (
        'error: plugin "loud" (mycli_loud) is disabled: --verbose is declared by Named and by plugin "loud" '
        "(mycli_loud). Rename one of them. If it is not yours, update or uninstall mycli_loud"
        )


def _said(result: object) -> str:
    """A refusal's sentence, its lines joined (the terminal's width wraps it)."""
    stderr: str = getattr(result, "stderr")
    return " ".join(stderr.split("usage:")[0].split())


def test_help_for_a_broken_plugin_is_refused_the_same_way(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _app(monkeypatch, plugin(Loud, "loud", "mycli_loud")).invoke("loud --help")
    assert (result.exit_code, _said(result)) == (
        2,
        'error: plugin "loud" (mycli_loud) is disabled: --verbose is declared by Named and by plugin "loud" '
        "(mycli_loud). Rename one of them. If it is not yours, update or uninstall mycli_loud",
        )


def test_a_broken_plugin_is_found_by_its_name_as_a_command_is(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _app(monkeypatch, plugin(3, "my_cache")).invoke("my-cache")
    assert (result.exit_code, _said(result)) == (
        2,
        'error: plugin "my_cache" (mycli_cache) is disabled: it is an object of type int: give a PluginGroup or '
        "PluginCommand class, or a function that returns one. If it is not yours, update or uninstall mycli_cache",
        )


def test_the_help_lists_a_broken_plugin_as_disabled_in_plain_text(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _app(monkeypatch, plugin(Cache), plugin(Loud, "loud", "mycli_loud"))
    plugins_box = cli.invoke("--help").stdout.split("Plugins\n", 1)[1].split("\n\n", 1)[0]
    assert " ".join(plugins_box.split()) == (
        'cache Manage the cache. loud (mycli_loud) disabled: --verbose is declared by Named and by plugin "loud" '
        "(mycli_loud). Rename one of them"
        )


def test_a_broken_plugin_is_red_on_a_terminal() -> None:
    spec = build_app_spec(Named, plugins = [plugin(Cache), plugin(Loud, "loud", "mycli_loud")])
    rendered = build_help_display(spec, program = "app").render(width = 200, colour = True)
    red = "\x1b[1;31m"
    assert f"{red}loud" in rendered and f"{red}disabled: --verbose is declared" in rendered
    assert f"{red}cache" not in rendered


def test_a_second_plugin_with_a_taken_name_is_disabled_not_the_first() -> None:
    spec = build_app_spec(App, plugins = [plugin(Cache, "cache", "a"), plugin(Cache, "cache2", "b")])
    assert list(spec.children) == ["version", "cache"]
    assert [(plugin.name, plugin.reason) for plugin in spec.disabled_plugins] == [(
        "cache2",
        'App: the command cache is both plugin "cache" (a) and plugin "cache2" (b). Rename one of them (a group '
        "takes name = ...)",
        )]


def test_a_plugin_that_clashes_with_verbosity_is_disabled_when_it_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    class Chatty(PluginGroup[Plain], name = "chat"):
        def go(self, *, v: bool = False) -> None: ...

    cli = _app(monkeypatch, plugin(Chatty, "chat", "mycli_chat"), verbosity = True)
    assert cli.invoke("version").stdout == "1\n"
    assert _said(cli.invoke("chat go")) == (
        'error: plugin "chat" (mycli_chat) is disabled: Chatty.go: v would be typed --verbose or -v, which kremy '
        "keeps for verbosity (Main(..., verbosity = True)). Rename it, or leave verbosity off. If it is not yours, "
        "update or uninstall mycli_chat"
        )


def test_a_plugin_that_would_be_typed_version_is_disabled_when_the_app_has_one(monkeypatch: pytest.MonkeyPatch) -> None:
    class Versioned(PluginGroup[App], name = "ver"):
        def go(self, *, version: bool = False) -> None: ...

    cli = _app(monkeypatch, plugin(Versioned, "ver", "mycli_ver"), version = "1.0")
    assert cli.invoke("version").exit_code == 0
    assert _said(cli.invoke("ver go")) == (
        'error: plugin "ver" (mycli_ver) is disabled: Versioned.go: version would be typed --version, which kremy '
        "keeps for a plugin's version. Rename it. If it is not yours, update or uninstall mycli_ver"
        )


def test_a_plugin_whose_default_does_not_fit_its_annotation_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    class Odd(PluginGroup[App], name = "odd"):
        def go(self, *, count: int = "x") -> None: ...  # type: ignore[assignment]

    cli = _app(monkeypatch, plugin(Odd, "odd", "mycli_odd"))
    assert cli.invoke("version").exit_code == 0
    assert _said(cli.invoke("odd go")) == (
        'error: plugin "odd" (mycli_odd) is disabled: Odd.go: the default of count doesn\'t fit its annotation: '
        "expected type: 'int', got type 'str'. Fix the default. If it is not yours, update or uninstall mycli_odd"
        )


class OnlyPlugins(BaseApp, plugins = "mycli"):
    """Everything is a plugin."""


def test_an_app_of_plugins_all_disabled_still_runs_its_help(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: [plugin(3)])
    cli = Runner(Main(OnlyPlugins), program = "app")
    assert cli.invoke("--help").stdout == (
        "usage: app <command>\n\nEverything is a plugin.\n\nPlugins\n"
        "  cache (mycli_cache)    disabled: it is an object of type int: give a\n"
        "                         PluginGroup or PluginCommand class, or a function that\n"
        "                         returns one\n"
        )
    assert _said(cli.invoke("")) == (
        "error: app has no command to run: every plugin is broken and disabled. See app --help"
        )


# ── the app's own fault is the app's, never a plugin's ────────────────────────────────────────

def test_the_app_s_own_bad_default_refuses_the_app_even_with_only_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    class Odd(BaseApp, plugins = "mycli"):
        count: int = flag(default = "x")                # type: ignore[assignment]

    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: [plugin(Cache)])
    assert refusal(lambda: Main(Odd)) == (
        "Odd: the default of count doesn't fit its annotation: expected type: 'int', got type 'str'. Fix the default"
        )


def test_the_app_s_own_version_flag_refuses_the_app_even_with_only_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    class Versioned(BaseApp, plugins = "mycli"):
        version: bool = False

    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: [plugin(Cache)])
    assert refusal(lambda: Main(Versioned, version = "1.0")) == (
        "Versioned: version would be typed --version, which kremy keeps for the app's version "
        "(Main(..., version = ...)). Rename it"
        )


# ── --version on a plugin: its distribution's, on when its metadata has a version ─────────────

def _versioned(monkeypatch: pytest.MonkeyPatch, *, app_version: str | None = "9.9") -> Runner:
    found = [
        Plugin(name = "cache", distribution = "mycli-cache", loaded = Cache, version = "0.4.1"),
        Plugin(name = "notify", distribution = "mycli-notify", loaded = Notify),            # no version in its metadata
        ]
    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: list(found))
    return Runner(Main(app_with(Named, [Deploy]), version = app_version), program = "app")


@pytest.mark.parametrize(
    "argv",
    ["cache --version", "cache stats --version", "cache --version stats", "cache stats --size 3 --version"],
    )
def test_a_plugin_prints_its_own_version_anywhere_on_its_path(monkeypatch: pytest.MonkeyPatch, argv: str) -> None:
    assert outcome(_versioned(monkeypatch), argv) == (0, "mycli-cache 0.4.1\n", "")


def test_the_apps_version_is_still_the_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _versioned(monkeypatch)
    assert cli.invoke("--version").stdout == "app 9.9\n"
    assert cli.invoke("deploy --version").stdout == "app 9.9\n"             # not a plugin's path


def test_a_plugin_has_its_version_even_when_the_app_has_none(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _versioned(monkeypatch, app_version = None).invoke("cache --version")
    assert (result.exit_code, result.stdout) == (0, "mycli-cache 0.4.1\n")


def test_a_plugin_without_a_version_has_no_version_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _versioned(monkeypatch).invoke("notify hello --version")
    assert (result.exit_code, result.stdout) == (2, "")
    assert _said(result) == 'error: --version is not a flag of "app notify" write: app notify hello --verbose'


def test_a_plugin_s_version_takes_no_value(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _versioned(monkeypatch).invoke("cache --version=1")
    assert (result.exit_code, result.stdout) == (2, "")
    assert _said(result) == "error: --version takes no value write: app cache --version"


def test_the_first_of_help_and_version_wins_on_a_plugin(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _versioned(monkeypatch)
    assert cli.invoke("cache --version --help").stdout == "mycli-cache 0.4.1\n"
    assert cli.invoke("cache --help --version").stdout.startswith("usage: app cache")


def test_the_help_of_a_plugin_lists_its_version_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _versioned(monkeypatch)
    for line in ("cache --help", "cache stats --help"):
        shown = " ".join(cli.invoke(line).stdout.split())
        assert "--version Print the plugin's version." in shown
        assert "Print the version." not in shown                    # the app's is not valid on a plugin's path
    assert "Print the plugin's version." not in " ".join(cli.invoke("notify --help").stdout.split())
    assert "Print the plugin's version." not in " ".join(cli.invoke("--help").stdout.split())


def test_a_plugin_flag_typed_version_is_refused_whatever_the_metadata_says(monkeypatch: pytest.MonkeyPatch) -> None:
    class Versioned(PluginGroup[Named], name = "ver"):
        def go(self, *, version: bool = False) -> None: ...

    for version in ("0.1", ""):
        found = [Plugin(name = "ver", distribution = "mycli_ver", loaded = Versioned, version = version)]
        monkeypatch.setattr(plugins_module, "load_plugins", lambda group, found = found: found)
        cli = Runner(Main(app_with(Named, [Deploy])), program = "app")           # the app has no version of its own
        result = cli.invoke("ver go")
        assert (result.exit_code, "keeps for a plugin's version" in _said(result)) == (2, True)


def test_version_on_a_disabled_plugin_is_refused_never_the_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    found = [Plugin(name = "loud", distribution = "mycli_loud", loaded = Loud, version = "1.0")]
    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: found)
    result = Runner(Main(app_with(Named, [Deploy]), version = "9.9"), program = "app").invoke("loud --version")
    assert (result.exit_code, result.stdout) == (2, "")
    assert _said(result) == (
        'error: plugin "loud" (mycli_loud 1.0) is disabled: --verbose is declared by Named and by plugin "loud" '
        "(mycli_loud 1.0). Rename one of them. If it is not yours, update or uninstall mycli_loud"
        )


def test_an_app_s_own_flag_typed_version_is_its_own_on_a_plugin_s_path(monkeypatch: pytest.MonkeyPatch) -> None:
    class Owner(BaseApp, plugins = "mycli"):
        version: str = "0"

        def go(self) -> str:
            return self.version

    class Stats(PluginGroup):
        def show(self) -> str:
            return "shown"

    found = [Plugin(name = "stats", distribution = "mycli-stats", loaded = Stats, version = "0.4.1")]
    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: found)
    cli = Runner(Main(Owner), program = "app")
    assert cli.invoke("--version 1.2 stats show").stdout == "shown\n"
    assert cli.invoke("stats show --version 1.2").stdout == "shown\n"
    assert cli.invoke("--version 1.2 go").stdout == "1.2\n"
    shown = cli.invoke("stats --help").stdout
    assert "--version  text" in shown and "Print the plugin's version." not in shown


def test_a_plugin_s_version_beside_a_command_s_own_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    class Host(BaseApp, plugins = "mycli"):
        def go(self, *, version: str = "0") -> str:
            return version

    class Store(PluginGroup):
        def stats(self) -> None: ...

    found = [Plugin(name = "store", distribution = "mycli-cache", loaded = Store, version = "0.4.1")]
    monkeypatch.setattr(plugins_module, "load_plugins", lambda group: found)
    cli = Runner(Main(Host), program = "app")
    for line in ("--version store", "store --version stats", "store stats --version"):
        assert cli.invoke(line).stdout == "mycli-cache 0.4.1\n", line
    assert cli.invoke("go --version 1.2").stdout == "1.2\n"
    assert cli.invoke("--version 1.2 go --help").stdout == cli.invoke("go --help").stdout


def test_a_disabled_plugin_is_found_by_its_entry_point_s_name_and_its_command_word(
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    class Stash(PluginGroup[App]):
        verbose: bool = False                           # the app's flag too: disabled

        def go(self) -> None: ...

    cli = _app(monkeypatch, plugin(Stash, "bad", "mycli_bad"))
    said = _said(cli.invoke("stash"))
    assert said == (
        'error: plugin "bad" (mycli_bad) is disabled: --verbose is declared by Named and by plugin "bad" (mycli_bad). '
        "Rename one of them. If it is not yours, update or uninstall mycli_bad"
        )
    assert _said(cli.invoke("bad")) == said
