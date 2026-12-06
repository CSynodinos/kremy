"""
Plugins: `Command` or `CommandGroup` classes from other packages, found through entry points (`PLAN_cli.md`, "The app
model"; `PLAN_classes.md`, C8).

All loading goes through one function, `load_plugins`, so that a cache of each plugin's names and flags can later
stand in front of it without changing the contract (`PLAN_cli.md`, "Later"). What it loads is checked by
`build_app_spec` as anything in `Main`'s list is: a class, or a factory of one, called once.

An app names its plugins' group by its name alone (`PLAN_classes.md`, question 4; the owner, 2026-12-06): `class
App(BaseApp, plugins = "mycli")` reads `mycli.plugins`; an app that names none reads no entry points, and never
imports this module.
"""
from ._app import Plugin
from ._spec import KremyDefinitionError
from importlib.metadata import EntryPoint, entry_points


__all__ = ["load_plugins"]


def load_plugins(group: str, /) -> list[Plugin]:
    """
    Every plugin of an entry-point group, loaded, in the order `importlib.metadata` gives them.

    Args:
        group (str): The entry-point group (`mycli.plugins`).

    Returns:
        list[Plugin]: Each entry point's name, its distribution, and what it loaded (checked by `build_app_spec`).

    Raises:
        KremyDefinitionError: A plugin that fails to import, naming it and its distribution (to uninstall or pin).
    """
    return [_load(entry_point) for entry_point in entry_points(group = group)]


def _load(entry_point: EntryPoint, /) -> Plugin:
    """
    One entry point, loaded.

    Args:
        entry_point (EntryPoint): From `importlib.metadata`.

    Raises:
        KremyDefinitionError: It fails to import (anything it raises while loading).
    """
    distribution = entry_point.dist.name if entry_point.dist is not None else ""
    version = entry_point.dist.version if entry_point.dist is not None else ""
    plugin = Plugin(name = entry_point.name, distribution = distribution, loaded = None, version = version)
    try:
        loaded = entry_point.load()
    except Exception as error:
        raise KremyDefinitionError(
            f"{plugin.label} can't be loaded ({entry_point.value}): {type(error).__name__}: {error}. Fix it, or "
            "uninstall its distribution"
            ) from error
    return Plugin(name = entry_point.name, distribution = distribution, loaded = loaded, version = version)
