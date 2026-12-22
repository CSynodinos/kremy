"""
Putting a class app together: `Main(App)` described and checked before anything runs.

`build_app_spec` follows `Main`'s documented order: the app, then what it lists in its `groups = [...]` (each item
resolved, a factory called once), each class checked by the rules of its kind and against where it is placed (and so is
each class a group lists in its own `groups = [...]`, at any depth, to the app's `depth`), names checked in each set,
and every flag checked to be unique along every path; then each plugin, on its own, disabled whole when it fails. Each
refusal is a `KremyDefinitionError` that names what is refused and how to write it instead.
"""
from .nodes import (
    GroupClass,
    take_command_name,
    build_group_spec,
    class_command_name,
    method_command,
    plugin_command,
    resolve_item_type,
    resolve_plugin_type,
    )
from .members import check_class_can_be_made, check_shadowed_builtins, collect_cls_members
from .flag_fields import build_layer_spec
from .checks import check_command_placement, check_unique_along_path
from .._spec import (
    AppSpec,
    DisabledPlugin,
    CommandSpec,
    GroupSpec,
    KremyDefinitionError,
    LayerSpec,
    command_key,
    describe_object,
    DEEPEST,
    every_command,
    function_label,
    is_hidden,
    is_displayed,
    )
from .._classes import PluginCommand, groups_keyword, is_plugin_command, own_doc, plugins_keyword
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any, cast
import re


__all__ = [
    "build_app_spec",
    "Plugin",
    ]


@dataclass(frozen = True, slots = True)
class Plugin:
    """
    A plugin found through an entry point, loaded: what is added to the app after its own groups.

    Args:
        name (str): The entry point's name (`cache`).
        distribution (str): The distribution it comes from (`mycli_cache`), or empty when unknown.
        loaded (object): What the entry point loaded: a `PluginGroup` or `PluginCommand` class, or a factory of
            one.
        version (str): The distribution's version (`0.3.1`), or empty when unknown: a message names it, so the user
            knows what to pin or uninstall.
        load_error (str): Why it could not be loaded, or empty: the plugin is then disabled, and `loaded` is `None`.
    """
    name: str
    distribution: str
    loaded: object
    version: str = ""
    load_error: str = ""

    @property
    def label(self) -> str:
        """How a message names it: `plugin "cache" (mycli_cache 0.3.1)`."""
        made_by = " ".join(part for part in (self.distribution, self.version) if part)
        return f'plugin "{self.name}"' + (f" ({made_by})" if made_by else "")


def build_app_spec(
    app: type,
    *,
    plugins: Iterable[Plugin] | None = None,
    check_app: Callable[[LayerSpec], None] | None = None,
    check: Callable[[str, CommandSpec | GroupSpec], None] | None = None,
    depth: int = 3,
    ) -> AppSpec:
    """
    Describe and check a class app: the app, then the groups it lists (and what each group lists), then the plugins,
    in that order.

    A plugin is checked on its own, and one that fails any check is disabled whole, never the app: it is left out
    of the commands and listed in `AppSpec.disabled_plugins` with its reason.

    A refusal carries the class it is about (`KremyDefinitionError.about`), so its display points at that class's
    line; the app's when no other class is to blame.

    Args:
        app (type): A `BaseApp` subclass.
        plugins (Iterable[Plugin] | None): The plugins, loaded; `None` reads the entry points of the group the app
            names (`class App(BaseApp, plugins = "mycli")`: `mycli.plugins`), none when it names none.
        check_app (Callable[[LayerSpec], None] | None): What else the app's own class must pass, before any plugin is
            added (so the app's fault is never taken for a plugin's), raising `KremyDefinitionError` when it doesn't.
        check (Callable[[str, CommandSpec | GroupSpec], None] | None): What else a plugin's command or group (by its
            name) must pass to be used, raising `KremyDefinitionError` when it doesn't.
        depth (int): How many command words a command may be reached by, at most (`Main(..., depth = ...)`).

    Raises:
        KremyDefinitionError: The first thing refused in the app or its groups, in `Main`'s order (a plugin's
            fault is never raised).
    """
    try:
        return _build(
            app = app,
            plugins = plugins,
            check_app = check_app,
            check = check,
            depth = depth,
            )
    except KremyDefinitionError as error:
        if error.about is None:
            error.about = app
        raise


def _check_class(cls: type) -> None:
    """What any class of the app must pass before its members are read."""
    check_shadowed_builtins(cls)
    check_class_can_be_made(cls)
    return


def _run_build_step[T](cls: type, step: Callable[[], T]) -> T:
    """
    Run one step of building the app for `cls`, and return what it returns.

    A `KremyDefinitionError` from the step that names no class yet is marked as about `cls`, so its display points at
    that class's line (`at shop.py:12, in Deploy`).
    """
    try:
        return step()
    except KremyDefinitionError as error:
        if error.about is None:
            error.about = cls
        raise


def _build(
    app: type,
    plugins: Iterable[Plugin] | None,
    check_app: Callable[[LayerSpec], None] | None,
    check: Callable[[str, CommandSpec | GroupSpec], None] | None,
    depth: int,
    ) -> AppSpec:
    """`build_app_spec`'s work, in `Main`'s order."""
    if plugins is None:
        group = _plugin_group(app)
        if group:
            from .plugins import load_plugins          # only for an app that has plugins: entry points cost start-up
            plugins = load_plugins(group)
        else:
            plugins = ()

    #* 1. The app, then each class it lists by the rules of its kind and against where it is placed, in the order
    #* listed (a factory called as its turn comes), each group's own list built with it.
    _run_build_step(app, lambda: _check_class(app))
    if is_hidden(app):
        raise KremyDefinitionError(
            f"{app.__name__} is the app, and the app is where the help starts: remove @hide (@hide_flags hides "
            "flags, @hide a group or a command)"
            )
    app_layer = build_layer_spec(app)
    if check_app is not None:
        check_app(app_layer)
    app_methods, app_private = collect_cls_members(app, "app")
    commands: dict[str, CommandSpec | GroupSpec] = {}
    owners: dict[str, str] = {}                         # name -> what holds it, for a clash
    plugin_of: dict[str, str] = {}
    for method_name, method, static in app_methods:
        take_command_name(app, owners, command_key(method_name), f"{app.__name__}.{method_name}")
        commands[command_key(method_name)] = method_command(
            method,
            (command_key(method_name),),
            (app_layer,),
            static = static,
            )
    placing = _Placing(app = app, seen = {}, distribution = "", depth = depth)
    commands.update(_build_nested(
        placing = placing,
        holder = app,
        path = (),
        layers = (app_layer,),
        owners = owners,
        ))
    for command in every_command(commands):
        _run_build_step(command.layers[-1].cls, lambda: _check_depth(command, app, depth))

    #* 2. Every flag unique along every path of the app and its groups, with everything known.
    for command in every_command(commands):
        #* A clash is about the class along the path that brought the later name: the innermost.
        _run_build_step(command.layers[-1].cls, lambda: check_unique_along_path(command, plugin_labels = {}))

    #* 3. Each plugin on its own, after all of that: one that fails anything is disabled whole, and the app goes on.
    disabled: list[DisabledPlugin] = []
    versions: dict[str, str] = {}
    own_version = any(flag.form == "--version" for flag in app_layer.flags)
    for plugin in plugins:
        named: list[tuple[str, bool]] = []        # its command word and whether it is hidden, once both are known
        try:
            added = _add_plugin(
                plugin = plugin,
                placing = placing,
                app_layer = app_layer,
                owners = owners,
                check = check,
                named = named,
                )
        except KremyDefinitionError as error:
            disabled.append(DisabledPlugin(
                name = plugin.name,
                label = plugin.label,
                distribution = plugin.distribution,
                reason = _reason_without(plugin.label, str(error)),
                word = named[0][0] if named else "",
                hidden = named[0][1] if named else False,
                ))
            continue
        name, node = added
        commands[name] = node
        plugin_of[name] = plugin.distribution or plugin.name        # never empty: it marks the command a plugin's
        #* An app with a flag of its own typed --version keeps it, on a plugin's path too.
        if plugin.distribution and plugin.version and not own_version:
            versions[name] = f"{plugin.distribution} {plugin.version}"
    if commands and not disabled and not any(is_displayed(node) for node in commands.values()):
        raise KremyDefinitionError(
            f"Every command of {app.__name__} is hidden, so the app would list none: remove @hide from one of them"
            )
    if not commands and not disabled:               # an app of plugins, all disabled, still shows its help and why
        raise KremyDefinitionError(
            f"{app.__name__} has no commands: give it a public method, or list a group in its groups = [...]"
            )

    return AppSpec(
        target = app,
        flags = app_layer.flags,
        children = commands,
        private_methods = app_private,
        doc = own_doc(app),
        layers = (app_layer,),
        plugins = plugin_of,
        plugin_versions = versions,
        disabled_plugins = tuple(disabled),
        )


@dataclass(frozen = True, slots = True)
class _Placing:
    """
    What building a tree of classes shares: the app, where each class was listed so far (a class goes in one place),
    the distribution of a plugin's tree (empty for the app's own), and the most command words a command may be reached
    by.
    """
    app: type
    seen: dict[type, str]
    distribution: str
    depth: int
    plugin: bool = False


def _note_placed(placing: _Placing, cls: type, where: str) -> None:
    """
    Note where a class is listed.

    Args:
        placing (_Placing): What the tree shares.
        cls (type): The class.
        where (str): How a message names the list (`Shop's groups`, `Deploy's groups`).

    Raises:
        KremyDefinitionError: It is listed somewhere already.
    """
    if cls in placing.seen:
        before = placing.seen[cls]
        places = f" in {where}" if before == where else f": in {before} and in {where}"
        raise KremyDefinitionError(f"{cls.__name__} is listed twice{places}. A class is in one place: list it once")
    placing.seen[cls] = where
    return


def _build_node(
    placing: _Placing,
    cls: GroupClass,
    path: tuple[str, ...],
    above: tuple[LayerSpec, ...],
    parent: type | None,
    ) -> GroupSpec:
    """
    A group, checked by the rules of a group and against where it is placed, with what it lists, built the same way, at
    any depth (a group past the app's depth refused before anything under it is made).

    Args:
        placing (_Placing): What the tree shares.
        cls (GroupClass): The group.
        path (tuple[str, ...]): The words that reach it.
        above (tuple[LayerSpec, ...]): The layers above it: the app's, then each group's.
        parent (type | None): The group that lists it, or `None` at the top.
    """
    _run_build_step(cls, lambda: _refuse_too_deep(cls.__name__, path, placing.app, placing.depth))
    _run_build_step(cls, lambda: _check_class(cls))
    _run_build_step(cls, lambda: check_command_placement(cls, placing.app, parent, plugin = placing.plugin))

    def nested(layers: tuple[LayerSpec, ...], owners: dict[str, str]) -> dict[str, CommandSpec | GroupSpec]:
        return _build_nested(placing = placing, holder = cls, path = path, layers = layers, owners = owners)

    return _run_build_step(
        cls,
        lambda: build_group_spec(
            cls = cls,
            path = path,
            above = above,
            distribution = placing.distribution,
            nested = nested,
            )
        )


def _build_nested(
    placing: _Placing,
    holder: type,
    path: tuple[str, ...],
    layers: tuple[LayerSpec, ...],
    owners: dict[str, str],
    ) -> dict[str, CommandSpec | GroupSpec]:
    """
    What the app or a group lists in its `groups = [...]`, in order: each item resolved (a factory called once), its
    name free beside the holder's own commands (its methods took theirs first), built under it.

    Args:
        placing (_Placing): What the tree shares.
        holder (type): The app or the group whose `groups` these are.
        path (tuple[str, ...]): The words that reach the holder (none for the app).
        layers (tuple[LayerSpec, ...]): The holder's layers: the app's, each group's above, its own.
        owners (dict[str, str]): The names taken in the holder so far, with what holds each.

    Raises:
        KremyDefinitionError: `groups` that is no list; an item that is no group (or a factory of one); a name taken;
            a class listed twice.
    """
    given = groups_keyword(holder)
    if given is None:
        return {}
    name_of = holder.__name__
    if not isinstance(given, (list, tuple)):
        base, example = ("BaseApp", "Deploy") if holder is placing.app else ("CommandGroup", "Canary")
        raise KremyDefinitionError(
            f"{name_of}: groups = {describe_object(given)} must list the groups under it: "
            f"class {name_of}({base}, groups = [{example}])"
            )
    parent = None if holder is placing.app else holder
    nodes: dict[str, CommandSpec | GroupSpec] = {}
    for index, item in enumerate(cast("list[object] | tuple[object, ...]", given), start = 1):
        cls = _run_build_step(holder, lambda: resolve_item_type(item, f"{name_of}'s groups, item {index}"))
        _run_build_step(cls, lambda: _note_placed(placing, cls, f"{name_of}'s groups"))
        name = _run_build_step(cls, lambda: class_command_name(cls))
        _run_build_step(cls, lambda: take_command_name(holder, owners, name, f"the group {cls.__name__}"))
        nodes[name] = _build_node(
            placing = placing,
            cls = cls,
            path = (*path, name),
            above = layers,
            parent = parent,
            )
    return nodes


def _check_depth(command: CommandSpec, app: type, depth: int) -> None:
    """
    Refuse a command reached by more command words than the app's `depth` allows: a group's method one word below it.

    Args:
        command (CommandSpec): The command.
        app (type): The app.
        depth (int): The most command words allowed.

    Raises:
        KremyDefinitionError: Naming the command, its path and the fix.
    """
    inner = command.layers[-1].cls
    label = inner.__name__ if is_plugin_command(inner) else function_label(command.target)
    _refuse_too_deep(label, command.path, app, depth)
    return


def _refuse_too_deep(label: str, path: tuple[str, ...], app: type, depth: int) -> None:
    """
    Refuse what is reached by more command words than `depth`.

    Args:
        label (str): How a message names it (`Promote`, `Canary.start`).
        path (tuple[str, ...]): The words that reach it.
        app (type): The app.
        depth (int): The most command words allowed.

    Raises:
        KremyDefinitionError: Past `depth`, with the fix: a higher depth, while kremy reads that many words.
    """
    words = len(path)
    if words <= depth:
        return
    fix = "flatten it" if words > DEEPEST else f"flatten it, or set Main({app.__name__}, depth = {words})"
    raise KremyDefinitionError(
        f"{label} is {words} levels below {app.__name__} ({' '.join(path)}); the limit is {depth}: {fix}"
        )


def _reason_without(label: str, message: str) -> str:
    """A refusal's message as a plugin's reason: its label taken off the front (`it is ...`, `it can't ...`)."""
    reason = message.removeprefix(label).removeprefix(":").lstrip()
    return f"it {reason}" if reason.startswith(("is ", "can't ")) else reason


def _add_plugin(
    plugin: Plugin,
    placing: _Placing,
    app_layer: LayerSpec,
    owners: dict[str, str],
    check: Callable[[str, CommandSpec | GroupSpec], None] | None,
    named: list[tuple[str, bool]],
    ) -> tuple[str, CommandSpec | GroupSpec]:
    """
    One plugin, checked and built on its own: a `PluginGroup` by every rule of a group, a `PluginCommand` by a plugin
    command's; its name free, every flag of each of its commands unique along its path, and whatever `check` adds.
    Nothing is taken (no name) unless all of it passes. Its command word (and whether it is hidden) goes in `named` once
    the word is known to be its own, so a plugin disabled after that is found by the word the user types.

    Raises:
        KremyDefinitionError: The first thing wrong with it, the plugin's own fault.
    """
    if plugin.load_error:
        raise KremyDefinitionError(plugin.load_error)
    app = placing.app
    cls = resolve_plugin_type(plugin.loaded, plugin.label)
    name = _run_build_step(cls, lambda: class_command_name(cls))
    taken = dict(owners)
    _run_build_step(cls, lambda: take_command_name(app, taken, name, plugin.label or f"the plugin {cls.__name__}"))
    named.append((name, is_hidden(cls)))
    #* Its own tree, which knows where the app's classes are: kept only when the plugin is.
    own = replace(placing, seen = dict(placing.seen), distribution = plugin.distribution, plugin = True)
    _run_build_step(cls, lambda: _note_placed(own, cls, plugin.label))
    node: CommandSpec | GroupSpec
    if is_plugin_command(cls):
        _run_build_step(cls, lambda: _check_class(cls))
        _run_build_step(cls, lambda: check_command_placement(cls, app, None, plugin = True))
        node = _run_build_step(cls, lambda: plugin_command(cast("type[PluginCommand[Any]]", cls), (name,), (app_layer,)))
    else:
        node = _build_node(placing = own, cls = cast("GroupClass", cls), path = (name,), above = (app_layer,), parent = None)
    for command in every_command({name: node}):
        _run_build_step(command.layers[-1].cls, lambda: _check_depth(command, app, placing.depth))
    for command in every_command({name: node}):
        _run_build_step(
            command.layers[-1].cls,
            lambda: check_unique_along_path(command, plugin_labels = {cls: plugin.label}),
            )
    if check is not None:
        _run_build_step(cls, lambda: check(name, node))
    owners[name] = plugin.label
    placing.seen.update(own.seen)
    return name, node


def _plugin_group(app: type) -> str:
    """
    The entry-point group an app's plugins are read from: `class App(BaseApp, plugins = "mycli")` gives
    `mycli.plugins`; empty when it names none.

    Raises:
        KremyDefinitionError: A name that is no text, or not a dotted name of letters, digits, `_` and `-`.
    """
    given = plugins_keyword(app)
    if given is None:
        return ""
    if not isinstance(given, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*(\.[A-Za-z_][A-Za-z0-9_-]*)*", given):
        shown = f'"{given}"' if isinstance(given, str) else describe_object(given)
        raise KremyDefinitionError(
            f'{app.__name__}: plugins = {shown} must name the app, as its plugins name it in their entry points: '
            'plugins = "mycli" reads the group mycli.plugins'
            )
    return f"{given}.plugins"
