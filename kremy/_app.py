"""
Putting a class app together: `Main(App, [Deploy, Status, Build])` described and checked before anything runs.

`build_app_spec` follows `Main`'s documented order (`PLAN_cli.md`, "Putting an app together"): the list is resolved
(a factory called once), each class is checked by the rules of its kind and against the app as its parent, names are
checked in each set, and every flag is checked to be unique along every path; only then is the `AppSpec` returned.
Each refusal is a `KremyDefinitionError` that names what is refused and says how to write it instead.
`PLAN_classes.md`, C2 and C3.
"""
from ._classes import (
    FLAG_DOC,
    BaseApp,
    Command,
    CommandGroup,
    _KremyBase,
    _BaseCommandContainer,
    class_name_keyword,
    declared_parent,
    own_doc,
    plugins_keyword,
    )
from ._spec import (
    REQUIRED,
    UNANNOTATED,
    AppSpec,
    LayerSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    KremyDefinitionError,
    _flag_kind,
    _get_function_label,
    _validate_parameter,
    command_key,
    every_command,
    flag_form,
    get_method_spec,
    )
from collections.abc import Callable, Iterable
from dataclasses import MISSING, Field, dataclass, fields, replace
from types import FunctionType
from typing import Any, Final, ForwardRef, TypeVar, get_type_hints
import inspect
import re
import sys


__all__ = [
    "Plugin",
    "build_app_spec",
    ]


@dataclass(frozen = True, slots = True)
class Plugin:
    """
    A plugin found through an entry point, loaded (`_plugins.load_plugins`): what `Main` adds after its list.

    Args:
        name (str): The entry point's name (`cache`).
        distribution (str): The distribution it comes from (`mycli_cache`), or empty when unknown.
        loaded (object): What the entry point loaded: a `Command` or `CommandGroup` class, or a factory of either.
        version (str): The distribution's version (`0.3.1`), or empty when unknown: a message names it, so that the
            user knows what to pin or uninstall (`PLAN_classes.md`, question 8).
    """
    name: str
    distribution: str
    loaded: object
    version: str = ""

    @property
    def label(self) -> str:
        """How a message names it: `plugin "cache" (mycli_cache 0.3.1)`."""
        made_by = " ".join(part for part in (self.distribution, self.version) if part)
        return f'plugin "{self.name}"' + (f" ({made_by})" if made_by else "")


def build_app_spec(
    app: type,
    items: Iterable[object] | None = None,
    /,
    *,
    plugins: Iterable[Plugin] | None = None,
    ) -> AppSpec:
    """
    Describe and check a class app: the app, then `Main`'s list, then the plugins, in that order.

    A refusal carries the class it is about (`KremyDefinitionError.about`), so that `LibTracebackDisplay` points at
    that class's line (`PLAN_classes.md`, question 8); the app's when no other class is to blame.

    Args:
        app (type): A `BaseApp` subclass.
        items (Iterable[object] | None): `Main`'s list: `CommandGroup` and `Command` classes, or factories (callables
            with no arguments) returning one, each called once.
        plugins (Iterable[Plugin] | None): The plugins, loaded; `None` reads the entry points of the group the app
            names (`class App(BaseApp, plugins = "mycli")`: `mycli.plugins`), none when it names none.

    Returns:
        AppSpec: The app, every command and group under it by name.

    Raises:
        KremyDefinitionError: The first thing refused, in `Main`'s order.
    """
    try:
        return _build(app, items, plugins)
    except KremyDefinitionError as error:
        if error.about is None:
            error.about = app
        raise


def _mark_with_cls[T](cls: type, make: Callable[[], T], /) -> T:
    """`make()`, a refusal from it marked as being about `cls` (unless it names a class already)."""
    try:
        return make()
    except KremyDefinitionError as error:
        if error.about is None:
            error.about = cls
        raise


def _build(app: type, items: Iterable[object] | None, plugins: Iterable[Plugin] | None, /) -> AppSpec:
    """`build_app_spec`'s work, in `Main`'s order."""

    # If no plugins are provided, try to load them from the entry points of the group the app names.
    if plugins is None:
        group = _plugin_group(app)
        if group:
            from ._plugins import load_plugins          # only for an app that has plugins: entry points cost start-up
            plugins = load_plugins(group)
        else:
            plugins = ()

    #* 1. Resolve: every class known (a factory called once), before anything is checked against the others.
    placed: list[tuple[type, str, str]] = []            # (class, how a message names it, its distribution)
    for index, item in enumerate(items or (), start = 1):
        placed.append((_resolve_item_type(item, f"Main's list, item {index}"), "", ""))
    for plugin in plugins:
        placed.append((_resolve_item_type(plugin.loaded, plugin.label), plugin.label, plugin.distribution))

    #* 2. Each class by the rules of its kind, and against the app as its parent.
    app_layer = _class_layer(app)
    app_methods, app_private = _collect_cls_members(app, "app")
    commands: dict[str, CommandSpec | GroupSpec] = {}
    owners: dict[str, str] = {}                         # name -> what holds it, for a clash
    plugin_of: dict[str, str] = {}
    for method_name, method in app_methods:
        _register_uniq_command(app, owners, command_key(method_name), f"{app.__name__}.{method_name}")
        commands[command_key(method_name)] = _method_command(method, (command_key(method_name),), (app_layer,))
    for cls, plugin_label, distribution in placed:
        _mark_with_cls(cls, lambda: _check_parent(cls, app))
        name = _mark_with_cls(cls, lambda: _class_command_name(cls))
        kind = "group" if issubclass(cls, CommandGroup) else "command"
        _mark_with_cls(cls, lambda: _register_uniq_command(app, owners, name, plugin_label or f"the {kind} {cls.__name__}"))
        commands[name] = _mark_with_cls(cls, lambda: (
            _build_group_spec(cls, name, app_layer, distribution) if issubclass(cls, CommandGroup)
            else _command_class(cls, name, app_layer)
            ))
        if distribution:
            plugin_of[name] = distribution
    if not commands:
        raise KremyDefinitionError(
            f"{app.__name__} has no commands: give it a public method, or put a group or a Command in Main's list"
            )

    #* 3. Every flag unique along every path, with everything known.
    labels = {cls: label for cls, label, _ in placed if label}
    for command in every_command(commands):
        #* A clash is about the class along the path that brought the later name: the innermost.
        _mark_with_cls(command.layers[-1].cls, lambda: _check_unique_along_path(command, plugin_labels = labels))

    return AppSpec(
        target = app,
        flags = app_layer.flags,
        commands = commands,
        private = app_private,
        doc = own_doc(app),
        layers = (app_layer,),
        plugins = plugin_of,
        )


def _plugin_group(app: type, /) -> str:
    """
    The entry-point group an app's plugins are read from: `class App(BaseApp, plugins = "mycli")` gives
    `mycli.plugins` (the owner, 2026-12-06: the bare minimum, the name alone); empty when it names none.

    Raises:
        KremyDefinitionError: A name that is no text, or not a dotted name of letters, digits, `_` and `-`.
    """
    given = plugins_keyword(app)
    if given is None:
        return ""
    if not isinstance(given, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*(\.[A-Za-z_][A-Za-z0-9_-]*)*", given):
        shown = f'"{given}"' if isinstance(given, str) else _get_obj_description(given)
        raise KremyDefinitionError(
            f'{app.__name__}: plugins = {shown} must name the app, as its plugins name it in their entry points: '
            'plugins = "mycli" reads the group mycli.plugins'
            )
    return f"{given}.plugins"


# ── 1. resolving Main's list ──────────────────────────────────────────────────────────────────

def _resolve_item_type(item: object, place: str, /) -> type:
    """
    A group or command class from an item of `Main`'s list or an entry point: a class as it is (a class is callable
    too, so this is asked first), anything else callable called once, with no arguments.

    Args:
        item (object): What was given.
        place (str): How a message names where it was given (`Main's list, item 2`, `plugin "cache" (mycli_cache)`).

    Raises:
        KremyDefinitionError: Not a group or command class, a factory that raised, or one that returned anything else.
    """
    if isinstance(item, type):
        if issubclass(item, (CommandGroup, Command)):
            return item
        if issubclass(item, BaseApp):
            raise KremyDefinitionError(
                f"{place}: {item.__name__} is a BaseApp, and the app is Main's first argument. The list takes groups "
                "and Command classes"
                )
        raise KremyDefinitionError(f"{place}: the class {item.__name__} is neither a CommandGroup nor a Command")
    if callable(item):
        label = _get_function_label(item)
        try:
            made = item()
        except Exception as error:
            raise KremyDefinitionError(f"{place}: {label}() raised {type(error).__name__}: {error}") from error
        if isinstance(made, type) and issubclass(made, (CommandGroup, Command)):
            return made
        raise KremyDefinitionError(
            f"{place}: {label}() returned {_get_obj_description(made)}, which is neither a CommandGroup nor a Command class"
            )
    raise KremyDefinitionError(
        f"{place} is {_get_obj_description(item)}: give a CommandGroup or Command class, or a function that returns one"
        )


def _get_obj_description(obj: object, /) -> str:
    """An object as a message names it, never by its `repr`: `the class Foo`, `an object of type int`."""
    return f"the class {obj.__name__}" if isinstance(obj, type) else f"an object of type {type(obj).__name__}"


# ── 2. a class, by the rules of its kind ─────────────────────────────────────────────────────

#* kremy's own bases: their members are never an app's (the `kremy` property among them).
_KREMY_BASES: Final = frozenset({*_KremyBase.__mro__, BaseApp, _BaseCommandContainer, CommandGroup, Command})


def _collect_cls_members(cls: type, kind: str, /) -> tuple[list[tuple[str, FunctionType]], frozenset[str]]:
    """
    A class's public methods (its commands, in the order declared, its bases' first) and its private methods'
    names, every other member checked against the rules of its kind.

    Args:
        cls (type): The class.
        kind (str): `app`, `group` or `command`.

    Returns:
        tuple[list[tuple[str, FunctionType]], frozenset[str]]: The public methods, the private methods' names.

    Raises:
        KremyDefinitionError: `kremy` used as a name; `__call__` on an app or a group; a public method on a Command
            class, or none `__call__`; a staticmethod, classmethod or property that is public; a group or command
            class inside a class; a public class attribute without an annotation; a name with `__`.
    """

    # Collect all members from the class and its bases, excluding kremy's own bases and object itself.
    members: dict[str, object] = {}
    for klass in reversed(cls.__mro__):
        if klass not in _KREMY_BASES and klass is not object:
            members.update(vars(klass))

    # Iterate over the collected members, checking each against the rules for its kind.
    annotated = set(getattr(cls, "__dataclass_fields__", {}))      # flags, and ClassVar names
    label = cls.__name__
    methods: list[tuple[str, FunctionType]] = []
    private: set[str] = set()
    for name, value in members.items():
        if name == "kremy":
            parent = " (self.kremy.parent is the app)" if kind != "app" else ""
            raise KremyDefinitionError(f"{label}.kremy: kremy is the library's{parent}; rename it")
        if name == "__call__":
            if kind == "command":
                continue
            what = "an app" if kind == "app" else "a group"
            raise KremyDefinitionError(
                f"{label} has __call__, and {what} is never run itself. Name the command as a method "
                f"(def run(self, ...)), or make {label} a Command"
                )
        if name in annotated or (name.startswith("__") and name.endswith("__")):
            continue
        if name.startswith("_"):
            if isinstance(value, (FunctionType, staticmethod, classmethod)):
                private.add(name)
            continue
        if "__" in name:
            raise KremyDefinitionError(f"{label}.{name} has a double underscore. Use one: {re.sub(r'_{2,}', '_', name)}")
        match value:
            case FunctionType():
                if kind == "command":
                    raise KremyDefinitionError(
                        f"{label}.{name} is a public method, and a Command is one command: its __call__. Make it "
                        f"private (_{name}), or make {label} a CommandGroup"
                        )
                methods.append((name, value))
            case staticmethod() | classmethod():
                decorator = "staticmethod" if isinstance(value, staticmethod) else "classmethod"
                raise KremyDefinitionError(
                    f"{label}.{name} is a {decorator}, and a command takes self first: def {name}(self, ...). Or make "
                    f"it private (_{name})"
                    )
            case property():
                raise KremyDefinitionError(
                    f"{label}.{name} is a property, which the command line can neither run nor type. Make it private "
                    f"(_{name}), or a method"
                    )
            case type():
                if issubclass(value, (BaseApp, CommandGroup, Command)):
                    raise KremyDefinitionError(
                        f"{label}.{name} is a class inside {label}, and nothing goes below a group. Put {name} in "
                        "Main's list"
                        )
            case Field():
                #* A flag() declared in a mixin that is no dataclass: dataclasses take fields only from dataclass
                #* bases, so it never became one of this class's flags.
                owner = next(klass for klass in cls.__mro__ if name in vars(klass))
                refusal = KremyDefinitionError(
                    f"{label}.{name} is a flag of {owner.__name__}, a mixin that isn't a dataclass, so {label} can't "
                    f"take its flags. Write @dataclass(kw_only = True) above class {owner.__name__}"
                    )
                refusal.about = owner                   # its line: where the fix goes
                raise refusal
            case _:
                raise KremyDefinitionError(
                    f"{label}.{name} has no annotation, and a flag must say its type: "
                    f"{name}: {type(value).__name__} = {value!r} (or _{name}, if it is no flag)"
                    )

    if kind == "command" and "__call__" not in members:
        raise KremyDefinitionError(f"{label} has no __call__, and a Command is run by it: def __call__(self, ...)")

    return methods, frozenset(private)


def _class_layer(cls: type, /) -> LayerSpec:
    """
    A class's flags (its public annotated attributes, every flag rule applied as for a keyword-only parameter) and
    the stand-in `validate_record` checks their values against.

    Args:
        cls (type): The app, a group or a command class (a dataclass, made so by kremy's base).

    Raises:
        KremyDefinitionError: An annotation that can't be resolved, a flag refused by the flags' rules (a switch's
            default, `__`, `--help`, a private one without a default, ...), a flag and a method of one name, two flags
            typed the same.
    """
    label = cls.__name__
    try:
        hints: dict[str, Any] = get_type_hints(cls, include_extras = True)
    except NameError as error:
        raise KremyDefinitionError(
            f"{label}: an annotation can't be resolved: {error}. Import it where {label} is defined"
            ) from None
    flags: list[Flag] = []
    for found in fields(cls):
        name = found.name
        annotation = hints.get(name, UNANNOTATED)
        if isinstance(found.default, FunctionType):
            raise KremyDefinitionError(f"{label}.{name} is both a flag and a method. Rename one of them")
        if name.startswith("_"):
            #* The app's own state: never on the command line, and its factory never run before the object is made
            #* (a client it makes would connect when Main builds, --help included). Only "has it a default?" matters.
            has_default = found.default is not MISSING or found.default_factory is not MISSING
            _validate_parameter(label, inspect.Parameter(
                name, inspect.Parameter.KEYWORD_ONLY, default = None if has_default else inspect.Parameter.empty,
                ), annotation)
            continue
        default = _field_default(found)
        parameter = inspect.Parameter(
            name,
            inspect.Parameter.KEYWORD_ONLY,
            default = inspect.Parameter.empty if default is REQUIRED else default,
            )
        _validate_parameter(label, parameter, annotation)
        form = flag_form(name)
        if (other := next((flag.name for flag in flags if flag.form == form), None)) is not None:
            raise KremyDefinitionError(f"{label}: {other} and {name} would both be typed {form}. Rename one of them")
        flags.append(
            Flag(
                name = name,
                form = form,
                annotation = annotation,
                kind = _flag_kind(annotation),
                default = default,
                owner = label,
                doc = str(found.metadata.get(FLAG_DOC, "")),
                of_class = cls,
                )
            )
    return LayerSpec(cls = cls, flags = tuple(flags), check = _generate_flag_validator(cls, tuple(flags)))


def _field_default(found: Field[Any], /) -> object:
    """A field's default: its value, what its factory makes (made once, for the help and the check), or `REQUIRED`."""
    if found.default is not MISSING:
        return found.default
    if found.default_factory is not MISSING:
        return found.default_factory()
    return REQUIRED


def _generate_flag_validator(cls: type, flags: tuple[Flag, ...], /) -> Callable[..., object]:
    """
    A callable whose signature is a class's flags (keyword-only, their defaults and annotations), named as the class:
    `validate_record` checks the values typed for the class against it as it checks a function's call, its defaults
    included, so a class's problems are worded as a function's are. Never called.

    Args:
        cls (type): The class.
        flags (tuple[Flag, ...]): Its flags.
    """
    def check(**values: object) -> None:
        raise AssertionError("a stand-in is never called")

    check.__signature__ = inspect.Signature([                           # type: ignore[attr-defined]
        inspect.Parameter(
            flag.name,
            inspect.Parameter.KEYWORD_ONLY,
            default = inspect.Parameter.empty if flag.default is REQUIRED else flag.default,
            annotation = Any if flag.annotation is UNANNOTATED else flag.annotation,
            )
        for flag in flags
        ])
    check.__name__ = check.__qualname__ = cls.__name__
    check.__module__ = cls.__module__
    return check


def _method_command(method: FunctionType, path: tuple[str, ...], layers: tuple[LayerSpec, ...], /) -> CommandSpec:
    """A method's command: its own spec (`get_method_spec`), then the flags of every class along its path."""
    return _along_path(get_method_spec(method, command_sequence = path), layers)


def _along_path(spec: CommandSpec, layers: tuple[LayerSpec, ...], /) -> CommandSpec:
    """A command's spec with its path's classes: their flags after its own, the innermost first."""
    path_flags = tuple(flag for layer in reversed(layers) for flag in layer.flags)
    return replace(spec, flags = (*spec.flags, *path_flags), layers = layers)


def _build_group_spec(cls: type, name: str, app_layer: LayerSpec, distribution: str, /) -> GroupSpec:
    """
    A group: its flags, its methods as commands (each with the group's and the app's flags), its private names.

    Raises:
        KremyDefinitionError: As `_members` and `_class_layer`; a group with no commands; two of its methods one name.
    """
    layer = _class_layer(cls)
    methods, private = _collect_cls_members(cls, "group")
    if not methods:
        raise KremyDefinitionError(f"{cls.__name__} has no commands: a group holds at least one (a public method)")
    layers = (app_layer, layer)
    commands: dict[str, CommandSpec] = {}
    owners: dict[str, str] = {}
    for method_name, method in methods:
        key = command_key(method_name)
        _register_uniq_command(cls, owners, key, f"{cls.__name__}.{method_name}")
        commands[key] = _method_command(method, (name, key), layers)
    return GroupSpec(
        command_sequence = (name,),
        target = cls,
        flags = (*layer.flags, *app_layer.flags),
        commands = commands,
        private = private,
        doc = own_doc(cls),
        layers = layers,
        plugin = distribution,
        )


def _command_class(cls: type, name: str, app_layer: LayerSpec, /) -> CommandSpec:
    """
    A command class: run by its `__call__`, whose parameters are its positionals only; its flags its attributes.

    Raises:
        KremyDefinitionError: As `_members` and `_class_layer`; a flag among `__call__`'s parameters (keyword-only,
            or a plain switch), with the fix to make it an attribute.
    """
    layer = _class_layer(cls)
    _collect_cls_members(cls, "command")
    call = vars(cls).get("__call__") or next(vars(k)["__call__"] for k in cls.__mro__ if "__call__" in vars(k))
    if not isinstance(call, FunctionType):
        raise KremyDefinitionError(
            f"{cls.__name__}.__call__ is no plain method, and a Command is run by it: def __call__(self, ...)"
            )
    spec = get_method_spec(call, command_sequence = (name,))
    for flag in spec.flags:
        kind = inspect.signature(call).parameters[flag.name].kind
        how = "is keyword-only" if kind is inspect.Parameter.KEYWORD_ONLY else "would be a switch"
        typed = getattr(flag.annotation, "__name__", None) or str(flag.annotation)
        default = "" if flag.default is REQUIRED else f"default = {flag.default!r}, "
        raise KremyDefinitionError(
            f"{cls.__name__}.__call__: {flag.name} {how}; a Command's flags are its attributes: "
            f"{flag.name}: {typed} = flag({default}doc = ...)"
            )
    doc = "\n\n".join(part for part in (own_doc(cls), spec.doc) if part)
    return replace(_along_path(spec, (app_layer, layer)), doc = doc)


def _class_command_name(cls: type, /) -> str:
    """
    A group's or command class's name: its `name = ...`, else its class name in lower case (`DeployAll` is
    `deployall`: the owner, 2026-12-06), read by the flags' rules (`command_key`).

    Raises:
        KremyDefinitionError: A `name = ...` that isn't one word of letters, digits, `-` and `_`, starts with `_` or
            `-`, or has `__`; a class name with `__`.
    """
    given = class_name_keyword(cls)
    name = given if given is not None else cls.__name__.lower()
    shown = f'name = "{given}"' if given is not None else f"its name {cls.__name__}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name):
        raise KremyDefinitionError(
            f"{cls.__name__}: {shown} can't be typed as one command: use letters, digits, - and _, starting with a "
            "letter or a digit"
            )
    if "__" in name:
        raise KremyDefinitionError(f"{cls.__name__}: {shown} has a double underscore. Use one")
    return command_key(name)


def _register_uniq_command(holder: type, owners: dict[str, str], name: str, what: str, /) -> None:
    """
    Take a command name in a set (the app's, or a group's), refusing one already taken.

    Args:
        holder (type): The app or the group, for the message.
        owners (dict[str, str]): The names taken so far, by what holds each.
        name (str): The name.
        what (str): What it names (`App.deploy`, `the group Deploy`, `plugin "cache" (mycli_cache)`).
    """
    if name in owners:
        raise KremyDefinitionError(
            f"{holder.__name__}: the command {name} is both {owners[name]} and {what}. Rename one of them (a group or "
            "a Command class takes name = ...)"
            )
    owners[name] = what
    return


def _check_parent(cls: type, app: type, /) -> None:
    """
    A group's or command class's parent, from its generic, against the app (`PLAN_classes.md`, question 9): a class
    the app is (or derives from), or a runtime-checkable `Protocol` whose members the app has. A name written as
    text (`CommandGroup["App"]`) is resolved where the class is defined.

    Raises:
        KremyDefinitionError: No parent named; one that can't be resolved; a class the app isn't; a `Protocol` that
            isn't runtime-checkable, or whose members the app lacks.
    """
    kind = "CommandGroup" if issubclass(cls, CommandGroup) else "Command"
    fix = f"class {cls.__name__}({kind}[{app.__name__}])"
    declared = declared_parent(cls)
    if declared is None or isinstance(declared, TypeVar):
        raise KremyDefinitionError(f"{cls.__name__} names no parent: {fix}")
    parent: object = declared
    if isinstance(declared, (str, ForwardRef)):
        text = declared if isinstance(declared, str) else declared.__forward_arg__
        try:
            module = sys.modules.get(cls.__module__)
            parent = eval(text, vars(module) if module is not None else {})  # a name, as get_type_hints reads one
        except NameError:
            raise KremyDefinitionError(
                f"{cls.__name__}'s parent {text} can't be found where {cls.__name__} is defined. Import it there"
                ) from None
    if isinstance(parent, type) and getattr(parent, "_is_protocol", False):
        name = parent.__name__
        if not getattr(parent, "_is_runtime_protocol", False):
            raise KremyDefinitionError(
                f"{cls.__name__}'s parent {name} is a Protocol kremy can't check against the app. Mark it "
                "@runtime_checkable"
                )
        from typing import get_protocol_members
        have = set(dir(app)) | set(getattr(app, "__dataclass_fields__", {}))
        missing = sorted(member for member in get_protocol_members(parent) if member not in have)
        if missing:
            needs = missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} and {missing[-1]}"
            raise KremyDefinitionError(f"{cls.__name__}'s parent {name} needs {needs}, which {app.__name__} doesn't have")
        return
    if not isinstance(parent, type):
        raise KremyDefinitionError(f"{cls.__name__}'s parent {parent!r} is no class: {fix}")
    if not issubclass(app, parent):
        raise KremyDefinitionError(f"{cls.__name__}'s parent is {parent.__name__}, and the app is {app.__name__}: {fix}")
    return


# ── 3. unique along every path ───────────────────────────────────────────────────────────────

def _check_unique_along_path(spec: CommandSpec, /, *, plugin_labels: dict[type, str]) -> None:
    """
    Every name typed after a command means one thing: the app's flags, the group's, the command's own flags and its
    positionals typed by name, compared in their typed form (`PLAN_cli.md`, "Every flag unique along its path").

    Args:
        spec (CommandSpec): The command, its path's flags in it.
        plugin_labels (dict[type, str]): How a plugin's class is named (`plugin "cache" (mycli_cache)`).

    Raises:
        KremyDefinitionError: The first clash, naming both owners, the outer first (`--verbose is declared by App and
            by Deploy`).
    """
    def owner_of(flag: Flag) -> str:
        if flag.of_class is not None and flag.of_class in plugin_labels:
            return plugin_labels[flag.of_class]
        return flag.owner

    #* Collect all flags and positionals along the command's path, associating each with its owner label.
    own_label = _get_function_label(inspect.unwrap(spec.target))
    entries: list[tuple[str, str]] = [
        *((flag.form, owner_of(flag)) for layer in spec.layers for flag in layer.flags),
        *((flag.form, flag.owner) for flag in spec.flags if flag.of_class is None),
        *((positional.form, own_label) for positional in spec.positionals if positional.form),
        ]

    #* Each entry is one flag or positional, and a class's own two of one form are refused before: any form seen twice
    #* is a clash, whatever the owners are called (two classes may share a name).
    seen: dict[str, str] = {}
    for form, owner in entries:
        if form in seen:
            raise KremyDefinitionError(f"{form} is declared by {seen[form]} and by {owner}. Rename one of them")
        seen[form] = owner

    return
