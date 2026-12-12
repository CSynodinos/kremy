"""
What another package writes to add to an app: a group, `PluginGroup`, or a single command run by its `__call__`,
`PluginCommand`. Either is declared as an entry point of the app's group (`class App(BaseApp, plugins = "mycli")` reads
`mycli.plugins`), as the class itself or a function with no arguments that returns one; an app never lists one in its
`groups = [...]`.

>>> from typing import Protocol
>>> from kremy.plugins import PluginGroup
>>> class AppInterface(Protocol):   # Protocol that represents the root the plugin plugs into
...     verbose: bool
...     def status(self) -> str:
...         pass
...     def controller(self) -> str:
...         pass
>>> class Cache(PluginGroup[AppInterface]):
...     def clear(self) -> str:
...         app_status = self.kremy.root.status()   # calls main app's status method; linter works here
...         return "cleared" + (" (verbose)" if self.kremy.root.verbose else "") + " | status: " + app_status
"""
from ._classes import PluginCommand, PluginGroup


__all__ = [
    "PluginCommand",
    "PluginGroup",
    ]
