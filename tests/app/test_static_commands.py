"""
A public `staticmethod` of the app or a group is a command, as a method is, called without the object: its parameters
are its inputs, its docstring its help. The objects along its path are still made, their flags checked and their
context managers entered. A `classmethod` is refused: a command runs on the objects kremy makes.
"""
import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag, hide, hide_flags
from kremy.plugins import PluginCommand
from kremy._app import Plugin, build_app_spec
from kremy.testing import Runner


made: list[str] = []


class Tools(CommandGroup):
    """Tools."""
    depth: int = flag(default = 1, doc = "How deep.")

    def __enter__(self) -> None:
        made.append("enter Tools")

    def __exit__(self, *exc: object) -> None:
        made.append("leave Tools")

    @staticmethod
    def ping(host: str = "local", /, *, loud: bool = False) -> str:
        """
        Ping a host.

        Args:
            host: Which one.
            loud: Say it twice.
        """
        return f"pong {host}" * (2 if loud else 1)

    @staticmethod
    async def later() -> str:
        """Answer later."""
        return "later"

    @hide
    @staticmethod
    def secret() -> str:
        return "secret"

    @staticmethod
    @hide
    def quiet() -> str:
        return "quiet"

    @hide_flags("trace")
    @staticmethod
    def trace(*, trace: bool = False) -> str:
        """Trace it."""
        return f"trace {trace}"


class App(BaseApp, groups = [Tools]):
    """The app."""

    @staticmethod
    def version() -> str:
        """Print the version."""
        return "1.0"


app = Runner(Main(App), program = "app")


def _out(argv: str) -> tuple[int, str, str]:
    result = app.invoke(argv)
    return result.exit_code, result.stdout, result.stderr


@pytest.mark.parametrize(("argv", "printed"), [
    ("version", "1.0\n"),                                   # on the app
    ("tools ping", "pong local\n"),                         # in a group
    ("tools ping web --loud --depth 3", "pong webpong web\n"),   # the group's flag typed too
    ("tools later", "later\n"),                             # async
    ("tools secret", "secret\n"),                           # hidden, @hide outside
    ("tools quiet", "quiet\n"),                             # hidden, @hide inside
    ("tools trace --trace", "trace True\n"),                # a hidden flag
    ])
def test_a_staticmethod_is_a_command(argv: str, printed: str) -> None:
    assert _out(argv) == (0, printed, "")


def test_the_group_is_made_and_entered_around_it() -> None:
    made.clear()
    assert _out("tools ping")[0] == 0
    assert made == ["enter Tools", "leave Tools"]


def test_the_group_s_flags_are_still_checked() -> None:
    assert _out("tools ping --depth many") == (2, "", "\n".join([
        'error: --depth: "many" is not an int',
        "usage: app tools ping [<host: text>] [--loud] [--depth <int>]",
        "see: app tools ping --help",
        "",
        ]))


def test_its_help_is_its_docstring_and_hidden_ones_are_left_out() -> None:
    assert _out("tools --help") == (0, "\n".join([
        "usage: app tools <command> [--depth <int>]",
        "",
        "Tools.",
        "",
        "Commands",
        "  ping     Ping a host.",
        "  later    Answer later.",
        "  trace    Trace it.",
        "",
        "Flags",
        "  --depth  int  How deep. (default: 1)",
        "",
        ]), "")
    assert _out("tools ping --help") == (0, "\n".join([
        "usage: app tools ping [<host: text>] [--loud] [--depth <int>]",
        "",
        "Ping a host.",
        "",
        "Arguments",
        "  <host>  text  Which one. (default: local)",
        "",
        "Flags",
        "  --loud    Say it twice.",
        "",
        "tools flags",
        "  --depth  int  How deep. (default: 1)",
        "",
        ]), "")


def _refused(make: object) -> str:
    assert callable(make)
    with pytest.raises(KremyDefinitionError) as caught:
        make()
    return str(caught.value)


def test_a_classmethod_is_refused() -> None:
    class Odd(CommandGroup):
        @classmethod
        def make(cls) -> None: ...

    class Host(BaseApp, groups = [Odd]):
        def go(self) -> None: ...

    assert _refused(lambda: Main(Host)) == (
        "Odd.make is a classmethod, and a command runs on the objects kremy makes, with their flags: "
        "def make(self, ...), a staticmethod, or private (_make)"
        )


def test_hide_above_a_classmethod_is_refused() -> None:
    assert _refused(lambda: hide(classmethod(lambda cls: None))) == (     # pyright: ignore[reportArgumentType]
        "@hide is above a classmethod, which is no command: a command is a method, def name(self, ...), or a "
        "staticmethod"
        )


def test_a_private_staticmethod_hidden_is_refused() -> None:
    class Odd(CommandGroup):
        def go(self) -> None: ...

        @hide
        @staticmethod
        def _inner() -> None: ...

    class Host(BaseApp, groups = [Odd]):
        pass

    assert _refused(lambda: Main(Host)) == (
        "Odd._inner is private (it starts with _), so it is not on the command line, and hiding it says nothing: "
        "remove @hide or @hide_flags"
        )


def test_a_plugin_command_s_public_staticmethod_is_refused() -> None:
    class Odd(PluginCommand):
        def __call__(self) -> None: ...

        @staticmethod
        def helper() -> None: ...

    class Host(BaseApp):
        def go(self) -> None: ...

    spec = build_app_spec(Host, plugins = [Plugin(name = "odd", distribution = "odd", loaded = Odd)])
    assert [plugin.reason for plugin in spec.disabled_plugins] == [
        "Odd.helper is a public method, and a PluginCommand is one command, its __call__. Make it private (_helper), "
        "or make Odd a PluginGroup",
        ]


def test_a_flag_of_a_mixin_that_is_no_dataclass_is_refused_for_a_group() -> None:
    class Retries:
        retries: int = flag(default = 0)

    class Odd(Retries, CommandGroup):
        def go(self) -> None: ...

    class Host(BaseApp, groups = [Odd]):
        pass

    assert _refused(lambda: Main(Host)) == (
        "Odd.retries is a flag of Retries, a mixin that isn't a dataclass, so Odd can't take its flags. "
        "Write @flags above class Retries"
        )


def test_an_attribute_without_an_annotation_is_refused_for_a_group() -> None:
    class Odd(CommandGroup):
        depth = 3

        def go(self) -> None: ...

    class Host(BaseApp, groups = [Odd]):
        pass

    assert _refused(lambda: Main(Host)) == (
        "Odd.depth has no annotation, and a flag must say its type: depth: int = 3 (or _depth, if it is no flag)"
        )
