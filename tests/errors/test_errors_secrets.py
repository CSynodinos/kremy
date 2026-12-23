"""
A secret's value is never shown: a usage problem's `write:` line has `<secret>` where it was typed, whatever form it was
typed in (a flag's own word, after `=`, glued to a short form, a bundle's last letter, by place, after `--`), and so
does a problem's sentence that quotes the word. The rest of the line is written as it would be.
"""
from collections.abc import Callable
from typing import Annotated, Any, NewType, TypedDict
import sys

import pytest

from enforced import Check
from kremy import BaseApp, CommandGroup, JsonIn, Main, TextTransform, flag
from kremy.models import SecretStr
from kremy.testing import Runner
from helpers import outcome


def login(*, password: SecretStr, times: int = 1) -> None:
    """Log in."""


def short(*, p: SecretStr, q: bool = False, times: int = 1) -> None:
    """Log in, by short flags."""


def user_short(user: str = "", *, p: SecretStr = SecretStr("unset"), q: bool = False) -> None:
    """Log a user in, by short flags."""


def named_like(*, token: SecretStr = SecretStr("unset"), tokens_file: str = "") -> None:
    """A flag whose name starts with a secret's."""


def keys(*keys: SecretStr, times: int = 1) -> None:
    """Store the keys."""


def by_place(name: str, key: SecretStr, *, times: int = 1) -> None:
    """Store a key for a name."""


class Deploy(CommandGroup):
    """Deploy."""

    def run(self, region: str = "eu") -> None:
        """Run."""


class App(BaseApp, groups = [Deploy]):
    """The app."""
    token: SecretStr = flag(default = SecretStr("unset"), doc = "The token.")


def _stderr(app: Callable[..., object] | type[BaseApp], argv: list[str]) -> str:
    result = Runner(Main(app), program = "app").invoke(argv)
    assert result.exit_code == 2
    return result.stderr


@pytest.mark.parametrize(("app", "argv", "expected"), [
    (login, ["--password", "hunter2", "--tims", "2"], (
        "error: --tims is not a flag of app\n"
        "write: app --password <secret> --times 2\n"
        "usage: app --password <secret> [--times <int>]\n"
        "see: app --help\n"
        )),
    (login, ["--password=hunter2", "--tims", "2"], (
        "error: --tims is not a flag of app\n"
        "write: app --password=<secret> --times 2\n"
        "usage: app --password <secret> [--times <int>]\n"
        "see: app --help\n"
        )),
    (login, ["--pasword", "hunter2"], (                     # the flag misspelled: its value is the fix's secret
        "error: --pasword is not a flag of app\n"
        "write: app --password <secret>\n"
        "usage: app --password <secret> [--times <int>]\n"
        "see: app --help\n"
        )),
    (short, ["-p", "hunter2", "--tims", "2"], (
        "error: --tims is not a flag of app\n"
        "write: app -p <secret> --times 2\n"
        "usage: app -p <secret> [-q] [--times <int>]\n"
        "see: app --help\n"
        )),
    (short, ["-phunter2", "--tims", "2"], (
        "error: -p<secret>: a flag's value is a word of its own\n"
        "error: --tims is not a flag of app\n"
        "write: app -p <secret> --times 2\n"
        "usage: app -p <secret> [-q] [--times <int>]\n"
        "see: app --help\n"
        )),
    (short, ["-qp", "hunter2", "--tims", "2"], (
        "error: -qp: -p takes a value, so it is a word of its own\n"
        "error: --tims is not a flag of app\n"
        "write: app -q -p <secret> --times 2\n"
        "usage: app -p <secret> [-q] [--times <int>]\n"
        "see: app --help\n"
        )),
    (short, ["-qphunter2", "--tims", "2"], (
        "error: -qp<secret>: -p takes a value, so it is a word of its own\n"
        "error: --tims is not a flag of app\n"
        "write: app -q -p <secret> --times 2\n"
        "usage: app -p <secret> [-q] [--times <int>]\n"
        "see: app --help\n"
        )),
    (keys, ["hunter2", "sesame", "--tims", "2"], (
        "error: --tims is not a flag of app\n"
        "write: app <secret> <secret> --times 2\n"
        "usage: app [<keys: secret>...] [--times <int>]\n"
        "see: app --help\n"
        )),
    (by_place, ["--tims", "2", "--", "ana", "hunter2"], (
        "error: --tims is not a flag of app\n"
        "write: app --times 2 -- ana <secret>\n"
        "usage: app <name: text> <key: secret> [--times <int>]\n"
        "see: app --help\n"
        )),
    (App, ["--token", "hunter2", "deploy", "rn"], (
        'error: "rn" is not a command of "app deploy"\n'
        "write: app --token <secret> deploy run\n"
        "usage: app deploy <command> [--token <secret>]\n"
        "see: app deploy --help\n"
        )),
    (App, ["deploy", "run", "--token=hunter2", "--regin", "us"], (
        'error: --regin is not a flag of "app deploy run"\n'
        "write: app deploy run --token=<secret> --region us\n"
        "usage: app deploy run [<region: text>] [--token <secret>]\n"
        "see: app deploy run --help\n"
        )),
    ])
def test_a_secret_is_written_as_its_placeholder(
    app: Callable[..., object] | type[BaseApp],
    argv: list[str],
    expected: str,
    ) -> None:
    assert _stderr(app, argv) == expected


def test_a_secret_with_a_value_problem_is_never_shown() -> None:
    assert _stderr(login, ["--password", "hunter2", "--times", "x"]) == (
        'error: --times: "x" is not an int\n'
        "usage: app --password <secret> [--times <int>]\n"
        "see: app --help\n"
        )


def test_the_plain_value_beside_a_secret_is_written_as_typed() -> None:
    assert _stderr(by_place, ["ana", "hunter2", "--tims", "2"]) == (
        "error: --tims is not a flag of app\n"
        "write: app ana <secret> --times 2\n"
        "usage: app <name: text> <key: secret> [--times <int>]\n"
        "see: app --help\n"
        )


def test_a_secret_that_is_also_a_command_s_word_hides_only_the_secret() -> None:
    #* Found by its place, never by its text: the command's word, the same text, is written as it is.
    assert _stderr(App, ["dploy", "--token", "deploy"]) == (
        'error: "dploy" is not a command of app\n'
        "error: --token must come after the command\n"
        'error: "app deploy" needs a command: run\n'
        "write: app deploy <run> --token <secret>\n"
        "usage: app deploy <command> [--token <secret>]\n"
        "see: app deploy --help\n"
        )


class Vault(CommandGroup):
    """The vault."""
    vault_key: SecretStr = flag(default = SecretStr("unset"), doc = "The vault's key.")

    def put(self, key: SecretStr) -> None:
        """Put a key."""

    def run(self) -> None:
        """Run."""


class Keeper(BaseApp, groups = [Vault]):
    """An app whose commands' secrets only the fix line reaches."""


def pairs(*, keys: dict[str, SecretStr] = {}, times: int = 1) -> None:
    """Store secrets by name."""


@pytest.mark.parametrize(("app", "argv", "expected"), [
    #* A secret flag misspelled where nothing reads it (the help asked for): the flag it is closest to says it is one.
    (Keeper, ["--help", "valt", "---vault-key", "hunter2"], (
        'error: "valt" is not a command of app\n'
        "write: app --help vault ---vault-key <secret>\n"
        "usage: app <command>\n"
        "see: app --help\n"
        )),
    (Keeper, ["--help", "valt", "--vault-kye", "hunter2"], (
        'error: "valt" is not a command of app\n'
        "write: app --help vault --vault-kye <secret>\n"
        "usage: app <command>\n"
        "see: app --help\n"
        )),
    #* The fix names another command than the one the problem was found in: its secrets are hidden by its own flags.
    (Keeper, ["vault", "pt", "hunter2"], (
        'error: "pt" is not a command of "app vault"\n'
        "write: app vault put <secret>\n"
        "usage: app vault <command> [--vault-key <secret>]\n"
        "see: app vault --help\n"
        )),
    (Keeper, ["vault", "pt", "--key=hunter2"], (
        'error: "pt" is not a command of "app vault"\n'
        "write: app vault put --key=<secret>\n"
        "usage: app vault <command> [--vault-key <secret>]\n"
        "see: app vault --help\n"
        )),
    (Keeper, ["valt", "run", "--vault-key", "hunter2"], (
        'error: "valt" is not a command of app\n'
        "write: app vault run --vault-key <secret>\n"
        "usage: app <command>\n"
        "see: app --help\n"
        )),
    #* A bundle's value after `=`, a short value that is also a word of the sentence, a bundle with an unknown letter.
    (short, ["-qp=hunter2", "--tims", "2"], (
        "error: -qp=<secret>: -p takes a value, so it is a word of its own\n"
        "error: --tims is not a flag of app\n"
        "write: app -q -p <secret> --times 2\n"
        "usage: app -p <secret> [-q] [--times <int>]\n"
        "see: app --help\n"
        )),
    (short, ["-qpa"], (
        "error: -qp<secret>: -p takes a value, so it is a word of its own\n"
        "write: app -q -p <secret>\n"
        "usage: app -p <secret> [-q] [--times <int>]\n"
        "see: app --help\n"
        )),
    (short, ["-xphunter2"], (
        "error: -xp<secret> is not a flag of app\n"
        "usage: app -p <secret> [-q] [--times <int>]\n"
        "see: app --help\n"
        )),
    #* A dict of secrets: the value after a pair's key, and a pair's word quoted by the sentence.
    (pairs, ["--keys", "hunter2"], (
        'error: --keys needs KEY=VALUE: "<secret>" has no =\n'
        "write: app --keys <KEY=secret>\n"
        "usage: app [--keys <KEY=secret>]... [--times <int>]\n"
        "see: app --help\n"
        )),
    (pairs, ["--keys", "=hunter2"], (
        'error: --keys needs a key before the =: "=<secret>"\n'
        "write: app --keys <KEY=secret>\n"
        "usage: app [--keys <KEY=secret>]... [--times <int>]\n"
        "see: app --help\n"
        )),
    (pairs, ["--keys", "db=hunter2", "--tims", "2"], (
        "error: --tims is not a flag of app\n"
        "write: app --keys db=<secret> --times 2\n"
        "usage: app [--keys <KEY=secret>]... [--times <int>]\n"
        "see: app --help\n"
        )),
    ])
def test_a_secret_is_hidden_wherever_the_line_reaches(
    app: Callable[..., object] | type[BaseApp],
    argv: list[str],
    expected: str,
    ) -> None:
    assert _stderr(app, argv) == expected


class Release(CommandGroup):
    """Releases."""

    def run(self) -> None:
        """Run."""


class Quick(BaseApp, groups = [Release]):
    """An app with a short secret flag, and a long switch whose letters hold it."""
    k: SecretStr = flag(default = SecretStr("unset"), doc = "The key.")
    quick: bool = flag(default = False, doc = "Be quick.")


def named(*, name: str = "anon") -> None:
    """Greet."""


@pytest.mark.parametrize(("app", "argv", "expected"), [
    #* A word that looks like a flag, right after a secret flag left without a value: it was meant as the secret.
    (login, ["--password", "-s3cret"], (
        "error: --password needs a value\n"
        "error: <secret> is not a flag of app\n"
        "usage: app --password <secret> [--times <int>]\n"
        "see: app --help\n"
        )),
    #* A long name typed with one dash is read as that flag, never as its letters: the word after it is no secret.
    (Quick, ["-quick", "rlease", "run"], (
        "error: -quick is a word, so it takes two dashes\n"
        'error: "rlease" is not a command of app\n'
        "write: app --quick release run\n"
        "usage: app <command> [-k <secret>] [--quick]\n"
        "see: app --help\n"
        )),
    #* A pair typed after `=`: its fix line is kept, the pair a placeholder of its own.
    (pairs, ["--keys=hunter2"], (
        'error: --keys needs KEY=VALUE: "<secret>" has no =\n'
        "write: app --keys <KEY=secret>\n"
        "usage: app [--keys <KEY=secret>]... [--times <int>]\n"
        "see: app --help\n"
        )),
    #* A pair with no value holds no secret: written as typed, so the fix line reads as it should.
    (pairs, ["--keys", "db=", "--tims", "2"], (
        "error: --tims is not a flag of app\n"
        "write: app --keys db= --times 2\n"
        "usage: app [--keys <KEY=secret>]... [--times <int>]\n"
        "see: app --help\n"
        )),
    #* A group's secret flag typed before the command: hidden where the fix line moves it.
    (Keeper, ["--vault-key", "hunter2", "valt", "run"], (
        "error: --vault-key must come after the command\n"
        'error: "valt" is not a command of app\n'
        "write: app vault run --vault-key <secret>\n"
        "usage: app <command>\n"
        "see: app --help\n"
        )),
    ])
def test_a_secret_is_hidden_only_where_it_is(
    app: Callable[..., object] | type[BaseApp],
    argv: list[str],
    expected: str,
    ) -> None:
    assert _stderr(app, argv) == expected


@pytest.mark.skipif(sys.platform == "win32", reason = "a POSIX shell's quoting")
def test_a_control_character_is_quoted_as_bash_writes_it() -> None:
    #* One line, and no code of its own sent to the terminal: $'...' with the character escaped.
    assert _stderr(named, ["--nme", "a\nb\x1b[0m\x85"]) == (
        "error: --nme is not a flag of app\n"
        "write: app --name $'a\\nb\\x1b[0m\\u0085'\n"
        "usage: app [--name <text>]\n"
        "see: app --help\n"
        )



def counted(*, times: int = 1) -> None:
    """Count."""


def test_a_control_character_in_a_sentence_is_shown_escaped() -> None:
    #* The sentence stays one line and sends the terminal no code: the character written as Python writes it.
    assert _stderr(counted, ["--times", "a\nb\x1b[0m\x85\u2028"]) == (
        'error: --times: "a\\nb\\x1b[0m\\x85\\u2028" is not an int\n'
        "usage: app [--times <int>]\n"
        "see: app --help\n"
        )


def test_kremy_s_marker_character_typed_is_written_escaped() -> None:
    #* U+E000 marks a space kremy keeps from wrapping, drawn as a space: one typed is escaped, never drawn as a space.
    assert _stderr(counted, ["--times", "a b\ue000"]) == (
        'error: --times: "a b\\ue000" is not an int\n'
        "usage: app [--times <int>]\n"
        "see: app --help\n"
        )
    if sys.platform != "win32":
        assert _stderr(named, ["--nme", "a b\ue000"]) == (
            "error: --nme is not a flag of app\n"
            "write: app --name $'a b\\ue000'\n"
            "usage: app [--name <text>]\n"
            "see: app --help\n"
            )


def signin(name: str = "anon", *, password: SecretStr = SecretStr("unset"), times: int = 1, quiet: bool = False) -> None:
    """Sign in."""


@pytest.mark.parametrize(("argv", "problems"), [
    #* A secret flag left without a value: the flag after it, or one a letter off, is told as itself.
    (["--password", "--tims", "2"], "error: --tims is not a flag of app\nwrite: app --password <secret> --times 2\n"),
    (["--password", "--qiet"], "error: --qiet is not a flag of app\nwrite: app --password <secret> --quiet\n"),
    (["--password", "-vvvv"], "error: -vvvv: -v counts to three at most\nwrite: app --password <secret> -vvv\n"),
    (["-v", "--password", "-v"], "error: -v is typed twice: type it once, as -vv to count two\n"),
    #* ... and one that is no flag of the app, nor near one, is what was typed for the secret.
    (["--password", "-hunter2"], "error: <secret> is not a flag of app\n"),
    ])
def test_after_a_secret_flag_without_its_value_only_a_word_no_flag_is_hidden(argv: list[str], problems: str) -> None:
    result = Runner(Main(signin, verbosity = True), program = "app").invoke(argv)
    assert (result.exit_code, result.stderr) == (2, (
        "error: --password needs a value\n"
        f"{problems}"
        "usage: app [<name: text>] [flags]\n"
        "see: app --help\n"
        ))


def plain_key(key: SecretStr, *, times: int = 1) -> None:
    """Store a key, typed by place or by name."""


def test_a_secret_positional_s_name_misspelled_hides_its_word_typed_by_place() -> None:
    #* `--ky` is read as `--key` with no value: the word typed in its place is still the secret, and never shown.
    assert _stderr(plain_key, ["hunter2", "--ky"]) == (
        "error: --ky is not a flag of app\n"
        "usage: app <key: secret> [--times <int>]\n"
        "see: app --help\n"
        )
    #* With a value: which of the two was meant as the secret is the user's to say; both are hidden.
    assert _stderr(plain_key, ["hunter2", "--ky", "other"]) == (
        "error: --ky is not a flag of app\n"
        "usage: app <key: secret> [--times <int>]\n"
        "see: app --help\n"
        )


def test_a_secret_with_a_space_in_a_bundle_before_the_command_is_hidden_whole() -> None:
    class Greeter(BaseApp):
        loud: bool = flag(default = False, short = "l")
        key: SecretStr = flag(default = SecretStr("unset"), short = "y")

        def greet(self, name: str = "Ana") -> None: ...

    assert _stderr(Greeter, ["-ly-my s3cret"]) == (
        "error: -ly<secret> must come after the command\n"
        "error: app needs a command: greet\n"
        "write: app <greet> -l -y=<secret>\n"
        "usage: app <command> [--loud] [--key <secret>]\n"
        "see: app --help\n"
        )


def place_only(user: str, password: SecretStr, /) -> None:
    """Log in, the password by place only."""


def count(times: int = 1, *, token: SecretStr = SecretStr("unset"), keys: dict[str, SecretStr] = {}) -> None:
    """Count, with a token."""


def put(name: str, key: SecretStr, *, n: Annotated[str, flag(short = "n")] = "", token_file: str = "") -> None:
    """Put a key."""


class Second(CommandGroup):
    """A group whose second command has the secret."""

    def a(self) -> None:
        """Nothing secret."""

    def b(self, *, key: Annotated[SecretStr, flag(short = "k")] = SecretStr("unset")) -> None:
        """A key."""


class Two(BaseApp, groups = [Second]):
    """An app with a token of its own."""
    token: SecretStr = flag(default = SecretStr("unset"), doc = "The token.")

    def go(self) -> None:
        """Go."""


_TOO_MANY = "app takes at most 2 arguments (<user>, <password>)"


@pytest.mark.parametrize(("app", "argv", "problems"), [
    #* A passphrase not in quotes: the word one too many right after a secret is the rest of it.
    (place_only, ["bob", "correct", "s3cret"], f'error: {_TOO_MANY}: "<secret>" is one too many\n'),
    (place_only, ["bob", "bob", "s3cret"], f'error: {_TOO_MANY}: "<secret>" is one too many\n'),
    (login, ["--password", "correct", "s3cret"], 'error: app takes no arguments: "<secret>" is one too many\n'),
    (count, ["--token", "correct", "5", "s3cret"],
     'error: app takes at most 1 argument (<times>): "<secret>" is one too many\n'),
    (Two, ["--token", "correct", "s3cret", "go"], 'error: "<secret>" is not a command of app\n'),
    #* A dash first, in the secret's place: read as a flag, and no flag's name.
    (place_only, ["bob", "-s3cret"], "error: <secret> is not a flag of app\n"),
    (place_only, ["bob", "-secret"], "error: <secret> is not a flag of app\n"),
    (place_only, ["bob", "--s3cret"], "error: <secret> is not a flag of app\n"),
    (place_only, ["-s3cret"], "error: <secret> is not a flag of app\n"),
    (login, ["--password", "-my_s3cret"], "error: --password needs a value\nerror: <secret> is not a flag of app\n"),
    (login, ["--password", "correct", "-s3cret"], "error: <secret> is not a flag of app\n"),
    #* ... or what starts with a flag's letter, no fix line writing it.
    (put, ["bob", "-ns3cret"], "error: -n<secret>: a flag's value is a word of its own\nerror: app needs <key>\n"),
    (put, ["bob", "-n-5=s3cret"], "error: -n<secret>: a flag's value is a word of its own\nerror: app needs <key>\n"),
    #* A dash first and a space in it, glued to a bundle's last letter: hidden whole.
    (user_short, ["ana", "-qp-my s3cret"],
     "error: -qp<secret>: -p takes a value, so it is a word of its own\nwrite: app ana -q -p=<secret>\n"),
    #* The rest of a word that starts with what takes a secret.
    (login, ["--password:s3cret"], "error: --password:<secret> is not a flag of app\nwrite: app --password <secret>\n"),
    (login, ["--passwords3cret"], "error: --password<secret> is not a flag of app\nwrite: app --password <secret>\n"),
    (login, ["-password:my_s3cret"], "error: -password:<secret> is not a flag of app\nwrite: app --password <secret>\n"),
    (login, ["--pasword:s3cret"], "error: --pasword:<secret> is not a flag of app\nwrite: app --password <secret>\n"),
    (login, ["--PASSWORD:s3cret=x"], "error: --PASSWORD:<secret> is not a flag of app\nwrite: app --password=<secret>\n"),
    (login, ["password=s3cret"], 'error: app takes no arguments: "password=<secret>" is one too many\n'),
    (login, ["\u2014password=s3cret"],
     'error: app takes no arguments: "\u2014password=<secret>" is one too many\n'),
    (place_only, ["bob", "--password:s3cret"], "error: --password:<secret> is not a flag of app\n"),
    (short, ["--ps3cret"], "error: --p<secret> is not a flag of app\n"),
    (short, ["--p1234"], "error: --p<secret>: a flag's value is a word of its own\nwrite: app -p <secret>\n"),
    #* All letters, one of them a flag's: the whole word is hidden, not what follows that letter.
    (short, ["-p", "-hunterps3cret"], "error: -p needs a value\nerror: <secret> is not a flag of app\n"),
    #* A dash first, after a name whose value is still to come.
    (login, ["--password=", "-s3cret"], "error: <secret> is not a flag of app\n"),
    (count, ["--token", "=", "--s3cret"], "error: <secret> is not a flag of app\n"),
    #* Past `--` a word that starts with a dash is typed by place.
    (login, ["--password", "--", "-s3cret"],
     "error: --password needs a value\nerror: app takes no arguments: \"<secret>\" is one too many\n"),
    #* -pq: the secret is q, or q is the switch and the next word the secret; no fix line says which.
    (short, ["-pq", "s3cret"],
     "error: -p<secret>: a flag's value is a word of its own\nerror: app takes no arguments: \"<secret>\" is one too many\n"),
    (user_short, ["-pq", "s3cret"], "error: -p<secret>: a flag's value is a word of its own\n"),
    (user_short, ["-qpq", "s3cret"], "error: -qp<secret>: -p takes a value, so it is a word of its own\n"),
    (user_short, ["-px", "ana"], "error: -p<secret>: a flag's value is a word of its own\nwrite: app -p <secret> ana\n"),
    #* Told as itself: the name of another flag, a letter off, though it starts with a secret's.
    (put, ["bob", "s3cret", "--key-fil", "x"],
     "error: --key-fil is not a flag of app\nwrite: app bob <secret> --token-file x\n"),
    (named_like, ["--tokens-fil", "x"], "error: --tokens-fil is not a flag of app\nwrite: app --tokens-file x\n"),
    #* The secret after a name typed another way, filling a positional that isn't secret.
    (count, ["--token=", "s3cret"], 'error: <times>: "<secret>" is not an int\n'),
    (count, ["--token", "=", "s3cret"], 'error: <times>: "<secret>" is not an int\n'),
    (count, ["token=s3cret"], 'error: <times>: "token=<secret>" is not an int\n'),
    (count, ["--token", "--", "s3cret", "s3cret"],
     "error: --token needs a value\n"
     'error: app takes at most 1 argument (<times>): "<secret>" is one too many\n'),
    (count, ["--keys", "db", "s3cret"],
     'error: --keys needs KEY=VALUE: "<secret>" has no =\nwrite: app --keys <KEY=secret> <secret>\n'),
    #* Glued to the short flag of another command than the line's, the second of its group.
    (Two, ["-ks3cret", "second", "b"], "error: -k<secret> is not a flag of app\n"),
    (Two, ["second", "a", "-ks3cret"], 'error: -k<secret> is not a flag of "app second a"\n'),
    #* Told as itself: a flag, a name near one, another name, what comes before the secret.
    (put, ["bob", "--colour", "red", "s3cret"], "error: --colour is not a flag of app\n"),
    (put, ["bob", "-nAna", "s3cret"], "error: -nAna: a flag's value is a word of its own\nwrite: app bob -n Ana <secret>\n"),
    (put, ["bob", "s3cret", "--colour2"], "error: --colour2 is not a flag of app\n"),
    (Two, ["--token", "s3cret", "goo"], 'error: "goo" is not a command of app\nwrite: app --token <secret> go\n'),
    ])
def test_a_secret_typed_another_way_is_hidden(
    app: Callable[..., object] | type[BaseApp],
    argv: list[str],
    problems: str,
    ) -> None:
    result = Runner(Main(app), program = "app").invoke(argv, width = 200)
    stderr = result.stderr
    assert result.exit_code == 2
    assert stderr.partition("usage: ")[0] == problems
    assert "s3cret" not in stderr and "1234" not in stderr


type Token = SecretStr
type Short = Annotated[SecretStr, Check(lambda text: len(text) < 3)]
type Several[T] = list[T]
Password = NewType("Password", SecretStr)


class Parsed(TextTransform[SecretStr]):
    """A secret made from the word typed, whose reasons quote it."""
    @classmethod
    def transform(cls, raw: str) -> SecretStr:
        if raw.startswith("hunter"):
            raise ValueError(f"{raw[:7]} is too well known")
        if raw != "sesame":
            raise ValueError("it needs an upper case letter")
        return SecretStr(raw)


class Worded(Parsed):
    """The same, with its wording."""
    words = ("token", "an API token")


class Login(TypedDict):
    password: str | SecretStr
    pin: int


def _taking(annotation: Any) -> Callable[..., None]:
    """A command with one flag, `--token`, of a type, and `--times`."""
    def go(*, token, times: int = 1) -> None: ...

    go.__annotations__["token"] = annotation
    return go


@pytest.mark.parametrize("annotation", [
    Token, Short, Password, Parsed, Worded, Token | None, list[Token], Several[SecretStr], tuple[Password, ...],
    JsonIn[Login], JsonIn[dict[str, str | Token]],
    ], ids = str)
@pytest.mark.parametrize("argv", [
    ["--token", "hunter2", "--tims", "2"], ["--token=hunter2", "--tims", "2"], ["--tokn", "hunter2"],
    ["--token", "hunter2", "--times", "x"], ["--token", '{"password": "hunter2"}'],
    ])
def test_a_secret_is_hidden_whatever_names_its_type(annotation: Any, argv: list[str]) -> None:
    result = Runner(Main(_taking(annotation)), program = "app").invoke(argv)
    assert "hunter2" not in result.output
    if "--tims" in argv:
        typed = " ".join(argv).replace("hunter2", "<secret>").replace("--tims", "--times")
        assert result.stderr.splitlines()[:2] == ["error: --tims is not a flag of app", f"write: app {typed}"]


def test_a_dict_of_named_secrets_is_hidden() -> None:
    result = Runner(Main(_taking(dict[str, Token])), program = "app").invoke("--token hunter2")
    assert (result.exit_code, result.stderr) == (2, (
        'error: --token needs KEY=VALUE: "<secret>" has no =\n'
        "write: app --token <KEY=secret>\n"
        "usage: app --token <KEY=secret>... [--times <int>]\n"
        "see: app --help\n"
        ))


def test_a_list_in_brackets_of_named_secrets_is_hidden() -> None:
    def store(tokens: list[Token]) -> None: ...

    assert _stderr(store, ["hunter2"]) == (
        "error: <tokens>: the value typed is not a list: write it in brackets, items\n"
        "split by commas\n"
        "usage: app <tokens: [secret,...]>\n"
        "see: app --help\n"
        )


@pytest.mark.parametrize(("annotation", "typed", "problem"), [
    (Parsed, "hunter2", "the value typed is not secret text: the reason is left out, as it quotes what was typed"),
    (Parsed, "hunter22", "the value typed is not secret text: the reason is left out, as it quotes what was typed"),
    (Parsed, "swordfish", "the value typed is not secret text: it needs an upper case letter"),
    (Worded, "swordfish", "the value typed is not an API token: it needs an upper case letter"),
    (JsonIn[Login], '{"password": "", "pin": "hunter2"}',
     "the value typed is not a JSON text: the reason is left out, as it quotes what was typed"),
    ], ids = str)
def test_a_reason_that_quotes_a_secret_is_left_out(annotation: Any, typed: str, problem: str) -> None:
    #* An app's own `transform` writes its reason from what it was given: one that holds none of it is still told.
    result = Runner(Main(_taking(annotation)), program = "app").invoke(["--token", typed], width = 200)
    shown = {Parsed: "secret", Worded: "token"}.get(annotation, "json")
    assert result.stderr.splitlines() == [
        f"error: --token: {problem}", f"usage: app --token <{shown}> [--times <int>]", "see: app --help",
        ]


@pytest.mark.parametrize(("annotation", "default", "usage", "row"), [
    (SecretStr, SecretStr("s3cret"), "[--flag <secret>]", "secret text"),
    (Token, SecretStr("s3cret"), "[--flag <secret>]", "secret text"),
    (SecretStr, "s3cret", "[--flag <secret>]", "secret text"),  # written as text: the annotation makes it one
    (Parsed, Parsed("sesame"), "[--flag <secret>]", "secret text"),
    (SecretStr | None, SecretStr("s3cret"), "[--flag <secret>]", "secret text"),
    (list[SecretStr], [SecretStr("s3cret")], "[--flag <secret>]...", "repeatable secret text"),
    (set[Token], {SecretStr("s3cret")}, "[--flag <secret>]...", "repeatable secret text"),
    (tuple[SecretStr, ...], (SecretStr("s3cret"),), "[--flag <secret>]...", "repeatable secret text"),
    (dict[str, SecretStr], {"k": SecretStr("s3cret")}, "[--flag <KEY=secret>]...", "repeatable KEY=secret text"),
    #* The annotation says nothing of a secret: the value is one.
    (str, SecretStr("s3cret"), "[--flag <text>]", "text"),
    (Any, SecretStr("s3cret"), "[--flag <text>]", "text"),
    (list[str], [SecretStr("s3cret")], "[--flag <text>]...", "repeatable text"),
    (set[str], {SecretStr("s3cret")}, "[--flag <text>]...", "repeatable text"),
    (tuple[str, ...], (SecretStr("s3cret"),), "[--flag <text>]...", "repeatable text"),
    (dict[str, str], {"k": SecretStr("s3cret")}, "[--flag <KEY=VALUE>]...", "repeatable KEY=VALUE  (default: k=)"),
    ], ids = str)
@pytest.mark.parametrize("ask", ["--help", "--help-all"])
def test_a_flag_s_secret_default_is_never_in_the_help(
    ask: str,
    annotation: Any,
    default: Any,
    usage: str,
    row: str,
    ) -> None:
    def go(*, flag = default) -> None: ...

    go.__annotations__["flag"] = annotation
    assert outcome(go, ask) == (0, f"usage: app {usage}\n\nFlags\n  --flag  {row}\n", "")


@pytest.mark.parametrize(("annotation", "default", "wording"), [
    (SecretStr, SecretStr("s3cret"), "secret"),
    (str, SecretStr("s3cret"), "text"),
    (list[SecretStr], [SecretStr("s3cret")], "[secret,...]"),
    (list[SecretStr], ["s3cret"], "[secret,...]"),              # written as text: the annotation makes it one
    (list[Token], [SecretStr("s3cret")], "[secret,...]"),
    (tuple[str, Token], ("s3cret", SecretStr("s3cret")), "[text,secret]"),
    (list[str], [SecretStr("s3cret")], "[text,...]"),
    (list[str], ["s3cret", SecretStr("s3cret")], "[text,...]"),
    ], ids = str)
@pytest.mark.parametrize("ask", ["--help", "--help-all"])
def test_a_positional_s_secret_default_is_never_in_the_help(ask: str, annotation: Any, default: Any, wording: str) -> None:
    def go(place = default) -> None: ...

    go.__annotations__["place"] = annotation
    result = Runner(Main(go), program = "app").invoke(ask)
    row = "secret text" if wording == "secret" else wording
    assert (result.exit_code, result.stdout, result.stderr) == (
        0, f"usage: app [<place: {wording}>]\n\nArguments\n  <place>, --place  {row}\n", "",
        )


class Without(CommandGroup):
    """The first."""

    def a(self) -> None:
        """No secret here."""


class WithKey(CommandGroup):
    """The second."""

    def b(self, *, key: Annotated[SecretStr, flag(short = "k")] = SecretStr("unset")) -> None:
        """A secret, by a flag no other command has."""


class Both(BaseApp, groups = [Without, WithKey]):
    """Both groups."""


@pytest.mark.parametrize(("argv", "expected"), [
    (["-ks3cret", "withkey", "b"], (
        "error: -k<secret> is not a flag of app\n"
        "usage: app <command>\n"
        "see: app --help\n"
        )),
    (["without", "a", "-ks3cret"], (
        'error: -k<secret> is not a flag of "app without a"\n'
        "usage: app without a\n"
        "see: app without a --help\n"
        )),
    (["without", "a", "-k", "s3cret"], (
        'error: -k is a flag of "app withkey b", not of "app without a"\n'
        "usage: app without a\n"
        "see: app without a --help\n"
        )),
    (["without", "a", "--key=s3cret"], (
        'error: --key is a flag of "app withkey b", not of "app without a"\n'
        "usage: app without a\n"
        "see: app without a --help\n"
        )),
    (["without", "a", "--key", "s3cret"], (
        'error: --key is a flag of "app withkey b", not of "app without a"\n'
        "usage: app without a\n"
        "see: app without a --help\n"
        )),
    ])
def test_a_secret_typed_for_another_command_s_flag_is_hidden(argv: list[str], expected: str) -> None:
    assert _stderr(Both, argv) == expected


class Safe(CommandGroup):
    """A secret flag in one command, none in the other."""

    def put(self, name: str, *, token: SecretStr = SecretStr("unset")) -> None:
        """Put a name."""

    def run(self, times: int = 1, *, tag: str = "") -> None:
        """Run it."""


class SafeKeeper(BaseApp, groups = [Safe]):
    """An app with a safe."""


@pytest.mark.parametrize(("argv", "problems"), [
    (["safe", "run", "--toen", "s3cret"], "error: --toen is not a flag of \"app safe run\"\n"),
    (["safe", "run", "--toen=s3cret"], "error: --toen is not a flag of \"app safe run\"\n"),
    (["safe", "run", "--toen", "s3cret", "-tag", "x"],
     "error: --toen is not a flag of \"app safe run\"\nerror: -tag is a word, so it takes two dashes\n"),
    #* A line whose fix keeps the secret where one goes has its fix, the same text typed for something else in it.
    (["safe", "put", "ana", "--toen", "ana"],
     "error: --toen is not a flag of \"app safe put\"\nwrite: app safe put ana --token <secret>\n"),
    ])
def test_a_secret_never_goes_to_the_flag_a_fix_guesses(argv: list[str], problems: str) -> None:
    result = Runner(Main(SafeKeeper), program = "app").invoke(argv, width = 200)
    assert (result.exit_code, result.stderr.partition("usage: ")[0]) == (2, problems)
    assert "s3cret" not in result.output


def numbered(n: int = 1, *, password: SecretStr = SecretStr("unset")) -> None:
    """A number, and a secret by name."""


def number_and_key(n: int, key: SecretStr) -> None:
    """A number, then a secret."""


@pytest.mark.parametrize(("app", "argv", "problem"), [
    (numbered, ["--password", "correct", "hunter2"], "error: <n>: the value typed is not an int\n"),
    (number_and_key, ["hunter2", "5"], "error: <n>: the value typed is not an int\n"),
    (number_and_key, ["hunter2"], "error: app needs <key>\nwrite: app <n> <key>\n"),
    (login, ["hunter2"], "error: app takes no arguments: the value typed is one too many\n"),
    (login, ["password", "=", "hunter2"], "error: app takes no arguments: the value typed is one too many\n"),
    (place_only, ["bob", "hunter2", "--", "more"],
     'error: app takes at most 2 arguments (<user>, <password>): "<secret>" is one too\nmany\n'),
    #* A value that is taken stays in the line, and one typed by name is quoted.
    (number_and_key, ["5"], "error: app needs <key>\nwrite: app 5 <key>\n"),
    (numbered, ["-n", "abc"], 'error: -n: "abc" is not an int\n'),
    ])
def test_a_value_refused_by_place_is_not_shown_where_a_secret_is_taken(
    app: Callable[..., object],
    argv: list[str],
    problem: str,
    ) -> None:
    assert _stderr(app, argv).partition("usage:")[0] == problem
