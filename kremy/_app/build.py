"""
Putting a class app together: `Main(App, [Deploy, Status, Build])` described and checked before anything runs.

`build_app_spec` follows `Main`'s documented order: the list is resolved (a factory called once), each class is
checked by the rules of its kind and against where it is placed (and so is each class a group lists in its
`commands = [...]`, at any depth, to the app's `depth`), names are checked in each set, and every flag is checked to be
unique along every path; then each plugin, on its own, disabled whole when it fails. Each refusal is a
`KremyDefinitionError` that names what is refused and how to write it instead.
"""
from .nodes import (
    CommandClass,
    GroupClass,
    add_command_once,
    build_group_spec,
    class_command_name,
    command_class,
    method_command,
    resolve_item_type,
    )
from .members import check_shadowed_builtins, collect_cls_members
from .flag_fields import class_layer
from .checks import check_command_placement, check_unique_along_path
from .._spec import (
    AppSpec,
    BrokenPlugin,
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
    word_is_displayed,
    )
from .._classes import CommandGroup, commands_keyword, is_command_class, own_doc, plugins_keyword
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import cast
import re


__all__ = [
    "build_app_spec",
    "Plugin",
    ]


@dataclass(frozen = True, slots = True)
class Plugin:
    """
    A plugin found through an entry point, loaded: what `Main` adds after its list.

    Args:
        name (str): The entry point's name (`cache`).
        distribution (str): The distribution it comes from (`mycli_cache`), or empty when unknown.
        loaded (object): What the entry point loaded: a `Command` or `CommandGroup` class, or a factory of either.
        version (str): The distribution's version (`0.3.1`), or empty when unknown: a message names it, so the user
            knows what to pin or uninstall.
        broken (str): Why it could not be loaded, or empty: the plugin is then disabled, and `loaded` is `None`.
    """
    name: str
    distribution: str
    loaded: object
    version: str = ""
    broken: str = ""

    @property
    def label(self) -> str:
        """How a message names it: `plugin "cache" (mycli_cache 0.3.1)`."""
        made_by = " ".join(part for part in (self.distribution, self.version) if part)
        return f'plugin "{self.name}"' + (f" ({made_by})" if made_by else "")


def build_app_spec(
    app: type,
    items: Iterable[object] | None = None,
    *,
    plugins: Iterable[Plugin] | None = None,
    check_app: Callable[[LayerSpec], None] | None = None,
    check: Callable[[str, CommandSpec | GroupSpec], None] | None = None,
    depth: int = 3,
    ) -> AppSpec:
    """
    Describe and check a class app: the app, then `Main`'s list (and what each group lists), then the plugins, in that
    order.

    A plugin is checked on its own, and one that fails any check is disabled whole, never the app: it is left out
    of the commands and listed in `AppSpec.broken` with its reason.

    A refusal carries the class it is about (`KremyDefinitionError.about`), so its display points at that class's
    line; the app's when no other class is to blame.

    Args:
        app (type): A `BaseApp` subclass.
        items (Iterable[object] | None): `Main`'s list: `CommandGroup` and `Command` classes, or factories (callables
            with no arguments) returning one, each called once.
        plugins (Iterable[Plugin] | None): The plugins, loaded; `None` reads the entry points of the group the app
            names (`class App(BaseApp, plugins = "mycli")`: `mycli.plugins`), none when it names none.
        check_app (Callable[[LayerSpec], None] | None): What else the app's own class must pass, before any plugin is
            added (so the app's fault is never taken for a plugin's), raising `KremyDefinitionError` when it doesn't.
        check (Callable[[str, CommandSpec | GroupSpec], None] | None): What else a plugin's command or group (by its
            name) must pass to be used, raising `KremyDefinitionError` when it doesn't.
        depth (int): How many command words a command may be reached by, at most (`Main(..., depth = ...)`).

    Raises:
        KremyDefinitionError: The first thing refused in the app or `Main`'s list, in `Main`'s order (a plugin's
            fault is never raised).
    """
    try:
        return _build(
            app = app,
            items = items,
            plugins = plugins,
            check_app = check_app,
            check = check,
            depth = depth,
            )
    except KremyDefinitionError as error:
        if error.about is None:
            error.about = app
        raise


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
    items: Iterable[object] | None,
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

    #* 1. Resolve: every class of Main's list known (a factory called once), before anything is checked; what a group
    #* lists is resolved as its group is built.
    placed = [
        resolve_item_type(item, f"Main's list, item {index}") for index, item in enumerate(items or (), start = 1)
        ]

    #* 2. Each class by the rules of its kind, and against where it is placed; a group's own list built with it.
    _run_build_step(app, lambda: check_shadowed_builtins(app))
    if is_hidden(app):
        raise KremyDefinitionError(
            f"{app.__name__} is the app, and the app is where the help starts: remove @hide (@hide_flags hides "
            "flags, @hide a group or a command)"
            )
    app_layer = class_layer(app)
    if check_app is not None:
        check_app(app_layer)
    app_methods, app_private = collect_cls_members(app, "app")
    commands: dict[str, CommandSpec | GroupSpec] = {}
    owners: dict[str, str] = {}                         # name -> what holds it, for a clash
    plugin_of: dict[str, str] = {}
    for method_name, method in app_methods:
        add_command_once(app, owners, command_key(method_name), f"{app.__name__}.{method_name}")
        commands[command_key(method_name)] = method_command(method, (command_key(method_name),), (app_layer,))
    placing = _Placing(app = app, seen = {}, distribution = "", depth = depth)
    for cls in placed:
        _run_build_step(cls, lambda: _note_placed(placing, cls, "Main's list"))
        name = _run_build_step(cls, lambda: class_command_name(cls))
        kind = "group" if issubclass(cls, CommandGroup) else "command"
        _run_build_step(cls, lambda: add_command_once(app, owners, name, f"the {kind} {cls.__name__}"))
        commands[name] = _build_node(
            placing = placing,
            cls = cls,
            path = (name,),
            above = (app_layer,),
            parent = None,
            )
    for command in every_command(commands):
        _run_build_step(command.layers[-1].cls, lambda: _check_depth(command, app, depth))

    #* 3. Every flag unique along every path of the app and its list, with everything known.
    for command in every_command(commands):
        #* A clash is about the class along the path that brought the later name: the innermost.
        _run_build_step(command.layers[-1].cls, lambda: check_unique_along_path(command, plugin_labels = {}))

    #* 4. Each plugin on its own, after all of that: one that fails anything is disabled whole, and the app goes on.
    broken: list[BrokenPlugin] = []
    versions: dict[str, str] = {}
    for plugin in plugins:
        try:
            added = _add_plugin(
                plugin = plugin,
                placing = placing,
                app_layer = app_layer,
                owners = owners,
                check = check,
                )
        except KremyDefinitionError as error:
            broken.append(BrokenPlugin(
                name = plugin.name,
                label = plugin.label,
                distribution = plugin.distribution,
                reason = _reason_without(plugin.label, str(error)),
                ))
            continue
        name, node = added
        commands[name] = node
        plugin_of[name] = plugin.distribution
        if plugin.distribution and plugin.version:
            versions[name] = f"{plugin.distribution} {plugin.version}"
    if commands and not broken and not any(word_is_displayed(node) for node in commands.values()):
        raise KremyDefinitionError(
            f"Every command of {app.__name__} is hidden, so the app would list none: remove @hide from one of them"
            )
    if not commands and not broken:               # an app of plugins, all disabled, still shows its help and why
        raise KremyDefinitionError(
            f"{app.__name__} has no commands: give it a public method, or put a group or a Command in Main's list"
            )

    return AppSpec(
        target = app,
        flags = app_layer.flags,
        commands = commands,
        private = app_private,
        doc = own_doc(app),
        layers = (app_layer,),
        plugins = plugin_of,
        plugin_versions = versions,
        broken = tuple(broken),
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
        where (str): How a message names the list (`Main's list`, `Deploy's commands`).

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
    cls: GroupClass | CommandClass,
    path: tuple[str, ...],
    above: tuple[LayerSpec, ...],
    parent: type | None,
    ) -> CommandSpec | GroupSpec:
    """
    A group or command class, checked by the rules of its kind and against where it is placed; a group with what it
    lists, built the same way, at any depth (a class past the app's depth refused before anything under it is made).

    Args:
        placing (_Placing): What the tree shares.
        cls (GroupClass | CommandClass): The class.
        path (tuple[str, ...]): The words that reach it.
        above (tuple[LayerSpec, ...]): The layers above it: the app's, then each group's.
        parent (type | None): The group that lists it, or `None` at the top.
    """
    _run_build_step(cls, lambda: _refuse_too_deep(cls.__name__, path, placing.app, placing.depth))
    _run_build_step(cls, lambda: check_shadowed_builtins(cls))
    _run_build_step(cls, lambda: check_command_placement(cls, placing.app, parent, plugin = placing.plugin))
    if not issubclass(cls, CommandGroup):
        return _run_build_step(cls, lambda: command_class(cls, path, above))

    def nested(layers: tuple[LayerSpec, ...], owners: dict[str, str]) -> dict[str, CommandSpec | GroupSpec]:
        return _build_nested(placing = placing, group = cls, path = path, layers = layers, owners = owners)

    return _run_build_step(cls, lambda: build_group_spec(
        cls = cls,
        path = path,
        above = above,
        distribution = placing.distribution,
        nested = nested,
        ))


def _build_nested(
    placing: _Placing,
    group: GroupClass,
    path: tuple[str, ...],
    layers: tuple[LayerSpec, ...],
    owners: dict[str, str],
    ) -> dict[str, CommandSpec | GroupSpec]:
    """
    What a group lists in its `commands = [...]`, in order: each item resolved (a factory called once), its name
    free in the group (its methods took theirs first), built under it.

    Args:
        placing (_Placing): What the tree shares.
        group (GroupClass): The group.
        path (tuple[str, ...]): The words that reach the group.
        layers (tuple[LayerSpec, ...]): The group's layers: the app's, each group's above, its own.
        owners (dict[str, str]): The names taken in the group so far, with what holds each.

    Raises:
        KremyDefinitionError: `commands` that is no list; an item refused as an item of `Main`'s list is; a name
            taken; a class listed twice.
    """
    given = commands_keyword(group)
    if given is None:
        return {}
    if not isinstance(given, (list, tuple)):
        raise KremyDefinitionError(
            f"{group.__name__}: commands = {describe_object(given)} must list the groups and Command classes in it: "
            f"class {group.__name__}(CommandGroup, commands = [Canary])"
            )
    nodes: dict[str, CommandSpec | GroupSpec] = {}
    for index, item in enumerate(cast("list[object] | tuple[object, ...]", given), start = 1):
        cls = resolve_item_type(item, f"{group.__name__}'s commands, item {index}")
        _run_build_step(cls, lambda: _note_placed(placing, cls, f"{group.__name__}'s commands"))
        name = _run_build_step(cls, lambda: class_command_name(cls))
        kind = "group" if issubclass(cls, CommandGroup) else "command"
        add_command_once(group, owners, name, f"the {kind} {cls.__name__}")
        nodes[name] = _build_node(
            placing = placing,
            cls = cls,
            path = (*path, name),
            above = layers,
            parent = group,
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
    label = inner.__name__ if is_command_class(inner) else function_label(command.target)
    _refuse_too_deep(label, command.command_sequence, app, depth)
    return


def _refuse_too_deep(label: str, path: tuple[str, ...], app: type, depth: int) -> None:
    """
    Refuse what is reached by more command words than `depth`.

    Args:
        label (str): How a message names it (`Step`, `Canary.start`).
        path (tuple[str, ...]): The words that reach it.
        app (type): The app.
        depth (int): The most command words allowed.

    Raises:
        KremyDefinitionError: Past `depth`, with the fix: a higher depth, while kremy reads that many words.
    """
    words = len(path)
    if words <= depth:
        return
    fix = "flatten it" if words > DEEPEST else f"flatten it, or set Main({app.__name__}, [...], depth = {words})"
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
    ) -> tuple[str, CommandSpec | GroupSpec]:
    """
    One plugin, checked and built on its own: every rule of a class in `Main`'s list, its name free, every flag of
    each of its commands unique along its path, and whatever `check` adds. Nothing is taken (no name) unless all of it
    passes.

    Raises:
        KremyDefinitionError: The first thing wrong with it, the plugin's own fault.
    """
    if plugin.broken:
        raise KremyDefinitionError(plugin.broken)
    app = placing.app
    cls = resolve_item_type(plugin.loaded, plugin.label)
    if commands_keyword(cls) is not None:
        raise KremyDefinitionError(
            f"{plugin.label}: {cls.__name__} has commands = [...], and a plugin is one group or one Command: its "
            "group can't hold others"
            )
    name = _run_build_step(cls, lambda: class_command_name(cls))
    kind = "group" if issubclass(cls, CommandGroup) else "command"
    taken = dict(owners)
    _run_build_step(cls, lambda: add_command_once(app, taken, name, plugin.label or f"the {kind} {cls.__name__}"))
    #* Its own tree, which knows where the app's classes are: kept only when the plugin is.
    own = replace(placing, seen = dict(placing.seen), distribution = plugin.distribution, plugin = True)
    _run_build_step(cls, lambda: _note_placed(own, cls, plugin.label))
    node = _build_node(placing = own, cls = cls, path = (name,), above = (app_layer,), parent = None)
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
