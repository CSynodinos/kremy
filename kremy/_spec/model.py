"""
What a spec is made of: a command (`CommandSpec`), a group (`GroupSpec`), a class app (`AppSpec`), the classes along
a path (`LayerSpec`), a positional and a flag, a disabled plugin; the markers for no default and no annotation; and
`KremyDefinitionError`, what refuses an app.
"""
from typing import ClassVar, Final, Literal
from collections.abc import Callable
from dataclasses import dataclass, field


__all__ = [
    "AppSpec",
    "CommandSpec",
    "DEEPEST",
    "DisabledPlugin",
    "Entry",
    "every_command",
    "Flag",
    "FLAG_DOC",
    "FLAG_SHORT",
    "FlagKind",
    "GroupSpec",
    "KremyDefinitionError",
    "LayerSpec",
    "Node",
    "Positional",
    "REQUIRED",
    "UNANNOTATED",
    ]


class _Marker:
    """A value that stands for the absence of one, named in its `repr`."""
    __slots__ = ("_name",)
    def __init__(self, name: str) -> None:
        self._name = name
        return
    def __repr__(self) -> str:
        return self._name
    def __reduce__(self) -> str:
        """Copied or pickled with an app, it is still the module's own one: it is told by `is`."""
        return self._name


#* Where a flag's doc and short name are kept in its field's metadata (`flag()`).
FLAG_DOC: Final = "kremy.doc"
FLAG_SHORT: Final = "kremy.short"

#* No default: the positional or flag must be typed (a required flag is reported with the other value problems).
REQUIRED: Final = _Marker("REQUIRED")
#* No annotation: the text as typed, never checked or converted.
UNANNOTATED: Final = _Marker("UNANNOTATED")

#* The most command words a class app's command is reached by: `Main(..., depth = ...)` goes up to it.
DEEPEST: Final = 8

#* A switch (exactly `bool`: typed alone, sets True), a count (a switch typed up to three times: `-vvv`), a value (one word), a list (repeated, gathered in order), a dict
#* (repeated, one KEY=VALUE each, gathered in order).
type FlagKind = Literal["switch", "count", "value", "list", "dict"]


class KremyDefinitionError(Exception):
    """
    The app is written in a way kremy refuses: the developer's mistake, found by `Main` before anything runs.

    Its message names what is refused and how to write it instead. Exported from `kremy`, and named so in a traceback
    (`kremy.KremyDefinitionError`), so an app may catch it.

    Args:
        *message (object): The message, as any exception's.
        about (type | None): For a class app, the class the refusal is about, whose line the display points at;
            `None` for the app's function or class.
        at (tuple[str, int, str] | None): The app's line to point at instead, as (file, line, function): for a
            refusal met while a command runs (a `JsonOut` JSON can't write), or while the app's module is imported.
    """
    #* On the class too: an app's own subclass may set them there, or never call this __init__.
    about: type | None = None
    at: tuple[str, int, str] | None = None

    def __init__(
        self,
        *message: object,
        about: type | None = None,
        at: tuple[str, int, str] | None = None,
        ) -> None:
        super().__init__(*message)
        if about is not None:
            self.about = about
        if at is not None:
            self.at = at
        return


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
        passed_by_keyword (bool): Passed by name, not by place: a switch made of a plain parameter before it holds its
            place (`def f(name, loud: bool = False, times = 1)`).
        form (str): How it is typed by name (`--name`); empty when it is typed by place only.
        short (str): Its short name's letter (`n` for `-n`), or empty.
    """
    name: str
    annotation: object
    default: object
    variadic: bool = False
    doc: str = ""
    passed_by_keyword: bool = False
    form: str = ""
    short: str = ""


@dataclass(frozen = True, slots = True)
class Flag:
    """
    A flag: a keyword-only parameter of a command, or an attribute of the app or a group.

    Args:
        name (str): The Python name (`dry_run`).
        form (str): How it is typed (`--dry-run`, `-n`).
        annotation (object): Its annotation, or `UNANNOTATED`.
        kind (FlagKind): `switch`, `count` (a switch typed up to three times in one word, as `-vvv`), `value`, `list`
            or `dict`.
        default (object): Its default, or `REQUIRED`.
        declared_by (str): Who declares it, for the messages (`greet`, `Deploy.run`, `App`).
        doc (str): Its doc, or empty.
        layer_class (type | None): The class whose attribute it is (its value goes to that object); `None` for a
            parameter of the command.
        short (str): Its short name's letter (`v` for `-v`), or empty.
        hidden (bool): Typed and checked as any flag, but never listed or suggested (`hide_flags`).
    """
    name: str
    form: str
    annotation: object
    kind: FlagKind
    default: object
    declared_by: str
    doc: str = ""
    layer_class: type | None = None
    short: str = ""
    hidden: bool = False


#* What is typed after a command, by name or by place.
type Entry = Flag | Positional


@dataclass(frozen = True, slots = True)
class LayerSpec:
    """
    One class along a class app's path (the app, a group), with the flags that are its attributes.

    Args:
        cls (type): The class; kremy makes its object when a command under it runs.
        flags (tuple[Flag, ...]): Its flags, in the order declared.
        signature_stand_in (Callable[..., object]): A stand-in whose signature is the class's flags, keyword-only, with
            their defaults: what `validate_record` checks the values typed for the class against.
    """
    cls: type
    flags: tuple[Flag, ...]
    signature_stand_in: Callable[..., object]


@dataclass(frozen = True, slots = True)
class CommandSpec:
    """
    A command: the words that reach it, what it calls, its positionals, flags and docstring.

    Args:
        path (tuple[str, ...]): The words that reach it (`("deploy", "run")`); empty for a function app.
        target (Callable[..., object]): What is called with the values typed.
        positionals (tuple[Positional, ...]): In the order they are typed; a variadic one is last.
        flags (tuple[Flag, ...]): Its own flags, then for a class app those of each class along its path, the
            innermost first.
        doc (str): Its docstring, cleaned, or empty.
        layers (tuple[LayerSpec, ...]): For a class app, the classes along the path, the app first; the last one's
            object is `target`'s `self`. Empty for a function app.
        hidden (bool): Typed as any command, but never listed or suggested (`hide`).
        static (bool): A `staticmethod` of the app or a group: called without the object (the objects along its
            path are still made and entered).
    """
    path: tuple[str, ...]
    target: Callable[..., object]
    positionals: tuple[Positional, ...]
    flags: tuple[Flag, ...]
    doc: str = ""
    layers: tuple[LayerSpec, ...] = ()
    hidden: bool = False
    static: bool = False

    @property
    def own_flags(self) -> tuple[Flag, ...]:
        """Its own flags (its keyword-only parameters, and plain switches), never a class's along its path."""
        return tuple(flag for flag in self.flags if flag.layer_class is None)


@dataclass(frozen = True, slots = True)
class GroupSpec:
    """
    A group of a class app (`mycli deploy`): its flags and its commands. A line that stops here needs a command.

    Args:
        path (tuple[str, ...]): The words that reach it, as typed (`("deploy",)`, `("deploy", "canary")`).
        target (type): The group's class.
        flags (tuple[Flag, ...]): Its own flags, then those of each group above it, the innermost first, then the
            app's.
        children (dict[str, CommandSpec | GroupSpec]): Its commands and the groups in it, by name: its methods, then
            its `groups = [...]`, in the order declared.
        private_methods (frozenset[str]): Its private methods' names, refused by name when typed.
        doc (str): The class's own docstring, cleaned, or empty.
        layers (tuple[LayerSpec, ...]): The app's layer, each group's above it, then its own.
        hidden (bool): Typed as any group, but never listed or suggested, nor its commands (`hide`).
    """
    path: tuple[str, ...]
    target: type
    flags: tuple[Flag, ...]
    children: dict[str, "CommandSpec | GroupSpec"]
    private_methods: frozenset[str] = frozenset()
    doc: str = ""
    layers: tuple[LayerSpec, ...] = ()
    hidden: bool = False
    positionals: ClassVar[tuple[Positional, ...]] = ()      # a group takes none


@dataclass(frozen = True, slots = True)
class DisabledPlugin:
    """
    A plugin the app can't use: disabled whole, with why.

    Args:
        name (str): The entry point's name (`cache`).
        label (str): How a message names it (`plugin "cache" (mycli_cache 0.3.1)`).
        distribution (str): The distribution it comes from, or empty when unknown.
        reason (str): What is wrong with it, ending with the fix.
        word (str): The command word its class gives it (`name = ...`, else its class name), what the user would type;
            empty when its class was never reached (it failed to import, its name is refused or taken): `name` is then
            used.
        hidden (bool): Its class is marked `@hide`: typed as any other, listed only by `--help-all`.
    """
    name: str
    label: str
    distribution: str
    reason: str
    word: str = ""
    hidden: bool = False

    @property
    def typed(self) -> str:
        """The word that names it on the command line and in the help."""
        return self.word or self.name


@dataclass(frozen = True, slots = True)
class AppSpec:
    """
    A class app as `Main` put it together: its global flags, and every command and group under it, by name.

    Args:
        target (type): The app's class.
        flags (tuple[Flag, ...]): Its global flags.
        children (dict[str, CommandSpec | GroupSpec]): Its methods, then the groups it lists
            (`groups = [...]`), then the plugins, by name.
        private_methods (frozenset[str]): Its private methods' names.
        doc (str): The class's own docstring, cleaned, or empty.
        layers (tuple[LayerSpec, ...]): Its own layer.
        plugins (dict[str, str]): The distribution of each command or group that is a plugin, by name (its entry
            point's name when the distribution is unknown).
        plugin_versions (dict[str, str]): What `--version` prints on a plugin's path (`mycli-cache 0.4.1`), by its
            command's name; only for a plugin whose distribution has a version.
        disabled_plugins (tuple[DisabledPlugin, ...]): The plugins that were disabled, each with its reason.
    """
    target: type
    flags: tuple[Flag, ...]
    children: dict[str, CommandSpec | GroupSpec]
    private_methods: frozenset[str] = frozenset()
    doc: str = ""
    layers: tuple[LayerSpec, ...] = ()
    plugins: dict[str, str] = field(default_factory = dict[str, str])
    plugin_versions: dict[str, str] = field(default_factory = dict[str, str])
    disabled_plugins: tuple[DisabledPlugin, ...] = ()
    path: ClassVar[tuple[str, ...]] = ()                    # no word reaches the app
    positionals: ClassVar[tuple[Positional, ...]] = ()

    def node(self, path: tuple[str, ...]) -> "AppSpec | GroupSpec | CommandSpec":
        """What a path the scanner read reaches: the app for `()`, a group, or a command."""
        found: AppSpec | GroupSpec | CommandSpec = self
        for name in path:
            assert not isinstance(found, CommandSpec), "a path ends at a command"
            found = found.children[name]
        return found


#* Anything the command line can stop at: the app, a group, a command. Each has a path, flags and positionals.
type Node = CommandSpec | GroupSpec | AppSpec


def every_command(commands: dict[str, CommandSpec | GroupSpec]) -> list[CommandSpec]:
    """
    Every command of a class app, at any depth, in the order declared: the app's own methods, then each group's in
    its place.
    """
    found: list[CommandSpec] = []
    for node in commands.values():
        found.extend(every_command(node.children) if isinstance(node, GroupSpec) else (node,))
    return found
