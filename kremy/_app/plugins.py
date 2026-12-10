"""
Plugins: `Command` or `CommandGroup` classes from other packages, found through entry points.

All loading goes through one function, `load_plugins`, so that a cache of each plugin's names and flags can stand in
front of it without changing the contract. What it loads is checked by `build_app_spec` as anything in `Main`'s list
is: a class, or a factory of one, called once.

An app names its plugins' group by its name alone: `class App(BaseApp, plugins = "mycli")` reads `mycli.plugins`; an
app that names none reads no entry points, and never imports this module.
"""
from .build import Plugin
from dataclasses import replace
from importlib.metadata import EntryPoint, entry_points


__all__ = ["load_plugins"]


def load_plugins(group: str) -> list[Plugin]:
    """
    Every plugin of an entry-point group, loaded, sorted by name (then by distribution): `importlib.metadata` promises
    no order, and when two plugins clash the earlier one wins, so which one that is must not depend on how the
    environment was built. A plugin that fails to import is returned with its `broken` reason, never raised: the app
    runs without it.

    Args:
        group (str): The entry-point group (`mycli.plugins`).

    Returns:
        list[Plugin]: Each entry point's name, its distribution, and what it loaded (checked by `build_app_spec`).
    """
    found = sorted(
        entry_points(group = group),
        key = lambda entry_point: (entry_point.name, _distribution_name(entry_point)),
        )
    return [_load(entry_point) for entry_point in found]


def _distribution_name(entry_point: EntryPoint) -> str:
    """The name of the distribution an entry point comes from, or empty when unknown."""
    return entry_point.dist.name if entry_point.dist is not None else ""


def _load(entry_point: EntryPoint) -> Plugin:
    """
    One entry point, loaded; one that fails to import (anything it raises while loading) comes back `broken`, with the
    reason and the fix.
    """
    distribution = _distribution_name(entry_point)
    version = entry_point.dist.version if entry_point.dist is not None else ""
    plugin = Plugin(name = entry_point.name, distribution = distribution, loaded = None, version = version)
    try:
        loaded = entry_point.load()
    except Exception as error:
        reason = f"can't be loaded ({entry_point.value}): {type(error).__name__}: {error}"
        return replace(plugin, broken = f"{plugin.label} {reason}. Fix it, or uninstall its distribution")
    return replace(plugin, loaded = loaded)
