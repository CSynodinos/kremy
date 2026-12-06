"""
What an editor reads of a class app (`PLAN_classes.md`, C1): run by pyright (`tests/test_classes.py` does, where
pyright is installed), never collected by pytest. Every `assert_type` must hold, and every line marked
`# pyright: ignore` must be an error, or pyright reports the ignore as unnecessary.
"""
# pyright: strict, reportUnnecessaryTypeIgnoreComment=true
from typing import assert_type

from kremy import BaseApp, Command, CommandGroup, flag


class App(BaseApp):
    verbose: bool = flag(default = False, doc = "Print every step.")
    tags: list[str] = flag(default_factory = list[str])     # `list` alone: list[Unknown] in strict, as for field()
    token: str = flag(doc = "Required.")

    def check(self) -> None: ...


class Deploy(CommandGroup[App]):
    region: str = flag(default = "eu")

    def run(self, tag: str, /) -> str:
        assert_type(self.kremy.parent, App)
        assert_type(self.kremy.parent.verbose, bool)
        return tag


class Build(Command[App], name = "make"):
    fast: bool = False

    def __call__(self, target: str = "site", /) -> None:
        assert_type(self.kremy.parent.tags, list[str])


app = App(token = "t", verbose = True)
assert_type(app.verbose, bool)
assert_type(app.tags, list[str])
assert_type(Deploy(region = "us").region, str)
assert_type(Build(fast = True).fast, bool)

App()                                   # pyright: ignore
App(token = "t")                        # every flag with a default may be left out: flag(default = ...) is read
flag(False)                             # pyright: ignore   (a default by keyword only: the owner, 2026-12-06)
App("t")                                # pyright: ignore
App(token = 3)                          # pyright: ignore
app.kremy.parent                        # pyright: ignore


class Strict(CommandGroup[App], check_return = True):   # pyright: ignore
    pass
