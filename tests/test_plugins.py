"""
Plugins (`PLAN_classes.md`, C8): loaded through one function, a `Command` or a `CommandGroup` (or a factory of
either), checked as `Main`'s list is, named by their distribution in every message and in the help. How an app names
its entry-point group is open (question 4): these tests give the plugins to `build_app_spec` directly.
"""
from importlib.metadata import EntryPoint
from pathlib import Path
import sys

import pytest

from kremy import BaseApp, Command, CommandGroup, KremyDefinitionError, flag
from kremy._app import Plugin, build_app_spec
from kremy._help import get_help_display
from kremy._spec import GroupSpec
import kremy._plugins as plugins_module
from kremy._plugins import load_plugins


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


class Cache(CommandGroup[App]):
    """Manage the cache."""
    size: int = flag(default = 10, doc = "How big.")

    def clear(self) -> None:
        """Empty it."""

    def stats(self) -> None:
        """Show its numbers."""


class Notify(Command[App]):
    """Send a message."""

    def __call__(self, text: str, /) -> None: ...


def plugin(loaded: object, name: str = "cache", distribution: str = "mycli_cache") -> Plugin:
    return Plugin(name = name, distribution = distribution, loaded = loaded)


def refused(*found: Plugin, items: list[object] | None = None) -> str:
    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(App, items or [Deploy], plugins = found)
    return str(caught.value)


# ── a plugin is a Command or a group, after Main's list ──────────────────────────────────────

def test_a_group_plugin_and_a_command_plugin() -> None:
    spec = build_app_spec(App, [Deploy], plugins = [plugin(Cache), plugin(Notify, "notify", "mycli_notify")])
    assert list(spec.commands) == ["version", "deploy", "cache", "notify"]
    assert spec.plugins == {"cache": "mycli_cache", "notify": "mycli_notify"}
    cache = spec.commands["cache"]
    assert isinstance(cache, GroupSpec)
    assert (list(cache.commands), cache.plugin) == (["clear", "stats"], "mycli_cache")


def test_a_factory_plugin_is_called_once() -> None:
    calls: list[int] = []

    def make() -> type:
        calls.append(1)
        return Cache

    assert "cache" in build_app_spec(App, plugins = [plugin(make)]).commands
    assert calls == [1]


def test_the_help_lists_plugins_in_a_box_of_their_own() -> None:
    #* The owner, 2026-12-07: a Plugins table after Commands, in place of a mark on each row.
    spec = build_app_spec(App, [Deploy], plugins = [plugin(Cache), plugin(Notify, "notify", "mycli_notify")])
    shown = get_help_display(spec, program = "mycli")
    assert [(row.name, row.doc) for row in shown.commands] == [
        ("version", "Print the version."), ("deploy", "Put a release on the servers."),
        ]
    assert [(row.name, row.doc, row.plugin) for row in shown.plugins] == [
        ("cache", "Manage the cache.", "mycli_cache"), ("notify", "Send a message.", "mycli_notify"),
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
    #* On a terminal, a box titled Plugins, its names bold as the commands' are.
    coloured = shown.render(width = 80, colour = True)
    assert "Plugins" in coloured and "\x1b[1mcache \x1b[0m" in coloured


def test_an_app_without_plugins_has_no_plugins_box() -> None:
    shown = get_help_display(build_app_spec(App, [Deploy]), program = "mycli")
    assert shown.plugins == () and "Plugins" not in shown.render(width = 80, colour = False)


# ── refused, naming the plugin and its distribution ──────────────────────────────────────────

def test_a_plugin_refused() -> None:
    class Loud(CommandGroup[App]):
        verbose: bool = False

        def go(self) -> None: ...

    class InGroup(Command[Deploy]):                 # type: ignore[type-var]  # a plugin can't enter a group
        def __call__(self) -> None: ...

    class Runnable(CommandGroup[App]):
        def __call__(self) -> None: ...

    class Taken(CommandGroup[App], name = "deploy"):    # the command's name is its class's, never the entry point's
        def go(self) -> None: ...

    def boom() -> type:
        raise RuntimeError("no config")

    assert refused(plugin(Loud)) == '--verbose is declared by App and by plugin "cache" (mycli_cache). Rename one of them'
    assert refused(plugin(Taken, "ship", "other")) == (
        'App: the command deploy is both the group Deploy and plugin "ship" (other). Rename one of them (a group or '
        "a Command class takes name = ...)"
        )
    assert refused(plugin(InGroup)) == "InGroup's parent is Deploy, and the app is App: class InGroup(Command[App])"
    assert refused(plugin(Runnable)).startswith("Runnable has __call__")
    assert refused(plugin(3)) == (
        'plugin "cache" (mycli_cache) is an object of type int: give a CommandGroup or Command class, or a function '
        "that returns one"
        )
    assert refused(plugin(boom)) == 'plugin "cache" (mycli_cache): boom() raised RuntimeError: no config'
    assert refused(plugin(App)) == (
        'plugin "cache" (mycli_cache): App is a BaseApp, and the app is Main\'s first argument. The list takes groups '
        "and Command classes"
        )


def test_a_plugin_with_no_known_distribution() -> None:
    assert refused(plugin(3, distribution = "")) == (
        'plugin "cache" is an object of type int: give a CommandGroup or Command class, or a function that returns one'
        )


# ── load_plugins: the one function that loads them ───────────────────────────────────────────

class _Dist:
    name, version = "mycli_cache", "0.3.1"


def test_load_plugins_reads_the_group_in_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "shop_plugins.py").write_text(
        "from kremy import Command\n"
        "class Hello(Command['object']):\n"
        "    def __call__(self) -> None: ...\n"
        "def make() -> type:\n"
        "    return Hello\n"
        )
    monkeypatch.syspath_prepend(str(tmp_path))
    found = [
        EntryPoint(name = "hello", value = "shop_plugins:Hello", group = "mycli.plugins"),
        EntryPoint(name = "made", value = "shop_plugins:make", group = "mycli.plugins"),
        ]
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
    with pytest.raises(KremyDefinitionError) as caught:
        load_plugins("mycli.plugins")
    assert str(caught.value) == (
        'plugin "cache" (mycli_cache 0.3.1) can\'t be loaded (mycli_cache.cli:Cache): ModuleNotFoundError: No module named '
        "'redis'. Fix it, or uninstall its distribution"
        )


# ── question 4: the app names its plugins, by its name alone ─────────────────────────────────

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
    assert "version" in build_app_spec(App).commands


def test_the_plugins_found_are_added_after_the_list(monkeypatch: pytest.MonkeyPatch) -> None:
    class Named(App, plugins = "mycli"):
        pass

    asked: list[str] = []

    def load(group: str) -> list[Plugin]:
        asked.append(group)
        return [plugin(Cache)]

    monkeypatch.setattr(plugins_module, "load_plugins", load)
    spec = build_app_spec(Named, [Notify])
    assert (asked, list(spec.commands), spec.plugins) == (
        ["mycli.plugins"], ["version", "notify", "cache"], {"cache": "mycli_cache"},
        )


@pytest.mark.parametrize("given", ["", "my cli", "mycli.", ".mycli", "1cli", 3])
def test_a_plugins_name_refused(given: object) -> None:
    import types

    app = types.new_class("Odd", (BaseApp,), {"plugins": given}, lambda ns: ns.update(go = lambda self: None))
    shown = f'"{given}"' if isinstance(given, str) else "an object of type int"
    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(app)
    assert str(caught.value) == (
        f'Odd: plugins = {shown} must name the app, as its plugins name it in their entry points: plugins = "mycli" '
        "reads the group mycli.plugins"
        )


def test_a_plugin_is_named_with_its_version() -> None:
    assert refused(Plugin(name = "cache", distribution = "mycli_cache", loaded = 3, version = "0.3.1")).startswith(
        'plugin "cache" (mycli_cache 0.3.1) is an object of type int'
        )


# ── question 8: a refusal points at the class it is about ────────────────────────────────────

def test_a_refusal_carries_its_class() -> None:
    class Loud(CommandGroup[App]):
        verbose: bool = False

        def go(self) -> None: ...

    class Runnable(CommandGroup[App]):
        def __call__(self) -> None: ...

    class Empty(BaseApp):
        pass

    for app, items, about in ((App, [Loud], Loud), (App, [Runnable], Runnable), (Empty, [], Empty), (App, [3], App)):
        with pytest.raises(KremyDefinitionError) as caught:
            build_app_spec(app, items, plugins = ())
        assert caught.value.about is about


def test_the_display_points_at_that_class_s_line() -> None:
    import inspect
    from kremy._errors import LibTracebackDisplay, RunContext, error_renderer

    class Runnable(CommandGroup[App]):
        def __call__(self) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(App, [Runnable], plugins = ())
    display = error_renderer(caught.value, RunContext(argv = (), program = "mycli", target = App))
    assert isinstance(display, LibTracebackDisplay)
    line = inspect.getsourcelines(Runnable)[1]
    assert display.place.endswith(f"tests/test_plugins.py:{line}, in test_the_display_points_at_that_class_s_line.<locals>.Runnable")
