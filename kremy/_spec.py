"""
What `Main` knows about a command before anything runs: its positionals, its flags, its docstring.

Built once from the app (`get_function_spec` for a function app, `get_method_spec` for a method), then read by the
scanner, the value step and the help. Nothing here is function-only: for a class app, `command_sequence` holds the
words before the command, and the flags come from several owners (the app, the group, the command).
`PLAN_function_app.md`, M1: the spec is built and checked for a function and for a method.
"""
from typing import (
    Annotated,
    Any,
    cast,
    Final,
    Literal,
    TypeAliasType,
    Union,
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
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field   # we don't use enforced.dataclass here since we want a lightweight solution that we can have full control over.
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum
from fractions import Fraction
from functools import partial
from pathlib import PurePath
from uuid import UUID
import inspect
import re


__all__ = [
    "REQUIRED",
    "UNANNOTATED",
    "AppSpec",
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
    ]


class _Marker:
    """A value that stands for the absence of one, named in its `repr`."""
    __slots__ = ("_name",)
    def __init__(self, name: str) -> None:
        self._name = name
        return
    def __repr__(self) -> str:
        return self._name


#* No default: the positional or flag must be typed (a required flag is reported with the other value problems).
REQUIRED: Final = _Marker("REQUIRED")
#* No annotation: the text as typed, never checked or converted (the owner, 2026-11-27).
UNANNOTATED: Final = _Marker("UNANNOTATED")

#* A switch (exactly `bool`: typed alone, sets True), a value (one word), a list (repeated collection, gathered in order).
type FlagKind = Literal["switch", "value", "list"]


class KremyDefinitionError(Exception):
    """
    The app is written in a way kremy refuses: the developer's mistake, found by `Main` before anything runs.

    Its message names what is refused and says how to write it instead. Exported from `kremy`, and named there in a
    traceback (`kremy.KremyDefinitionError`, not the private `kremy._spec`): an app may catch it.

    Attributes:
        about (type | None): For a class app, the class the refusal is about (a group, a command class, a plugin's
            class, the app): `LibTracebackDisplay` points at its line (`PLAN_classes.md`, question 8). `None`: the
            app's function, or the app class.
    """
    about: type | None = None


KremyDefinitionError.__module__ = "kremy"


@dataclass(frozen = True, slots = True)
class Positional:
    """
    Dataclass representing a positional argument: a parameter before `/` (or a plain one), or `*args`.

    A plain one (neither before `/` nor `*args`) is typed by place or by name, as Python allows (the owner,
    2026-11-29): `greet Ana` or `greet --name Ana`.

    Args:
        name (str): The parameter's name; the help and the messages write it in capitals (`NAME`).
        annotation (object): Its annotation, or `UNANNOTATED`.
        default (object): Its default, or `REQUIRED`.
        variadic (bool): True for `*args`: as many words as are given, none included.
        doc (str): Its entry in the docstring's `Args:` section, or empty.
        by_name (bool): Passed to the command by name, not by place: a switch made of a plain parameter comes before
            it in the signature, and holds the place it would take (`def f(name, loud: bool = False, times = 1)`).
        form (str): How it is typed by name (`-x`, `--secret`), as a flag's form (`flag_form`); empty when it is typed
            by place only: before `/`, or `*args`.
    """
    name: str
    annotation: object
    default: object
    variadic: bool = False
    doc: str = ""
    by_name: bool = False
    form: str = ""


@dataclass(frozen = True, slots = True)
class Flag:
    """
    Dataclass representing a flag: `keyword-only` parameter of a command (later also an attribute of the app or of a group).

    Args:
        name (str): Flag name (`dry_run`, `n`).
        form (str): How it is typed (`--dry-run`, `-n`): see `flag_form`.
        annotation (object): Its annotation, or `UNANNOTATED`.
        kind (FlagKind): `switch`, `value` or `list`.
        default (object): Its default, or `REQUIRED`.
        owner (str): Who declares it, for the help's groups and the messages (`greet`, `Deploy.run`, `App`).
        doc (str): Its doc (the docstring's `Args:` entry, or `flag(doc = ...)`), or empty.
        of_class (type | None): The class whose attribute it is (the app, a group, a command class): its value goes
            to that class's object, not to the command's call. `None` for a parameter of the command.
    """
    name: str
    form: str
    annotation: object
    kind: FlagKind
    default: object
    owner: str
    doc: str = ""
    of_class: type | None = None


@dataclass(frozen = True, slots = True)
class LayerSpec:
    """
    One class along a class app's path (the app, a group, a command class), with the flags that are its attributes.

    Args:
        cls (type): The class; kremy makes its object when a command under it runs.
        flags (tuple[Flag, ...]): Its public annotated attributes, in the order declared (`of_class` is `cls`).
        check (Callable[..., object]): A stand-in whose signature is the class's flags, keyword-only, with their
            defaults: what `validate_record` checks the values typed for the class against, as it checks a
            function's (defaults included). Made once per class.
    """
    cls: type
    flags: tuple[Flag, ...]
    check: Callable[..., object]


@dataclass(frozen = True, slots = True)
class CommandSpec:
    """
    Dataclass representing a command's specification: its command sequence, target function, positionals, flags, and docstring.

    Args:
        command_sequence (tuple[str, ...]): The sequence of subcommand names leading to this command (e.g. `("deploy", "image")`);
            empty for a top-level function app.
        target (Callable): The underlying callable invoked with the parsed and validated arguments.
        positionals (tuple[Positional, ...]): In the order they are typed; a variadic one is last.
        flags (tuple[Flag, ...]): Every flag the command accepts: its own (in the order declared), then for a class
            app the flags of each class along its path, the innermost first (a group's, then the app's).
        doc (str): The command's docstring, cleaned (`inspect.cleandoc`), or empty.
        layers (tuple[LayerSpec, ...]): For a class app, the classes along the path, the app first (the app; the
            app and a group; the app and a command class): kremy makes their objects, the last one's `self` for
            `target`. Empty for a function app.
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
    A group of a class app (`mycli deploy`): its flags and its commands. Not runnable: a line that stops here is
    `missing_command`.

    Args:
        command_sequence (tuple[str, ...]): Its name, as typed (`("deploy",)`).
        target (type): The group's class.
        flags (tuple[Flag, ...]): Every flag of its path: its own, then the app's (as a command's are listed).
        commands (dict[str, CommandSpec]): Its commands by name, in the order declared.
        private (frozenset[str]): Its private methods' names (`_notify`): named as private when typed.
        doc (str): The class's own docstring, cleaned, or empty.
        layers (tuple[LayerSpec, ...]): The app's layer, then its own.
        plugin (str): The distribution it came from, for a plugin (`mycli_cache`); empty for the app's own.
        positionals (tuple[Positional, ...]): None: a group takes none (so the scanner's tables read it as a command).
    """
    command_sequence: tuple[str, ...]
    target: type
    flags: tuple[Flag, ...]
    commands: dict[str, "CommandSpec"]
    private: frozenset[str] = frozenset()
    doc: str = ""
    layers: tuple[LayerSpec, ...] = ()
    plugin: str = ""
    positionals: tuple[Positional, ...] = ()


@dataclass(frozen = True, slots = True)
class AppSpec:
    """
    A class app as `Main` put it together: its global flags, and every command and group under it, by name.

    Args:
        target (type): The app's class (`BaseApp`).
        flags (tuple[Flag, ...]): Its global flags.
        commands (dict[str, CommandSpec | GroupSpec]): Its methods, groups and command classes, by name: the app's
            methods first, then `Main`'s list, then plugins.
        private (frozenset[str]): Its private methods' names.
        doc (str): The class's own docstring, cleaned, or empty.
        layers (tuple[LayerSpec, ...]): Its own layer.
        plugins (dict[str, str]): For each command or group that is a plugin, its distribution (`mycli_cache`).
        command_sequence (tuple[str, ...]): Empty: the app is reached by no word.
        positionals (tuple[Positional, ...]): None.
    """
    target: type
    flags: tuple[Flag, ...]
    commands: dict[str, "CommandSpec | GroupSpec"]
    private: frozenset[str] = frozenset()
    doc: str = ""
    layers: tuple[LayerSpec, ...] = ()
    plugins: dict[str, str] = field(default_factory = dict)
    command_sequence: tuple[str, ...] = ()
    positionals: tuple[Positional, ...] = ()

    def node(self, path: tuple[str, ...], /) -> "AppSpec | GroupSpec | CommandSpec":
        """
        What a path reaches: the app for `()`, a group, or a command.

        Args:
            path (tuple[str, ...]): Names as the scanner read them (`("deploy", "run")`).
        """
        found: AppSpec | GroupSpec | CommandSpec = self
        for name in path:
            assert not isinstance(found, CommandSpec), "a path ends at a command"
            found = found.commands[name]
        return found


#* Anything the command line can stop at: the app, a group, a command. Each has a path, flags and positionals.
type Node = CommandSpec | GroupSpec | AppSpec


def every_command(commands: dict[str, CommandSpec | GroupSpec], /) -> list[CommandSpec]:
    """
    Every command of a class app, in the order declared: the app's own and its command classes, each group's.

    Args:
        commands (dict[str, CommandSpec | GroupSpec]): The app's commands and groups by name (`AppSpec.commands`).
    """
    found: list[CommandSpec] = []
    for entry in commands.values():
        found.extend(entry.commands.values() if isinstance(entry, GroupSpec) else (entry,))
    return found


def flag_form(name: str) -> str:
    """
    How a flag's name is typed: one dash for one letter, two for a word, `_` written as `-`, one trailing `_` dropped.

    The trailing `_` is PEP 8's way around a keyword (`from_`, `type_`): nobody types `--from-` (the owner,
    2026-11-28). So `x_` is one letter, `-x`.

    Args:
        name (str): The Python name (`dry_run`, `n`, `from_`).

    Returns:
        str: `--dry-run`, `-n`, `--from`.
    """
    if name.endswith("_") and len(name) > 1:
        name = name[:-1]
    formatted_name = name.replace("_", "-")
    return f"-{formatted_name}" if len(name) == 1 else f"--{formatted_name}"


def command_key(name: str, /) -> str:
    """
    A command's name as the scanner looks it up, by the flags' rules (`PLAN_classes.md`, question 5): one trailing
    `_` dropped, `_` read as `-` (`deploy_all` and `deploy-all` are one command, `import_` is `import`).

    Args:
        name (str): A method's name, a class's name in lower case, a `name = ...`, or a word typed.
    """
    if name.endswith("_") and len(name) > 1:
        name = name[:-1]
    return name.replace("_", "-")


def get_function_spec(fn: Callable[..., object], /) -> CommandSpec:
    """
    Build a `CommandSpec` from a plain function passed to `Main(fn)`.

    Inspects the function's signature and type annotations, following `__wrapped__` for functions decorated with
    `functools.wraps`. Parameters are interpreted as follows:

        * Positional-or-keyword and positional-only (before /) → Positional; a positional-or-keyword one is typed by
          place or by name (`--name Ana`), one before / by place only.
        * *args → variadic Positional (by place only).
        * Keyword-only (after * or *args) → Flag.
        * Parameters whose name starts with _ are private and silently skipped.

    Args:
        fn (Callable): A function or coroutine. Only ones defined via `def` or `async def` are accepted.

    Returns:
        CommandSpec: The specification of the command derived from the function's signature.

    Raises:
        KremyDefinitionError: For any of the following scenarios:
            - `fn` is not a named `def`/`async def` (e.g. a lambda, `functools.partial`, builtin, bound method,
                callable object, or class).
            - An annotation can't be resolved (a name not imported where `fn` is defined).
            - Two flags, or a flag and a positional typed by name, would be typed the same (`type` and `type_`: a
                trailing `_` is dropped).
            - A fixed-length tuple (`tuple[int, str]`): each word is one value.
            - A parameter is rejected: `**kwargs`; a name with `__`; a `bool` positional with a default (a required
                one and `*args: bool` are accepted); a private positional; a private keyword-only parameter without a default; a `bool` flag (switch) that defaults to `True`, has no
                default, or has a non-`bool` default; `bool` used inside a union or `Annotated`; a flag whose
                derived form, or a positional's typed by name, would collide with `--help` or `-h`.
    """
    if not isinstance(fn, FunctionType) or fn.__name__ == "<lambda>":
        obj_kind, fix = _what_refused_obj_is_it(fn)
        raise KremyDefinitionError(f"Main takes a function written with def or async def, got {obj_kind}: {fix}")
    all_parameters = list(inspect.signature(fn).parameters.values())
    return _build_command_spec(fn, all_parameters, command_sequence = ())     # No command sequence since this is the top-level function, not nested under any command words


def get_method_spec(method: Callable[..., object], /, *, command_sequence: tuple[str, ...]) -> CommandSpec:
    """
    The `CommandSpec` of a method that is a command (`Deploy.run`), with its first parameter (`self`) left out.

    The method is read as it is stored in its class, unbound: there is no object yet when `Main` builds (the app or
    group is made at run time, from its flags). Can be described any number of times.

    Args:
        method (Callable): The function in the class (`Deploy.run`, not `Deploy().run`).
        command_sequence (tuple[str, ...]): The sequence of command words that lead to this method (`("deploy", "run")`, `("check",)`, etc.).

    Returns:
        CommandSpec: The specification of the command derived from the method's signature, with `self` left out.

    Raises:
        KremyDefinitionError: If `method` isn't the function in the class (a bound method, anything else), it has no
            `self` to leave out, or a parameter is refused (as for `get_function_spec`). A `staticmethod` with
            parameters can't be told apart from here: the class's own checks find it.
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
        kind, _ = _what_refused_obj_is_it(method)
        raise KremyDefinitionError(f"get_method_spec takes a function stored in a class, got {kind}")
    parameters = list(inspect.signature(method).parameters.values())
    #* self comes first and by position; anything else there would be a real parameter lost.
    if not parameters or parameters[0].kind not in (parameters[0].POSITIONAL_ONLY, parameters[0].POSITIONAL_OR_KEYWORD):
        raise KremyDefinitionError(
            f"{_get_function_label(method)} has no self: a command method takes self first: def {method.__name__}(self, ...)"
            )
    all_params_no_self = parameters[1:]
    return _build_command_spec(method, all_params_no_self, command_sequence = command_sequence)


def _build_command_spec(
    fn: Callable[..., object],
    parameters: list[inspect.Parameter],
    /,
    *,
    command_sequence: tuple[str, ...],
    ) -> CommandSpec:
    """
    The `CommandSpec` of `fn`, from the parameters given.

    Args:
        fn (Callable): The function or the unbound method; its annotations and docstring are read through `__wrapped__`.
        parameters (list[inspect.Parameter]): The parameters that come from the command line, in signature order.
        command_sequence (tuple[str, ...]): The words that reach the command.

    Returns:
        CommandSpec: The specification of the command, including its positionals, flags, and documentation.

    Raises:
        KremyDefinitionError: The first parameter refused, in signature order (see `_check_parameter`).
    """

    #* The signature says what each parameter is (its kind, its default); the hints only give its annotation.
    #* Iterating the hints instead would miss every unannotated parameter and include "return".
    original_func: Any = inspect.unwrap(fn)  # in case it's wrapped with functools.wraps
    label = _get_function_label(original_func)
    try:
        type_hints: dict[str, Any] = get_type_hints(original_func, include_extras = True)
    except NameError as error:
        #* get_type_hints doesn't say which parameter: the message names the command and the missing name.
        raise KremyDefinitionError(
            f"{label}: an annotation can't be resolved: {error}. Import it where {label} is defined"
            ) from None
    doc = inspect.cleandoc(original_func.__doc__ or "")
    docs = _arg_docs_from_docstring(doc)
    owner = label

    #* Collect the positional and keyword-only (flags) parameters into separate lists.
    positionals: list[Positional] = []
    flags: list[Flag] = []
    #* The first plain parameter made a switch (`loud: bool = False`): every positional after it is passed by name.
    promoted: str | None = None
    for parameter in parameters:
        name: str = parameter.name
        annotation: Any = type_hints.get(name, UNANNOTATED)
        _validate_parameter(label, parameter, annotation)
        if name.startswith("_"):
            continue                                        # private: never on the command line
        if _is_plain_switch(parameter, annotation) and promoted is None:
            promoted = name
        if parameter.kind is parameter.VAR_POSITIONAL and promoted is not None:
            #* Python fills *args only once every plain parameter before it is given by place, the switch's too.
            raise KremyDefinitionError(
                f"{label}: {promoted} would be a switch, but it comes before *{name}, which Python fills only once "
                f"every parameter before it is given by place. Move it after *{name}, where it is keyword-only: "
                f"def {original_func.__name__}(..., *{name}, {promoted}: bool = False)"
                )
        #* Typed by name: a flag, or a plain positional (the owner, 2026-11-29); before / and *args by place only.
        named = parameter.kind in (parameter.KEYWORD_ONLY, parameter.POSITIONAL_OR_KEYWORD)
        form = flag_form(name) if named else ""
        #* Dropping a trailing _ can make two names one (type and type_), and positionals share the flags' names.
        if named and (other := next((p.name for p in (*positionals, *flags) if p.form == form), None)) is not None:
            raise KremyDefinitionError(f"{label}: {other} and {name} would both be typed {form}. Rename one of them")
        if parameter.kind is parameter.KEYWORD_ONLY or _is_plain_switch(parameter, annotation):
            flags.append(
                Flag(
                    name = name,
                    form = form,
                    annotation = annotation,
                    kind = _flag_kind(annotation),
                    default = _default(parameter),
                    owner = owner,
                    doc = docs.get(name, ""),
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
                    )
                )

    return CommandSpec(
        command_sequence = command_sequence,
        target = fn,
        positionals = tuple(positionals),
        flags = tuple(flags),
        doc = doc,
        )


_PRIVATE_NAME_REASON = "and a private name is never read from the command line"
def _validate_parameter(label: str, parameter: inspect.Parameter, annotation: object) -> None:
    """
    Refuse a parameter that the command line couldn't give, or could only give by guessing.

    Args:
        label (str): How the command is named in the message (`greet`, `Deploy.run`).
        parameter (inspect.Parameter): From the signature.
        annotation (object): Its annotation, or `UNANNOTATED`.

    Raises:
        KremyDefinitionError: For `**kwargs`; a private positional, or a private keyword-only parameter without a default;
            a name with `__`; a fixed-length tuple; `bool` in a positional with a default, or in a union for a positional; a flag, or a
            positional typed by name, that would be `--help` or `-h`; `bool` in a union or in `Annotated` for a flag; a switch whose default
            isn't `False`.
    """
    name: str = parameter.name
    kind = parameter.kind
    variadic: bool = kind is parameter.VAR_POSITIONAL
    if kind is parameter.VAR_KEYWORD:
        raise KremyDefinitionError(
            f"{label}: **{name} can't be given on the command line: no command line could name what it takes. "
            "Name each flag as a keyword-only parameter instead (after *)"
            )
    if name.startswith("_"):
        if kind is parameter.KEYWORD_ONLY:
            if parameter.default is parameter.empty:
                raise KremyDefinitionError(f"{label}: {name} has no default, {_PRIVATE_NAME_REASON}. Give it one: {name} = ...")
            return
        if variadic:
            raise KremyDefinitionError(
                f"{label}: *{name} is private, {_PRIVATE_NAME_REASON}. Remove it, or name it {name.lstrip('_') or 'args'}"
                )
        raise KremyDefinitionError(
            f"{label}: {name} is positional, {_PRIVATE_NAME_REASON}. Make it keyword-only (after *): *, {name} = ..."
            )
    if "__" in name:
        #* Any name written like that is a problem (the owner, 2026-11-28): dry__run would be --dry--run.
        single = re.sub(r"_{2,}", "_", name)
        raise KremyDefinitionError(f"{label}: {name} has a double underscore. Use one: {single}")
    if _fixed_tuple(annotation):
        #* Each word is one value, and a repeated flag only gathers in order: nothing can say "these two words".
        raise KremyDefinitionError(
            f"{label}: {name} is a fixed-length tuple, and each word on the command line is one value. Write "
            "tuple[T, ...] for several of one type, or one parameter per item"
            )
    #* What is typed with dashes: a flag, or a plain positional by name. Before / or *args, h and help are by place only.
    if kind in (parameter.KEYWORD_ONLY, parameter.POSITIONAL_OR_KEYWORD) and (form := flag_form(name)) in ("--help", "-h"):
        #* A switch can't go before / (it is given by name): only a positional has the second way out.
        as_flag = kind is parameter.KEYWORD_ONLY or _is_plain_switch(parameter, annotation)
        fix = "Rename it" if as_flag else "Rename it, or put it before / to type it by place only"
        raise KremyDefinitionError(f"{label}: {name} would be typed {form}, which kremy keeps for the help. {fix}")
    if (unreadable := _unreadable_enum_member(annotation)) is not None:
        #* No command line can type that member: only its default could ever reach it (PLAN_errors.md, "The Enum
        #* question"). A member of text or a number is read by its value's text (enforced 0.2.2).
        enum_name, member, value = unreadable
        raise KremyDefinitionError(
            f"{label}: {name} is a {enum_name}, whose member {member} has the value {value!r}, which no command line "
            "can type. Give it a value of text or a number"
            )
    if (unreadable_type := _unreadable_type(annotation)) is not None:
        #* No text makes one (kremy 0.1.2, A5): it would build, then refuse every value typed. The app's mistake,
        #* refused where it is written.
        shown_type = _annotation_name(unreadable_type)
        whole = "" if unreadable_type is annotation else f" (in {_annotation_name(annotation)})"
        article = "an" if shown_type[:1].lower() in "aeiou" else "a"
        raise KremyDefinitionError(
            f"{label}: {name} is {article} {shown_type}{whole}, which no command line can type: no text is read as one. Make "
            f"it a Transform[str, {shown_type}] that builds one from the text, or give it a type read from text (text, "
            "a number, a path, a date, a duration, an Enum, a Literal)"
            )
    boolean_annotation = _bool_annotation_detector(annotation)
    #* A plain parameter with bool and a default can only be a switch (the owner, 2026-11-29): it is checked as one.
    if kind is not parameter.KEYWORD_ONLY and not _is_plain_switch(parameter, annotation):
        shown = f"*{name}" if variadic else name
        if boolean_annotation == "union":
            raise KremyDefinitionError(
                f"{label}: {shown} mixes bool with other types, and each word is read as one type. "
                f"Write {shown}: bool"
                )
        #* Text is read as a bool where no switch could say it (the owner, 2026-11-28 and 2026-11-29): an item of
        #* *args, and a required positional (a switch is always optional: it can't make the user choose). Before /
        #* with a default, it could only be a switch, and a switch is given by name, which / forbids.
        if boolean_annotation is not None and not variadic and parameter.default is not parameter.empty:
            raise KremyDefinitionError(
                f"{label}: {name} is a bool with a default before /, which can only be a switch, and a switch is "
                f"given by name. Move it after the /, or make it keyword-only: *, {name}: bool = False"
                )
        return
    match boolean_annotation:
        case "union":
            raise KremyDefinitionError(
                f"{label}: {name} mixes bool with other types, and a switch has two states: typed or not. "
                f"Write {name}: bool = False"
                )
        case "annotated":
            raise KremyDefinitionError(
                f"{label}: {name} wraps bool in Annotated, and only exactly bool makes a switch. Write {name}: bool = False"
                )
        case "bool":
            if parameter.default is parameter.empty:
                raise KremyDefinitionError(f"{label}: {name} is a switch and has no default. Write {name}: bool = False")
            if parameter.default is not False:
                must = f"{label}: {name} is a switch, and a switch's default must be False (typing it always sets True)"
                if parameter.default is True:
                    #* Changing a default would reverse every script that types the flag: the name says what it changes.
                    opposite = name[3:] if name.startswith("no_") and len(name) > 3 else f"no_{name}"
                    raise KremyDefinitionError(f"{must}: {opposite}: bool = False")
                raise KremyDefinitionError(f"{must}. Write {name}: bool = False")
        case _:
            pass    # Undefined case or None, can ignore for now
    return


def _unreadable_enum_member(annotation: object, /) -> tuple[str, str, object] | None:
    """
    The first member of an `Enum` in an annotation whose value can't be read from text, even by enforced 0.2.2 (which
    reads a member from the text of its value, whatever its type: `"1"` -> `Level.ONE`): a value whose type has no
    reading from text (a tuple, an object, `None`). The `Enum` alone, `| None`, in a list, set or tuple, inside
    `Annotated`. `Main` refuses it with the fix (`PLAN_errors.md`, "The `Enum` question", E4; needs
    `enforced>=0.2.2`).

    Args:
        annotation (object): A parameter's annotation, or `UNANNOTATED`.

    Returns:
        tuple[str, str, object] | None: The `Enum`'s name, the member's name and its value; `None` when every
            member of every `Enum` in it can be typed.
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


def _unreadable_type(annotation: object, /) -> object | None:
    """
    The part of an annotation no text can be read as (kremy 0.1.2, A5), or `None` when a command line can type it.
    Read from text: `_READABLE_FROM_TEXT` (text, numbers, bool, bytes, `Decimal`, `Fraction`, `UUID`, paths, dates,
    times, durations), an `Enum` (its members' values: `_unreadable_enum_member` checks those), a `Literal`, a
    `TypeModel` by what it is made from (`Port` from `int`), a `Transform` by what it takes, no annotation or `Any`
    (the text as it is). Through `Annotated` and a type alias; a list, set, frozenset or `tuple[T, ...]` by its item
    (each item one word); a union when any member other than `None` is. Refused: any other class (a plain class of
    the app's, `dict`, `object`'s other children).

    Args:
        annotation (object): A parameter's annotation, or `UNANNOTATED`.
    """
    from enforced import Transform, TypeModel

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
    if origin in (list, set, frozenset, tuple) or (isinstance(origin, type) and issubclass(origin, Iterable) and origin.__module__ == "collections.abc"):
        #* A list or a set, or an abstract one (Sequence[str], Iterable[Path]): read by its items, each one word.
        items = [item for item in get_args(annotation) if item is not Ellipsis]
        return next((found for item in items if (found := _unreadable_type(item)) is not None), None)
    if origin is not None:
        #* Another generic (dict[str, str], a class's own generic): read as its class.
        return _unreadable_type(origin) and annotation
    if not isinstance(annotation, type):
        return None                                     # something kremy doesn't know: left to enforced, as before
    if annotation in (list, set, frozenset, tuple) or issubclass(annotation, (*_READABLE_FROM_TEXT, Enum)):
        return None
    if annotation.__module__ == "collections.abc" and issubclass(annotation, Iterable):
        return None                                     # an abstract collection, its items text
    if issubclass(annotation, Transform):
        taken = next(
            (
                get_args(base)[0] for klass in annotation.__mro__ for base in getattr(klass, "__orig_bases__", ())
                if get_origin(base) is Transform and get_args(base)
                ),
            None,
            )
        return None if taken is None or _unreadable_type(taken) is None else annotation
    model = cast(type, TypeModel)                       # typed by enforced as a type variable; a class at run time
    if issubclass(annotation, model):
        made_from = next(
            (
                base for base in annotation.__mro__
                if not issubclass(base, model) and base.__module__ != "typing" and base is not object
                ),
            None,
            )
        return None if made_from is None or _unreadable_type(made_from) is None else annotation
    return annotation


def _annotation_name(annotation: object, /) -> str:
    """An annotation as a refusal names it, as it is written: `Pos`, `dict[str, str]`, never with `typing.`."""
    if isinstance(annotation, type) and get_origin(annotation) is None:
        return annotation.__name__
    return str(annotation).replace("typing.", "")


#* What enforced reads from text (its coercions from str, and the Enum change of 0.2.2 reads a member's value by them).
_READABLE_FROM_TEXT: Final = (
    str, int, float, complex, bytes, Decimal, Fraction, UUID, PurePath, date, datetime, time, timedelta,
    )


def _is_plain_switch(parameter: inspect.Parameter, annotation: object, /) -> bool:
    """
    Whether a plain parameter (neither before `/` nor after `*`) is a flag: it has `bool` in its annotation and a
    default, so it can only be a switch (`verbose: bool = False`), and is checked as one (`Annotated[bool]`,
    `bool | None` and a default other than `False` are refused as for any switch).

    Args:
        parameter (inspect.Parameter): From the signature.
        annotation (object): Its annotation, or `UNANNOTATED`.
    """
    return (
        parameter.kind is parameter.POSITIONAL_OR_KEYWORD
        and parameter.default is not parameter.empty
        and _bool_annotation_detector(annotation) is not None
        )


def _bool_annotation_detector(annotation: object) -> Literal["bool", "annotated", "union"] | None:
    """
    Detects how `bool` appears in an annotation: exactly (`bool`), inside `Annotated`, in a union; `None` if it isn't present.

    Args:
        annotation (object): The parameter's annotation, or `UNANNOTATED`.

    Returns:
        Literal["bool", "annotated", "union"] | None: How `bool` appears in the annotation, or `None` if absent.
    """
    if annotation is bool:
        return "bool"
    stripped = annotation
    while get_origin(stripped) is Annotated:
        stripped = stripped.__origin__                      # type: ignore[attr-defined]
    if stripped is bool:
        return "annotated"
    if get_origin(stripped) in (Union, UnionType) and any(_bool_annotation_detector(member) for member in get_args(stripped)):
        return "union"
    return


def _get_function_label(fn: Callable[..., object]) -> str:
    """
    How a command is named in a message: `greet`, `Deploy.run`; never the `<locals>` of where it was defined.

    Args:
        fn (Callable): The function or the unbound method.
    """
    qualname: str = getattr(fn, "__qualname__", getattr(fn, "__name__", "?"))
    return qualname.rsplit("<locals>.", 1)[-1]


def _what_refused_obj_is_it(obj: object) -> tuple[str, str]:
    """
    How a refused callable is named in a message, and the fix for it: by its kind and name, never its `repr` (which
    holds a memory address, so a message could not be asserted whole).

    Args:
        obj (object): What was given instead of a `def` or `async def`.

    Returns:
        tuple[str, str]: The kind (`a lambda`, `the class Deploy`), and the fix.
    """
    match obj:
        case FunctionType():
            return "a lambda", "write it as a def, with a name and annotations"
        case partial():
            return "a functools.partial", "write a def that calls it"
        case MethodType():
            return _bound_name(obj), "write a def that calls it"
        case BuiltinFunctionType():
            return f"the builtin {obj.__name__}", "write a def that calls it"
        case type():
            return f"the class {obj.__name__}", "write a def"
        case _:
            return f"an object of type {type(obj).__name__}", "write a def that calls it"


def _bound_name(method: MethodType) -> str:
    """
    How a bound method is named in a message: `a bound method (Deploy().run)`, or `the classmethod Maker.make` (whose
    `__self__` is the class itself, so `type(__self__)` would name `type`).

    Args:
        method (MethodType): A method bound to an object or, for a classmethod, to its class.
    """
    bound_to = method.__self__
    if isinstance(bound_to, type):
        return f"the classmethod {bound_to.__name__}.{method.__func__.__name__}"
    return f"a bound method ({type(bound_to).__name__}().{method.__func__.__name__})"


def _default(parameter: inspect.Parameter) -> object:
    """
    A parameter's default, `REQUIRED` when it has none, `()` for `*args` (none given is no words).

    Args:
        parameter (inspect.Parameter): From the function's signature.
    """
    if parameter.kind is parameter.VAR_POSITIONAL:
        return ()
    return REQUIRED if parameter.default is parameter.empty else parameter.default


def _flag_kind(annotation: object) -> FlagKind:
    """
    A switch for exactly `bool`; a list (repeated, gathered in order) for `list[X]`, `set[X]`, `frozenset[X]`,
    `tuple[X, ...]`, a bare one (of text) and any of them `| None` (`None` when not typed), inside `Annotated` too;
    a value for anything else.

    Args:
        annotation (object): The flag's annotation, or `UNANNOTATED` (always a value: decision 3).
    """
    if annotation is bool:
        return "switch"
    return "list" if _is_repeated(annotation) else "value"


#* Several of one type: a repeated flag gathers into any of them (the owner, 2026-11-28).
_REPEATED: Final = (list, set, frozenset, tuple)


def _is_repeated(annotation: object) -> bool:
    """
    Whether a flag is repeated to gather several values: `list[X]`, `set[X]`, `frozenset[X]`, `tuple[X, ...]`, their
    `typing` names, a bare one (a collection of text), or one of them `| None`, any of them inside `Annotated`.

    A fixed-length tuple (`tuple[int, str]`) is not: `_validate_parameter` refuses it.

    Args:
        annotation (object): The flag's annotation.
    """
    while get_origin(annotation) is Annotated:
        annotation = annotation.__origin__                  # type: ignore[attr-defined]
    if annotation in _REPEATED:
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

    Args:
        annotation (object): A parameter's annotation.
    """
    while get_origin(annotation) is Annotated:
        annotation = annotation.__origin__                  # type: ignore[attr-defined]
    origin = get_origin(annotation)
    if origin is tuple:
        items = get_args(annotation)
        return not (len(items) == 2 and items[1] is Ellipsis)
    if origin in (Union, UnionType):
        return any(_fixed_tuple(member) for member in get_args(annotation))
    return False


#* An entry of `Args:`: `name: text` or `name (type): text`; `*args` may be written with its stars.
_ARG_ENTRY = re.compile(r"\*{0,2}(\w+)\s*(?:\([^)]*\))?\s*:\s*(.*)")
#* The headings of the section whose entries are the parameters' docs (Google style): the help leaves it out, as rows.
ARG_HEADINGS: Final = ("Args", "Arguments", "Parameters")


def _arg_docs_from_docstring(doc: str) -> dict[str, str]:
    """
    The entries of a Google-style `Args:` section (or `Arguments:`, `Parameters:`), by parameter name, each on one line.

    The section is the first `Args:` at the margin; one indented deeper (inside an example) is text. An entry runs
    until the next one; a line indented deeper continues it. The section ends at the next line at the margin (the
    next section, or the text after it).

    Example doc:
        Args:
            param1 (int): The first parameter.
            param2 (str): The second parameter.
            *args: Additional positional arguments.
            **kwargs: Additional keyword arguments.

    Args:
        doc (str): A cleaned docstring (`inspect.cleandoc`).
    """

    # Initialize the dictionary to hold argument documentation.
    docs: dict[str, str] = {}
    lines = doc.splitlines()
    #* Only a section at the margin: an indented "Args:" belongs to something else (an example in the text).
    starts = [index for index, line in enumerate(lines) if line.rstrip() in {f"{heading}:" for heading in ARG_HEADINGS}]
    if not starts:
        return docs
    else:
        # Process each line in the Args section, capturing argument names and their documentation.
        entry_indent: int | None = None
        current: str | None = None
        for line in lines[starts[0] + 1:]:
            if not line.strip():
                continue
            indent = _indent(line)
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
            else:
                continue
        return docs


def _indent(line: str) -> int:
    """How many spaces a line starts with."""
    return len(line) - len(line.lstrip(" "))
