"""
What `Main` knows about a command before anything runs: its positionals, its flags, its docstring.

Built once from the app (`get_function_spec` for a function, `get_method_spec` for a method), then read by the
scanner, the value step and the help. For a class app, `command_sequence` holds the words before the command, and
the flags come from several owners (the app, the group, the command).
"""
from typing import (
    Annotated,
    Any,
    Final,
    Literal,
    NamedTuple,
    TypeAliasType,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    )
from types import (
    BuiltinFunctionType,
    FunctionType,
    MethodType,
    UnionType,
    )
from decimal import Decimal
from enum import Enum
from fractions import Fraction
from functools import partial
from pathlib import PurePath
from uuid import UUID
from collections.abc import Callable, Iterable, Mapping
from dataclasses import MISSING, Field, dataclass, field
from datetime import date, datetime, time, timedelta
from enforced import Transform, TypeModel, validate
import inspect
import re


__all__ = [
    "REQUIRED",
    "UNANNOTATED",
    "AppSpec",
    "BrokenPlugin",
    "LayerSpec",
    "CommandSpec",
    "GroupSpec",
    "Node",
    "KremyDefinitionError",
    "Flag",
    "FlagKind",
    "Positional",
    "get_function_spec",
    "get_method_spec",
    "command_key",
    "every_command",
    "flag_form",
    "dict_types",
    ]


class _Marker:
    """A value that stands for the absence of one, named in its `repr`."""
    __slots__ = ("_name",)
    def __init__(self, name: str) -> None:
        self._name = name
        return
    def __repr__(self) -> str:
        return self._name


#* Where a flag's doc and short name are kept in its field's metadata (`flag()`).
FLAG_DOC: Final = "kremy.doc"
FLAG_SHORT: Final = "kremy.short"

#* No default: the positional or flag must be typed (a required flag is reported with the other value problems).
REQUIRED: Final = _Marker("REQUIRED")
#* No annotation: the text as typed, never checked or converted.
UNANNOTATED: Final = _Marker("UNANNOTATED")

#* A switch (exactly `bool`: typed alone, sets True), a value (one word), a list (repeated, gathered in order), a dict
#* (repeated, one KEY=VALUE each, gathered in order).
type FlagKind = Literal["switch", "count", "value", "list", "dict"]


class KremyDefinitionError(Exception):
    """
    The app is written in a way kremy refuses: the developer's mistake, found by `Main` before anything runs.

    Its message names what is refused and how to write it instead. Exported from `kremy`, and named so in a traceback
    (`kremy.KremyDefinitionError`), so an app may catch it.

    Attributes:
        about (type | None): For a class app, the class the refusal is about, whose line the display points at;
            `None` for the app's function or class.
        at (tuple[str, int, str] | None): For a refusal met while a command runs (a `JsonOut` JSON can't write),
            the app's line that met it, as (file, line, function); the display points there instead.
    """
    about: type | None = None
    at: tuple[str, int, str] | None = None


KremyDefinitionError.__module__ = "kremy"


@dataclass(frozen = True, slots = True)
class Positional:
    """
    A positional: a parameter before `/`, a plain one (typed by place or by name: `greet Ana`, `greet --name Ana`),
    or `*args`.

    Args:
        name (str): The parameter's name.
        annotation (object): Its annotation, or `UNANNOTATED`.
        default (object): Its default, or `REQUIRED`.
        variadic (bool): `*args`: as many words as are given, none included.
        doc (str): Its entry in the docstring's `Args:`, or empty.
        by_name (bool): Passed by name, not by place: a switch made of a plain parameter before it holds its place
            (`def f(name, loud: bool = False, times = 1)`).
        form (str): How it is typed by name (`--name`); empty when it is typed by place only.
        short (str): Its short name's letter (`n` for `-n`), or empty.
    """
    name: str
    annotation: object
    default: object
    variadic: bool = False
    doc: str = ""
    by_name: bool = False
    form: str = ""
    short: str = ""


@dataclass(frozen = True, slots = True)
class Flag:
    """
    A flag: a keyword-only parameter of a command, or an attribute of the app, a group or a command class.

    Args:
        name (str): The Python name (`dry_run`).
        form (str): How it is typed (`--dry-run`, `-n`).
        annotation (object): Its annotation, or `UNANNOTATED`.
        kind (FlagKind): `switch`, `count` (a switch typed up to three times in one word, as `-vvv`), `value`, `list`
            or `dict`.
        default (object): Its default, or `REQUIRED`.
        owner (str): Who declares it, for the messages (`greet`, `Deploy.run`, `App`).
        doc (str): Its doc, or empty.
        of_class (type | None): The class whose attribute it is (its value goes to that object); `None` for a
            parameter of the command.
        short (str): Its short name's letter (`v` for `-v`), or empty.
    """
    name: str
    form: str
    annotation: object
    kind: FlagKind
    default: object
    owner: str
    doc: str = ""
    of_class: type | None = None
    short: str = ""


@dataclass(frozen = True, slots = True)
class LayerSpec:
    """
    One class along a class app's path (the app, a group, a command class), with the flags that are its attributes.

    Args:
        cls (type): The class; kremy makes its object when a command under it runs.
        flags (tuple[Flag, ...]): Its flags, in the order declared.
        check (Callable[..., object]): A stand-in whose signature is the class's flags, keyword-only, with their
            defaults: what `validate_record` checks the values typed for the class against.
    """
    cls: type
    flags: tuple[Flag, ...]
    check: Callable[..., object]


@dataclass(frozen = True, slots = True)
class CommandSpec:
    """
    A command: the words that reach it, what it calls, its positionals, flags and docstring.

    Args:
        command_sequence (tuple[str, ...]): The words that reach it (`("deploy", "run")`); empty for a function app.
        target (Callable[..., object]): What is called with the values typed.
        positionals (tuple[Positional, ...]): In the order they are typed; a variadic one is last.
        flags (tuple[Flag, ...]): Its own flags, then for a class app those of each class along its path, the
            innermost first.
        doc (str): Its docstring, cleaned, or empty.
        layers (tuple[LayerSpec, ...]): For a class app, the classes along the path, the app first; the last one's
            object is `target`'s `self`. Empty for a function app.
    """
    command_sequence: tuple[str, ...]
    target: Callable[..., object]
    positionals: tuple[Positional, ...]
    flags: tuple[Flag, ...]
    doc: str = ""
    layers: tuple[LayerSpec, ...] = ()


@dataclass(frozen = True, slots = True)
class GroupSpec:
    """
    A group of a class app (`mycli deploy`): its flags and its commands. A line that stops here needs a command.

    Args:
        command_sequence (tuple[str, ...]): Its name, as typed (`("deploy",)`).
        target (type): The group's class.
        flags (tuple[Flag, ...]): Its own flags, then the app's.
        commands (dict[str, CommandSpec]): Its commands by name, in the order declared.
        private (frozenset[str]): Its private methods' names, refused by name when typed.
        doc (str): The class's own docstring, cleaned, or empty.
        layers (tuple[LayerSpec, ...]): The app's layer, then its own.
        plugin (str): The distribution it came from, for a plugin; empty otherwise.
        positionals (tuple[Positional, ...]): None: a group takes none.
    """
    command_sequence: tuple[str, ...]
    target: type
    flags: tuple[Flag, ...]
    commands: dict[str, CommandSpec]
    private: frozenset[str] = frozenset()
    doc: str = ""
    layers: tuple[LayerSpec, ...] = ()
    plugin: str = ""
    positionals: tuple[Positional, ...] = ()


@dataclass(frozen = True, slots = True)
class BrokenPlugin:
    """
    A plugin the app can't use: disabled whole, with why.

    Args:
        name (str): The entry point's name (`cache`), what the user would type.
        label (str): How a message names it (`plugin "cache" (mycli_cache 0.3.1)`).
        distribution (str): The distribution it comes from, or empty when unknown.
        reason (str): What is wrong with it, ending with the fix.
    """
    name: str
    label: str
    distribution: str
    reason: str


@dataclass(frozen = True, slots = True)
class AppSpec:
    """
    A class app as `Main` put it together: its global flags, and every command and group under it, by name.

    Args:
        target (type): The app's class.
        flags (tuple[Flag, ...]): Its global flags.
        commands (dict[str, CommandSpec | GroupSpec]): Its methods, then `Main`'s list, then the plugins, by name.
        private (frozenset[str]): Its private methods' names.
        doc (str): The class's own docstring, cleaned, or empty.
        layers (tuple[LayerSpec, ...]): Its own layer.
        plugins (dict[str, str]): The distribution of each command or group that is a plugin, by name.
        plugin_versions (dict[str, str]): What `--version` prints on a plugin's path (`mycli-cache 0.4.1`), by its
            command's name; only for a plugin whose distribution has a version.
        broken (tuple[BrokenPlugin, ...]): The plugins that were disabled, each with its reason.
        command_sequence (tuple[str, ...]): Empty: no word reaches the app.
        positionals (tuple[Positional, ...]): None.
    """
    target: type
    flags: tuple[Flag, ...]
    commands: dict[str, CommandSpec | GroupSpec]
    private: frozenset[str] = frozenset()
    doc: str = ""
    layers: tuple[LayerSpec, ...] = ()
    plugins: dict[str, str] = field(default_factory = dict[str, str])
    plugin_versions: dict[str, str] = field(default_factory = dict[str, str])
    broken: tuple[BrokenPlugin, ...] = ()
    command_sequence: tuple[str, ...] = ()
    positionals: tuple[Positional, ...] = ()

    def node(self, path: tuple[str, ...]) -> "AppSpec | GroupSpec | CommandSpec":
        """What a path the scanner read reaches: the app for `()`, a group, or a command."""
        found: AppSpec | GroupSpec | CommandSpec = self
        for name in path:
            assert not isinstance(found, CommandSpec), "a path ends at a command"
            found = found.commands[name]
        return found


#* Anything the command line can stop at: the app, a group, a command. Each has a path, flags and positionals.
type Node = CommandSpec | GroupSpec | AppSpec


def every_command(commands: dict[str, CommandSpec | GroupSpec]) -> list[CommandSpec]:
    """Every command of a class app, in the order declared: the app's own and its command classes, each group's."""
    found: list[CommandSpec] = []
    for entry in commands.values():
        found.extend(entry.commands.values() if isinstance(entry, GroupSpec) else (entry,))
    return found


def without_trailing_underscore(name: str) -> str:
    """
    A name as it is typed and shown: one trailing `_` dropped (`from_` is `from`), PEP 8's way around a keyword that
    nobody types.
    """
    return name[:-1] if name.endswith("_") and len(name) > 1 else name


def forms_of(entry: "Flag | Positional") -> tuple[str, ...]:
    """Every way a flag, or a positional typed by name, is typed: its form, then its short one (`--verbose`, `-v`)."""
    if not entry.form:
        return ()
    #* A one-letter name given its own letter as its short name (`n` with short "n") is typed one way, not two.
    return (entry.form, f"-{entry.short}") if entry.short and f"-{entry.short}" != entry.form else (entry.form,)


def listed(names: list[str]) -> str:
    """Names read as a list: `a and b`, `a, b and c`."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def check_typed_once(label: str, entries: "Iterable[Flag | Positional]") -> None:
    """
    Refuse names that would be typed the same: every form (`--type`, `-n`) shared by two or more, all of them at once.

    Args:
        label (str): What the message starts with (a function's or a class's name).
        entries (Iterable[Flag | Positional]): What is typed by name.

    Raises:
        KremyDefinitionError: Every clash, each with all the names that share its form, and the fix.
    """
    owners: dict[str, list[str]] = {}
    for entry in entries:
        for typed in forms_of(entry):
            owners.setdefault(typed, []).append(entry.name)
    clashes = [(typed, names) for typed, names in owners.items() if len(names) > 1]
    if not clashes:
        return
    said = [
        f"{listed(names)} would {'both' if len(names) == 2 else 'all'} be typed {typed}" for typed, names in clashes
        ]
    pair = len(clashes) == 1 and len(clashes[0][1]) == 2
    fix = "Rename one of them" if pair else "Rename them, so each form is typed once"
    raise KremyDefinitionError(f"{label}: {'; '.join(said)}. {fix}")


def flag_form(name: str) -> str:
    """
    How a flag's name is typed: one dash for one letter, two for a word, `_` as `-`, one trailing `_` dropped.

    Args:
        name (str): The Python name (`dry_run`, `n`, `from_`).

    Returns:
        str: `--dry-run`, `-n`, `--from`.
    """
    name = without_trailing_underscore(name)
    formatted_name = name.replace("_", "-")
    return f"-{formatted_name}" if len(name) == 1 else f"--{formatted_name}"


def command_key(name: str) -> str:
    """
    A command's name as the scanner looks it up, by the flags' rules: one trailing `_` dropped, `_` read as `-`
    (`deploy_all` and `deploy-all` are one command).
    """
    return without_trailing_underscore(name).replace("_", "-")


def get_function_spec(fn: Callable[..., object]) -> CommandSpec:
    """
    The `CommandSpec` of a function given to `Main(fn)`, read through `__wrapped__`.

    A plain parameter, or one before `/`, is a positional (the plain one typed by place or by name); `*args` a
    variadic positional; a keyword-only parameter a flag; a private one (`_name`) is left out.

    Args:
        fn (Callable[..., object]): A function written with `def` or `async def`.

    Raises:
        KremyDefinitionError: Anything else than a named function, an annotation that can't be resolved, two
            parameters typed alike, or a parameter refused (`check_parameter`).
    """
    if not isinstance(fn, FunctionType) or fn.__name__ == "<lambda>":
        refused = _describe_refused_callable(fn)
        raise KremyDefinitionError(
            f"Main takes a function written with def or async def, got {refused.kind}: {refused.fix}"
            )
    all_parameters = list(inspect.signature(fn).parameters.values())
    return _build_command_spec(fn, all_parameters, command_sequence = ())


def get_method_spec(method: Callable[..., object], *, command_sequence: tuple[str, ...]) -> CommandSpec:
    """
    The `CommandSpec` of a method that is a command (`Deploy.run`), its `self` left out.

    The method is read as it is stored in its class, unbound: the object is made only when a command runs.

    Args:
        method (Callable[..., object]): The function in the class (`Deploy.run`, not `Deploy().run`).
        command_sequence (tuple[str, ...]): The words that reach it (`("deploy", "run")`).

    Raises:
        KremyDefinitionError: A bound method or anything else than a function, one with no `self`, or a parameter
            refused as for `get_function_spec`.
    """
    if isinstance(method, MethodType):
        if isinstance(method.__self__, type):               # a classmethod: bound to the class itself
            raise KremyDefinitionError(
                f"get_method_spec takes the function in the class, got {_bound_name(method)}: a command method "
                f"takes self first: def {method.__func__.__name__}(self, ...)"
                )
        owner_class = type(method.__self__).__name__
        raise KremyDefinitionError(
            f"get_method_spec takes the function in the class ({owner_class}.{method.__func__.__name__}), "
            f"got {_bound_name(method)}"
            )
    if not isinstance(method, FunctionType):
        raise KremyDefinitionError(
            f"get_method_spec takes a function stored in a class, got {_describe_refused_callable(method).kind}"
            )
    parameters = list(inspect.signature(method).parameters.values())
    #* self comes first and by position; anything else there would be a real parameter lost.
    if not parameters or parameters[0].kind not in (parameters[0].POSITIONAL_ONLY, parameters[0].POSITIONAL_OR_KEYWORD):
        raise KremyDefinitionError(
            f"{function_label(method)} has no self: a command method takes self first: def {method.__name__}(self, ...)"
            )
    return _build_command_spec(method, parameters[1:], command_sequence = command_sequence)


def _build_command_spec(
    fn: Callable[..., object],
    parameters: list[inspect.Parameter],
    *,
    command_sequence: tuple[str, ...],
    ) -> CommandSpec:
    """
    The `CommandSpec` of `fn`, from the parameters the command line gives (in signature order).

    Raises:
        KremyDefinitionError: The first parameter refused, in signature order.
    """
    #* The signature says what each parameter is (its kind, its default); the hints only give its annotation.
    #* Iterating the hints instead would miss every unannotated parameter and include "return".
    original: Any = inspect.unwrap(fn)
    label = function_label(original)
    try:
        type_hints: dict[str, Any] = get_type_hints(original, include_extras = True)
    except NameError as error:
        #* get_type_hints doesn't say which parameter: the message names the command and the missing name.
        raise KremyDefinitionError(
            f"{label}: an annotation can't be resolved: {error}. Import it where {label} is defined"
            ) from None
    doc = inspect.cleandoc(original.__doc__ or "")
    docs = arg_docs_from_docstring(doc)

    positionals: list[Positional] = []
    flags: list[Flag] = []
    #* The first plain parameter made a switch (`loud: bool = False`): every positional after it is passed by name.
    promoted: str | None = None
    for parameter in parameters:
        name: str = parameter.name
        annotation, short = _without_marker(label, name, type_hints.get(name, UNANNOTATED))
        check_parameter(label, parameter, annotation)
        if name.startswith("_"):
            continue                                        # private: never on the command line
        if _is_plain_switch(parameter, annotation) and promoted is None:
            promoted = name
        if parameter.kind is parameter.VAR_POSITIONAL and promoted is not None:
            #* Python fills *args only once every plain parameter before it is given by place, the switch's too.
            raise KremyDefinitionError(
                f"{label}: {promoted} would be a switch, but it comes before *{name}, which Python fills only once "
                f"every parameter before it is given by place. Move it after *{name}, where it is keyword-only: "
                f"def {original.__name__}(..., *{name}, {promoted}: bool = False)"
                )
        #* Typed by name: a flag, or a plain positional; before / and *args by place only.
        named = parameter.kind in (parameter.KEYWORD_ONLY, parameter.POSITIONAL_OR_KEYWORD)
        if short and not named:
            shown = f"*{name}" if parameter.kind is parameter.VAR_POSITIONAL else name
            raise KremyDefinitionError(
                f"{label}: {shown} is typed by place only, so it takes no short name. Remove its flag(short = ...)"
                )
        form = flag_form(name) if named else ""
        #* Dropping a trailing _ can make two names one (type and type_), positionals share the flags' names, and a
        #* short name may be another's one-letter name: checked once all are read, so every clash is reported.
        if parameter.kind is parameter.KEYWORD_ONLY or _is_plain_switch(parameter, annotation):
            flags.append(
                Flag(
                    name = name,
                    form = form,
                    annotation = annotation,
                    kind = flag_kind(annotation),
                    default = _default(parameter),
                    owner = label,
                    doc = docs.get(name, ""),
                    short = short,
                    )
                )
        else:
            positionals.append(
                Positional(
                    name = name,
                    annotation = annotation,
                    default = _default(parameter),
                    variadic = parameter.kind is parameter.VAR_POSITIONAL,
                    doc = docs.get(name, ""),
                    by_name = promoted is not None,
                    form = form,
                    short = short,
                    )
                )

    check_typed_once(label, (*positionals, *flags))
    return CommandSpec(
        command_sequence = command_sequence,
        target = fn,
        positionals = tuple(positionals),
        flags = tuple(flags),
        doc = doc,
        )


def _without_marker(label: str, name: str, annotation: object) -> tuple[object, str]:
    """
    An annotation with kremy's `flag()` marker taken out of its `Annotated` (`Annotated[bool, flag(short = "l")]` is
    `bool`, so a switch is still exactly `bool`), and the marker's short name, or empty.

    Raises:
        KremyDefinitionError: Two markers; a marker with a default or a doc, which are the parameter's own there.
    """
    if get_origin(annotation) is not Annotated:
        return annotation, ""
    inner, *extras = get_args(annotation)
    markers = [cast("Field[object]", extra) for extra in extras if _is_marker(extra)]
    if not markers:
        return annotation, ""
    if len(markers) > 1:
        raise KremyDefinitionError(f"{label}: {name} has two flag() markers. Keep one")
    marker = markers[0]
    if marker.default is not MISSING or marker.default_factory is not MISSING:
        raise KremyDefinitionError(
            f"{label}: {name}'s flag() takes no default in a signature: the parameter's own is it ({name}: ... = "
            "<default>)"
            )
    if marker.metadata[FLAG_DOC]:
        raise KremyDefinitionError(
            f"{label}: {name}'s flag() takes no doc in a signature: it is the docstring's Args: entry for {name}"
            )
    rest = [extra for extra in extras if extra is not marker]
    cleaned: object = Annotated[inner, *rest] if rest else inner
    return cleaned, str(marker.metadata[FLAG_SHORT])


def _is_marker(extra: object) -> bool:
    """Whether an `Annotated` extra is kremy's `flag()` (a field holding a short name)."""
    return isinstance(extra, Field) and FLAG_SHORT in cast("Field[object]", extra).metadata


def check_parameter(label: str, parameter: inspect.Parameter, annotation: object) -> None:
    """
    Refuse a parameter that the command line couldn't give, or could only give by guessing: each rule in turn.

    Args:
        label (str): How the command is named in the message (`greet`, `Deploy.run`).
        parameter (inspect.Parameter): From the signature (a class's flag as a keyword-only one).
        annotation (object): Its annotation, or `UNANNOTATED`.

    Raises:
        KremyDefinitionError: The first rule it breaks, with the fix.
    """
    ParameterValidationPipeline(label, parameter, annotation).run()
    return


_PRIVATE_NAME_REASON: Final = "and a private name is never read from the command line"


def _unreadable_enum_member(annotation: object) -> tuple[str, str, object] | None:
    """
    The first `Enum` member in an annotation whose value no text can be read as (a tuple, an object, `None`), as
    (the `Enum`'s name, the member's name, its value); `None` when every member can be typed. A member is read from
    the text of its value, whatever its type (`"1"` is `Level.ONE`).
    """
    if isinstance(annotation, TypeAliasType):
        return _unreadable_enum_member(annotation.__value__)
    origin = get_origin(annotation)
    if origin is Annotated:
        return _unreadable_enum_member(get_args(annotation)[0])
    if origin is not None:
        #* A union's members, a collection's items: the first unreadable one found, in the order written.
        return next(
            (found for member in get_args(annotation) if (found := _unreadable_enum_member(member)) is not None),
            None,
            )
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        for member in annotation:
            if not isinstance(member.value, _READABLE_FROM_TEXT):
                return annotation.__name__, member.name, member.value
    return None


class ParameterValidationPipeline:
    """
    The rules a parameter must pass to be typed on a command line, run in order by `run`: the first it breaks raises
    its `KremyDefinitionError`, with the fix.

    Args:
        label (str): How the command is named in a message (`greet`, `Deploy.run`).
        parameter (inspect.Parameter): From the signature (a class's flag as a keyword-only one).
        annotation (object): Its annotation, or `UNANNOTATED`.
    """

    @validate
    def __init__(self, label: str, parameter: inspect.Parameter, annotation: object) -> None:
        self.label = label
        self.parameter = parameter
        self.annotation = annotation
        return

    def run(self) -> None:
        """Each rule in turn; the first one the parameter breaks raises."""
        if self.parameter.kind is self.parameter.VAR_KEYWORD:
            raise KremyDefinitionError(
                f"{self.label}: **{self.parameter.name} can't be given on the command line: no "
                f"command line could name what "
                "it takes. Name each flag as a keyword-only parameter instead (after *)"
                )
        if self.parameter.name.startswith("_"):
            self._check_private()
            return
        self._refuse_double_underscore()
        self._refuse_fixed_tuple()
        self._refuse_help_form()
        self._refuse_unreadable_enum()
        if _is_mapping(self.annotation):
            self._check_mapping()
        else:
            self._refuse_unreadable_type()
        self._refuse_unsupported_type()
        as_switch = _is_plain_switch(self.parameter, self.annotation)
        if self.parameter.kind is not self.parameter.KEYWORD_ONLY and not as_switch:
            self._check_bool_positional()
        else:
            self._check_switch()
        return

    def _check_bool_positional(self) -> None:
        """
        `bool` in a positional: read from text where no switch could say it (an item of `*args`, a required one); never
        in a union, and never with a default before `/`, where it could only be a switch, which is given by name.
        """
        name = self.parameter.name
        variadic = self.parameter.kind is self.parameter.VAR_POSITIONAL
        shown = f"*{name}" if variadic else name
        appears = _how_bool_appears(self.annotation)
        if appears == "union":
            raise KremyDefinitionError(
                f"{self.label}: {shown} mixes bool with other types, and each word is read as one "
                f"type. Write {shown}: bool"
                )
        if appears is not None and not variadic and self.parameter.default is not self.parameter.empty:
            raise KremyDefinitionError(
                f"{self.label}: {name} is a bool with a default before /, which can only be a switch, and a switch is "
                f"given by name. Move it after the /, or make it keyword-only: *, {name}: bool = False"
                )
        return

    def _check_switch(self) -> None:
        """A switch is exactly `bool`, defaults to `False`: typing it always sets True."""
        name = self.parameter.name
        match _how_bool_appears(self.annotation):
            case "union":
                raise KremyDefinitionError(
                    f"{self.label}: {name} mixes bool with other types, and a switch has two states: typed or not. "
                    f"Write {name}: bool = False"
                    )
            case "annotated":
                raise KremyDefinitionError(
                    f"{self.label}: {name} wraps bool in Annotated, and only exactly bool makes a "
                    f"switch. Write {name}: bool = False"
                    )
            case "bool":
                if self.parameter.default is self.parameter.empty:
                    raise KremyDefinitionError(
                        f"{self.label}: {name} is a switch and has no default. Write {name}: bool = False"
                        )
                if self.parameter.default is not False:
                    must = (
                        f"{self.label}: {name} is a switch, and a switch's default must be False (typing it always "
                        "sets True)"
                        )
                    if self.parameter.default is True:
                        #* Changing a default would reverse every script that types the flag: the name says it.
                        opposite = name[3:] if name.startswith("no_") and len(name) > 3 else f"no_{name}"
                        raise KremyDefinitionError(f"{must}: {opposite}: bool = False")
                    raise KremyDefinitionError(f"{must}. Write {name}: bool = False")
            case None:
                pass                                            # no bool in it: a value flag
        return

    def _check_private(self) -> None:
        """A private parameter is never typed: keyword-only, with a default."""
        name = self.parameter.name
        if self.parameter.kind is self.parameter.KEYWORD_ONLY:
            if self.parameter.default is self.parameter.empty:
                raise KremyDefinitionError(
                    f"{self.label}: {name} has no default, {_PRIVATE_NAME_REASON}. Give it one: {name} = ..."
                    )
            return
        if self.parameter.kind is self.parameter.VAR_POSITIONAL:
            raise KremyDefinitionError(
                f"{self.label}: *{name} is private, {_PRIVATE_NAME_REASON}. Remove it, or name it "
                f"{name.lstrip('_') or 'args'}"
                )
        raise KremyDefinitionError(
            f"{self.label}: {name} is positional, {_PRIVATE_NAME_REASON}. Make it keyword-only (after "
            f"*): *, {name} = ..."
            )

    def _refuse_double_underscore(self) -> None:
        """`dry__run` would be typed `--dry--run`."""
        if "__" in self.parameter.name:
            single = re.sub(r"_{2,}", "_", self.parameter.name)
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} has a double underscore. Use one: {single}"
                )
        return

    def _refuse_fixed_tuple(self) -> None:
        """Each word is one value, and a repeated flag only gathers in order: nothing can say "these two words"."""
        if _fixed_tuple(self.annotation):
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} is a fixed-length tuple, and each word on the "
                f"command line is one value. Write "
                "tuple[T, ...] for several of one type, or one parameter per item"
                )
        return

    def _refuse_help_form(self) -> None:
        """Nothing typed by name may be `--help` or `-h`; before `/` or `*args`, `h` and `help` are typed by place."""
        kind = self.parameter.kind
        by_name = (self.parameter.KEYWORD_ONLY, self.parameter.POSITIONAL_OR_KEYWORD)
        if kind in by_name and (form := flag_form(self.parameter.name)) in ("--help", "-h"):
            #* A switch can't go before / (it is given by name): only a positional has the second way out.
            as_flag = kind is self.parameter.KEYWORD_ONLY or _is_plain_switch(self.parameter, self.annotation)
            fix = "Rename it" if as_flag else "Rename it, or put it before / to type it by place only"
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} would be typed {form}, which kremy keeps for the help. {fix}"
                )
        return

    def _refuse_unreadable_enum(self) -> None:
        """An `Enum` member no command line can type: only its default could ever reach it."""
        if (unreadable := _unreadable_enum_member(self.annotation)) is not None:
            enum_name, member, value = unreadable
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} is a {enum_name}, whose member {member} has the "
                f"value {value!r}, which no "
                "command line can type. Give it a value of text or a number"
                )
        return

    def _refuse_unreadable_type(self) -> None:
        """A type no text makes: the app would build, then refuse every value typed."""
        if (unreadable := _unreadable_type(self.annotation)) is not None:
            shown_type = annotation_name(unreadable)
            whole = "" if unreadable is self.annotation else f" (in {annotation_name(self.annotation)})"
            article = "an" if shown_type[:1].lower() in "aeiou" else "a"
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} is {article} {shown_type}{whole}, which no "
                f"command line can type: no text is "
                f"read as one. Make it a Transform[str, {shown_type}] that builds one from the text, or give it a type "
                "read from text (text, a number, a path, a date, a duration, an Enum, a Literal)"
                )
        return

    def _refuse_unsupported_type(self) -> None:
        """A type that can't work where the app runs (`kremy.models.Pipe` on Windows): refused with its own reason."""
        for cls in _classes_in(self.annotation):
            unsupported = getattr(cls, "__kremy_unsupported__", None)
            if unsupported is not None and (reason := unsupported()) is not None:
                raise KremyDefinitionError(
                    f"{self.label}: {self.parameter.name} is {_article(cls.__name__)} {cls.__name__}, {reason}"
                    )
        return

    def _check_mapping(self) -> None:
        """
        A mapping is read only as a `dict` flag, typed as KEY=VALUE pairs: its keys text, its values one type read from
        text each. Any other mapping (`Mapping`, `defaultdict`), and a `dict` that isn't a flag, are refused.
        """
        name = self.parameter.name
        mapping = _the_mapping(self.annotation)
        if not _is_dict(mapping):
            shown = annotation_name(mapping)
            raise KremyDefinitionError(
                f"{self.label}: {name} is {_article(shown)} {shown}, and only a dict is typed on a "
                f"command line, as KEY=VALUE "
                f"pairs. Write {name}: dict[str, str], after *"
                )
        if self.parameter.kind is not self.parameter.KEYWORD_ONLY:
            stars = "*" if self.parameter.kind is self.parameter.VAR_POSITIONAL else ""
            raise KremyDefinitionError(
                f"{self.label}: {stars}{name} is a dict, and only a flag is typed as KEY=VALUE pairs: "
                f"a positional is one word "
                f"each. Make it a flag: *, {name}: dict[str, str]"
                )
        key, value = dict_types(mapping)
        if key is not str:
            raise KremyDefinitionError(
                f"{self.label}: {name}'s keys are text, as typed on a command line. Write dict[str, "
                f"{annotation_name(value)}]"
                )
        if _is_repeated(value) or _is_mapping(value):
            items = [item for item in get_args(value) if item is not Ellipsis]
            suggested = annotation_name(items[-1]) if items and not _is_mapping(value) else "str"
            raise KremyDefinitionError(
                f"{self.label}: {name}'s values are {annotation_name(value)}, and KEY=VALUE has one value per key. Use "
                f"dict[str, {suggested}]"
                )
        if (unreadable := _unreadable_type(value)) is not None:
            shown = annotation_name(unreadable)
            raise KremyDefinitionError(
                f"{self.label}: {name}'s values are {_article(shown)} {shown}, which no command line "
                f"can type: no text is read "
                f"as one. Make it a Transform[str, {shown}] that builds one from the text, or give it a type read from "
                "text (text, a number, a path, a date, a duration, an Enum, a Literal)"
                )
        return


def _classes_in(annotation: object) -> list[type]:
    """Every class an annotation names: through `Annotated`, a type alias, a union and a generic's arguments."""
    if isinstance(annotation, TypeAliasType):
        return _classes_in(annotation.__value__)
    if isinstance(annotation, type) and get_origin(annotation) is None:
        return [annotation]
    origin = get_origin(annotation)
    if origin is Literal:
        return []
    arguments = get_args(annotation)[:1] if origin is Annotated else get_args(annotation)
    found = [origin] if isinstance(origin, type) else []
    return found + [cls for argument in arguments for cls in _classes_in(argument)]


def _article(shown: str) -> str:
    """`a` or `an` for a type's name."""
    return "an" if shown[:1].lower() in "aeiou" else "a"


#* TypeModel as a class to test against: enforced types the name as the model's type variable.
_TYPE_MODEL: Final = cast(type, TypeModel)


def is_type_model(cls: type) -> bool:
    """Whether a class is a `TypeModel` (`Email`, `Port`, an app's own)."""
    return issubclass(cls, _TYPE_MODEL)


def is_transform(cls: type) -> bool:
    """Whether a class is a `Transform`."""
    return issubclass(cls, Transform)


def typemodel_base(model: type) -> type | None:
    """
    The builtin a `TypeModel` is made from, what the user types (`str` for `Email`, `int` for `Port`): the first class
    of its MRO that is no `TypeModel` and no part of `typing`.
    """
    return next(
        (
            base for base in model.__mro__
            if not is_type_model(base) and base.__module__ != "typing" and base is not object
            ),
        None,
        )


def transform_input(transform: type) -> object | None:
    """What a `Transform[In, Out]` takes, what the user types (`int` for `Seconds(Transform[int, int])`)."""
    for klass in transform.__mro__:
        for base in getattr(klass, "__orig_bases__", ()):
            if get_origin(base) is Transform and get_args(base):
                return get_args(base)[0]
    return None


def _unreadable_type(annotation: object) -> object | None:
    """
    The part of an annotation no text can be read as, or `None` when a command line can type it.

    Read from text: `_READABLE_FROM_TEXT`, an `Enum`, a `Literal`, no annotation, `Any` or `object` (the text as it
    is), a `TypeModel` by what it is made from, a `Transform` by what it takes; through `Annotated` and a type alias;
    a collection by its items; a union when any member but `None` is. Any other class is refused (`dict`, an app's
    own class).
    """
    if annotation is UNANNOTATED or annotation is Any or annotation is object or annotation is type(None):
        return None                                     # object takes any value, text included, as Any does
    if isinstance(annotation, TypeAliasType):
        return _unreadable_type(annotation.__value__)
    origin = get_origin(annotation)
    if origin is Annotated:
        return _unreadable_type(get_args(annotation)[0])
    if origin is Literal:
        return None
    if origin in (Union, UnionType):
        members = [member for member in get_args(annotation) if member is not type(None)]
        found = [_unreadable_type(member) for member in members]
        return None if any(item is None for item in found) else (found[0] if found else None)
    if origin in _REPEATED or _is_abstract_collection(origin):
        #* A list or a set, or an abstract one (Sequence[str], Iterable[Path]): read by its items, each one word.
        items = [item for item in get_args(annotation) if item is not Ellipsis]
        return next((found for item in items if (found := _unreadable_type(item)) is not None), None)
    if origin is not None:
        #* Another generic (dict[str, str], a class's own generic): read as its class.
        return _unreadable_type(origin) and annotation
    if not isinstance(annotation, type):
        return None                                     # something kremy doesn't know: left to enforced
    if _is_read_from_text(annotation) or _is_abstract_collection(annotation):
        return None                                     # an abstract collection: its items text
    if is_transform(annotation):
        taken = transform_input(annotation)
        return None if taken is None or _unreadable_type(taken) is None else annotation
    if is_type_model(annotation):
        made_from = typemodel_base(annotation)
        return None if made_from is None or _unreadable_type(made_from) is None else annotation
    return annotation


def _is_read_from_text(cls: type) -> bool:
    """Whether text is read as a class: one of `_READABLE_FROM_TEXT`, an `Enum`, or a bare collection (of text)."""
    return cls in _REPEATED or issubclass(cls, (*_READABLE_FROM_TEXT, Enum))


def _is_abstract_collection(cls: object) -> bool:
    """Whether a class is one of `collections.abc`'s collections (`Sequence`, `Iterable`, ...)."""
    return isinstance(cls, type) and issubclass(cls, Iterable) and cls.__module__ == "collections.abc"


def annotation_name(annotation: object) -> str:
    """An annotation as a refusal names it, as it is written: `Pos`, `dict[str, str]`, never with `typing.`."""
    if isinstance(annotation, type) and get_origin(annotation) is None:
        return annotation.__name__
    return str(annotation).replace("typing.", "")


#* What enforced reads from text (its coercions from str); an Enum member is read by its value's.
_READABLE_FROM_TEXT: Final = (
    str, int, float, complex, bytes, Decimal, Fraction, UUID, PurePath, date, datetime, time, timedelta,
    )


def _is_plain_switch(parameter: inspect.Parameter, annotation: object) -> bool:
    """
    Whether a plain parameter (neither before `/` nor after `*`) is a flag: with `bool` in its annotation and a
    default it can only be a switch (`verbose: bool = False`), and is checked as one.
    """
    return (
        parameter.kind is parameter.POSITIONAL_OR_KEYWORD
        and parameter.default is not parameter.empty
        and _how_bool_appears(annotation) is not None
        )


def _how_bool_appears(annotation: object) -> Literal["bool", "annotated", "union"] | None:
    """How `bool` appears in an annotation: exactly, inside `Annotated`, in a union; `None` when it doesn't."""
    if annotation is bool:
        return "bool"
    stripped = annotation
    while get_origin(stripped) is Annotated:
        stripped = get_args(stripped)[0]
    if stripped is bool:
        return "annotated"
    if get_origin(stripped) in (Union, UnionType) and any(_how_bool_appears(member) for member in get_args(stripped)):
        return "union"
    return None


def function_label(fn: Callable[..., object]) -> str:
    """How a command is named in a message: `greet`, `Deploy.run`; never the `<locals>` of where it was defined."""
    qualname: str = getattr(fn, "__qualname__", getattr(fn, "__name__", "?"))
    return qualname.rsplit("<locals>.", 1)[-1]


def describe_object(obj: object) -> str:
    """
    An object as a message names it, never by its `repr` (which holds an address, so a message could not be asserted
    whole): `the class Deploy`, `an object of type int`.
    """
    if isinstance(obj, type):
        return f"the class {obj.__name__}"
    return f"an object of type {type(obj).__name__}"


class _Refused(NamedTuple):
    """What was given instead of a `def`, as a message names it, and the fix."""
    kind: str
    fix: str


def _describe_refused_callable(obj: object) -> _Refused:
    """A callable `Main` refuses, by its kind (`a lambda`, `the builtin print`), with the fix."""
    match obj:
        case FunctionType():
            return _Refused("a lambda", "write it as a def, with a name and annotations")
        case partial():
            return _Refused("a functools.partial", "write a def that calls it")
        case MethodType():
            return _Refused(_bound_name(obj), "write a def that calls it")
        case BuiltinFunctionType():
            return _Refused(f"the builtin {obj.__name__}", "write a def that calls it")
        case type():
            return _Refused(describe_object(obj), "write a def")
        case _:
            return _Refused(describe_object(obj), "write a def that calls it")


def _bound_name(method: MethodType) -> str:
    """
    A bound method as a message names it: `a bound method (Deploy().run)`, or `the classmethod Maker.make` (bound to
    the class itself, so `type(__self__)` would name `type`).
    """
    bound_to = method.__self__
    if isinstance(bound_to, type):
        return f"the classmethod {bound_to.__name__}.{method.__func__.__name__}"
    return f"a bound method ({type(bound_to).__name__}().{method.__func__.__name__})"


def _default(parameter: inspect.Parameter) -> object:
    """A parameter's default, `REQUIRED` when it has none, `()` for `*args` (no words)."""
    if parameter.kind is parameter.VAR_POSITIONAL:
        return ()
    return REQUIRED if parameter.default is parameter.empty else parameter.default


def flag_kind(annotation: object) -> FlagKind:
    """A switch for exactly `bool`, a dict for a `dict`, a list for a collection (`_is_repeated`), else a value."""
    if annotation is bool:
        return "switch"
    if _is_dict(_the_mapping(annotation)):
        return "dict"
    return "list" if _is_repeated(annotation) else "value"


def _the_mapping(annotation: object) -> object:
    """An annotation without its `Annotated`, its alias and its `| None`: what a flag's value is read as."""
    while True:
        if isinstance(annotation, TypeAliasType):
            annotation = annotation.__value__
        elif get_origin(annotation) is Annotated:
            annotation = get_args(annotation)[0]
        elif get_origin(annotation) in (Union, UnionType):
            members = [member for member in get_args(annotation) if member is not type(None)]
            if len(members) != 1:
                return annotation
            annotation = members[0]
        else:
            return annotation


def _is_dict(annotation: object) -> bool:
    """Whether an annotation, as `_the_mapping` leaves it, is exactly `dict`, bare or with its types."""
    return annotation is dict or get_origin(annotation) is dict


def _is_mapping(annotation: object) -> bool:
    """Whether a flag's value is read as a mapping: a `dict`, or any other (`Mapping`, `defaultdict`, `OrderedDict`)."""
    mapping = _the_mapping(annotation)
    origin = get_origin(mapping) or mapping
    return isinstance(origin, type) and issubclass(origin, Mapping)


def dict_types(annotation: object) -> tuple[object, object]:
    """A `dict` flag's key and value types (`str` and `str` for a bare `dict`), as annotated."""
    args = get_args(_the_mapping(annotation))
    return (args[0], args[1]) if len(args) == 2 else (str, str)


#* Several of one type: a repeated flag gathers into any of them.
_REPEATED: Final[tuple[type, ...]] = (list, set, frozenset, tuple)


def _is_repeated(annotation: object) -> bool:
    """
    Whether a flag is repeated to gather several values: a list, set, frozenset or `tuple[X, ...]`, bare or of a type,
    or one of them `| None`, inside `Annotated` too. A fixed-length tuple is not (it is refused).
    """
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    if isinstance(annotation, type) and annotation in _REPEATED:
        return True
    origin = get_origin(annotation)
    if origin is tuple:
        return _fixed_tuple(annotation) is False
    if origin in _REPEATED:
        return True
    if origin in (Union, UnionType):
        members = [member for member in get_args(annotation) if member is not type(None)]
        return len(members) == 1 and len(get_args(annotation)) == 2 and _is_repeated(members[0])
    return False


def _fixed_tuple(annotation: object) -> bool:
    """
    Whether an annotation is, or holds, a fixed-length tuple (`tuple[int, str]`, `tuple[()]`), inside `Annotated` or
    a union too; `tuple[X, ...]` and a bare `tuple` are not.
    """
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    origin = get_origin(annotation)
    if origin is tuple:
        items = get_args(annotation)
        return not (len(items) == 2 and items[1] is Ellipsis)
    if origin in (Union, UnionType):
        return any(_fixed_tuple(member) for member in get_args(annotation))
    return False


#* An entry of `Args:`: `name: text` or `name (type): text`; `*args` may be written with its stars.
_ARG_ENTRY = re.compile(r"\*{0,2}(\w+)\s*(?:\([^)]*\))?\s*:\s*(.*)")
#* The headings of the section whose entries are the parameters' docs (Google style): the help shows them as rows.
ARG_HEADINGS: Final = ("Args", "Arguments", "Parameters")


def arg_docs_from_docstring(doc: str) -> dict[str, str]:
    """
    The entries of a Google-style `Args:` section (or `Arguments:`, `Parameters:`), by parameter name, each on one line.

    The section is the first such heading at the margin (an indented one is text, in an example). An entry runs to
    the next one, a line indented deeper continuing it; the section ends at the next line at the margin.

    Args:
        doc (str): A cleaned docstring (`inspect.cleandoc`).
    """
    docs: dict[str, str] = {}
    lines = doc.splitlines()
    starts = [index for index, line in enumerate(lines) if line.rstrip() in {f"{heading}:" for heading in ARG_HEADINGS}]
    if not starts:
        return docs
    entry_indent: int | None = None
    current: str | None = None
    for line in lines[starts[0] + 1:]:
        if not line.strip():
            continue
        indent = indent_of(line)
        if indent == 0:
            break                                           # the next section, or the text after the sections
        if entry_indent is None:
            entry_indent = indent
        match = _ARG_ENTRY.fullmatch(line.strip()) if indent == entry_indent else None
        if match:
            name, text = match.groups()                     # both groups always take part in a match
            current = str(name)
            docs[current] = str(text).strip()
        elif current is not None:
            docs[current] = f"{docs[current]} {line.strip()}".strip()
    return docs


def indent_of(line: str) -> int:
    """How many spaces a line starts with."""
    return len(line) - len(line.lstrip(" "))
