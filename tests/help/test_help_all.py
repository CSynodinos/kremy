"""
`--help-all`: the help with what is hidden listed too, each entry marked `(hidden)` (and dim and slanted on a terminal),
a line under it saying what the mark means. Usage lines, errors and suggestions never list a hidden thing, with it or
without it.
"""
import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag, hide, hide_flags
from kremy._app import build_app_spec
from kremy._help import build_help_display
from kremy.testing import Runner
from cases.app_cases import app_with
from helpers import outcome

NOTE = "(hidden) marks what the help leaves out without --help-all."


@hide_flags("trace")
class App(BaseApp):
    """The app."""
    verbose: bool = flag(default = False, doc = "Print every step.")
    trace: bool = flag(default = False, doc = "Trace every call.")

    def status(self) -> str:
        """Show the status."""
        return "status"

    @hide
    def secret(self) -> str:
        """A command nobody is told of."""
        return "secret"

    def plain(self, *, loud: bool = False) -> str:
        """Nothing hidden here."""
        return "plain"


class Deploy(CommandGroup[App]):
    """Put a release on the servers."""

    @hide_flags("retries")
    def run(self, tag: str, /, *, retries: int = 3, fast: bool = False) -> str:
        """Deploy the release."""
        return f"run {tag}"

    @hide
    def reset(self) -> str:
        """Start again."""
        return "reset"


@hide
class Debug(CommandGroup[App]):
    """Look inside."""

    def dump(self) -> str:
        """Print the state."""
        return "state"


cli = Runner(Main(app_with(App, [Deploy, Debug])), program = "app")


def _help(argv: str) -> str:
    result = cli.invoke(argv)
    assert (result.exit_code, result.stderr) == (0, "")
    return result.stdout


def test_the_app_s_help_all_lists_the_hidden_commands_groups_and_flags_marked() -> None:
    assert _help("--help-all") == "\n".join([
        "usage: app <command> [--verbose]",
        "",
        "The app.",
        "",
        "Commands",
        "  status    Show the status.",
        "  secret    A command nobody is told of. (hidden)",
        "  plain     Nothing hidden here.",
        "  deploy    Put a release on the servers.",
        "  debug     Look inside. (hidden)",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "  --trace      Trace every call. (hidden)",
        "",
        NOTE,
        "",
        ])


def test_the_plain_help_is_what_it_was_and_has_no_note() -> None:
    assert _help("--help") == "\n".join([
        "usage: app <command> [--verbose]",
        "",
        "The app.",
        "",
        "Commands",
        "  status    Show the status.",
        "  plain     Nothing hidden here.",
        "  deploy    Put a release on the servers.",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "",
        ])


def test_a_group_s_help_all_lists_its_hidden_command() -> None:
    assert _help("deploy --help-all") == "\n".join([
        "usage: app deploy <command> [--verbose]",
        "",
        "Put a release on the servers.",
        "",
        "Commands",
        "  run      Deploy the release.",
        "  reset    Start again. (hidden)",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "  --trace      Trace every call. (hidden)",
        "",
        NOTE,
        "",
        ])


def test_a_command_s_help_all_lists_its_hidden_flag_with_its_wording() -> None:
    assert _help("deploy run --help-all") == "\n".join([
        "usage: app deploy run <tag: text> [--fast] [--verbose]",
        "",
        "Deploy the release.",
        "",
        "Arguments",
        "  <tag>  text  (required)",
        "",
        "Flags",
        "  --retries  int  (default: 3) (hidden)",
        "  --fast",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "  --trace      Trace every call. (hidden)",
        "",
        NOTE,
        "",
        ])


def test_the_help_all_of_a_hidden_group_is_the_help_with_its_hidden_flags() -> None:
    assert _help("debug --help-all") == "\n".join([
        "usage: app debug <command> [--verbose]",
        "",
        "Look inside.",
        "",
        "Commands",
        "  dump    Print the state.",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "  --trace      Trace every call. (hidden)",
        "",
        NOTE,
        "",
        ])


@pytest.mark.parametrize(
    "argv",
    ["--help-all deploy", "deploy --help-all", "-h --help-all deploy", "deploy --help-all --nope"],
    )
def test_help_all_works_anywhere_before_the_dashes_and_wins_over_the_rest(argv: str) -> None:
    assert _help(argv) == _help("deploy --help-all")


def test_a_command_with_nothing_hidden_of_its_own_still_lists_the_app_s_hidden_flag() -> None:
    assert _help("plain --help-all") == "\n".join([
        "usage: app plain [--loud] [--verbose]",
        "",
        "Nothing hidden here.",
        "",
        "Flags",
        "  --loud",
        "",
        "Global flags",
        "  --verbose    Print every step.",
        "  --trace      Trace every call. (hidden)",
        "",
        NOTE,
        "",
        ])


def test_a_command_with_nothing_hidden_anywhere_has_no_note() -> None:
    class Open(BaseApp):
        verbose: bool = False

        def go(self) -> str:
            return ""

    assert outcome(Open, "go --help-all") == (0, "\n".join([
        "usage: app go [--verbose]",
        "",
        "Global flags",
        "  --verbose",
        "",
        ]), "")


def test_a_function_app_s_help_all_lists_its_hidden_flag() -> None:
    @hide_flags("dump")
    def greet(name: str, /, *, dump: bool = False, loud: bool = False) -> str:
        """Say hello."""
        return name

    assert outcome(greet, "--help-all") == (0, "\n".join([
        "usage: app <name: text> [--loud]",
        "",
        "Say hello.",
        "",
        "Arguments",
        "  <name>  text  (required)",
        "",
        "Flags",
        "  --dump    (hidden)",
        "  --loud",
        "",
        NOTE,
        "",
        ]), "")


def test_help_all_takes_no_value() -> None:
    result = cli.invoke("--help-all=x")
    assert (result.exit_code, result.stdout) == (2, "")
    assert result.stderr.splitlines() == [
        "error: --help-all takes no value",
        "error: app needs a command: status, plain, deploy",
        "write: app --help-all <status|plain|deploy>",
        "usage: app <command> [--verbose]",
        "see: app --help",
        ]


def test_errors_and_suggestions_list_no_hidden_thing_after_help_all_either() -> None:
    result = cli.invoke("scret")
    assert (result.exit_code, result.stderr.splitlines()) == (2, [
        'error: "scret" is not a command of app',
        "usage: app <command> [--verbose]",
        "see: app --help",
        ])


def test_a_hidden_row_is_dim_and_slanted_with_colour_and_marked_without_it() -> None:
    spec = build_app_spec(app_with(App, [Deploy, Debug]))
    display = build_help_display(spec, program = "app", show_hidden = True)
    coloured = display.render(width = 80, colour = True)
    #* One style for everything hidden (dim, italic); the visible rows have neither; the text says nothing more.
    assert "\x1b[2;3msecret" in coloured
    assert "\x1b[2;3mdebug" in coloured
    assert "\x1b[2;3m--trace" in coloured
    assert "\x1b[2;3mstatus" not in coloured
    assert "(hidden)" not in coloured
    assert NOTE not in coloured
    plain = display.render(width = 80, colour = False)
    assert plain.count("(hidden)") == 3 + 1
    assert NOTE in plain


@pytest.mark.parametrize("make", [
    lambda: Main(_greet_with_help_all),
    lambda: Main(_AppWithHelpAll),
    ])
def test_a_flag_named_help_all_is_refused(make: object) -> None:
    assert callable(make)
    with pytest.raises(KremyDefinitionError) as caught:
        make()
    assert str(caught.value).endswith("help_all would be typed --help-all, which kremy keeps for the help. Rename it")


def _greet_with_help_all(*, help_all: bool = False) -> None: ...


class _AppWithHelpAll(BaseApp):
    help_all: bool = False

    def go(self) -> None: ...
