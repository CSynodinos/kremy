"""
Completion never offers what is hidden: a hidden command, a hidden group and everything in it, a hidden flag, a flag a
command hides with `hide_flags`, a hidden plugin and a hidden member of a plugin. Every line completion can reach is
walked, at every word, and nothing hidden ever appears; a line through a hidden group or command is offered nothing.
"""
from dataclasses import replace
from typing import Literal

import pytest

from kremy import BaseApp, CommandGroup, flag, hide, hide_flags
from kremy._app import Plugin, build_app_spec
from kremy._completion.engine import Candidate, complete
from kremy._spec import AppSpec
from kremy.plugins import PluginCommand, PluginGroup


class Deploy(CommandGroup["App"]):
    """Put a release on the servers."""
    region: Literal["eu", "us"] = flag(default = "eu", doc = "Where to deploy.")

    @hide_flags("dump", "retries")
    def run(self, tag: Literal["v1", "v2"], /, *, dump: bool = False, fast: bool = False, retries: int = 0) -> str:
        """Deploy the release."""
        return f"run {tag}"

    @hide
    def reset(self) -> str:
        """Start again."""
        return "reset"


class Canary(CommandGroup["App", "Debug"]):
    """A canary."""

    def start(self) -> str:
        """Start one."""
        return "start"


@hide
class Debug(CommandGroup["App"], groups = [Canary]):
    """Look inside."""
    depth: int = flag(default = 1, doc = "How deep.")

    def probe(self, *, raw: bool = False) -> str:
        """Probe."""
        return "probe"


@hide_flags("trace")
class App(BaseApp, groups = [Deploy, Debug]):
    """The app."""
    verbose: bool = flag(default = False, short = "v", doc = "Print every step.")
    trace: bool = flag(default = False, short = "t", doc = "Trace every call.")

    def status(self) -> str:
        """Show the status."""
        return "status"

    @hide
    def secret(self) -> str:
        """A command nobody is told of."""
        return "secret"


@hide_flags("token")
class Cache(PluginGroup[App]):
    """The cache."""
    token: str = flag(default = "", doc = "A token nobody is told of.")

    def clear(self) -> str:
        """Empty it."""
        return "cleared"

    @hide
    def purge(self) -> str:
        """Empty it for good."""
        return "purged"


@hide
class Ghost(PluginCommand[App]):
    """A plugin nobody is told of."""

    def __call__(self) -> str:
        return "boo"


#* Every hidden name; the visible ones share no prefix with them past their first letters.
_HIDDEN: frozenset[str] = frozenset({
    "reset", "debug", "canary", "start", "probe", "secret", "purge", "ghost",
    "--dump", "--retries", "--depth", "--raw", "--trace", "-t", "--token",
    })


def _app() -> AppSpec:
    plugins = [
        Plugin(name = "cache", distribution = "mycli_cache", loaded = Cache),
        Plugin(name = "ghost", distribution = "mycli_ghost", loaded = Ghost),
        ]
    spec = build_app_spec(App, plugins = plugins)
    #* As `Main` gives it when the plugins' distributions have versions: their --version is on their paths.
    return replace(spec, plugin_versions = {"cache": "mycli-cache 1.0", "ghost": "mycli-ghost 1.0"})


def _every_line(app: AppSpec) -> list[tuple[str, ...]]:
    """Every line completion leads to, up to five words: each word offered, a path's value as `x`."""
    lines: list[tuple[str, ...]] = [()]
    frontier: list[tuple[str, ...]] = [()]
    for _ in range(5):
        following: list[tuple[str, ...]] = []
        for line in frontier:
            offered = complete(app, line, "", has_version = True) + complete(app, line, "-", has_version = True)
            for candidate in offered:
                word = candidate.value if candidate.kind == "plain" else "x"
                following.append((*line, word))
        frontier = list(dict.fromkeys(following))
        lines.extend(frontier)
    return lines


def _currents() -> list[str]:
    """Every word state: nothing yet, a dash, two, and every prefix of every hidden name."""
    prefixes = {name[:end] for name in _HIDDEN for end in range(1, len(name) + 1)}
    return ["", "-", "--", *sorted(prefixes)]


def test_the_app_is_built_with_everything_hidden_in_it() -> None:
    app = _app()
    assert (list(app.children), app.disabled_plugins) == (["status", "secret", "deploy", "debug", "cache", "ghost"], ())


def test_nothing_hidden_is_offered_anywhere() -> None:
    app = _app()
    lines = _every_line(app)
    assert len(lines) > 100                             # the walk reaches far
    shown = [
        (line, current, candidate.value)
        for line in lines
        for current in _currents()
        for candidate in complete(app, line, current, has_version = True)
        if candidate.value in _HIDDEN
        ]
    assert shown == []


@pytest.mark.parametrize("line", [
    ("secret",),
    ("debug",),
    ("debug", "probe"),
    ("debug", "canary"),
    ("debug", "canary", "start"),
    ("deploy", "reset"),
    ("cache", "purge"),
    ("ghost",),
    ("--verbose", "debug", "probe"),
    ])
@pytest.mark.parametrize("current", ["", "-", "--", "--r", "p"])
def test_a_line_through_something_hidden_is_offered_nothing(line: tuple[str, ...], current: str) -> None:
    assert complete(_app(), line, current, has_version = True) == []


def test_the_top_level_lists_only_what_is_shown() -> None:
    assert complete(_app(), [], "", has_version = True) == [
        Candidate("plain", "status", "Show the status."),
        Candidate("plain", "deploy", "Put a release on the servers."),
        Candidate("plain", "cache", "The cache."),
        ]


def test_the_app_s_flags_leave_the_hidden_one_out() -> None:
    assert complete(_app(), [], "-", has_version = True) == [
        Candidate("plain", "--verbose", "Print every step."),
        Candidate("plain", "--help", "Print the help."),
        Candidate("plain", "--version", "Print the version."),
        Candidate("plain", "-v", "Print every step."),
        Candidate("plain", "-h", "Print the help."),
        ]


def test_a_hidden_flag_typed_is_read_and_still_not_offered() -> None:
    assert complete(_app(), ["--trace"], "", has_version = True) == [
        Candidate("plain", "status", "Show the status."),
        Candidate("plain", "deploy", "Put a release on the servers."),
        Candidate("plain", "cache", "The cache."),
        ]
    assert complete(_app(), ["-tv", "status"], "--", has_version = True) == [
        Candidate("plain", "--help", "Print the help."),
        Candidate("plain", "--version", "Print the version."),
        ]


def test_hide_flags_on_a_command_leaves_its_flags_out() -> None:
    assert complete(_app(), ["deploy", "run"], "--", has_version = True) == [
        Candidate("plain", "--fast", ""),
        Candidate("plain", "--region", "Where to deploy."),
        Candidate("plain", "--verbose", "Print every step."),
        Candidate("plain", "--help", "Print the help."),
        Candidate("plain", "--version", "Print the version."),
        ]


def test_a_hidden_flag_waiting_for_its_value_is_offered_nothing() -> None:
    assert complete(_app(), ["deploy", "run", "--retries"], "", has_version = True) == []
    assert complete(_app(), ["cache", "clear", "--token"], "", has_version = True) == []


def test_a_plugin_s_hidden_member_and_flag_are_left_out() -> None:
    assert complete(_app(), ["cache"], "", has_version = True) == [Candidate("plain", "clear", "Empty it.")]
    assert complete(_app(), ["cache", "clear"], "--", has_version = True) == [
        Candidate("plain", "--verbose", "Print every step."),
        Candidate("plain", "--help", "Print the help."),
        Candidate("plain", "--version", "Print the plugin's version."),
        ]
