"""
A line is read three times over: by the scanner (what runs), by the help's path (`--help` on it) and by completion (a
TAB after it). On every line the scanner accepts, the other two must read the same: the same command, the same words
typed by place, the same flags. The apps are `fuzzing.apps`, and one whose own flags are named `--version`.
"""
import pytest

pytest.importorskip("hypothesis")

from typing import Any, Literal

from hypothesis import example, given, strategies as st

from kremy import BaseApp, CommandGroup, Main, flag
from kremy._app import Plugin, build_app_spec
from kremy._completion.engine import _read_line              # pyright: ignore[reportPrivateUsage]
from kremy._scan import ScannedCommand, UsageProblem, scan_app, scan_commandspec
from kremy._scan.tree import path_reached
from kremy._spec import AppSpec, CommandSpec, build_function_spec
from kremy.plugins import PluginGroup
from fuzzing.apps import Shop, lists, tool
from fuzzing.lines import lists_lines, shop_lines, tool_lines
from fuzzing.strategies import argv_near


class Release(CommandGroup):
    """Releases."""
    channel: str = flag(default = "main", short = "c", doc = "Where from.")

    def run(self, tag: str = "", *, version: Literal["v1", "v2"] = "v1", quiet: bool = False) -> None:
        """Release a version."""

    def show(self, *names: str, depth: int = 1) -> None:
        """Show releases."""


class CommandVersion(BaseApp, groups = [Release]):
    """An app whose command has a flag typed --version."""
    loud: bool = flag(default = False, short = "l", doc = "Say more.")

    def list_all(self, mode: str = "") -> None:
        """List."""


class AppVersion(BaseApp):
    """An app with a flag of its own typed --version."""
    version: str = flag(default = "", doc = "Which one.")
    loud: bool = flag(default = False, short = "l", doc = "Say more.")

    def go(self, where: str = "", *, depth: int = 1) -> None:
        """Go."""

    def list_all(self) -> None:
        """List."""


class Cache(PluginGroup):
    """A plugin whose distribution has a version."""
    def stats(self, size: int = 1, /) -> None:
        """Show it."""


_PLUGIN = [Plugin(name = "cache", distribution = "app-cache", loaded = Cache, version = "0.4.1")]
_APPS: dict[str, AppSpec] = {
    "command": build_app_spec(CommandVersion, plugins = ()),
    "command, plugin": build_app_spec(CommandVersion, plugins = _PLUGIN),
    "app": build_app_spec(AppVersion, plugins = ()),
    "app, plugin": build_app_spec(AppVersion, plugins = _PLUGIN),
    }
_WORDS = [
    "release", "run", "show", "list-all", "list_all", "go", "cache", "stats", "--version", "--channel", "-c", "--quiet",
    "--loud", "-l", "--depth", "-d", "--tag", "--names", "--where", "--mode", "v1", "v2", "3", "--",
    ]


def _shop() -> AppSpec:
    spec = Main(Shop)._root                              # pyright: ignore[reportPrivateUsage]
    assert isinstance(spec, AppSpec)
    return spec


SHOP, TOOL, LISTS = _shop(), build_function_spec(tool), build_function_spec(lists)


def check_read_alike(app: AppSpec | CommandSpec, argv: list[str]) -> bool:
    """Assert that the three read a line alike; `False` for one the scanner refuses, or that asks for help or a version."""
    try:
        scanned = scan_app(app, argv) if isinstance(app, AppSpec) else scan_commandspec(app, argv)
    except UsageProblem:
        return False
    if scanned.help or scanned.version:
        return False
    if isinstance(app, AppSpec):
        end = argv.index("--") if "--" in argv else len(argv)
        assert path_reached(app, argv[:end]) == scanned.path, argv
    line = _read_line(app, argv)
    assert line is not None, argv
    assert (tuple(line.path), line.placed, line.waiting) == (
        scanned.path, len(scanned.words_by_place), None,
        ), argv
    assert set(line.typed) == _forms(line.node, scanned), argv
    return True


def _forms(node: Any, scanned: ScannedCommand) -> set[str]:
    """The flags (and the positionals by name) the scanner read, by their own forms."""
    return {entry.form for entry in (*node.positionals, *node.flags) if entry.name in scanned.flag_forms}


@pytest.mark.fuzz
@given(line = shop_lines())
def test_a_class_app_s_line_is_read_alike(line: tuple[list[str], object, str]) -> None:
    assert check_read_alike(SHOP, line[0])


@pytest.mark.fuzz
@given(line = tool_lines())
def test_a_function_app_s_line_is_read_alike(line: tuple[list[list[str]], object]) -> None:
    assert check_read_alike(TOOL, [word for unit in line[0] for word in unit])


@pytest.mark.fuzz
@given(line = lists_lines())
def test_a_line_with_words_in_brackets_is_read_alike(line: tuple[list[list[str]], object]) -> None:
    assert check_read_alike(LISTS, [word for unit in line[0] for word in unit])


@pytest.mark.fuzz
@pytest.mark.parametrize("app", list(_APPS))
@given(argv = st.one_of(st.lists(st.sampled_from(_WORDS), max_size = 7), argv_near(_WORDS, letters = "lcd")))
@example(argv = ["release", "run", "--version", "v2", "x"])
@example(argv = ["--version", "1.2", "go", "x"])
@example(argv = ["--version", "go", "go"])
@example(argv = ["--version", "1.2", "cache", "stats"])
def test_a_flag_named_version_is_read_alike(app: str, argv: list[str]) -> None:
    check_read_alike(_APPS[app], argv)


@pytest.mark.parametrize(("app", "argv"), [
    ("command", ["release", "run", "--version", "v2", "x"]),
    ("command, plugin", ["release", "run", "--version=v2", "x"]),
    ("app", ["--version", "1.2", "go", "x"]),
    ("app", ["--version", "go", "go"]),
    ("app", ["go", "--version", "1.2"]),
    ("app, plugin", ["--version", "1.2", "cache", "stats"]),
    ])
def test_these_lines_run(app: str, argv: list[str]) -> None:
    assert check_read_alike(_APPS[app], argv)
