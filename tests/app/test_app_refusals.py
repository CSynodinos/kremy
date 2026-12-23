"""
What a class can say that no command line could honour, or that would fail only when a command runs: refused when `Main`
builds, whatever names the mistake (`flag()` in the wrong place, an `InitVar`, a name used twice, a decorated method, an
annotation that is no type, a class no object can be made of).
"""
import functools
from abc import ABC, abstractmethod
from dataclasses import InitVar, field
from typing import Annotated, ClassVar, Protocol

import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag, flags
from kremy.plugins import PluginCommand
from kremy.testing import Runner
from kremy._app import Plugin, build_app_spec
from enforced.data_types import SecretStr
from cases.app_cases import app_with, refused
from helpers import refusal


class Base(BaseApp):
    def go(self) -> str:
        return "went"


type Counted = Annotated[int, flag(short = "c")]


class MarkedInt(Base):
    count: Annotated[int, flag(short = "c")] = 1


class MarkedSwitch(Base):
    loud: Annotated[bool, flag(short = "l")] = False


class MarkedRequired(Base):
    name: Annotated[str, flag()]


class MarkedByAlias(Base):
    count: Counted = 1


class MarkedList(Base):
    tags: Annotated[list[str], flag(short = "t")] = flag(default_factory = list)


class MarkedSecret(Base):
    token: Annotated[SecretStr, flag(short = "t")] = "hunter2"        # type: ignore[assignment]


_MARKED = "{} has its flag() in its annotation, which is how a signature writes one. On a class it is the value: {}"


@pytest.mark.parametrize(("app", "message"), [
    (MarkedInt, _MARKED.format("MarkedInt.count", 'count: int = flag(default = 1, short = "c")')),
    (MarkedSwitch, _MARKED.format("MarkedSwitch.loud", 'loud: bool = flag(default = False, short = "l")')),
    (MarkedRequired, _MARKED.format("MarkedRequired.name", "name: str = flag()")),
    (MarkedByAlias, _MARKED.format("MarkedByAlias.count", 'count: ... = flag(default = 1, short = "c")')),
    (MarkedList, _MARKED.format("MarkedList.tags", 'tags: list[str] = flag(default_factory = ..., short = "t")')),
    (MarkedSecret, _MARKED.format("MarkedSecret.token", 'token: SecretStr = flag(default = ..., short = "t")')),
    ])
def test_a_marker_in_a_class_s_annotation(app: type, message: str) -> None:
    assert refused(app) == message


def test_a_marker_in_a_signature_is_read_through_an_alias() -> None:
    def tally(*, count: Counted = 1) -> str:
        return str(count)

    assert Runner(Main(tally)).invoke("-c 4").stdout == "4\n"


def _inside(*, n: Annotated[int, flag(short = "n")] | None = None) -> None: ...
def _default(*, n = flag(default = 3)) -> None: ...                                     # type: ignore[no-untyped-def]
def _default_short(*, n: int = flag(default = 3, short = "n", doc = "How many.")) -> None: ...
def _default_none(*, n: str = flag()) -> None: ...
def _default_secret(*, t: SecretStr = flag(default = "hunter2")) -> None: ...           # type: ignore[assignment]
def _twice(*, n: Annotated[int, flag(short = "n"), flag(doc = "How many.")] = 1) -> None: ...
def _factory(*, n: Annotated[list[str], flag(default_factory = list)]) -> None: ...


_AS_DEFAULT = (
    "{}: {} = flag(...) is how a class writes a flag, and in a signature the default is the parameter's own. Write {}"
    )


@pytest.mark.parametrize(("function", "message"), [
    (_inside, "_inside: n's flag() is inside its type, where it marks a part of it. Put it around the whole: "
     'n: Annotated[..., flag(short = "n")]'),
    (_default, _AS_DEFAULT.format("_default", "n", "n: int = 3")),
    (_default_short, _AS_DEFAULT.format("_default_short", "n", 'n: Annotated[int, flag(short = "n")] = 3')
     + "; its doc goes in the docstring's Args:"),
    (_default_none, _AS_DEFAULT.format("_default_none", "n", "n: str")),
    (_default_secret, _AS_DEFAULT.format("_default_secret", "t", "t: SecretStr = ...")),
    (_twice, "_twice: n has two flag() markers. Keep one"),
    ])
def test_a_marker_in_the_wrong_place_of_a_signature(function: object, message: str) -> None:
    assert refusal(lambda: Main(function)) == message  # type: ignore[arg-type]


def test_a_marker_s_default_factory_in_a_signature() -> None:
    assert refusal(lambda: Main(_factory)) == (
        "_factory: n's flag() takes no default in a signature: the parameter's own is it (n: ... = <default>)"
        )


class KeptOut(Base):
    num: int = field(init = False, default = 3)


class OnlyInit(Base):
    token: InitVar[str]


class PrivateKeptOut(Base):
    _started: str = field(init = False)

    def __post_init__(self) -> None:
        self._started = "now"

    def when(self) -> str:
        return self._started


def test_what_a_dataclass_keeps_apart() -> None:
    assert refused(KeptOut) == (
        "KeptOut.num has init = False, so no value typed could reach it. Make it private (_num) if it is the app's own "
        "state, or write it without init to make it a flag"
        )
    assert refused(OnlyInit) == (
        "OnlyInit.token is an InitVar, which is no attribute of the object, and a flag is one. Write token: str, and "
        "read self.token in __post_init__"
        )
    assert Runner(Main(PrivateKeptOut)).invoke("when").stdout == "now\n"


class FlagFirst(Base):
    x: int = 1


class MethodAfter(FlagFirst):
    def x(self) -> None: ...                                                            # type: ignore[override]


class PropertyAfter(FlagFirst):
    @property
    def x(self) -> int:                                                                 # type: ignore[override]
        return 1


class MethodFirst(Base):
    def status(self) -> None: ...


class FlagAfter(MethodFirst):
    status: str = "s"                                                                   # type: ignore[assignment]


def test_a_name_that_is_a_flag_in_one_class_and_a_method_in_another() -> None:
    assert refused(MethodAfter) == "MethodAfter.x is both a flag and a method. Rename one of them"
    assert refused(PropertyAfter) == "PropertyAfter.x is both a flag and a property. Rename one of them"
    assert refused(FlagAfter) == "FlagAfter.status is both a flag and a method. Rename one of them"


class HasRegion(ABC):
    @property
    @abstractmethod
    def region(self) -> str: ...

    def shout(self) -> str:
        return self.region.upper()


class HasPlace:
    @property
    def region(self) -> str:
        return "nowhere"


class AbstractMet(HasRegion, Base):
    region: str = "eu"                                                                  # type: ignore[assignment]


class PropertyOverridden(Base, HasPlace):
    region: str = "eu"                                                                  # type: ignore[assignment]

    def shout(self) -> str:
        return self.region.upper()


class AbstractRequired(HasRegion, Base):
    region: str                                                                         # type: ignore[assignment]


class OverriddenByFactory(Base, HasPlace):
    region: list[str] = flag(default_factory = list)                                    # type: ignore[assignment]


@pytest.mark.parametrize("app", [AbstractMet, PropertyOverridden])
def test_a_flag_s_default_overrides_a_base_s_property(app: type[BaseApp]) -> None:
    runner = Runner(Main(app))
    assert (runner.invoke("shout").stdout, runner.invoke("shout --region us").stdout) == ("EU\n", "US\n")


def test_a_flag_that_can_t_override_a_property() -> None:
    assert refused(AbstractRequired) == (
        "AbstractRequired.region is abstract in one of its bases, and a flag stands for it only with a default: "
        "region: ... = <default>"
        )
    assert refused(OverriddenByFactory) == (
        "OverriddenByFactory.region is both a flag and a property. Rename one of them"
        )


class Verbose(Protocol):
    level: int

    @property
    def verbose(self) -> bool: ...


class Needing(Verbose, Base):
    verbose: bool = False                                                               # type: ignore[assignment]
    level: int = 1


def test_a_protocol_says_what_is_needed_and_clashes_with_nothing() -> None:
    assert [flag.name for flag in build_app_spec(Needing).flags] == ["verbose", "level"]


class Bare:
    retries: int


class Valued:
    retries: int = 3


class NoType:
    retries = flag(default = 0)


class Quiet:
    limit: ClassVar[int] = 3
    _state: int
    region: str


class TakesBare(Bare, Base): ...
class TakesValued(Valued, Base): ...
class TakesNoType(NoType, Base): ...


class TakesQuiet(Quiet, Base):
    region: str = "eu"                              # the mixin says it needs one, and here it is


class NotAFlag(Bare, Base):
    retries: ClassVar[int]  # pyright: ignore[reportIncompatibleVariableOverride]

    def __post_init__(self) -> None:
        type(self).retries = 5

    def tries(self) -> int:
        return self.retries


def test_a_mixin_s_attribute_the_app_says_is_no_flag() -> None:
    assert build_app_spec(NotAFlag).flags == ()
    assert Runner(Main(NotAFlag)).invoke("tries").stdout == "5\n"


@pytest.mark.parametrize(("app", "about", "message"), [
    (TakesBare, Bare, "TakesBare.retries is a flag of Bare, a mixin that isn't a dataclass, so TakesBare can't take its "
     "flags. Write @flags above class Bare. If it is no flag, name it _retries, or write retries: ClassVar[...] in "
     "TakesBare"),
    (TakesValued, Valued, "TakesValued.retries is a flag of Valued, a mixin that isn't a dataclass, so TakesValued "
     "can't take its flags. Write @flags above class Valued. If it is no flag, name it _retries, or write retries: "
     "ClassVar[...] in TakesValued"),
    (TakesNoType, NoType, "NoType.retries has no annotation, and a flag must say its type: retries: ... = flag(...), "
     "with @flags above class NoType"),
    ])
def test_an_attribute_of_a_plain_mixin(app: type, about: type, message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        build_app_spec(app)
    assert (str(caught.value), caught.value.about) == (message, about)


def test_a_plain_mixin_s_class_variable_private_state_and_needs_are_welcome() -> None:
    assert [flag.name for flag in build_app_spec(TakesQuiet).flags] == ["region"]


def _plugin_reason(loaded: object) -> str:
    spec = build_app_spec(Base, plugins = [Plugin(name = "x", distribution = "", loaded = loaded)])
    return spec.disabled_plugins[0].reason


def test_an_attribute_of_a_plugin_command_s_plain_mixin() -> None:
    class Notify(Bare, PluginCommand):
        def __call__(self) -> None: ...

    assert _plugin_reason(Notify) == (
        "Notify.retries is a flag of Bare, and a PluginCommand takes no flags as attributes: its inputs are __call__'s "
        "parameters (def __call__(self, ..., *, retries: int)). Or make Notify a PluginGroup, which takes them"
        )


class Cached(Base):
    @functools.cache
    def x(self) -> None: ...


class CachedProperty(Base):
    @functools.cached_property
    def x(self) -> int:
        return 1


class Partial(Base):
    x = functools.partialmethod(Base.go)


class Handle(Base):
    x = object()


class CachedHelper(Base):
    @functools.cache
    def _x(self) -> None: ...


@pytest.mark.parametrize(("app", "kind"), [
    (Cached, "_lru_cache_wrapper"), (CachedProperty, "cached_property"), (Partial, "partialmethod"),
    ])
def test_a_decorated_method_that_is_no_function(app: type, kind: str) -> None:
    assert refused(app) == (
        f"{app.__name__}.x is no plain method, but an object of type {kind}, and a command is one: def x(self, ...). "
        "Make this one private (_x), and call it from there"
        )


def test_a_decorated_method_of_a_plugin_command() -> None:
    class Notify(PluginCommand):
        @functools.cache
        def x(self) -> None: ...

        def __call__(self) -> None: ...

    assert _plugin_reason(Notify) == (
        "Notify.x is no plain method, but an object of type _lru_cache_wrapper, and a PluginCommand is one command, its "
        "__call__. Make it private (_x)"
        )


def test_no_message_shows_an_object_s_address() -> None:
    assert refused(Handle) == (
        "Handle.x has no annotation, and a flag must say its type: x: object = ... (or _x, if it is no flag)"
        )
    assert list(build_app_spec(CachedHelper).children) == ["go"]


class NoType1(Base):
    xs: "list[str"                                                                      # type: ignore[syntax]


class NoType2(Base):
    xs: "int.foo"                                                                       # type: ignore[name-defined]


class NoType3(Base):
    def y(self, a: "int.foo") -> None: ...                                              # type: ignore[name-defined]


def test_an_annotation_that_is_no_type() -> None:
    message = refused(NoType1)                      # what Python says of the text differs between its versions
    assert message.startswith("NoType1: an annotation can't be read: SyntaxError: ")
    assert message.endswith(". Write a type there")
    foo = "AttributeError: type object 'int' has no attribute 'foo'. Write a type there"
    assert refused(NoType2) == f"NoType2: an annotation can't be read: {foo}"
    assert refused(NoType3) == f"NoType3.y: an annotation can't be read: {foo}"


def test_a_flags_class_whose_annotation_is_no_type() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        @flags
        class Odd:
            x: "int.foo" = 1                                                            # type: ignore[name-defined]
    assert str(caught.value) == (
        "Odd: an annotation can't be read: AttributeError: type object 'int' has no attribute 'foo'. Write a type there"
        )


def test_kremy_as_a_flag_with_no_default() -> None:
    class Taken(Base):
        kremy: object                                                                   # type: ignore[assignment]

    assert refused(Taken) == "Taken.kremy: kremy is the library's (self.kremy.root is the app); rename it"


class Stopper(ABC):
    @abstractmethod
    def stop(self) -> None: ...


class Pauser(Stopper):
    @abstractmethod
    def pause(self) -> None: ...

    @abstractmethod
    def rest(self) -> None: ...


def test_a_class_no_object_can_be_made_of() -> None:
    class Halt(Stopper, CommandGroup):
        def go(self) -> None: ...

    class Wait(Pauser, CommandGroup):
        def go(self) -> None: ...

    class Tight(CommandGroup):
        __slots__ = ()

        def go(self) -> None: ...

    assert refused(Base, [Halt]) == (
        "Halt leaves stop abstract, so no Halt can be made. Write def stop(self, ...) in Halt"
        )
    assert refused(Base, [Wait]) == (
        "Wait leaves pause, rest and stop abstract, so no Wait can be made. Write def pause(self, ...) in Wait"
        )
    assert refused(Base, [Tight]) == (
        "Tight has __slots__, which leave no room for what kremy keeps on it (self.kremy). Remove __slots__"
        )


def test_flags_above_a_plugin_command() -> None:
    class Notify(PluginCommand):
        def __call__(self) -> None: ...

    assert refusal(lambda: flags(Notify)) == (
        "Notify is a kremy class, and @flags is for the plain class whose flags it mixes in: remove @flags"
        )


def test_a_default_factory_that_raises() -> None:
    class Env(Base):
        user: str = flag(default_factory = lambda: {}["USER"])

    message = (
        "Env: the default_factory of user raised KeyError: 'USER'. Main calls it, for the help and the check, before any "
        "command runs: return a value whatever is missing"
        )
    assert refused(Env) == message
    assert refused(app_with(Env, [])) == message


def test_a_plugin_s_factory_that_ends_the_program_disables_the_plugin() -> None:
    def make() -> type:
        raise SystemExit("needs X")

    assert _plugin_reason(make).endswith("make() raised SystemExit: needs X")


def test_a_base_that_keeps_kremy_from_reading_a_class_is_named() -> None:
    #* Without this the class is no dataclass: a traceback, or its own flags taken for a mixin's.
    class Quiet:
        def __init_subclass__(cls, **keywords: object) -> None: ...

    class Deploy(CommandGroup):
        region: str = "eu"

        def run(self) -> None: ...

    class Canary(Quiet, Deploy):
        share: int = 1

    class Status(Quiet, CommandGroup):
        def show(self) -> None: ...

    class App(Quiet, BaseApp):
        def ping(self) -> None: ...

    for app, name in ((app_with(BaseApp, [Canary]), "Canary"), (app_with(BaseApp, [Status]), "Status"), (App, "App")):
        assert refusal(lambda: Main(app)) == (
            f"{name} was never set up by kremy: the __init_subclass__ of Quiet doesn't call "
            "super().__init_subclass__(**keywords). Call it there"
            )
