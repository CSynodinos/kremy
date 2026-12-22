"""
The completion engine: what is offered at the word being completed, for a class app (its groups to any depth, its
plugins) and a function app, every answer asserted whole. Values by type (`values_of`), worded as the help words them.
"""
from dataclasses import replace
from datetime import date, timedelta
from enum import Enum, IntEnum, StrEnum
from pathlib import Path, PurePath
from typing import Annotated, Any, Literal, Optional
import os
import random

import pytest

from kremy import BaseApp, CommandGroup, Main, flag
from kremy._app import Plugin, build_app_spec
from kremy._completion.engine import Candidate, complete
from kremy._completion.values import Values, enum_words, values_of
from kremy._spec import UNANNOTATED, AppSpec, CommandSpec, build_function_spec
from kremy.models import (
    DataSize,
    Dir,
    Email,
    Executable,
    ExistingDir,
    ExistingFile,
    File,
    FileOrStdin,
    FileOrStdout,
    NewFile,
    Pipe,
    PositiveInt,
    Socket,
    )
from kremy.plugins import PluginCommand, PluginGroup


# ── the app ──────────────────────────────────────────────────────────────────────────────────

class Color(Enum):
    RED = "red"
    BLUE = "blue"


class Level(IntEnum):
    LOW = 1
    HIGH = 2


type Region = Literal["eu", "us", "ap"]
#* A long choice: the help cuts it, completion offers it whole.
Version = Literal[tuple(f"v{number:02d}" for number in range(40))]  # pyright: ignore[reportInvalidTypeForm]
_VERSIONS = [f"v{number:02d}" for number in range(40)]


class Canary(CommandGroup["Shop", "Deploy"]):
    """Release to a few servers first."""

    def start(self, percent: Literal[5, 10, 50] = 5, /) -> str:
        """Start a canary."""
        return "start"


class Deploy(CommandGroup["Shop"], groups = [Canary]):
    """
    Put a release on the servers.

    It goes region by region.
    """
    region: Region = flag(default = "eu", short = "r", doc = "Where to deploy.")

    def run(
        self,
        tag: str,
        /,
        *,
        color: Color = Color.RED,
        level: Level = Level.LOW,
        tags: list[Region] | None = None,
        env: dict[str, str] | None = None,
        dry_run: bool = False,
        depth: int = 1,
        ) -> str:
        """
        Deploy a tag.

        Args:
            color (Color): The banner's colour.
            level (Level): How careful.
            tags (list[Region]): Where else.
            env (dict[str, str]): Set on the servers.
            dry_run (bool): Say what it would do.
            depth (int): How deep.
        """
        return "run"


class Shop(BaseApp, groups = [Deploy]):
    """Run the shop."""
    quiet: bool = flag(default = False, short = "q", doc = "Print nothing.")
    loud: bool = flag(default = False, short = "l", doc = "Print more.\nEven more.")
    config: File | None = flag(default = None, doc = "The config file.")

    def copy(self, source: ExistingFile, target: Dir, /) -> str:
        """Copy a file into a folder."""
        return "copy"

    def pick(self, version: Version, /) -> str:            # pyright: ignore[reportInvalidTypeForm]
        """Pick a version."""
        return "pick"

    def tail(self, name: str, mode: Literal["head", "tail"] = "tail", *files: Path, lines: int = 10) -> str:
        """
        Show a file's end.

        Args:
            name (str): The log's name.
            mode (str): Which end.
        """
        return "tail"


def _shop(**options: Any) -> AppSpec:
    """The app as `Main` scans it."""
    spec = Main(Shop, **options)._root                   # pyright: ignore[reportPrivateUsage]
    assert isinstance(spec, AppSpec)
    return spec


def _offered(words: list[str], current: str, *, version: bool = False, **options: Any) -> list[Candidate]:
    return complete(_shop(**options), words, current, has_version = version)


def _plain(*values: str) -> list[Candidate]:
    return [Candidate("plain", value) for value in values]


_HELP = Candidate("plain", "--help", "Print the help.")
_SHORT_HELP = Candidate("plain", "-h", "Print the help.")
_VERSION = Candidate("plain", "--version", "Print the version.")
_FILES = Candidate("file", "")
_DIRS = Candidate("dir", "")
_QUIET = Candidate("plain", "--quiet", "Print nothing.")
_LOUD = Candidate("plain", "--loud", "Print more.")
_CONFIG = Candidate("plain", "--config", "The config file.")
_APP_FLAGS = [_QUIET, _LOUD, _CONFIG]


# ── the top level and the groups ─────────────────────────────────────────────────────────────

def test_the_top_level_offers_the_commands_and_groups_with_their_summaries() -> None:
    assert _offered([], "") == [
        Candidate("plain", "copy", "Copy a file into a folder."),
        Candidate("plain", "pick", "Pick a version."),
        Candidate("plain", "tail", "Show a file's end."),
        Candidate("plain", "deploy", "Put a release on the servers."),
        ]


@pytest.mark.parametrize(("current", "offered"), [
    ("t", ["tail"]),
    ("de", ["deploy"]),
    ("x", []),
    ("DEPLOY", []),
    ])
def test_the_commands_are_filtered_by_what_is_typed(current: str, offered: list[str]) -> None:
    assert [candidate.value for candidate in _offered([], current)] == offered


def test_a_group_offers_its_commands_and_groups() -> None:
    assert _offered(["deploy"], "") == [
        Candidate("plain", "run", "Deploy a tag."),
        Candidate("plain", "canary", "Release to a few servers first."),
        ]


def test_a_group_nested_in_a_group_offers_its_commands() -> None:
    assert _offered(["deploy", "canary"], "") == [Candidate("plain", "start", "Start a canary.")]
    assert _offered(["deploy", "canary", "start"], "") == _plain("5", "10", "50")
    assert _offered(["deploy", "canary", "start", "5"], "") == []


def test_three_deep_with_the_app_s_flags_before_the_path() -> None:
    assert _offered(["-q", "--config", "shop.toml", "deploy", "canary", "start"], "--") == [
        Candidate("plain", "--region", "Where to deploy."),
        _LOUD,
        _HELP,
        ]


def test_an_underscore_is_typed_as_a_dash() -> None:
    class Tools(BaseApp):
        def dry_run(self) -> str:
            """Try it."""
            return ""

        def dry_out(self) -> str:
            """Dry it."""
            return ""

    spec = Main(Tools)._root                             # pyright: ignore[reportPrivateUsage]
    assert spec is not None
    assert complete(spec, [], "dry_r", has_version = False) == [Candidate("plain", "dry-run", "Try it.")]
    assert complete(spec, [], "dry-", has_version = False) == [
        Candidate("plain", "dry-run", "Try it."),
        Candidate("plain", "dry-out", "Dry it."),
        ]
    assert complete(spec, ["dry_run"], "-", has_version = False) == [_HELP, _SHORT_HELP]


def test_a_choice_read_as_a_flag_is_offered_only_where_it_is_a_value() -> None:
    def tune(mode: Literal["-fast", "slow", -1], /, *, level: Literal["-x", "y"] = "y") -> str:
        return f"{mode} {level}"

    spec = build_function_spec(tune)
    slow, minus_one = Candidate("plain", "slow"), Candidate("plain", "-1")
    assert complete(spec, [], "", has_version = False) == [slow, minus_one]
    assert complete(spec, ["--level"], "", has_version = False) == [Candidate("plain", "y")]
    assert complete(spec, ["--"], "", has_version = False) == [Candidate("plain", "-fast"), slow, minus_one]


# ── flags ────────────────────────────────────────────────────────────────────────────────────

def test_a_lone_dash_offers_every_form_then_the_short_ones() -> None:
    assert _offered([], "-", version = True) == [
        *_APP_FLAGS,
        _HELP,
        _VERSION,
        Candidate("plain", "-q", "Print nothing."),
        Candidate("plain", "-l", "Print more."),
        _SHORT_HELP,
        ]


def test_two_dashes_offer_the_long_forms_only() -> None:
    assert _offered([], "--", version = True) == [*_APP_FLAGS, _HELP, _VERSION]


def test_the_flags_are_filtered_by_what_is_typed() -> None:
    assert _offered([], "--c") == [_CONFIG]
    assert _offered([], "--v", version = True) == [_VERSION]
    assert _offered([], "-q") == []                     # a short form only on a lone dash


def test_a_group_between_the_path_s_words_offers_only_the_help_and_the_version() -> None:
    assert _offered(["deploy"], "-", version = True) == [_HELP, _VERSION, _SHORT_HELP]
    assert _offered(["deploy"], "--") == [_HELP]


def test_a_command_offers_its_flags_then_its_path_s() -> None:
    assert _offered(["deploy", "run"], "-", version = True) == [
        Candidate("plain", "--color", "The banner's colour."),
        Candidate("plain", "--level", "How careful."),
        Candidate("plain", "--tags", "Where else."),
        Candidate("plain", "--env", "Set on the servers."),
        Candidate("plain", "--dry-run", "Say what it would do."),
        Candidate("plain", "--depth", "How deep."),
        Candidate("plain", "--region", "Where to deploy."),
        *_APP_FLAGS,
        _HELP,
        _VERSION,
        Candidate("plain", "-r", "Where to deploy."),
        Candidate("plain", "-q", "Print nothing."),
        Candidate("plain", "-l", "Print more."),
        _SHORT_HELP,
        ]


def test_a_command_s_positionals_typed_by_name_come_first() -> None:
    assert _offered(["tail"], "--") == [
        Candidate("plain", "--name", "The log's name."),
        Candidate("plain", "--mode", "Which end."),
        Candidate("plain", "--lines", ""),
        *_APP_FLAGS,
        _HELP,
        ]


def test_a_positional_filled_by_place_or_by_name_is_not_offered_by_name() -> None:
    assert _offered(["tail", "app.log"], "--n") == []
    assert _offered(["tail", "--name", "app.log"], "--") == [
        Candidate("plain", "--mode", "Which end."),
        Candidate("plain", "--lines", ""),
        *_APP_FLAGS,
        _HELP,
        ]


def test_a_flag_typed_is_offered_no_more() -> None:
    assert _offered(["deploy", "run", "--color", "red", "--dry-run", "-r", "us"], "--d") == [
        Candidate("plain", "--depth", "How deep."),
        ]


def test_a_flag_typed_before_the_path_is_offered_no_more() -> None:
    assert _offered(["--quiet", "deploy", "run"], "--") == [
        Candidate("plain", "--color", "The banner's colour."),
        Candidate("plain", "--level", "How careful."),
        Candidate("plain", "--tags", "Where else."),
        Candidate("plain", "--env", "Set on the servers."),
        Candidate("plain", "--dry-run", "Say what it would do."),
        Candidate("plain", "--depth", "How deep."),
        Candidate("plain", "--region", "Where to deploy."),
        _LOUD,
        _CONFIG,
        _HELP,
        ]


def test_switches_typed_in_a_bundle_are_offered_no_more() -> None:
    assert _offered(["-ql"], "-") == [_CONFIG, _HELP, _SHORT_HELP]
    assert _offered(["copy", "-lq"], "-") == [_CONFIG, _HELP, _SHORT_HELP]


def test_a_list_or_a_dict_flag_is_offered_again() -> None:
    line = ["deploy", "run", "--tags", "eu", "--env", "A=1", "--color", "red", "--level", "1", "--depth", "2"]
    assert _offered(line, "--") == [
        Candidate("plain", "--tags", "Where else."),
        Candidate("plain", "--env", "Set on the servers."),
        Candidate("plain", "--dry-run", "Say what it would do."),
        Candidate("plain", "--region", "Where to deploy."),
        *_APP_FLAGS,
        _HELP,
        ]


def test_the_help_and_the_version_typed_are_offered_no_more() -> None:
    assert _offered(["--help"], "--", version = True) == [*_APP_FLAGS, _VERSION]
    assert _offered(["-h", "--version"], "--", version = True) == _APP_FLAGS
    assert _offered(["--help-all"], "--") == _APP_FLAGS


def test_a_value_after_equals_waits_for_nothing() -> None:
    assert _offered(["--config=shop.toml"], "") == _offered([], "")
    assert _offered(["deploy", "run", "--depth=3"], "--de") == []
    assert _offered(["deploy", "run", "-d5"], "--de") == []   # -d is no flag of run: the line is unread


def test_an_int_flag_glued_to_its_number_is_read() -> None:
    class Ping(BaseApp):
        def ping(self, *, c: int = 1, quiet: bool = False) -> str:
            """Ping."""
            return ""

    spec = Main(Ping)._root                              # pyright: ignore[reportPrivateUsage]
    assert spec is not None
    assert complete(spec, ["ping", "-c5"], "--", has_version = False) == [Candidate("plain", "--quiet", ""), _HELP]


# ── a flag waiting for its value ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("words", "current", "offered"), [
    (["deploy", "run", "--color"], "", _plain("red", "blue")),                  # an Enum
    (["deploy", "run", "--color"], "b", _plain("blue")),
    (["deploy", "run", "--level"], "", _plain("1", "2")),                       # an IntEnum
    (["deploy", "run", "--tags"], "", _plain("eu", "us", "ap")),                # a list of a choice
    (["deploy", "run", "--tags", "eu", "--tags"], "a", _plain("ap")),
    (["deploy", "run", "--env"], "", []),                                       # a dict
    (["deploy", "run", "--depth"], "", [_FILES]),                               # an int: the shell's own
    (["deploy", "run", "-r"], "", _plain("eu", "us", "ap")),                    # by its short form
    (["deploy", "run", "--region"], "x", []),
    (["--config"], "", [_FILES]),                                               # a path type, before the path
    (["deploy", "run", "--config"], "", [_FILES]),
    (["tail", "--mode"], "", _plain("head", "tail")),                           # a positional typed by name
    (["tail", "--name"], "", [_FILES]),
    ])
def test_a_flag_waiting_for_its_value_offers_only_its_values(
    words: list[str],
    current: str,
    offered: list[Candidate],
    ) -> None:
    assert _offered(words, current) == offered


def test_a_flag_waiting_for_its_value_offers_no_flag_even_after_a_dash() -> None:
    assert _offered(["deploy", "run", "--color"], "-") == []


def test_a_flag_left_without_its_value_reads_no_further() -> None:
    assert _offered(["--config", "--quiet"], "") == []


# ── positionals ──────────────────────────────────────────────────────────────────────────────

def test_positionals_are_offered_by_place() -> None:
    assert _offered(["copy"], "") == [_FILES]                                   # ExistingFile
    assert _offered(["copy", "a.txt"], "") == [_DIRS]                           # Dir
    assert _offered(["copy", "a.txt", "out"], "") == []                         # all filled


def test_a_variadic_positional_repeats() -> None:
    assert _offered(["tail", "app"], "") == _plain("head", "tail")
    assert _offered(["tail", "app", "h"], "") == [_FILES]
    assert _offered(["tail", "app", "head", "a", "b", "c"], "") == [_FILES]


def test_a_positional_typed_by_name_leaves_the_place_to_the_next() -> None:
    assert _offered(["tail", "--name", "app"], "") == _plain("head", "tail")
    assert _offered(["tail", "--mode", "head"], "") == [_FILES]


def test_a_positional_typed_in_brackets_is_offered_nothing() -> None:
    def tag(names: list[Literal["a", "b"]], paths: tuple[Path, ...], then: Literal["x", "y"]) -> None: ...

    command = build_function_spec(tag)
    assert complete(command, [], "", has_version = False) == []                    # neither a choice's words nor files
    assert complete(command, ["[a]"], "", has_version = False) == []
    assert complete(command, ["[a]", "[p]"], "", has_version = False) == _plain("x", "y")
    assert complete(command, ["--names"], "", has_version = False) == []           # typed by name too


def test_a_long_choice_is_offered_whole() -> None:
    assert _offered(["pick"], "") == _plain(*_VERSIONS)
    assert _offered(["pick"], "v3") == _plain(*(value for value in _VERSIONS if value.startswith("v3")))


def test_after_two_dashes_every_word_is_a_positional() -> None:
    assert _offered(["tail", "--"], "") == [_FILES]
    assert _offered(["tail", "--"], "-") == [_FILES]
    assert _offered(["tail", "--", "-x"], "") == _plain("head", "tail")
    assert _offered(["tail", "--", "--lines"], "t") == _plain("tail")


def test_two_dashes_before_the_command_read_no_further() -> None:
    assert _offered(["--"], "") == []
    assert _offered(["deploy", "--"], "") == []


def test_a_negative_number_is_a_positional() -> None:
    assert _offered(["tail", "-5"], "") == _plain("head", "tail")


# ── a line that can't be read ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("words", [
    ["nope"],
    ["deploy", "nope"],
    ["_private"],
    ["--nope"],
    ["deploy", "--region", "eu"],                       # a flag between the path's words
    ["-qx"],
    ["--help=yes"],
    ["deploy", "run", "--nope"],
    ["deploy", "run", "--depth", "--dry-run"],
    ])
@pytest.mark.parametrize("current", ["", "-", "--", "r"])
def test_a_line_it_can_t_read_is_offered_nothing(words: list[str], current: str) -> None:
    assert _offered(words, current, version = True) == []


def test_a_private_method_is_never_offered() -> None:
    class Secretive(BaseApp):
        def shown(self) -> str:
            """Shown."""
            return ""

        def _helper(self) -> str:
            return ""

    spec = Main(Secretive)._root                         # pyright: ignore[reportPrivateUsage]
    assert spec is not None
    assert complete(spec, [], "", has_version = False) == [Candidate("plain", "shown", "Shown.")]
    assert complete(spec, [], "_", has_version = False) == []
    assert complete(spec, ["_helper"], "", has_version = False) == []


# ── kremy's flags ────────────────────────────────────────────────────────────────────────────

_VERBOSE = Candidate("plain", "--verbose", "Print more: -v, -vv, -vvv or --verbose, each one more.")
_SHORT_VERBOSE = Candidate("plain", "-v", "Print more: -v, -vv, -vvv or --verbose, each one more.")
_LOG = Candidate("plain", "--log", "Append what echo prints, errors and log records to this file.")


def test_the_verbosity_and_the_log_are_offered_with_the_app_s_flags() -> None:
    assert _offered([], "-", verbosity = True, log = True) == [
        *_APP_FLAGS,
        _VERBOSE,
        _LOG,
        _HELP,
        Candidate("plain", "-q", "Print nothing."),
        Candidate("plain", "-l", "Print more."),
        _SHORT_VERBOSE,
        _SHORT_HELP,
        ]
    assert _offered(["--log"], "", log = True) == [_FILES]


@pytest.mark.parametrize(("words", "again"), [
    (["copy"], True),
    (["-v", "copy"], True),
    (["-vv", "copy"], True),
    (["copy", "-v", "--verbose"], True),
    (["-vvv", "copy"], False),
    (["-v", "copy", "-vv"], False),
    (["copy", "--verbose", "-v", "-v"], False),
    (["-qvv", "copy", "-v"], False),
    ])
def test_the_verbosity_is_offered_until_it_is_typed_three_times(words: list[str], again: bool) -> None:
    assert (_VERBOSE in _offered(words, "--", verbosity = True)) is again


def test_the_version_is_offered_everywhere_the_app_has_one() -> None:
    assert _offered(["deploy", "canary", "start"], "--v", version = True) == [_VERSION]
    assert _offered(["deploy", "canary", "start"], "--v") == []


# ── plugins ──────────────────────────────────────────────────────────────────────────────────

class Cache(PluginGroup[Shop]):
    """The cache."""

    def clear(self, *, everything: bool = False) -> str:
        """Empty it."""
        return "cleared"


class Ping(PluginCommand[Shop]):
    """Answer."""

    def __call__(self, *, twice: bool = False) -> str:
        return "pong"


class Odd(PluginCommand[Shop], name = "odd-one"):
    """No __call__: disabled."""


def _with_plugins() -> AppSpec:
    plugins = [
        Plugin(name = "cache", distribution = "shop_cache", loaded = Cache),
        Plugin(name = "ping", distribution = "shop_ping", loaded = Ping),
        Plugin(name = "odd", distribution = "shop_odd", loaded = Odd),
        ]
    spec = build_app_spec(Shop, plugins = plugins)
    #* As `Main` gives it when a plugin's distribution has a version: the cache's has, the ping's hasn't.
    return replace(spec, plugin_versions = {"cache": "shop-cache 1.0"})


def test_plugins_are_offered_and_a_disabled_one_never() -> None:
    spec = _with_plugins()
    assert [plugin.typed for plugin in spec.disabled_plugins] == ["odd-one"]
    assert complete(spec, [], "", has_version = True)[-2:] == [
        Candidate("plain", "cache", "The cache."),
        Candidate("plain", "ping", "Answer."),
        ]
    assert complete(spec, [], "o", has_version = True) == []
    assert complete(spec, ["odd-one"], "", has_version = True) == []
    assert complete(spec, ["odd"], "-", has_version = True) == []


def test_a_plugin_group_and_command_complete_as_any() -> None:
    spec = _with_plugins()
    assert complete(spec, ["cache"], "", has_version = True) == [Candidate("plain", "clear", "Empty it.")]
    assert complete(spec, ["ping"], "--", has_version = True) == [Candidate("plain", "--twice", ""), *_APP_FLAGS, _HELP]


def test_a_plugin_s_version_is_offered_on_its_path_only() -> None:
    spec = _with_plugins()
    plugin_version = Candidate("plain", "--version", "Print the plugin's version.")
    assert complete(spec, ["cache"], "--", has_version = True) == [_HELP, plugin_version]
    assert complete(spec, ["cache", "clear"], "--v", has_version = False) == [plugin_version]
    assert complete(spec, ["ping"], "--v", has_version = True) == []          # its distribution has none
    assert complete(spec, ["copy"], "--v", has_version = True) == [_VERSION]  # elsewhere, the app's


# ── a function app ───────────────────────────────────────────────────────────────────────────

def greet(name: Literal["ana", "bo"], times: int = 1, /, *, loud: bool = False, color: Color = Color.RED) -> str:
    """
    Say hello.

    Args:
        loud (bool): Shout it.
    """
    return name


def _greet() -> CommandSpec:
    spec = Main(greet, version = "1.0", verbosity = True)._root  # pyright: ignore[reportPrivateUsage]
    assert isinstance(spec, CommandSpec)
    return spec


def test_a_function_app_completes_as_a_command() -> None:
    assert complete(_greet(), [], "", has_version = True) == _plain("ana", "bo")
    assert complete(_greet(), ["ana"], "", has_version = True) == [_FILES]
    assert complete(_greet(), ["ana", "2"], "", has_version = True) == []
    assert complete(_greet(), [], "--", has_version = True) == [
        Candidate("plain", "--loud", "Shout it."),
        Candidate("plain", "--color", ""),
        _VERBOSE,
        _HELP,
        _VERSION,
        ]
    assert complete(_greet(), ["--color"], "", has_version = True) == _plain("red", "blue")
    assert complete(_greet(), ["--loud", "-vvv"], "-", has_version = True) == [
        Candidate("plain", "--color", ""),
        _HELP,
        _VERSION,
        _SHORT_HELP,
        ]
    assert complete(_greet(), ["nope", "--nope"], "", has_version = True) == []


# ── values by type ───────────────────────────────────────────────────────────────────────────

class Seconds(DataSize):
    """A transform of text."""


@pytest.mark.parametrize(("annotation", "values"), [
    (Literal["a", "b"], Values(words = ("a", "b"))),
    (Literal["a", "b"] | None, Values(words = ("a", "b"))),
    (Optional[Literal["a"]], Values(words = ("a",))),
    (Literal["a"] | Literal["b", "a"], Values(words = ("a", "b"))),
    (Annotated[Literal["a"], "meta"], Values(words = ("a",))),
    (Region, Values(words = ("eu", "us", "ap"))),
    (list[Literal["a", "b"]], Values(words = ("a", "b"))),
    (tuple[Literal["a"], ...], Values(words = ("a",))),
    (Color, Values(words = ("red", "blue"))),
    (Color | int, Values(words = ("red", "blue"), listing = "file")),
    (bool, Values()),
    (dict[str, int], Values()),
    (dict[str, int] | None, Values()),
    (File, Values(listing = "file")),
    (ExistingFile, Values(listing = "file")),
    (NewFile, Values(listing = "file")),
    (FileOrStdin, Values(listing = "file")),
    (FileOrStdout, Values(listing = "file")),
    (Executable, Values(listing = "file")),
    (Pipe, Values(listing = "file")),
    (Socket, Values(listing = "file")),
    (Dir, Values(listing = "dir")),
    (ExistingDir, Values(listing = "dir")),
    (ExistingDir | None, Values(listing = "dir")),
    (list[Dir], Values(listing = "dir")),
    (Dir | File, Values(listing = "dir")),                    # the first member's listing
    (File | Dir, Values(listing = "file")),
    (Path, Values(listing = "file")),
    (PurePath, Values(listing = "file")),
    (os.PathLike, Values(listing = "file")),
    (os.PathLike[str], Values(listing = "file")),
    (str, Values(listing = "file")),
    (int, Values(listing = "file")),
    (Email, Values(listing = "file")),
    (PositiveInt, Values(listing = "file")),
    (Seconds, Values(listing = "file")),
    (UNANNOTATED, Values(listing = "file")),
    (Any, Values(listing = "file")),
    (list, Values(listing = "file")),
    ])
def test_the_values_of_a_type(annotation: object, values: Values) -> None:
    assert values_of(annotation) == values


class Delay(Enum):
    SHORT = timedelta(seconds = 90)
    LONG = timedelta(hours = 1)


class Day(Enum):
    FIRST = date(2026, 1, 1)


class Nested(Enum):
    INNER = Color.RED


class Mixed(Enum):
    TEXT = "a"
    NUMBER = 2
    REAL = 1.5
    FLAG = True
    RAW = b"x"
    NONE = None
    PATH = Path("a/b")


class Mode(StrEnum):
    FAST = "fast"
    SLOW = "slow"


class Size(str, Enum):
    S = "small"
    L = "large"


@pytest.mark.parametrize("enum", [Color, Level, Delay, Day, Nested, Mixed, Mode, Size])
def test_an_enum_is_worded_as_the_help_words_it(enum: type[Enum]) -> None:
    from kremy._help.type_wording import choice_values

    assert enum_words(enum) == choice_values(enum)


@pytest.mark.parametrize("annotation", [
    Literal["a", "b"],
    Literal[1, 2] | None,
    Region,
    list[Region],
    Annotated[Color, "meta"],
    Color | Literal["green"],
    Version,
    ])
def test_a_choice_s_values_are_the_help_s(annotation: object) -> None:
    from kremy._help.type_wording import choice_values

    assert values_of(annotation).words == choice_values(annotation)


@pytest.mark.parametrize(("doc", "description"), [
    ("Deploy a tag.", "Deploy a tag."),
    ("Deploy a tag\nover two lines.\n\nMore.", "Deploy a tag over two lines."),
    ("\nAfter a blank line.", "After a blank line."),
    ("Args:\n    name (str): A name.", ""),
    ("Summary.\nReturns:\n    int: Something.", "Summary."),
    ("Run it like this:\n\nMore.", "Run it like this:"),
    ("Two kinds:\n  - one\n  - two", "Two kinds: - one - two"),
    ("", ""),
    ])
def test_a_command_s_description_is_the_help_s_summary_on_one_line(doc: str, description: str) -> None:
    def go(self: BaseApp) -> None:
        pass

    go.__doc__ = doc

    tool = type("Tool", (BaseApp,), {"go": go})
    assert complete(build_app_spec(tool), [], "g", has_version = False) == [Candidate("plain", "go", description)]


def test_a_value_the_shell_cannot_take_is_left_out() -> None:
    def odd(word: Literal["a\tb", "c\nd", "", "ok"]) -> str:
        return word

    spec = Main(odd)._root                              # pyright: ignore[reportPrivateUsage]
    assert complete(spec, [], "", has_version = False) == _plain("ok")


def test_a_description_is_one_line() -> None:
    class Tabbed(BaseApp):
        flagged: bool = flag(default = False, doc = "A\ttab.\nA second line.")

        def run(self) -> str:
            """First line
            continued.

            Second paragraph.
            """
            return ""

    spec = Main(Tabbed)._root                            # pyright: ignore[reportPrivateUsage]
    assert spec is not None
    assert complete(spec, [], "", has_version = False) == [Candidate("plain", "run", "First line continued.")]
    assert complete(spec, [], "--f", has_version = False) == [Candidate("plain", "--flagged", "A tab.")]


def test_a_command_s_own_version_flag_is_read_and_completed_as_its_own() -> None:
    class Tools(BaseApp):
        def run(self, target: Literal["x", "y"], /, *, version: Literal["v1", "v2"] = "v1") -> str:
            """Run."""
            return ""

    spec = Main(Tools)._root                             # pyright: ignore[reportPrivateUsage]
    assert spec is not None
    assert complete(spec, ["run", "--version"], "", has_version = False) == _plain("v1", "v2")
    assert complete(spec, ["run", "--version", "v2"], "", has_version = False) == _plain("x", "y")
    assert complete(spec, ["run", "--version=v2", "x"], "--", has_version = False) == [_HELP]


def test_a_flag_typed_with_an_underscore_is_completed() -> None:
    assert _offered(["deploy", "run"], "--dry_") == [Candidate("plain", "--dry-run", "Say what it would do.")]
    assert _offered(["deploy", "run"], "--dry_r") == [Candidate("plain", "--dry-run", "Say what it would do.")]
    assert _offered(["deploy", "run"], "--dry_x") == []


def test_an_empty_value_after_equals_is_a_value() -> None:
    assert _offered(["--config="], "t") == [Candidate("plain", "tail", "Show a file's end.")]
    assert _offered(["deploy", "run", "--region="], "--de") == [Candidate("plain", "--depth", "How deep.")]


# ── never raising ────────────────────────────────────────────────────────────────────────────

_JUNK = [
    "", "-", "--", "---", "-=", "--=", "=", "-vvvv", "-qlv", "-ql5", "-r5", "-d5", "--region=", "--region=eu",
    "--help=x", "-h", "--help-all", "--version", "--version=1", "deploy_", "DEPLOY", "_private", "\n", "\t", "-5",
    "-.5", "ü", "--ü", "a=b", "--env", "A=1", "copy", "deploy", "run", "canary", "start", "tail", "pick", "cache",
    "ping", "odd-one", "odd", "clear", "--tags", "--color", "red", "--config", "--log", "--verbose", "-v", "x" * 300,
    ]


@pytest.mark.parametrize("seed", range(4))
def test_random_lines_never_raise(seed: int) -> None:
    chance = random.Random(seed)
    apps: list[AppSpec | CommandSpec] = [
        _with_plugins(),
        _shop(version = "1", verbosity = True, log = True),
        _greet(),
        ]
    for _ in range(1500):
        app = chance.choice(apps)
        words = [chance.choice(_JUNK) for _ in range(chance.randrange(8))]
        current = chance.choice(_JUNK)
        offered = complete(app, words, current, has_version = chance.random() < 0.5)
        for candidate in offered:
            assert candidate.kind in ("plain", "file", "dir")
            assert not any(sign in f"{candidate.value}{candidate.description}" for sign in "\t\n\r")


# ── what a request loads ─────────────────────────────────────────────────────────────────────

_LOADS = '''
import sys
from enum import Enum
from typing import Literal
from kremy import BaseApp, CommandGroup, Main, flag

class Color(Enum):
    RED = "red"

class Deploy(CommandGroup["App"]):
    """Deploy."""
    def run(self, tag: Literal["v1"], /, *, color: Color = Color.RED) -> str:
        """Run."""
        return tag

class App(BaseApp, groups = [Deploy]):
    """The app."""
    quiet: bool = flag(default = False, short = "q", doc = "Hush.")

spec = Main(App, verbosity = True)._root
before = set(sys.modules)
from kremy._completion.engine import complete
lines = [([], ""), ([], "-"), (["deploy"], ""), (["deploy", "run"], ""), (["deploy", "run", "--color"], "")]
for words, current in lines:
    complete(spec, words, current, has_version = True)
print(sorted(set(sys.modules) - before))
'''


def test_the_engine_loads_nothing_but_itself() -> None:
    import subprocess
    import sys

    done = subprocess.run([sys.executable, "-c", _LOADS], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout) == (
        0,
        "['kremy._completion', 'kremy._completion.engine', 'kremy._completion.values']\n",
        )
