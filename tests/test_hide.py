"""
`hide` and `hide_flags`: typed and checked as any other, and absent from everything kremy shows or offers (the help, the
usage lines, the lists in a message, a "did you mean"). The decorators and the app's build refuse what makes no sense.
"""
import pytest

from kremy import BaseApp, Command, CommandGroup, KremyDefinitionError, Main, flag, flags, hide, hide_flags
from kremy._app import Plugin, build_app_spec
from kremy._help import get_help_display
from kremy.testing import Runner


@hide_flags("trace")
class App(BaseApp):
    """The app."""
    verbose: bool = flag(default = False, doc = "Print every step.")
    trace: bool = flag(default = False, doc = "Trace every call.")

    def status(self) -> str:
        """Show the status."""
        return f"status trace={self.trace}"

    @hide
    def secret(self) -> str:
        """A command nobody is told of."""
        return "secret"


class Deploy(CommandGroup[App]):
    """Put a release on the servers."""
    region: str = flag(default = "eu", doc = "Where to deploy.")

    @hide_flags("dump", "retries")
    def run(self, tag: str, /, *, dump: bool = False, fast: bool = False, retries: int = 0) -> str:
        """Deploy the release."""
        return f"run {tag} dump={dump} fast={fast} retries={retries}"

    @hide
    def reset(self) -> str:
        """Start again."""
        return "reset"


@hide
class Debug(CommandGroup[App]):
    """Look inside."""
    depth: int = flag(default = 1, doc = "How deep.")

    @hide_flags("raw")
    def probe(self, *, raw: bool = False) -> str:
        """Probe."""
        return f"probe {self.depth} raw={raw}"


@hide
class Zap(Command[App]):
    """Do it at once."""

    def __call__(self, *, force: bool = False) -> str:
        return f"zap {force}"


cli = Runner(Main(App, [Deploy, Debug, Zap]), program = "app")


def _out(argv: str) -> tuple[int, str, str]:
    result = cli.invoke(argv)
    return result.exit_code, result.stdout, result.stderr


# ── typed and checked as any other ───────────────────────────────────────────────────────────

@pytest.mark.parametrize(("argv", "printed"), [
    ("secret", "secret\n"),                             # a hidden command of the app
    ("deploy reset", "reset\n"),                        # a hidden command of a group
    ("debug probe", "probe 1 raw=False\n"),             # a hidden group
    ("debug probe --depth 3 --raw", "probe 3 raw=True\n"),  # its flag, and a hidden flag of its command
    ("zap --force", "zap True\n"),                      # a hidden Command class
    ("--trace status", "status trace=True\n"),          # a hidden flag of the app, before the path
    ("status --trace", "status trace=True\n"),          # and after the command
    ("deploy run v1 --dump", "run v1 dump=True fast=False retries=0\n"),      # a hidden flag of a method
    ("deploy run v1 --retries 2", "run v1 dump=False fast=False retries=2\n"),
    ("deploy run v1 --fast", "run v1 dump=False fast=True retries=0\n"),
    ])
def test_a_hidden_thing_is_typed_as_any_other(argv: str, printed: str) -> None:
    assert _out(argv) == (0, printed, "")


def test_a_hidden_flag_s_value_is_checked_and_the_mistake_names_it() -> None:
    assert _out("deploy run v1 --retries many") == (2, "", "\n".join([
        'error: --retries: "many" is not an int',
        "usage: app deploy run <tag: text> [--fast] [--region <text>] [--verbose]",
        "see: app deploy run --help",
        "",
        ]))
    assert _out("deploy run v1 --retries") == (2, "", "\n".join([
        "error: --retries needs a value",
        "write: app deploy run v1 --retries <int>",
        "usage: app deploy run <tag: text> [--fast] [--region <text>] [--verbose]",
        "see: app deploy run --help",
        "",
        ]))


# ── never listed ─────────────────────────────────────────────────────────────────────────────

def test_the_app_s_help_lists_neither_a_hidden_command_nor_a_hidden_group_nor_a_hidden_flag() -> None:
    assert _out("--help") == (0, "\n".join([
        "usage: app <command> [--verbose]",
        "",
        "The app.",
        "",
        "Commands",
        "  status    Show the status.",
        "  deploy    Put a release on the servers.",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "",
        ]), "")


def test_a_group_s_help_lists_neither_its_hidden_command() -> None:
    assert _out("deploy --help") == (0, "\n".join([
        "usage: app deploy <command> [--region <text>] [--verbose]",
        "",
        "Put a release on the servers.",
        "",
        "Commands",
        "  run    Deploy the release.",
        "",
        "Flags",
        "  --region  text  Where to deploy. (default: eu)",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "",
        ]), "")


def test_a_command_s_help_lists_neither_its_hidden_flag_nor_a_hidden_flag_of_the_app() -> None:
    assert _out("deploy run --help") == (0, "\n".join([
        "usage: app deploy run <tag: text> [--fast] [--region <text>] [--verbose]",
        "",
        "Deploy the release.",
        "",
        "Arguments",
        "  <tag>  text  (required)",
        "",
        "Flags",
        "  --fast",
        "",
        "deploy flags",
        "  --region  text  Where to deploy. (default: eu)",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "",
        ]), "")


def test_the_help_of_a_hidden_group_the_user_typed_is_shown_whole() -> None:
    assert _out("debug --help") == (0, "\n".join([
        "usage: app debug <command> [--depth <int>] [--verbose]",
        "",
        "Look inside.",
        "",
        "Commands",
        "  probe    Probe.",
        "",
        "Flags",
        "  --depth  int  How deep. (default: 1)",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "",
        ]), "")


def test_the_help_of_a_command_of_a_hidden_group_leaves_out_its_hidden_flags() -> None:
    assert _out("debug probe --help") == (0, "\n".join([
        "usage: app debug probe [--depth <int>] [--verbose]",
        "",
        "Probe.",
        "",
        "debug flags",
        "  --depth  int  How deep. (default: 1)",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "",
        ]), "")


def test_the_usage_line_of_a_command_lists_no_hidden_flag_even_when_all_are_listed() -> None:
    spec = build_app_spec(App, [Deploy]).node(("deploy", "run"))
    usage = get_help_display(spec, program = "app").usage
    assert usage == "app deploy run <tag: text> [--fast] [--region <text>] [--verbose]"


# ── never suggested, never listed in a message ───────────────────────────────────────────────

_APP_TAIL = ["usage: app <command> [--verbose]", "see: app --help"]
_DEPLOY_TAIL = ["usage: app deploy <command> [--region <text>] [--verbose]", "see: app deploy --help"]
_RUN_TAIL = ["usage: app deploy run <tag: text> [--fast] [--region <text>] [--verbose]", "see: app deploy run --help"]
_STATUS_TAIL = ["usage: app status [--verbose]", "see: app status --help"]


@pytest.mark.parametrize(("argv", "lines"), [
    ("", ["error: app needs a command: status, deploy", "write: app <status|deploy>", *_APP_TAIL]),
    ("deploy", ['error: "app deploy" needs a command: run', "write: app deploy <run>", *_DEPLOY_TAIL]),
    #* A near miss of a hidden name: no "did you mean", so no write: line.
    ("scret", ['error: "scret" is not a command of app', *_APP_TAIL]),
    ("dbug", ['error: "dbug" is not a command of app', *_APP_TAIL]),
    ("zapp", ['error: "zapp" is not a command of app', *_APP_TAIL]),
    ("deploy rest", ['error: "rest" is not a command of "app deploy"', *_DEPLOY_TAIL]),
    ("--trac status", ["error: --trac is not a flag of app", *_APP_TAIL]),
    ("deploy run v1 --dum", ['error: --dum is not a flag of "app deploy run"', *_RUN_TAIL]),
    #* A flag of a hidden command or group typed elsewhere: never "a flag of app zap".
    ("status --force", ['error: --force is not a flag of "app status"', *_STATUS_TAIL]),
    ("status --depth 3", ['error: --depth is not a flag of "app status"', *_STATUS_TAIL]),
    ])
def test_a_mistake_never_suggests_or_lists_a_hidden_thing(argv: str, lines: list[str]) -> None:
    assert _out(argv) == (2, "", "\n".join([*lines, ""]))


def test_a_hidden_flag_the_user_typed_is_named_with_the_visible_command_it_belongs_to() -> None:
    assert _out("status --dump") == (2, "", "\n".join([
        'error: --dump is a flag of "app deploy run", not of "app status"',
        *_STATUS_TAIL,
        "",
        ]))


def test_a_hidden_thing_is_in_no_display_it_was_not_typed_in() -> None:
    #* Every line that asks for help or makes a mistake, none of which types a hidden word: none shows one.
    hidden = ("secret", "debug", "zap", "reset", "--trace", "--dump", "--retries", "probe", "--raw")
    lines = [
        "", "--help", "-h", "deploy", "deploy --help", "deploy run", "deploy run --help", "status --help",
        "status --nope",
        "nope", "deploy nope", "deploy run v1 --nope", "stat", "deplo", "--verbos status", "status --verbos",
        "status --force", "status --depth 3", "deploy run v1 --forc",
        ]
    for argv in lines:
        _, out, err = _out(argv)
        shown = out + err
        assert not [word for word in hidden if word in shown], (argv, shown)


# ── plugins ──────────────────────────────────────────────────────────────────────────────────

@hide
class Quiet(Command[App]):
    """Run it quietly."""

    def __call__(self) -> str:
        return "quiet"


class Loud(Command[App]):
    """Run it loudly."""

    def __call__(self) -> str:
        return "loud"


def test_a_hidden_plugin_is_typed_and_never_listed() -> None:
    plugins = [
        Plugin(name = "quiet", distribution = "mycli_quiet", loaded = Quiet),
        Plugin(name = "loud", distribution = "mycli_loud", loaded = Loud),
        ]
    spec = build_app_spec(App, [Deploy], plugins = plugins)
    assert (list(spec.commands), spec.broken) == (["status", "secret", "deploy", "quiet", "loud"], ())
    shown = get_help_display(spec, program = "app")
    assert [row.name for row in shown.plugins] == ["loud"]
    assert [row.name for row in shown.commands] == ["status", "deploy"]


# ── refused, with the fix ────────────────────────────────────────────────────────────────────

def _refusal(make: object) -> str:
    assert callable(make)
    with pytest.raises(KremyDefinitionError) as caught:
        make()
    return str(caught.value)


def test_hide_takes_no_names() -> None:
    assert _refusal(lambda: hide("trace")) == (  # pyright: ignore[reportCallIssue, reportArgumentType]
        '@hide takes no names: it hides the group, command or method it decorates. To hide flags write '
        '@hide_flags("trace")'
        )


def test_hide_flags_takes_names_in_text() -> None:
    assert _refusal(lambda: hide_flags()) == '@hide_flags takes the names of the flags to hide: @hide_flags("trace")'
    refusal = _refusal(lambda: hide_flags(3))  # pyright: ignore[reportArgumentType]
    assert refusal == "@hide_flags takes flag names in text, got an object of type int"


def test_the_decorators_take_a_class_or_a_method() -> None:
    refusal = _refusal(lambda: hide(5))  # pyright: ignore[reportArgumentType, reportUnknownLambdaType]
    assert refusal == "@hide decorates a group or command class or a method, got an object of type int"
    assert _refusal(lambda: hide_flags("x")(5)) == (  # pyright: ignore[reportArgumentType]
        "@hide_flags decorates an app, a group or command class, a method or a function, got an object of type int"
        )


def test_a_hidden_flag_that_is_not_a_flag_is_refused_naming_the_flags() -> None:
    @hide_flags("zzz")
    class Odd(CommandGroup[App]):
        q: int = 1

        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Odd: hide_flags names zzz, which is no flag of Odd (its flags: q). Fix the name, or remove it"
        )


def test_a_hidden_flag_without_a_default_is_refused() -> None:
    @hide_flags("token")
    class Odd(CommandGroup[App]):
        token: str

        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Odd: hide_flags names token, which has no default. A hidden flag is never listed, so no usage line would say "
        "it is required: give it a default, or remove it from hide_flags"
        )


def test_a_positional_can_not_be_hidden() -> None:
    class Odd(CommandGroup[App]):
        @hide_flags("name")
        def go(self, name: str, /) -> str:
            return name

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Odd.go: hide_flags names name, which is a positional argument, and only flags can be hidden. Make it "
        "keyword-only (after *), or remove it from hide_flags"
        )


def test_hiding_a_thing_and_its_flags_is_a_conflict() -> None:
    @hide
    @hide_flags("depth")
    class Odd(CommandGroup[App]):
        depth: int = 1

        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Odd is hidden, so its flags are never listed: remove @hide_flags, or remove @hide to keep it visible and "
        "hide only some flags"
        )


def test_hiding_a_command_and_its_flags_is_a_conflict() -> None:
    class Odd(CommandGroup[App]):
        @hide
        @hide_flags("loud")
        def go(self, *, loud: bool = False) -> str:
            return ""

        def other(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Odd.go is hidden, so its flags are never listed: remove @hide_flags, or remove @hide to keep it visible and "
        "hide only some flags"
        )


def test_the_flags_of_a_command_in_a_hidden_group_can_still_be_hidden() -> None:
    @hide
    class Fine(CommandGroup[App]):
        @hide_flags("loud")
        def go(self, *, loud: bool = False) -> str:
            return f"{loud}"

    assert Runner(Main(App, [Fine]), program = "app").invoke("fine go --loud").stdout == "True\n"


def test_a_group_whose_commands_are_all_hidden_is_refused() -> None:
    class Odd(CommandGroup[App]):
        @hide
        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Every command of Odd is hidden, so the group would list none: remove @hide from one of them, or hide the "
        "group (@hide on class Odd)"
        )


def test_a_function_app_can_hide_flags_not_itself() -> None:
    @hide
    def only() -> str:
        return ""

    assert _refusal(lambda: Main(only)) == (
        "only is the app's only command, and an app with nothing to list can't hide it: remove @hide (@hide_flags "
        "hides flags)"
        )


def test_the_app_can_not_be_hidden() -> None:
    @hide
    class Odd(BaseApp):
        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(Odd)) == (
        "Odd is the app, and the app is where the help starts: remove @hide (@hide_flags hides flags, @hide a group "
        "or a command)"
        )


def test_a_command_class_is_hidden_whole_not_by_its_call() -> None:
    class Odd(Command[App]):
        @hide
        def __call__(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Odd.__call__ is marked @hide, and a Command is hidden as a whole: put @hide on class Odd"
        )


def test_a_private_method_is_not_hidden_but_not_there_at_all() -> None:
    class Odd(CommandGroup[App]):
        @hide
        def _inner(self) -> str:
            return ""

        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Odd._inner is private (it starts with _), so it is not on the command line, and hiding it says nothing: "
        "remove @hide or @hide_flags"
        )


def test_a_set_of_flags_is_not_hidden_whole() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        @flags
        @hide
        class Shared:
            quiet: bool = False
    assert str(caught.value) == (
        "Shared is a set of flags, and a set of flags can't be hidden whole: remove @hide. @hide_flags hides flags "
        "(on the class that takes them, or on this one)"
        )


def test_an_app_whose_commands_are_all_hidden_is_refused() -> None:
    class Odd(BaseApp):
        @hide
        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(Odd)) == (
        "Every command of Odd is hidden, so the app would list none: remove @hide from one of them"
        )


def test_a_hidden_group_whose_commands_are_all_hidden_is_not_told_to_hide_itself() -> None:
    @hide
    class Odd(CommandGroup[App]):
        @hide
        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Every command of Odd is hidden, so the group would list none: remove @hide from one of them"
        )


def test_a_hidden_subclass_of_a_template_that_hides_flags_is_no_conflict() -> None:
    @hide_flags("deep")
    class Template(CommandGroup[App]):
        deep: bool = False

        def go(self) -> str:
            return f"{self.deep}"

    @hide
    class Concrete(Template):
        pass

    runner = Runner(Main(App, [Concrete]), program = "app")
    assert runner.invoke("concrete go --deep").stdout == "True\n"
    assert "concrete" not in runner.invoke("--help").stdout


def test_a_hidden_command_class_with_hidden_flags_on_its_call_is_a_conflict() -> None:
    @hide
    class Odd(Command[App]):
        @hide_flags("loud")
        def __call__(self, *, loud: bool = False) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Odd is hidden, so its flags are never listed: remove @hide_flags, or remove @hide to keep it visible and "
        "hide only some flags"
        )


def test_a_set_of_flags_marked_above_its_flags_decorator_is_refused_where_it_is_mixed_in() -> None:
    @hide
    @flags
    class Shared:
        quiet: bool = False

    class Odd(CommandGroup[App], Shared):
        def go(self) -> str:
            return ""

    assert _refusal(lambda: Main(App, [Odd])) == (
        "Shared is a set of flags, and a set of flags can't be hidden whole: remove @hide. @hide_flags hides flags "
        "(on the class that takes them, or on this one)"
        )


@pytest.mark.parametrize("kind", [staticmethod, classmethod, property])
def test_a_decorator_above_a_staticmethod_classmethod_or_property_says_it_is_no_command(kind: type) -> None:
    def body(self: object) -> str:
        return ""

    assert _refusal(lambda: hide(kind(body))) == (
        f"@hide is above a {kind.__name__}, which is no command: a command is a plain method, def name(self, ...)"
        )
