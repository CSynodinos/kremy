"""
Putting a class app together: `Main(App, [Deploy, Status, Build])` described and checked before anything runs.

`build_app_spec` follows `Main`'s documented order: the list is resolved (a factory called once), each class is
checked by the rules of its kind and against the app as its parent, names are checked in each set, and every flag is
checked to be unique along every path; only then is the `AppSpec` returned. Each refusal is a `KremyDefinitionError`
that names what is refused and how to write it instead.
"""
from ._classes import (
    FLAG_DOC,
    FLAG_SHORT,
    BaseApp,
    Command,
    CommandContainer,
    CommandGroup,
    KremyBase,
    class_name_keyword,
    declared_parent,
    own_doc,
    plugins_keyword,
    )
from ._spec import (
    REQUIRED,
    UNANNOTATED,
    AppSpec,
    BrokenPlugin,
    LayerSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    KremyDefinitionError,
    annotation_name,
    arg_docs_from_docstring,
    check_parameter,
    command_key,
    describe_object,
    every_command,
    flag_form,
    flag_kind,
    check_typed_once,
    forms_of,
    function_label,
    get_method_spec,
    )
from collections.abc import Callable, Iterable
from dataclasses import MISSING, Field, dataclass, fields, replace
from types import FunctionType
from typing import Any, Final, ForwardRef, Literal, NamedTuple, TypeVar, cast, get_type_hints
import inspect
import re
import sys


__all__ = [
    "Plugin",
    "build_app_spec",
    ]


#* A group's class, a command class: what `Main`'s list and the plugins give, once resolved.
type GroupClass = type[CommandGroup[Any]]
type CommandClass = type[Command[Any]]
#* What a class is to the rules of its members.
type ClassKind = Literal["app", "group", "command"]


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
    ) -> AppSpec:
    """
    Describe and check a class app: the app, then `Main`'s list, then the plugins, in that order.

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

    Raises:
        KremyDefinitionError: The first thing refused in the app or `Main`'s list, in `Main`'s order (a plugin's
            fault is never raised).
    """
    try:
        return _build(app, items, plugins, check_app, check)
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
    ) -> AppSpec:
    """`build_app_spec`'s work, in `Main`'s order."""
    if plugins is None:
        group = _plugin_group(app)
        if group:
            from ._plugins import load_plugins          # only for an app that has plugins: entry points cost start-up
            plugins = load_plugins(group)
        else:
            plugins = ()

    #* 1. Resolve: every class of Main's list known (a factory called once), before anything is checked.
    placed = [
        _resolve_item_type(item, f"Main's list, item {index}") for index, item in enumerate(items or (), start = 1)
        ]

    #* 2. Each class by the rules of its kind, and against the app as its parent.
    for layer in (app, *placed):
        _run_build_step(layer, lambda: _check_shadowed_builtins(layer))
    app_layer = _class_layer(app)
    if check_app is not None:
        check_app(app_layer)
    app_methods, app_private = _collect_cls_members(app, "app")
    commands: dict[str, CommandSpec | GroupSpec] = {}
    owners: dict[str, str] = {}                         # name -> what holds it, for a clash
    plugin_of: dict[str, str] = {}
    for method_name, method in app_methods:
        _add_command_once(app, owners, command_key(method_name), f"{app.__name__}.{method_name}")
        commands[command_key(method_name)] = _method_command(method, (command_key(method_name),), (app_layer,))
    for cls in placed:
        _run_build_step(cls, lambda: _check_parent(cls, app))
        name = _run_build_step(cls, lambda: _class_command_name(cls))
        kind = "group" if issubclass(cls, CommandGroup) else "command"
        _run_build_step(cls, lambda: _add_command_once(app, owners, name, f"the {kind} {cls.__name__}"))
        commands[name] = _run_build_step(cls, lambda: (
            _build_group_spec(cls, name, app_layer, "") if issubclass(cls, CommandGroup)
            else _command_class(cls, name, app_layer)
            ))

    #* 3. Every flag unique along every path of the app and its list, with everything known.
    for command in every_command(commands):
        #* A clash is about the class along the path that brought the later name: the innermost.
        _run_build_step(command.layers[-1].cls, lambda: _check_unique_along_path(command, plugin_labels = {}))

    #* 4. Each plugin on its own, after all of that: one that fails anything is disabled whole, and the app goes on.
    broken: list[BrokenPlugin] = []
    versions: dict[str, str] = {}
    for plugin in plugins:
        try:
            added = _add_plugin(app, plugin, app_layer, owners, check)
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


def _reason_without(label: str, message: str) -> str:
    """A refusal's message as a plugin's reason: its label taken off the front (`it is ...`, `it can't ...`)."""
    reason = message.removeprefix(label).removeprefix(":").lstrip()
    return f"it {reason}" if reason.startswith(("is ", "can't ")) else reason


def _add_plugin(
    app: type,
    plugin: Plugin,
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
    cls = _resolve_item_type(plugin.loaded, plugin.label)
    _run_build_step(cls, lambda: _check_shadowed_builtins(cls))
    _run_build_step(cls, lambda: _check_parent(cls, app))
    name = _run_build_step(cls, lambda: _class_command_name(cls))
    kind = "group" if issubclass(cls, CommandGroup) else "command"
    taken = dict(owners)
    _run_build_step(cls, lambda: _add_command_once(app, taken, name, plugin.label or f"the {kind} {cls.__name__}"))
    node = _run_build_step(cls, lambda: (
        _build_group_spec(cls, name, app_layer, plugin.distribution) if issubclass(cls, CommandGroup)
        else _command_class(cls, name, app_layer)
        ))
    for command in every_command({name: node}):
        _run_build_step(
            command.layers[-1].cls,
            lambda: _check_unique_along_path(command, plugin_labels = {cls: plugin.label}),
            )
    if check is not None:
        _run_build_step(cls, lambda: check(name, node))
    owners[name] = plugin.label
    return name, node


def _check_shadowed_builtins(cls: type) -> None:
    """
    Refuse a class whose public member is named like a builtin its annotations use: in the class's body the name is
    the member (`def list(self) -> list[str]`: `list[str]` subscripts the method), and Python's `TypeError` says
    nothing of why. Read only for a class that has such a member; another `TypeError` is left as it is. (Before 3.14
    Python raises it itself, when the class is made.)

    Refusal Examples:
    ```python
    class Example1:
        list: list[str]  # Error: named like Python's builtin `list`

    class Example2:
        dict: dict[str, int]  # Error: named like Python's builtin `dict`
    ```

    Raises:
        KremyDefinitionError: Naming the member, with the fix: a trailing `_`, which kremy leaves out of the name typed.
    """
    import builtins

    shadowing = [name for name in vars(cls) if not name.startswith("_") and hasattr(builtins, name)]
    if not shadowing:
        return
    owners: list[type | Callable[..., object]] = [cls]
    for member in vars(cls).values():
        function: object = getattr(member, "__func__", member)             # a classmethod's or staticmethod's own
        if inspect.isfunction(function):
            owners.append(function)
    for owner in owners:
        try:
            inspect.get_annotations(owner)
        except TypeError:
            name = _shadowing_in(owner, shadowing)
            if name is None:
                raise
            raise KremyDefinitionError(
                f"{cls.__name__}.{name} is named like Python's {name}, so in {cls.__name__}'s body {name} is this "
                f"member, and an annotation such as {name}[str] can't use the builtin. Name it {name}_: it is still "
                f"typed {name}"
                ) from None

    return


def _shadowing_in(owner: type | Callable[..., object], shadowing: list[str]) -> str | None:
    """Which of the shadowing names an owner's annotations use, as their text shows; `None` when none is."""
    if sys.version_info < (3, 14):
        return None                                     # before 3.14 the class itself fails, before kremy reads it
    import annotationlib
    try:
        texts = annotationlib.get_annotations(owner, format = annotationlib.Format.STRING).values()
    except (TypeError, NameError):
        return None
    used = " ".join(str(text) for text in texts)
    return next((name for name in shadowing if re.search(rf"\b{name}\b", used)), None)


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


# ── 1. resolving Main's list ──────────────────────────────────────────────────────────────────

def _resolve_item_type(item: object, place: str) -> GroupClass | CommandClass:
    """
    A group or command class from an item of `Main`'s list or an entry point: a class as it is (a class is callable
    too, so this is asked first), anything else callable called once, with no arguments.

    Args:
        item (object): What was given.
        place (str): How a message names where it was given (`Main's list, item 2`, `plugin "cache" (mycli_cache)`).

    Raises:
        KremyDefinitionError: Not a group or command class, a factory that raised, or one that returned anything else.
    """
    if not callable(item):
        raise KremyDefinitionError(
            f"{place} is {describe_object(item)}: give a CommandGroup or Command class, or a function that returns one"
            )
    if isinstance(item, type):
        if issubclass(item, (CommandGroup, Command)):
            return cast("GroupClass | CommandClass", item)
        if issubclass(item, BaseApp):
            raise KremyDefinitionError(
                f"{place}: {item.__name__} is a BaseApp, and the app is Main's first argument. The list takes groups "
                "and Command classes"
                )
        raise KremyDefinitionError(f"{place}: the class {item.__name__} is neither a CommandGroup nor a Command")
    label = function_label(item)
    try:
        made = item()
    except Exception as error:
        raise KremyDefinitionError(f"{place}: {label}() raised {type(error).__name__}: {error}") from error
    if _is_group_or_command_class(made):
        return cast("GroupClass | CommandClass", made)
    raise KremyDefinitionError(
        f"{place}: {label}() returned {describe_object(made)}, which is neither a CommandGroup nor a Command class"
        )


def _is_group_or_command_class(obj: object) -> bool:
    """Whether an object is a `CommandGroup` or a `Command` class."""
    return isinstance(obj, type) and issubclass(obj, (CommandGroup, Command))


# ── 2. a class, by the rules of its kind ─────────────────────────────────────────────────────

#* kremy's own bases: their members are never an app's (the `kremy` property among them).
_KREMY_BASES: Final = frozenset({*KremyBase.__mro__, BaseApp, CommandContainer, CommandGroup, Command})


def _collect_cls_members(cls: type, kind: ClassKind) -> tuple[list[tuple[str, FunctionType]], frozenset[str]]:
    """
    A class's public methods (its commands, in the order declared, its bases' first) and its private methods'
    names, every other member checked against the rules of its kind.

    Raises:
        KremyDefinitionError: `kremy` used as a name; `__call__` on an app or a group, or none on a Command; a public
            method on a Command; a public staticmethod, classmethod or property; a group or command class inside a
            class; a public class attribute without an annotation; a name with `__`.
    """
    members: dict[str, object] = {}
    for klass in reversed(cls.__mro__):
        if klass not in _KREMY_BASES and klass is not object:
            members.update(vars(klass))

    annotated = set(getattr(cls, "__dataclass_fields__", {}))      # flags, and ClassVar names
    label = cls.__name__
    methods: list[tuple[str, FunctionType]] = []
    private: set[str] = set()
    for name, value in members.items():
        if name == "kremy":
            raise KremyDefinitionError(f"{label}.kremy: kremy is the library's (self.kremy.root is the app); rename it")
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
        if isinstance(value, FunctionType) and kind != "command":
            methods.append((name, value))
            continue
        _refuse_member(cls, name, value, kind = kind)

    if kind == "command" and "__call__" not in members:
        raise KremyDefinitionError(f"{label} has no __call__, and a Command is run by it: def __call__(self, ...)")
    _check_context_pairs(label, members)

    return methods, frozenset(private)


#* A context manager's two halves, each with how the missing one is written.
_CONTEXT_PAIRS: Final = (
    ("__enter__", "__exit__", "def __enter__(self) -> Self", "def __exit__(self, *exc: object) -> None"),
    ("__aenter__", "__aexit__", "async def __aenter__(self) -> Self", "async def __aexit__(self, *exc: object) -> None"),
    )


def _check_context_pairs(label: str, members: dict[str, object]) -> None:
    """
    Refuse half a context manager: kremy enters an object it makes, and leaves it when the command ends.

    Raises:
        KremyDefinitionError: `__enter__` without `__exit__`, or the other way round (and the async pair).
    """
    for enter, leave, enter_written, leave_written in _CONTEXT_PAIRS:
        if (enter in members) != (leave in members):
            has, lacks, written = (enter, leave, leave_written) if enter in members else (leave, enter, enter_written)
            raise KremyDefinitionError(
                f"{label} has {has} but no {lacks}: kremy enters an object it makes, and leaves it when the command "
                f"ends. Write {written}"
                )
    return


def _refuse_member(cls: type, name: str, value: object, *, kind: ClassKind) -> None:
    """
    A public member that is neither a flag nor a command: refused, with the fix; a plain class inside is let be.

    Raises:
        KremyDefinitionError: A public method on a Command; a staticmethod, classmethod or property; a group or
            command class inside a class; a flag of a mixin that isn't a dataclass; an attribute with no annotation.
    """
    label = cls.__name__
    match value:
        case FunctionType():
            raise KremyDefinitionError(
                f"{label}.{name} is a public method, and a Command is one command: its __call__. Make it "
                f"private (_{name}), or make {label} a CommandGroup"
                )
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
            if kind == "command":
                annotation = inspect.get_annotations(owner).get(name)
                default = _field_default(cast("Field[object]", value))
                refusal = _attribute_on_command(
                    cls = cls,
                    name = name,
                    owner = owner,
                    annotation = annotation,
                    default = default,
                    )
                refusal.about = owner
                raise refusal
            refusal = KremyDefinitionError(
                f"{label}.{name} is a flag of {owner.__name__}, a mixin that isn't a dataclass, so {label} can't "
                f"take its flags. Write @flags above class {owner.__name__}"
                )
            refusal.about = owner                   # its line: where the fix goes
            raise refusal
        case _:
            if kind == "command":
                raise _attribute_on_command(
                    cls = cls,
                    name = name,
                    owner = cls,
                    annotation = type(value),
                    default = value,
                    )
            raise KremyDefinitionError(
                f"{label}.{name} has no annotation, and a flag must say its type: "
                f"{name}: {type(value).__name__} = {value!r} (or _{name}, if it is no flag)"
                )


def _attribute_on_command(
    cls: type,
    name: str,
    owner: type,
    annotation: object,
    default: object,
    ) -> KremyDefinitionError:
    """
    The refusal of a public attribute on a `Command`, its own or a mixin's: a `Command` takes its inputs in
    `__call__`, so the fix is the parameter it becomes there; a mixin's belongs on the app or a group.
    """
    typed = f": {annotation_name(annotation)}" if annotation is not None else ""
    given = "" if default is REQUIRED else f" = {default!r}"
    parameter = f"def __call__(self, ..., *, {name}{typed}{given})"
    if owner is cls:
        return KremyDefinitionError(
            f"{cls.__name__}.{name} is an attribute, and a Command takes its inputs in __call__: {parameter}. Or make "
            f"it private (_{name})"
            )
    return KremyDefinitionError(
        f"{cls.__name__}.{name} is a flag of {owner.__name__}, and a Command takes no flags as attributes: its inputs "
        f"are __call__'s parameters ({parameter}). Mix {owner.__name__} into the app or a group instead"
        )


class FlagField(NamedTuple):
    """
    One flag of a class, as every kind of flag set gives it (a dataclass, a `@flags` class; a dataclass parameter and
    a pydantic model later): what `_class_layer` reads, whatever the set is made of.

    Args:
        name (str): The attribute's name.
        annotation (object): Its annotation as resolved, or `UNANNOTATED`.
        default (object): Its default (a factory's product), or `REQUIRED`; for a private name only whether it has
            one (`None`, never a factory run).
        doc (str): `flag(doc = ...)`, else the entry of its class's docstring `Args:`, else empty.
        short (str): Its short name's letter, or empty.
        is_method (bool): Its default is a function: a flag and a method of one name.
    """
    name: str
    annotation: object
    default: object
    doc: str
    short: str
    is_method: bool


def flag_fields(cls: type, hints: dict[str, Any]) -> tuple[FlagField, ...]:
    """
    The flags of a class that is a dataclass (the app, a group, a `@flags` or `dataclass(kw_only = True)` mixin).

    Args:
        cls (type): The class.
        hints (dict[str, Any]): Its annotations, resolved.
    """
    found: list[FlagField] = []
    for field in fields(cls):
        private = field.name.startswith("_")
        if private:
            #* The app's own state: never on the command line, and its factory never run before the object is made
            #* (a client it makes would connect when Main builds, --help included). Only "has it a default?" matters.
            has_default = field.default is not MISSING or field.default_factory is not MISSING
            default: object = None if has_default else REQUIRED
        else:
            default = _field_default(field)
        found.append(
            FlagField(
                name = field.name,
                annotation = hints.get(field.name, UNANNOTATED),
                default = default,
                doc = "" if private else _flag_doc(cls, field),
                short = str(field.metadata.get(FLAG_SHORT, "")),
                is_method = isinstance(field.default, FunctionType),
                )
            )
    return tuple(found)


def _flag_doc(cls: type, field: Field[Any]) -> str:
    """A flag's doc: its own `flag(doc = ...)`, else its entry in the `Args:` of the class that declares it."""
    if (own := str(field.metadata.get(FLAG_DOC, ""))):
        return own
    for klass in cls.__mro__:
        if field.name in inspect.get_annotations(klass):
            doc = own_doc(klass) or inspect.cleandoc(vars(klass).get("__doc__") or "")     # a plain dataclass's
            return arg_docs_from_docstring(doc).get(field.name, "")
    return ""


def check_flags_class(cls: type) -> None:
    """
    A `@flags` class's flags, checked where it is written: every flag rule as a group's own, and each default against
    its annotation, about the class.

    Raises:
        KremyDefinitionError: As `_class_layer` refuses; an annotation that can't be resolved yet is left to the
            class the flags are mixed into.
    """
    from ._bind import check_layer_defaults

    try:
        get_type_hints(cls, include_extras = True)
    except NameError:
        return                                          # defined further down: read again when it is mixed in
    try:
        check_layer_defaults(_class_layer(cls))
    except KremyDefinitionError as refusal:
        refusal.about = cls
        raise


def _class_layer(cls: type) -> LayerSpec:
    """
    A class's flags (its public annotated attributes, every flag rule applied as for a keyword-only parameter) and
    the stand-in `validate_record` checks their values against.

    Raises:
        KremyDefinitionError: An annotation that can't be resolved, a flag refused by the flags' rules, a flag and a
            method of one name, two flags typed the same.
    """
    label = cls.__name__
    try:
        hints: dict[str, Any] = get_type_hints(cls, include_extras = True)
    except NameError as error:
        raise KremyDefinitionError(
            f"{label}: an annotation can't be resolved: {error}. Import it where {label} is defined"
            ) from None
    flags: list[Flag] = []
    for found in flag_fields(cls, hints):
        name = found.name
        annotation = found.annotation
        if found.is_method:
            raise KremyDefinitionError(f"{label}.{name} is both a flag and a method. Rename one of them")
        if name.startswith("_"):
            check_parameter(label, inspect.Parameter(
                name, inspect.Parameter.KEYWORD_ONLY, default = None if found.default is None else inspect.Parameter.empty,
                ), annotation)
            continue
        default = found.default
        parameter = inspect.Parameter(
            name,
            inspect.Parameter.KEYWORD_ONLY,
            default = inspect.Parameter.empty if default is REQUIRED else default,
            )
        check_parameter(label, parameter, annotation)
        form = flag_form(name)
        short = found.short
        flags.append(
            Flag(
                name = name,
                form = form,
                annotation = annotation,
                kind = flag_kind(annotation),
                default = default,
                owner = label,
                doc = found.doc,
                of_class = cls,
                short = short,
                )
            )
    check_typed_once(label, flags)
    return LayerSpec(cls = cls, flags = tuple(flags), check = _flags_signature(cls, tuple(flags)))


def _field_default(found: Field[Any]) -> object:
    """A field's default: its value, what its factory makes (made once, for the help and the check), or `REQUIRED`."""
    if found.default is not MISSING:
        return found.default
    if found.default_factory is not MISSING:
        return found.default_factory()
    return REQUIRED


def _flags_signature(cls: type, flags: tuple[Flag, ...]) -> Callable[..., object]:
    """
    A stand-in whose signature is a class's flags (keyword-only, with their defaults and annotations), named as the
    class: `validate_record` checks the values typed for the class against it as it checks a function's call, so a
    class's problems are worded as a function's are. Never called.
    """
    def check(**values: object) -> None:
        raise AssertionError("a stand-in is never called")

    setattr(check, "__signature__", inspect.Signature([
        inspect.Parameter(
            flag.name,
            inspect.Parameter.KEYWORD_ONLY,
            default = inspect.Parameter.empty if flag.default is REQUIRED else flag.default,
            annotation = Any if flag.annotation is UNANNOTATED else flag.annotation,
            )
        for flag in flags
        ]))
    check.__name__ = check.__qualname__ = cls.__name__
    check.__module__ = cls.__module__
    return check


def _method_command(method: FunctionType, path: tuple[str, ...], layers: tuple[LayerSpec, ...]) -> CommandSpec:
    """A method's command: its own spec, then the flags of every class along its path."""
    return _along_path(get_method_spec(method, command_sequence = path), layers)


def _along_path(spec: CommandSpec, layers: tuple[LayerSpec, ...]) -> CommandSpec:
    """A command's spec with its path's classes: their flags after its own, the innermost first."""
    path_flags = tuple(flag for layer in reversed(layers) for flag in layer.flags)
    return replace(spec, flags = (*spec.flags, *path_flags), layers = layers)


def _build_group_spec(cls: GroupClass, name: str, app_layer: LayerSpec, distribution: str) -> GroupSpec:
    """
    A group: its flags, its methods as commands (each with the group's and the app's flags), its private names.

    Raises:
        KremyDefinitionError: As its members and flags are refused; a group with no commands; two of its methods
            one name.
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
        _add_command_once(cls, owners, key, f"{cls.__name__}.{method_name}")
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


def _command_class(cls: CommandClass, name: str, app_layer: LayerSpec) -> CommandSpec:
    """
    A command class: run by its `__call__`, whose signature is its inputs, read as a function's; its doc its class's
    docstring, whose `Args:` describe `__call__`'s parameters. It holds no flags: its attributes are private state.

    Raises:
        KremyDefinitionError: As its members are refused; a public attribute (its own or a mixin's); a docstring on
            `__call__`; an `Args:` entry naming no parameter of `__call__`.
    """
    _refuse_command_attributes(cls)
    layer = _class_layer(cls)
    _collect_cls_members(cls, "command")
    call = vars(cls).get("__call__") or next(vars(k)["__call__"] for k in cls.__mro__ if "__call__" in vars(k))
    if not isinstance(call, FunctionType):
        raise KremyDefinitionError(
            f"{cls.__name__}.__call__ is no plain method, and a Command is run by it: def __call__(self, ...)"
            )
    if inspect.unwrap(call).__doc__:
        raise KremyDefinitionError(
            f"{cls.__name__}.__call__ has a docstring, and a Command's doc is its class's: move it there (its Args: "
            "describe __call__'s parameters)"
            )
    spec = get_method_spec(call, command_sequence = (name,))
    doc = own_doc(cls)
    docs = arg_docs_from_docstring(doc)
    parameters = list(inspect.signature(call).parameters)[1:]
    unknown = [entry for entry in docs if entry not in parameters]
    if unknown:
        raise KremyDefinitionError(
            f"{cls.__name__}: its docstring's Args: names {unknown[0]}, and __call__ has no such parameter. Fix the "
            "name, or remove the entry"
            )
    spec = replace(
        spec,
        positionals = tuple(replace(entry, doc = docs.get(entry.name, "")) for entry in spec.positionals),
        flags = tuple(replace(entry, doc = docs.get(entry.name, "")) for entry in spec.flags),
        doc = doc,
        )
    return _along_path(spec, (app_layer, layer))


def _refuse_command_attributes(cls: type) -> None:
    """
    Refuse a public annotated attribute on a `Command`, its own or a mixin's: a `Command` takes its inputs in
    `__call__`, so no inherited field can change what a word on the command line means.

    Raises:
        KremyDefinitionError: The first one, about its class (a mixin's line, for a mixin's).
    """
    hints = _hints_or_none(cls)
    for found in fields(cls):
        if found.name.startswith("_"):
            continue
        owner = next(
            (klass for klass in cls.__mro__ if found.name in inspect.get_annotations(klass)),
            cls,
            )
        refusal = _attribute_on_command(
            cls = cls,
            name = found.name,
            owner = owner,
            annotation = hints.get(found.name),
            default = _field_default(found),
            )
        refusal.about = owner
        raise refusal
    return


def _hints_or_none(cls: type) -> dict[str, Any]:
    """A class's annotations, resolved; none when one can't be (the class's own checks say so after)."""
    try:
        return get_type_hints(cls, include_extras = True)
    except NameError:
        return {}


def _checked_name(cls: type, given: object) -> str | None:
    """
    A class's `name = ...` as given: text, or `None` for none.

    Raises:
        KremyDefinitionError: Anything else, naming what it was and the fix.
    """
    if given is None or isinstance(given, str):
        return given
    raise KremyDefinitionError(
        f'{cls.__name__}: name = {describe_object(given)} must be the command as typed, in text: name = "make"'
        )


def _class_command_name(cls: GroupClass | CommandClass) -> str:
    """
    A group's or command class's name: its `name = ...`, else its class name in lower case (`DeployAll` is
    `deployall`), read by the flags' rules (`command_key`).

    Raises:
        KremyDefinitionError: A name that isn't text, or isn't one word of letters, digits, `-` and `_`, starting with
            a letter or a digit; a name with `__`.
    """
    given = _checked_name(cls, class_name_keyword(cls))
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


def _add_command_once(holder: type, owners: dict[str, str], name: str, what: str) -> None:
    """
    Take a command name in a set (the app's, or a group's), refusing one already taken.

    Args:
        holder (type): The app or the group, for the message.
        owners (dict[str, str]): The names taken so far, with what holds each.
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


def _check_parent(cls: GroupClass | CommandClass, app: type) -> None:
    """
    A group's or command class's parent, from its generic, against the app: a class the app is (or derives from), or
    a `Protocol` whose members the app has (read with `get_protocol_members`: no `@runtime_checkable` needed). A name written as text (`CommandGroup["App"]`) is
    resolved where the class is defined.

    Raises:
        KremyDefinitionError: No parent named; one that can't be resolved; a class the app isn't; a `Protocol` whose
            members the app lacks.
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
        have = set(dir(app)) | set(getattr(app, "__dataclass_fields__", {}))
        missing = sorted(member for member in _protocol_members(parent) if member not in have)
        if missing:
            needs = missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} and {missing[-1]}"
            raise KremyDefinitionError(f"{cls.__name__}'s parent {name} needs {needs}, which {app.__name__} doesn't have")
        return
    if not isinstance(parent, type):
        raise KremyDefinitionError(f"{cls.__name__}'s parent {parent!r} is no class: {fix}")
    if not issubclass(app, parent):
        raise KremyDefinitionError(f"{cls.__name__}'s parent is {parent.__name__}, and the app is {app.__name__}: {fix}")
    return


def _protocol_members(protocol: type) -> frozenset[str]:
    """A `Protocol`'s members: `typing.get_protocol_members` (3.13), else what it reads (`__protocol_attrs__`, 3.12)."""
    if sys.version_info >= (3, 13):
        from typing import get_protocol_members

        return get_protocol_members(protocol)
    return frozenset(getattr(protocol, "__protocol_attrs__", ()))


# ── 3. unique along every path ───────────────────────────────────────────────────────────────

def _by(owners: list[str]) -> str:
    """Owners as a message lists them: `A and by B`, `A, by B and by C`."""
    if len(owners) == 2:
        return f"{owners[0]} and by {owners[1]}"
    return f"{owners[0]}, " + ", ".join(f"by {owner}" for owner in owners[1:-1]) + f" and by {owners[-1]}"


def _check_unique_along_path(spec: CommandSpec, *, plugin_labels: dict[type, str]) -> None:
    """
    Every name typed after a command means one thing: the app's flags, the group's, the command's own flags and its
    positionals typed by name, compared in their typed form.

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

    own_label = function_label(inspect.unwrap(spec.target))
    entries: list[tuple[str, str]] = [
        *((typed, owner_of(flag)) for layer in spec.layers for flag in layer.flags for typed in forms_of(flag)),
        *((typed, flag.owner) for flag in spec.flags if flag.of_class is None for typed in forms_of(flag)),
        *((typed, own_label) for positional in spec.positionals for typed in forms_of(positional)),
        ]

    #* Each entry is one flag or positional, and a class's own two of one form are refused before: any form seen twice
    #* is a clash, whatever the owners are called (two classes may share a name).
    declared: dict[str, list[str]] = {}
    for form, owner in entries:
        declared.setdefault(form, []).append(owner)
    clashes = [(form, owners) for form, owners in declared.items() if len(owners) > 1]
    if clashes:
        said = [f"{form} is declared by {_by(owners)}" for form, owners in clashes]
        pair = len(clashes) == 1 and len(clashes[0][1]) == 2
        fix = "Rename one of them" if pair else "Rename them, so each form is typed once"
        raise KremyDefinitionError(f"{'; '.join(said)}. {fix}")

    return
