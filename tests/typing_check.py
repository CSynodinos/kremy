"""
What an editor reads of a class app: run by pyright (`tests/app/test_building_blocks.py` does, where
pyright is installed), never collected by pytest. Every `assert_type` must hold, and every line marked
`# pyright: ignore` must be an error, or pyright reports the ignore as unnecessary.
"""
# pyright: strict, reportUnnecessaryTypeIgnoreComment=true
from typing import Any, Protocol, assert_type

from dataclasses import field

from kremy import AppParent, BaseApp, CommandGroup, Main, flag, flags, JsonIn


class App(BaseApp):
    verbose: bool = flag(default = False, doc = "Print every step.")
    tags: list[str] = flag(default_factory = list[str])     # `list` alone: list[Unknown] in strict, as for field()
    token: str = flag(doc = "Required.")

    def check(self) -> None: ...


class Deploy(CommandGroup[App]):
    region: str = flag(default = "eu")

    def run(self, tag: str, /) -> str:
        assert_type(self.kremy.root, App)
        assert_type(self.kremy.root.verbose, bool)
        return tag


class Build(CommandGroup[App], name = "make"):
    _cache: dict[str, str] = field(default_factory = dict[str, str])       # private state: allowed

    def site(self, target: str = "site", /, *, fast: bool = False) -> None:
        assert_type(self.kremy.root.tags, list[str])


class Verbose(Protocol):
    verbose: bool


class Cache(CommandGroup[Verbose]):
    def clear(self) -> None:
        assert_type(self.kremy.root, Verbose)                 # a Protocol parent gives a Protocol root


@flags
class Retries:
    retries: int = flag(default = 0, doc = "How often to retry.")
    patience: float = 1.5
    reason: str = flag(doc = "Required.")


class Backup(Retries, CommandGroup[App]):
    def now(self) -> None:
        assert_type(self.retries, int)
        assert_type(self.patience, float)


assert_type(Retries(reason = "x").retries, int)
assert_type(Retries(reason = "x", patience = 2.0).patience, float)
Retries()                               # pyright: ignore   (reason has no default)
Retries(reason = 3)                     # pyright: ignore


app = App(token = "t", verbose = True)
assert_type(app.verbose, bool)
assert_type(app.tags, list[str])
assert_type(Deploy(region = "us").region, str)
Build(fast = True)                      # pyright: ignore   (a method's inputs are its parameters, never the group's)

App()                                   # pyright: ignore
App(token = "t")                        # every flag with a default may be left out: flag(default = ...) is read
flag(False)                             # pyright: ignore   (a default by keyword only)
App("t")                                # pyright: ignore
App(token = 3)                          # pyright: ignore
assert_type(app.kremy.parent, None)     # the app has no parent
assert_type(app.kremy.root, App)        # the app's root is itself


# ── nested: the generic types the root and the parent ────────────────────────

class Canary(CommandGroup[App, Deploy]):
    percent: int = flag(default = 10)

    def start(self) -> None:
        assert_type(self.kremy.root, App)
        assert_type(self.kremy.parent, Deploy)
        assert_type(self.kremy.parent.region, str)


class Promote(CommandGroup[App, Canary]):
    def run(self) -> None:
        assert_type(self.kremy.parent.percent, int)
        assert_type(self.kremy.parent.kremy.parent, Deploy)


class Finder(CommandGroup[App, Canary]):
    def run(self) -> None:
        assert_type(self.kremy.find(Deploy), Deploy)          # the class asked for, however far above
        assert_type(self.kremy.find(App), App)
        self.kremy.find("Deploy")                       # pyright: ignore   (a class, never a name)


class Loose(CommandGroup):                              # no generic: the root Any, the parent None (a generic types it)
    def go(self) -> None:
        assert_type(self.kremy.parent, None)


AppGroup = CommandGroup[App, AppParent]                 # a template: the root said once


class Top(AppGroup):                                    # directly under the app: no parent
    def go(self) -> None:
        assert_type(self.kremy.root, App)
        assert_type(self.kremy.parent, None)


class Below(AppGroup[Top]):
    def run(self) -> None:
        assert_type(self.kremy.parent, Top)


class Shared(AppGroup[AppParent]):                      # a class template: what its groups share
    dry_run: bool = flag(default = False)


class Db(Shared):
    def go(self) -> None:
        assert_type(self.kremy.parent, None)
        assert_type(self.dry_run, bool)


class Migrate(Shared[Db]):
    def go(self) -> None:
        assert_type(self.kremy.parent, Db)


class Listed(BaseApp, groups = [Deploy, lambda: Canary]):    # the tree on the class: a group, or a factory
    pass


class Grouped(CommandGroup[App], groups = [Promote]):
    pass


class NotAList(BaseApp, groups = Deploy):               # pyright: ignore   (a list of groups)
    pass


Main(Listed)
Main(Listed, version = "1.0", verbosity = True, depth = 3)
Main(Listed, [Deploy])                                  # pyright: ignore   (Main takes the app alone)


class Strict(CommandGroup[App], check_return = True):   # pyright: ignore
    pass


# ── kremy.models: what a path is, a value's type ─────────────────────────────

from kremy.models import DataSize, Dir, ExistingFile, Glob, Port, Regex


def save(source: ExistingFile, *, to: Dir, size: DataSize) -> None:
    assert_type(source.read_text(), str)                # a Path
    assert_type(to.mkdir(parents = True, exist_ok = True), None)
    assert_type(size.value, int)


assert_type(Regex("a").value.pattern, str)
assert_type(Glob("*.py").matches("a.py"), bool)
assert_type(Port(80) + 1, int)


def limits(plain: JsonIn, counts: JsonIn[dict[str, int]], numbers: JsonIn[list[int]]) -> None:
    assert_type(plain.value, dict[str, str])            # no type given: text to text
    assert_type(counts.value, dict[str, int])
    assert_type(numbers.value, list[int])
    assert_type(JsonIn[dict[str, int]]("{}").value, dict[str, int])


class Anywhere(CommandGroup[App, Any]):                 # the parent said nothing of: placed where it is listed
    def go(self) -> None:
        assert_type(self.kremy.root, App)
        assert_type(self.kremy.parent, Any)


# ── kremy.plugins: what another package adds ─────────────────────────────────

from kremy.plugins import PluginCommand, PluginGroup


class CacheGroup(PluginGroup[Verbose]):                # its root a Protocol: it never imports the app
    def clear(self) -> None:
        assert_type(self.kremy.root, Verbose)
        assert_type(self.kremy.parent, None)                # a plugin is directly under the app


class Notify(PluginCommand[Verbose]):
    def __call__(self, text: str, /) -> None:
        assert_type(self.kremy.root.verbose, bool)
        assert_type(self.kremy.parent, None)


class Nested(PluginGroup[App, Deploy]):                 # pyright: ignore   (a plugin names its root only)
    pass
