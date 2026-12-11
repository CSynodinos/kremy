"""
The building blocks of a class app: `flag()`, `BaseApp`, `CommandGroup[RootT, ParentT]` and `Command[RootT, ParentT]`.

A class derived from one of them is a standard dataclass (the app's and a group's annotated attributes are their
flags, all keyword-only; a `Command` takes its inputs in `__call__`), on an `enforced.Enforced` base, so that what Python hands it (built directly, assigned in a command) is checked as
well. The command line is not read here: `Main` describes the classes (`_app`), and the binder checks what was
typed. `Enforced`'s options are fixed once on kremy's base and are not kremy's API: a class keyword of enforced's on
an app is refused.

At run time kremy hands each object it makes one thing, under the one name it reserves: `self.kremy`, whose `root`
is the app (for the app itself as for a group or a command class) and whose `parent` is the group above.

Where a group or a command class goes is said by `Main`'s list (the top level) and each group's `commands = [...]`; the
generic (`CommandGroup[Shop, Deploy]`) is optional and only types `self.kremy` (the build refuses one that disagrees).
"""
from ._spec import FLAG_DOC, FLAG_SHORT, KremyDefinitionError
from ._main_flags.verbosity import verbosity_level
from collections.abc import Callable, Sequence
from dataclasses import MISSING, dataclass, field
from typing import Any, Final, Generic, Never, Self, cast, dataclass_transform, overload
from enforced import Enforced, dataclass as enforced_dataclass, validate
import sys

if sys.version_info >= (3, 13):
    from typing import TypeVar
else:
    from typing_extensions import TypeVar               # a TypeVar's default: in typing from 3.13


__all__ = [
    "AppParent",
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
_COMMANDS: Final = "__kremy_commands__"

#* The app a class is under, and the group directly above it (None: directly under the app). Without a generic the
#* root is Any; a class that names only the app (`CommandGroup[Shop]`) is directly under it.
RootT = TypeVar("RootT", default = Any)
ParentT = TypeVar("ParentT", default = None)
#* The parent left free in an app's templates (`ShopGroup = CommandGroup[Shop, AppParent]`): `class Deploy(ShopGroup)`
#* is directly under the app, `class Canary(ShopGroup[Deploy])` under Deploy.
AppParent = TypeVar("AppParent", default = None)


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
            refusal = KremyDefinitionError(
                f"flag declares one flag; a class of flags is written @flags: @flags above class {target.__name__}"
                )
            refusal.about = target
            _show_when_uncaught(refusal)
            raise refusal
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
    try:
        _refuse_flags_class(cls)
        own_doc = vars(cls).get("__doc__")
        enforced_dataclass(kw_only = True, deep = True)(cls)    # as the app's classes: items checked too
        type.__setattr__(cls, _DOC, own_doc)            # its docstring, before dataclass wrote one of its own
        from ._app import check_flags_class             # the class app's builder: loaded only by one who writes flags

        check_flags_class(cls)
    except KremyDefinitionError as refusal:
        _show_when_uncaught(refusal)
        raise
    type.__setattr__(cls, _FLAGS, True)
    return cls


def _show_when_uncaught(refusal: KremyDefinitionError) -> None:
    """
    A refusal raised as a module is imported shows as `run` shows one, if nothing catches it. Its place is read now: once
    the module has failed, Python no longer tells where its classes are.
    """
    import inspect
    from ._errors.renderer import show_uncaught_refusals

    about = refusal.about
    if about is not None and refusal.at is None:
        try:
            file, line = inspect.getsourcefile(about), inspect.getsourcelines(about)[1]
        except (OSError, TypeError):
            file, line = None, 0
        if file is not None:
            refusal.at = (file, line, about.__qualname__)
    show_uncaught_refusals()
    return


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


class KremyContext(Generic[RootT, ParentT]):
    """
    What kremy hands every object it makes at run time, as `self.kremy` (the one name kremy reserves, so an app keeps
    every other name for its own API).

    Args:
        root (RootT): The app: for a group or a command class, typed by its generic (`CommandGroup[App]`); for the
            app, itself.
        parent (ParentT): The group directly above (`CommandGroup[App, Deploy]`), or `None` directly under the app,
            and for the app.
        owner (object): The object this context belongs to (`find` starts from it).
    """
    __slots__ = ("_owner", "_parent", "_root")

    def __init__(self, root: RootT, parent: ParentT, owner: object) -> None:
        self._root: RootT = root
        self._parent: ParentT = parent
        self._owner = owner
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
    def parent(self) -> ParentT:
        """
        The group directly above: `self.kremy.parent.region` in `deploy canary start`; `None` for a class directly
        under the app. An ancestor further up is the parent's parent (`self.kremy.parent.kremy.parent`).

        Attributes:
            parent (ParentT): The parent group's instance, or `None`.
        """
        return self._parent

    @property
    def verbose(self) -> int:
        """
        How verbose the run is: 0 (not asked for, or the app has no verbosity) to 3 (`-vvv`).

        Attributes:
            verbose: The level.
        """
        return verbosity_level()

    def find[T](self, kind: type[T]) -> T:
        """
        Find the nearest object in the tree that fits the type exactly.

        Args:
            kind (type[T]): The class of the group, or of the app, to find.

        Returns:
            T: The object above.

        Example:
            ```python
            class App(BaseApp):
                ...
            
            class Subsystem(CommandGroup[Deploy]):
            
            class Deploy(CommandGroup[App], commands = [Subsystem]):
                ...
            
            ```

        Raises:
            KremyDefinitionError: Nothing above is of that class; its message names what is.
        """
        owner = self._owner
        if type(owner) is kind:
            import warnings

            name = kind.__name__
            warnings.warn(
                f"{name} asked for a {name} above it, and that is itself: self.kremy.find({name}) returns it. Remove "
                f"the call, or ask for the group above {name}",
                stacklevel = 2,
                )
            return cast(T, owner)
        above: list[object] = []
        node = self._parent
        while node is not None:
            above.append(node)
            node = vars(node)[_CONTEXT].parent
        if owner is not self._root:
            above.append(self._root)
        for node in above:
            if type(node) is kind:
                return cast(T, node)
        import inspect

        wanted, asking = kind.__name__, type(owner).__name__
        if not above:
            found = f"the app has nothing above it: ask from a group or a command under a {wanted}"
        else:
            names = ", then ".join(type(node).__name__ for node in above)
            found = f"what is above it is {names} (the app last): ask for one of those, or put {asking} under a {wanted}"
        refusal = KremyDefinitionError(f"{asking} asked for a {wanted} above it, and {found}")
        here = inspect.currentframe()
        caller = None if here is None else here.f_back          # the app's line that asked
        if caller is not None:
            refusal.at = (caller.f_code.co_filename, caller.f_lineno, caller.f_code.co_name)

        raise refusal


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
    def kremy(self) -> KremyContext[Self, None]:
        """kremy's run-time state: `self.kremy.root` is the app itself, and it has no parent."""
        return _context_of(self)


class CommandContainer(KremyBase, Generic[RootT, ParentT]):
    """
    What a group and a command class share: a name (`name = ...`, else the class's in lower case), the groups and
    command classes under it (`commands = [...]`, a group's only), and `self.kremy`.
    """
    __slots__ = ()

    def __init_subclass__(
        cls,
        *,
        name: str | None = None,
        commands: "Sequence[Nested] | None" = None,
        **keywords: Never,
        ) -> None:
        if cls.__module__ != __name__:
            kind = next(base.__name__ for base in cls.__mro__ if base in (CommandGroup, Command))
            if kind == "Command" and commands is not None:
                raise KremyDefinitionError(
                    f"{cls.__name__} is a Command, which is one command and holds no other: remove commands = [...], "
                    f"or make {cls.__name__} a CommandGroup"
                    )
            takes = "it takes name = ... and commands = [...]" if kind == "CommandGroup" else "it takes name = ..."
            _refuse_keywords(cls, kind, keywords, takes)
        super().__init_subclass__()
        type.__setattr__(cls, _NAME, name)
        if commands is not None:
            #* Inherited, as a method is: a subclass of a group holds what the group holds, unless it lists its own.
            type.__setattr__(cls, _COMMANDS, commands)  # what it holds is checked by Main
        return

    @property
    def kremy(self) -> KremyContext[RootT, ParentT]:
        """
        kremy's run-time state: `self.kremy.root` is the app, `self.kremy.parent` the group directly above.

        Attributes:
            root: The root app instance.
            parent: The parent group's instance, or `None` directly under the app.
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


class CommandGroup(CommandContainer[RootT, ParentT]):
    """
    A group of commands (`mycli deploy run`): its annotated attributes are its flags (typed after the command), its
    public methods its commands, and the groups and command classes it lists its nested ones:
    `class Deploy(CommandGroup, commands = [Canary])` gives `mycli deploy canary ...`. The generic types
    `self.kremy`: `CommandGroup[App]` (directly under the app) gives `self.kremy.root: App`, `CommandGroup[App, Deploy]`
    (under Deploy) `self.kremy.parent: Deploy` too. Named after the class in lower case, or `name = ...` as a class
    keyword. A group has no `__call__`: nothing is both runnable and a group.
    """
    __slots__ = ()


class Command(CommandContainer[RootT, ParentT]):
    """
    One command, run by its `__call__` (`mycli build out --fast`), whose parameters are its arguments and flags, read
    as a function's; its doc is its class's docstring. It has no public attribute (no flags as attributes, a mixin's
    included) and no public method: its private ones are its own, for the steps of a longer job. It holds no other
    command (no `commands = [...]`). The generic types `self.kremy`, as a group's: `class Build(Command[App])`. Named
    after the class in lower case, or `name = ...`.
    """
    __slots__ = ()

    def __init_subclass__(cls, *, name: str | None = None, **keywords: Never) -> None:
        #* No commands = [...] for an editor; given anyway, the base refuses it.
        super().__init_subclass__(name = name, **keywords)
        return


#* What a group's `commands = [...]` holds, as `Main`'s list does: a group or command class, or a function with no
#* arguments that returns one (called once, when `Main` builds: so a class defined further down can be listed).
type Nested = type[CommandContainer[Any, Any]] | Callable[[], type[CommandContainer[Any, Any]]]


def is_command_class(cls: type) -> bool:
    """Whether a class is a `Command` class (whose flags are a command's own)."""
    return issubclass(cls, Command)


def class_name_keyword(cls: type) -> object:
    """
    The `name = ...` a group or command class gave itself, as given (`Main` checks it); `None` when it gave none (a
    subclass inherits none).
    """
    return vars(cls).get(_NAME)


def commands_keyword(cls: type) -> object:
    """
    The `commands = [...]` a group gave itself or its base group, as given (`Main` checks it); `None` when none did.
    """
    return getattr(cls, _COMMANDS, None)


def plugins_keyword(cls: type) -> object:
    """The `plugins = ...` an app gave itself or its base app, as given (`Main` checks it); `None` when none did."""
    return getattr(cls, _PLUGINS, None)


def own_doc(cls: type) -> str:
    """A class's own docstring, cleaned, or empty: never its base's, nor the one dataclass writes."""
    import inspect
    return inspect.cleandoc(vars(cls).get(_DOC) or "")


def attach(instance: object, root: object, parent: object = None) -> None:
    """
    Give an object kremy made its run-time state: `self.kremy`, its `root` the app (the app itself for the app), its
    `parent` the group above (`None` directly under the app, and for the app).
    """
    object.__setattr__(instance, _CONTEXT, KremyContext(root, parent, instance))
    return


def declared_generic(cls: type) -> tuple[object, object] | None:
    """
    What a group's or command class's generic says, as written: `(App, None)` for `CommandGroup[App]` (directly under
    the app), `(App, Deploy)` for `CommandGroup[App, Deploy]`, the text `"App"` (or a `ForwardRef`) for a name written
    as text, resolved by `Main`. Read through templates: `ShopGroup = CommandGroup[Shop, AppParent]` gives
    `(Shop, None)` for `class Deploy(ShopGroup)` and `(Shop, Deploy)` for `class Canary(ShopGroup[Deploy])`, and a
    class template's own parameter as the subclass gave it. A parameter left free is its default (`Any` for the root,
    `None` for the parent). `None` when the class has no generic at all (`class Deploy(CommandGroup)`).
    """
    from types import get_original_bases
    from typing import TypeVar as AnyTypeVar, get_args, get_origin          # typing's: typing_extensions' make one too

    def default_of(argument: object) -> object:
        default = getattr(argument, "__default__", None)
        return None if default is None or "NoDefault" in repr(default) else default

    def walk(klass: type, given: dict[object, object]) -> tuple[object, ...] | None:
        for base in get_original_bases(klass):
            origin = get_origin(base) or base
            arguments = tuple(given.get(argument, argument) for argument in get_args(base))
            if origin in (CommandGroup, Command):
                return arguments
            if isinstance(origin, type) and CommandContainer in origin.__mro__:
                parameters: tuple[object, ...] = getattr(origin, "__parameters__", ())
                bound = dict(zip(parameters, arguments))
                found = walk(origin, bound)
                if found is not None:
                    return found
        return None

    arguments = walk(cls, {})
    if not arguments or all(argument in (RootT, ParentT) for argument in arguments):
        return None                                     # no generic: the class says nothing of where it goes
    root, parent = (*arguments, None)[:2]
    root, parent = (
        default_of(argument) if isinstance(argument, AnyTypeVar) else argument for argument in (root, parent)
        )
    return (None if root is Any else root), parent
