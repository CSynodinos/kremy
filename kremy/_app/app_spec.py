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
    PluginClass,
    class_command_name,
    flags_along,
    method_command,
    plugin_command,
    resolve_item_type,
    resolve_plugin_type,
    take_command_name,
    )
from .members import Method, check_class_can_be_made, check_shadowed_builtins, collect_cls_members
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
    is_displayed,
    )
from .._spec.hiding import is_hidden
from .._classes import PluginCommand, groups_keyword, is_plugin_command, own_doc, plugins_keyword
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Final, cast
import re


__all__ = [
    "build_app_spec",
    "Plugin",
    ]


#* The most command words a command is reached by, unless `Main(..., depth = ...)` says.
_DEFAULT_DEPTH: Final = 3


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


@contextmanager
def refusals_about(cls: type) -> Generator[None]:
    """
    A `KremyDefinitionError` raised within that names no class yet is about `cls`, so its display points at that class's
    line (`at shop.py:12, in Deploy`).
    """
    try:
        yield
    except KremyDefinitionError as error:
        if error.about is None:
            error.about = cls
        raise


def build_app_spec(
    app: type,
    *,
    plugins: Iterable[Plugin] | None = None,
    check_app: Callable[[LayerSpec], None] | None = None,
    check: Callable[[str, CommandSpec | GroupSpec], None] | None = None,
    depth: int | None = None,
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
        depth (int | None): How many command words a command may be reached by, at most (`Main(..., depth = ...)`).

    Raises:
        KremyDefinitionError: The first thing refused in the app or its groups, in `Main`'s order (a plugin's
            fault is never raised).
    """
    with refusals_about(app):
        if plugins is None:
            plugins = _installed_plugins(app)

        #* 1. The app, then each class it lists by the rules of its kind and against where it is placed, in the order
        #* listed (a factory called as its turn comes), each group's own list built with it.
        _check_class(app)
        if is_hidden(app):
            raise KremyDefinitionError(
                f"{app.__name__} is the app, and the app is where the help starts: remove @hide (@hide_flags hides "
                "flags, @hide a group or a command)"
                )
        layer = build_layer_spec(app)
        if check_app is not None:
            check_app(layer)
        methods, private_methods = collect_cls_members(app, "app")
        tree = _TreeBuilder(app, _DEFAULT_DEPTH if depth is None else depth)
        taken: dict[str, str] = {}
        children = tree.build_children(app, methods, (), (layer,), taken)

        #* 2. Every flag unique along every path of the app and its groups, with everything known.
        tree.check_commands(children)

        #* 3. Each plugin on its own, after all of that: one that fails anything is disabled whole, and the app goes on.
        added: dict[str, Plugin] = {}
        disabled: list[DisabledPlugin] = []
        for plugin in plugins:
            word, hidden = "", False                    # known once its class is, and the word is its own
            try:
                if plugin.load_error:
                    raise KremyDefinitionError(plugin.load_error)
                cls = resolve_plugin_type(plugin.loaded, plugin.label)
                name = class_command_name(cls)
                take_command_name(app, dict(taken), name, plugin.label)
                word, hidden = name, is_hidden(cls)
                node = tree.build_plugin(
                    cls = cls,
                    name = name,
                    label = plugin.label,
                    app_layer = layer,
                    check = check,
                    )
            except KremyDefinitionError as error:
                disabled.append(DisabledPlugin(
                    name = plugin.name,
                    label = plugin.label,
                    distribution = plugin.distribution,
                    reason = _reason_without(plugin.label, str(error)),
                    word = word,
                    hidden = hidden,
                    ))
                continue
            children[name], taken[name], added[name] = node, plugin.label, plugin
        if not disabled:                                # an app of plugins, all disabled, still shows its help and why
            _refuse_nothing_listed(app, children)

    #* An app with a flag of its own typed --version keeps it, on a plugin's path too.
    own_version = any(flag.form == "--version" for flag in layer.flags)
    return AppSpec(
        target = app,
        flags = layer.flags,
        children = children,
        private_methods = private_methods,
        doc = own_doc(app),
        layers = (layer,),
        plugins = {name: plugin.distribution or plugin.name for name, plugin in added.items()},
        plugin_versions = {
            name: f"{plugin.distribution} {plugin.version}" for name, plugin in added.items()
            if plugin.distribution and plugin.version and not own_version
            },
        disabled_plugins = tuple(disabled),
        )


def _check_class(cls: type) -> None:
    """What any class of the app must pass before its members are read."""
    check_shadowed_builtins(cls)
    check_class_can_be_made(cls)
    return


def _refuse_nothing_listed(app: type, children: dict[str, CommandSpec | GroupSpec]) -> None:
    """
    Refuse an app whose help would list no command.

    Raises:
        KremyDefinitionError: It has none, or hides them all.
    """
    if not children:
        raise KremyDefinitionError(
            f"{app.__name__} has no commands: give it a public method, or list a group in its groups = [...]"
            )
    if not any(is_displayed(node) for node in children.values()):
        raise KremyDefinitionError(
            f"Every command of {app.__name__} is hidden, so the app would list none: remove @hide from one of them"
            )
    return


class _TreeBuilder:
    """
    Builds what is under a class app: its groups at any depth, then each plugin.

    Args:
        app (type): The app.
        depth (int): The most command words a command may be reached by.

    Attributes:
        listed_in (dict[type, str]): Where each class was listed so far (`Shop's groups`): a class goes in one place.
    """

    def __init__(self, app: type, depth: int) -> None:
        self.app = app
        self.depth = depth
        self.listed_in: dict[type, str] = {}
        return

    def build_children(
        self,
        holder: type,
        methods: list[Method],
        path: tuple[str, ...],
        layers: tuple[LayerSpec, ...],
        taken: dict[str, str],
        ) -> dict[str, CommandSpec | GroupSpec]:
        """
        What is directly under the app or a group: its methods, then what it lists in its `groups = [...]`, in order,
        each item resolved (a factory called once) and built under it.

        Args:
            holder (type): The app or the group.
            methods (list[Method]): Its public methods.
            path (tuple[str, ...]): The words that reach it (none for the app).
            layers (tuple[LayerSpec, ...]): The app's layer, each group's above it, its own.
            taken (dict[str, str]): The names taken in it, with what holds each: filled here.

        Raises:
            KremyDefinitionError: `groups` that is no list; an item that is no group (or a factory of one); a name
                taken; a class listed twice; whatever is refused in a group.
        """
        children: dict[str, CommandSpec | GroupSpec] = {}
        for method_name, method, static in methods:
            name = command_key(method_name)
            take_command_name(holder, taken, name, f"{holder.__name__}.{method_name}")
            children[name] = method_command(method, (*path, name), layers, static = static)
        place = f"{holder.__name__}'s groups"
        for index, item in enumerate(self._listed_groups(holder), start = 1):
            cls = resolve_item_type(item, f"{place}, item {index}")
            with refusals_about(cls):
                self._note_listed(cls, place)
                name = class_command_name(cls)
                take_command_name(holder, taken, name, f"the group {cls.__name__}")
                children[name] = self._build_group(cls, (*path, name), layers)
        return children

    def _listed_groups(self, holder: type) -> list[object] | tuple[object, ...]:
        """
        The app's or a group's `groups = [...]`, as given.

        Raises:
            KremyDefinitionError: It is no list.
        """
        given = groups_keyword(holder)
        if given is None:
            return ()
        if not isinstance(given, (list, tuple)):
            base, example = ("BaseApp", "Deploy") if holder is self.app else ("CommandGroup", "Canary")
            raise KremyDefinitionError(
                f"{holder.__name__}: groups = {describe_object(given)} must list the groups under it: "
                f"class {holder.__name__}({base}, groups = [{example}])"
                )
        return cast("list[object] | tuple[object, ...]", given)

    def _note_listed(self, cls: type, place: str) -> None:
        """
        Note where a class is listed (`Shop's groups`).

        Raises:
            KremyDefinitionError: It is listed somewhere already.
        """
        if cls in self.listed_in:
            before = self.listed_in[cls]
            places = f" in {place}" if before == place else f": in {before} and in {place}"
            raise KremyDefinitionError(f"{cls.__name__} is listed twice{places}. A class is in one place: list it once")
        self.listed_in[cls] = place
        return

    def _build_group(
        self,
        cls: GroupClass,
        path: tuple[str, ...],
        above: tuple[LayerSpec, ...],
        *,
        plugin: bool = False,
        ) -> GroupSpec:
        """
        A group, checked by the rules of a group and against where it is placed: its flags, its methods as commands
        (each with the flags of every class along its path), the groups it lists, its private names. One past the app's
        depth is refused before anything under it is made.

        Args:
            cls (GroupClass): The group.
            path (tuple[str, ...]): The words that reach it (`("deploy", "canary")`).
            above (tuple[LayerSpec, ...]): The layers above it: the app's, then each group's.
            plugin (bool): It is a plugin.

        Raises:
            KremyDefinitionError: As its members and flags are refused; a group with no commands; two of its commands
                one name; every command hidden.
        """
        self._refuse_too_deep(cls.__name__, path)
        _check_class(cls)
        parent = above[-1].cls if len(above) > 1 else None
        check_command_placement(cls, self.app, parent, plugin = plugin)
        layer = build_layer_spec(cls)
        methods, private_methods = collect_cls_members(cls, "group")
        layers = (*above, layer)
        children = self.build_children(cls, methods, path, layers, {})
        if not children:
            raise KremyDefinitionError(
                f"{cls.__name__} has no commands: a group holds at least one (a public method, or a group in "
                "groups = [...])"
                )
        if all(child.hidden for child in children.values()):
            #* Even a hidden group lists its commands in the help the user asks of it.
            hide_group = "" if is_hidden(cls) else f", or hide the group (@hide on class {cls.__name__})"
            raise KremyDefinitionError(
                f"Every command of {cls.__name__} is hidden, so the group would list none: remove @hide from one of "
                f"them{hide_group}"
                )
        return GroupSpec(
            path = path,
            target = cls,
            flags = flags_along(layers),
            children = children,
            private_methods = private_methods,
            doc = own_doc(cls),
            layers = layers,
            hidden = is_hidden(cls),
            )

    def _refuse_too_deep(self, label: str, path: tuple[str, ...]) -> None:
        """
        Refuse what is reached by more command words than the depth allows.

        Args:
            label (str): How a message names it (`Promote`, `Canary.start`).
            path (tuple[str, ...]): The words that reach it.

        Raises:
            KremyDefinitionError: Past the depth, with the fix: a higher one, while kremy reads that many words.
        """
        words, app_name = len(path), self.app.__name__
        if words <= self.depth:
            return
        fix = "flatten it" if words > DEEPEST else f"flatten it, or set Main({app_name}, depth = {words})"
        raise KremyDefinitionError(
            f"{label} is {words} levels below {app_name} ({' '.join(path)}); the limit is {self.depth}: {fix}"
            )

    def build_plugin(
        self,
        cls: PluginClass,
        name: str,
        label: str,
        app_layer: LayerSpec,
        check: Callable[[str, CommandSpec | GroupSpec], None] | None,
        ) -> CommandSpec | GroupSpec:
        """
        One plugin, checked and built on its own: a `PluginGroup` by every rule of a group, a `PluginCommand` by a
        plugin command's; every flag of each of its commands unique along its path, and whatever `check` adds. Where its
        classes are is noted only when all of it passes.

        Raises:
            KremyDefinitionError: The first thing wrong with it, the plugin's own fault.
        """
        own = _TreeBuilder(self.app, self.depth)
        own.listed_in.update(self.listed_in)
        own._note_listed(cls, label)
        node: CommandSpec | GroupSpec
        if is_plugin_command(cls):
            _check_class(cls)
            check_command_placement(cls, self.app, None, plugin = True)
            node = plugin_command(cast("type[PluginCommand[Any]]", cls), (name,), (app_layer,))
        else:
            node = own._build_group(cast("GroupClass", cls), (name,), (app_layer,), plugin = True)
        own.check_commands({name: node}, plugin_labels = {cls: label})
        if check is not None:
            check(name, node)
        self.listed_in = own.listed_in
        return node

    def check_commands(
        self,
        children: dict[str, CommandSpec | GroupSpec],
        plugin_labels: dict[type, str] | None = None,
        ) -> None:
        """
        Check every command, now that all are known: none reached by more words than the depth allows (a group's method
        is one word below it), then every flag unique along its path.

        Raises:
            KremyDefinitionError: About the innermost class along the path, the one that brought the later name.
        """
        commands = every_command(children)
        for command in commands:
            inner = command.layers[-1].cls
            with refusals_about(inner):
                label = inner.__name__ if is_plugin_command(inner) else function_label(command.target)
                self._refuse_too_deep(label, command.path)
        for command in commands:
            with refusals_about(command.layers[-1].cls):
                check_unique_along_path(command, plugin_labels = plugin_labels or {})
        return


def _reason_without(label: str, message: str) -> str:
    """A refusal's message as a plugin's reason: its label taken off the front (`it is ...`, `it can't ...`)."""
    reason = message.removeprefix(label).removeprefix(":").lstrip()
    return f"it {reason}" if reason.startswith(("is ", "can't ")) else reason


def _installed_plugins(app: type) -> Iterable[Plugin]:
    """
    The plugins of the entry-point group an app names: `class App(BaseApp, plugins = "mycli")` reads `mycli.plugins`;
    none when it names none.

    Raises:
        KremyDefinitionError: A name that is no text, or not a dotted name of letters, digits, `_` and `-`.
    """
    given = plugins_keyword(app)
    if given is None:
        return ()
    if not isinstance(given, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*(\.[A-Za-z_][A-Za-z0-9_-]*)*", given):
        shown = f'"{given}"' if isinstance(given, str) else describe_object(given)
        raise KremyDefinitionError(
            f'{app.__name__}: plugins = {shown} must name the app, as its plugins name it in their entry points: '
            'plugins = "mycli" reads the group mycli.plugins'
            )
    from .installed_plugins import load_plugins                   # only for an app that has plugins: entry points cost start-up

    return load_plugins(f"{given}.plugins")
