"""
The building blocks of a class app: `flag()`, `BaseApp`, `CommandGroup[ParentT]` and `Command[ParentT]`.

A class derived from one of them is a standard dataclass (the app's and a group's annotated attributes are their
flags, all keyword-only; a `Command` takes its inputs in `__call__`), on an `enforced.Enforced` base, so that what Python hands it (built directly, assigned in a command) is checked as
well. The command line is not read here: `Main` describes the classes (`_app`), and the binder checks what was
typed. `Enforced`'s options are fixed once on kremy's base and are not kremy's API: a class keyword of enforced's on
an app is refused.

At run time kremy hands each object it makes one thing, under the one name it reserves: `self.kremy`, whose `root`
is the app, for the app itself as for a group or a command class.
"""
from ._spec import FLAG_DOC, FLAG_SHORT, KremyDefinitionError
from ._main_flags.verbosity import verbosity_level
from collections.abc import Callable
from dataclasses import MISSING, dataclass, field
from typing import Any, Final, Never, Self, dataclass_transform, overload
from enforced import Enforced, dataclass as enforced_dataclass, validate


__all__ = [
    "BaseApp",
    "Command",
    "CommandGroup",
    "KremyContext",
    "flag",
    "flags",
    ]


#* Where kremy keeps an object's run-time state (`self.kremy`), and a class's `name = ...`: dunder names, never a flag.
_CONTEXT: Final = "__kremy_context__"
_NAME: Final = "__kremy_name__"
_DOC: Final = "__kremy_doc__"
_PLUGINS: Final = "__kremy_plugins__"
_FLAGS: Final = "__kremy_flags__"                       # set on a `@flags` class, never inherited


@overload
def flag(target: type, /) -> Never: ...                 # `@flag` above a class: an error in an editor, and when run
@overload
def flag[T](*, default: T, doc: str = "", short: str = "") -> T: ...
@overload
def flag[T](*, default_factory: Callable[[], T], doc: str = "", short: str = "") -> T: ...
@overload
def flag(*, doc: str = "", short: str = "") -> Any: ...
@validate
def flag(
    target: object = MISSING,
    /,
    *,
    default: Any = MISSING,
    default_factory: Callable[[], Any] | None = None,
    doc: str = "",
    short: str = "",
    ) -> Any:
    """
    A flag that is an attribute of the app or a group, with its doc and its short name: a real `dataclasses.Field`
    (keyword-only), the rest in its metadata. Every argument is given by keyword: `dataclass_transform` reads a
    default only by the name `default`, so an editor knows which flags have one.

    Without a default it is required (by every command under it). A `bool` flag is a switch: its default is `False`.

        >>> class App(BaseApp):
        ...     verbose: bool = flag(default = False, doc = "Print every step.", short = "v")
        ...     tags: list[str] = flag(default_factory = list, doc = "Repeat to add several.")
        ...     token: str = flag(doc = "Required: there is no default.")

    In a signature, the same marker gives a parameter its short name, its default and doc staying the parameter's
    own: `loud: Annotated[bool, flag(short = "l")] = False`.

    Args:
        default (Any): Its default; none means required.
        default_factory (Callable[[], Any] | None): Makes its default, once per object (a list's, a set's).
        doc (str): What the help shows for it.
        short (str): One letter, typed with one dash as well as the long form (`-v` for `--verbose`).

    Returns:
        Any: The field (typed as the default, for an editor).

    Raises:
        InvalidDataError: An argument of the wrong type (enforced checks them).
        KremyDefinitionError: Both a default and a default_factory; a short name that isn't one letter, or is `h`; a
            class given (`@flag` above it: a class of flags is written `@flags`).
        TypeError: Anything else given by place.
    """
    if target is not MISSING:
        if isinstance(target, type):
            raise KremyDefinitionError(
                f"flag declares one flag; a class of flags is written @flags: @flags above class {target.__name__}"
                )
        raise TypeError("flag() takes every argument by keyword: flag(default = ...)")
    factory = MISSING if default_factory is None else default_factory
    if default is not MISSING and factory is not MISSING:
        raise KremyDefinitionError("flag() takes a default or a default_factory, not both. Give one of them")
    if short and not (len(short) == 1 and short.isascii() and short.isalpha()):
        raise KremyDefinitionError(f'flag(short = "{short}"): a short name is one letter, typed with one dash: short = "v"')
    if short == "h":
        raise KremyDefinitionError('flag(short = "h"): -h is kremy\'s, for the help. Choose another letter')
    meta = {
        FLAG_DOC: doc, FLAG_SHORT: short,
        }
    return field(
        default = default,
        default_factory = factory,
        kw_only = True,
        metadata = meta
        )


@dataclass_transform(kw_only_default = True, field_specifiers = (flag,))
def flags[C: type](cls: C) -> C:
    """
    A class of flags to mix into the app or a group (`class Deploy(Retries, CommandGroup[App])`): every public annotated
    attribute is a flag, and `flag()` gives it its doc and short name. It is enforced's `dataclass(kw_only = True, deep = True)`
    (a value given in code, or assigned, is checked, items included), and checks the flags where it is written (a flag kremy refuses, a
    method, a base that is already a `@flags` class), so the line that is wrong is the one reported.

        >>> @flags
        ... class Retries:
        ...     retries: int = flag(default = 0, doc = "How often to retry.")

    A `@flags` class holds flags and private helpers only: a public method belongs in a plain class, mixed in beside it.
    It inherits from no other `@flags` class (mix both in instead), takes no options, and is no `BaseApp`,
    `CommandGroup` or `Command` itself.

    Args:
        cls (type): The class.

    Returns:
        type: The same class, made a dataclass.

    Raises:
        KremyDefinitionError: As above, about the class (its line is the one shown).
    """
    if not _is_class(cls):
        raise KremyDefinitionError("@flags goes above a class: @flags above class Retries")
    _refuse_flags_class(cls)
    own_doc = vars(cls).get("__doc__")
    enforced_dataclass(kw_only = True, deep = True)(cls)    # as the app's classes: items checked too
    type.__setattr__(cls, _DOC, own_doc)                # its docstring, before dataclass wrote one of its own
    from ._app import check_flags_class                 # the class app's builder: loaded only by one who writes flags

    check_flags_class(cls)
    type.__setattr__(cls, _FLAGS, True)
    return cls


def _is_class(value: object) -> bool:
    """Whether something is a class (`@flags` above a function is a mistake only a caller can make)."""
    return isinstance(value, type)


def _refuse_flags_class(cls: type[object]) -> None:
    """What a `@flags` class may not be, found before it is made a dataclass: refused about the class."""
    from types import FunctionType

    name = cls.__name__

    def refuse(message: str) -> KremyDefinitionError:
        refusal = KremyDefinitionError(message)
        refusal.about = cls
        return refusal

    if issubclass(cls, (BaseApp, CommandGroup, Command)):
        raise refuse(
            f"{name} is a kremy class, and @flags is for the plain class whose flags it mixes in: remove @flags"
            )
    for base in cls.__mro__[1:]:
        if vars(base).get(_FLAGS):
            raise refuse(
                f"{name} inherits from the @flags class {base.__name__}: write {name}'s own flags only, and mix both "
                f"into the group (class Deploy({base.__name__}, {name}, CommandGroup[App]))"
                )
    for member, value in vars(cls).items():
        if member.startswith("_"):
            continue
        if isinstance(value, (FunctionType, staticmethod, classmethod, property)):
            shown = "" if isinstance(value, property) else "()"
            raise refuse(
                f"{name} has a method, {member}{shown}: a @flags class holds flags only. Put the method in a plain "
                "class and mix both in"
            )


class KremyContext[RootT]:
    """
    What kremy hands every object it makes at run time, as `self.kremy` (the one name kremy reserves, so an app keeps
    every other name for its own API).

    Args:
        root (RootT): The app: for a group or a command class, typed by its generic (`CommandGroup[App]`); for the
            app, itself.
    """
    __slots__ = ("_root",)

    def __init__(self, root: RootT) -> None:
        self._root: RootT = root
        return

    @property
    def root(self) -> RootT:
        """
        The app: `self.kremy.root.verbose`, wherever it is read (a mixin shared by the app and a group too).

        Attributes:
            root (RootT): The root app instance.
        """
        return self._root

    @property
    def verbose(self) -> int:
        """
        How verbose the run is: 0 (not asked for, or the app has no verbosity) to 3 (`-vvv`).

        Attributes:
            verbose: The level.
        """
        return verbosity_level()


@dataclass_transform(kw_only_default = True, field_specifiers = (flag,))
class KremyBase(Enforced, deep = True):
    """
    kremy's base of the three: the class made a dataclass (keyword-only), `Enforced`'s options fixed here once (a
    subclass naming none inherits them), and the class keywords kremy takes read before anything of enforced's could
    be passed on (none is).
    """
    __slots__ = ()

    def __init_subclass__(cls, **keywords: Any) -> None:
        super().__init_subclass__()                     # nothing of enforced's passed on: its options aren't kremy's API
        if cls.__module__ != __name__:                  # an app's class; kremy's own bases stay plain
            #* Its own docstring, kept before dataclass writes one of its own (`Deploy(region: str = 'eu')`).
            type.__setattr__(cls, _DOC, vars(cls).get("__doc__"))
            dataclass(kw_only = True)(cls)
        return


def _refuse_keywords(cls: type, kind: str, keywords: dict[str, Any], takes: str) -> None:
    """
    Refuse class keywords a kind doesn't take, `Enforced`'s among them, with what it takes instead.

    Raises:
        KremyDefinitionError: For the first one.
    """
    if keywords:
        raise KremyDefinitionError(f"{cls.__name__}: {next(iter(keywords))} is not a class keyword of {kind}; {takes}")
    return


class BaseApp(KremyBase):
    """
    The app of a class app: its annotated attributes are the global flags (typed after the command, or before the
    path), its public methods the top-level commands. `Main(App, [Deploy, Status, Build])` puts it together.

        >>> class App(BaseApp):
        ...     verbose: bool = flag(default = False, doc = "Print every step.")
        ...
        ...     def check(self) -> None:
        ...         \"\"\"Check that the settings can be read.\"\"\"

    Its one class keyword names its plugins: `class App(BaseApp, plugins = "mycli")` reads the entry points of the
    group `mycli.plugins`; without it, none are read. Its name is how it was started.
    """
    __slots__ = ()

    def __init_subclass__(cls, *, plugins: str | None = None, **keywords: Never) -> None:
        _refuse_keywords(cls, "BaseApp", keywords, "it takes plugins = ...")
        super().__init_subclass__()
        if plugins is not None:
            type.__setattr__(cls, _PLUGINS, plugins)    # a class derived from the app inherits it
        return

    @property
    def kremy(self) -> KremyContext[Self]:
        """kremy's run-time state: `self.kremy.root` is the app itself."""
        return _context_of(self)


class CommandContainer[ParentT](KremyBase):
    """What a group and a command class share: a name (`name = ...`, else the class's in lower case) and a parent."""
    __slots__ = ()

    def __init_subclass__(cls, *, name: str | None = None, **keywords: Never) -> None:
        if cls.__module__ != __name__:
            kind = next(base.__name__ for base in cls.__mro__ if base in (CommandGroup, Command))
            _refuse_keywords(cls, kind, keywords, "it takes name = ...")
        super().__init_subclass__()
        type.__setattr__(cls, _NAME, name)
        return

    @property
    def kremy(self) -> KremyContext[ParentT]:
        """
        kremy's run-time state: `self.kremy.root` is the app.

        Attributes:
            root: The root app instance.
        """
        return _context_of(self)


def _context_of(instance: object) -> Any:
    """
    The context kremy attached to an object it made.

    Raises:
        AttributeError: The object was made outside a run (by hand, in a test), so it has none.
    """
    context = vars(instance).get(_CONTEXT)
    if context is None:
        raise AttributeError(
            f"{type(instance).__name__}.kremy is set by kremy when a command runs, and this "
            f"{type(instance).__name__} was made outside one"
            )
    return context


class CommandGroup[ParentT](CommandContainer[ParentT]):
    """
    A group of commands under the app (`mycli deploy run`): its annotated attributes are its flags (typed after the
    command), its public methods its commands. Its parent is the app, typed by the generic:
    `class Deploy(CommandGroup[App])` gives `self.kremy.root: App`. Named after the class in lower case, or
    `name = ...` as a class keyword. A group has no `__call__`: nothing is both runnable and a group.
    """
    __slots__ = ()


class Command[ParentT](CommandContainer[ParentT]):
    """
    One command under the app, run by its `__call__` (`mycli build out --fast`), whose parameters are its arguments
    and flags, read as a function's; its doc is its class's docstring. It has no public attribute (no flags as
    attributes, a mixin's included) and no public method: its private ones are its own, for the steps of a longer job.
    Its parent is the app, typed by the generic: `class Build(Command[App])`. Named after the class in lower case, or
    `name = ...`.
    """
    __slots__ = ()


def is_command_class(cls: type) -> bool:
    """Whether a class is a `Command` class (whose flags are a command's own)."""
    return issubclass(cls, Command)


def class_name_keyword(cls: type) -> object:
    """
    The `name = ...` a group or command class gave itself, as given (`Main` checks it); `None` when it gave none (a
    subclass inherits none).
    """
    return vars(cls).get(_NAME)


def plugins_keyword(cls: type) -> object:
    """The `plugins = ...` an app gave itself or its base app, as given (`Main` checks it); `None` when none did."""
    return getattr(cls, _PLUGINS, None)


def own_doc(cls: type) -> str:
    """A class's own docstring, cleaned, or empty: never its base's, nor the one dataclass writes."""
    import inspect
    return inspect.cleandoc(vars(cls).get(_DOC) or "")


def attach(instance: object, root: object) -> None:
    """Give an object kremy made its run-time state: `self.kremy`, its `root` the app (the app itself for the app)."""
    object.__setattr__(instance, _CONTEXT, KremyContext(root))
    return


def declared_parent(cls: type) -> object | None:
    """
    The parent a group or command class names in its generic, as written: `App` for `CommandGroup[App]`, the text
    `"App"` (or a `ForwardRef`) for `CommandGroup["App"]`, resolved by `Main` when it builds (a class may be made
    before its app exists). `None` when it names none.
    """
    from types import get_original_bases
    from typing import get_args, get_origin

    for klass in cls.__mro__:
        for base in get_original_bases(klass):
            if get_origin(base) in (CommandGroup, Command) and get_args(base):
                return get_args(base)[0]
    return None
