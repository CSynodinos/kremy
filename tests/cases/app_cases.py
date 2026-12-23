"""
What the class app tests share: an app, its groups and commands.
"""
from typing import Any, cast

from kremy import BaseApp, CommandGroup, Main, flag
from helpers import refusal


class App(BaseApp):
    """Deploy and watch."""
    _version: str = "1.0.0"
    verbose: bool = flag(default = False, doc = "Print every step.")

    def version(self) -> str:
        """Print the version."""
        return self._version

    def _helper(self) -> None: ...


class Deploy(CommandGroup[App]):
    """Put a release on the servers."""
    region: str = flag(default = "eu", doc = "Where to.")
    token: str = flag(doc = "The token.")

    def run(self, tag: str, /, *, dry_run: bool = False) -> None:
        """Deploy the release."""

    def rollback_(self) -> None: ...

    def _notify(self) -> None: ...


class Status(CommandGroup["App"]):                  # the parent as text: resolved when Main builds
    force: bool = False

    def show(self, *services: str) -> None: ...


class Clean(CommandGroup[App]):
    force: bool = False                             # a sibling's flag of the same name: never typed in one place

    def all(self) -> None: ...


def app_with[T: type](app: T, groups: list[Any]) -> T:
    """
    The app with these groups under it: a subclass of it naming them in `groups = [...]`, as a test that wants a subset
    of an app writes one. It keeps the app's name, docstring and place, so every message and help reads as the app's.
    """
    import types
    from kremy._classes import own_doc

    made = types.new_class(
        app.__name__,
        (app,),
        {"groups": groups},
        lambda namespace: namespace.update(__doc__ = own_doc(app) or None, __qualname__ = app.__qualname__),
        )
    made.__module__ = app.__module__
    return cast(T, made)


def refused(app: Any, items: list[Any] | None = None, **options: Any) -> str:
    """Why `Main` refuses the app, with these groups under it when given, and these options of `Main`'s."""
    return refusal(lambda: Main(app_with(app, items) if items is not None else app, **options))
