"""
The completion scripts: each shell's script as printed, against its golden file (the script for the command `mycli`),
and each one run by its real shell against a fake app: an executable that records what it was asked (the request and
its words) and prints canned lines. A shell that isn't installed skips its tests, saying so; none runs on
Windows. One test runs a real kremy app through bash, from the script it prints to the candidates it offers.

`python tests/completion/test_completion_scripts.py` writes the golden files again, when a script changes on purpose.
"""
from collections.abc import Callable, Iterator
from pathlib import Path
import json
import os
import select
import shutil
import subprocess
import sys
import time

import pytest

from kremy._completion.scripts import script_for


GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "completion"
SHELLS = ("bash", "zsh", "fish")
#* The fake app's name: not `mycli`, which fish completes as the MySQL client from its own completions; a `-` makes
#* the function's name differ from the command's.
FAKE = "kremy-demo"
#* Plain candidates with a space, a `:` and descriptions (one empty), then the shell's own file listing.
CANNED = "plain\tdeploy now\tDeploy the app\nplain\tstatus\t\nplain\thttp://x:1/a b\tA URL\nfile\t\t\n"

_RESPONDER = '''
import json
import os
import sys

with open(os.environ["FAKE_RECORD"], "w", encoding = "utf-8") as record:
    json.dump([os.environ.get("KREMY_COMPLETE"), os.environ.get("_KREMY_COMPLETE_WORDS")], record)
with open(os.environ["FAKE_ANSWER"], "rb") as answer:
    sys.stdout.buffer.write(answer.read())
'''

_POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32", reason = "bash, zsh and fish are tested on Linux and macOS")


def _needs(shell: str) -> str:
    """
    The shell's path; without it the test is skipped, saying so, and fails where every shell must be there
    (`KREMY_TESTS_NEED_SHELLS`, set by the CI).
    """
    path = shutil.which(shell)
    if path is None:
        if os.environ.get("KREMY_TESTS_NEED_SHELLS"):
            pytest.fail(f"{shell} is not installed, and KREMY_TESTS_NEED_SHELLS says it must be")
        pytest.skip(f"{shell} is not installed")
    return path


@pytest.mark.parametrize("shell", SHELLS)
def test_the_script_is_its_golden_file(shell: str) -> None:
    assert script_for(shell, "mycli") == (GOLDEN / f"{shell}.txt").read_text(encoding = "utf-8")


def test_an_unknown_shell_raises() -> None:
    with pytest.raises(KeyError, match = "tcsh"):
        script_for("tcsh", "mycli")


@pytest.mark.parametrize(
    ("shell", "command", "quoted", "function"),
    [
        ("bash", "my-cli", "'my-cli'", "_my_2d_cli_kremy_complete"),
        ("bash", "my_cli", "'my_cli'", "_my_cli_kremy_complete"),
        ("bash", "it's", "'it'\\''s'", "_it_27_s_kremy_complete"),
        ("zsh", "it's", "'it'\\''s'", "_it_27_s_kremy_complete"),
        ("fish", "it's\\x", "'it\\'s\\\\x'", "_it_27_s_5c_x_kremy_complete"),
        ],
    )
def test_the_command_is_quoted_and_the_function_named_from_it(
    shell: str,
    command: str,
    quoted: str,
    function: str,
    ) -> None:
    script = script_for(shell, command)
    assert quoted in script
    assert f"{function}()" in script or f"function {function}\n" in script


#* The fake app and the shells' sessions.


@pytest.fixture
def fake(tmp_path: Path) -> "Fake":
    return Fake(tmp_path)


class Fake:
    """A fake app on `PATH` in a folder of its own, with a working folder holding `a dir/` and `file one`."""

    def __init__(self, root: Path) -> None:
        self.bin = root / "bin"
        self.work = root / "work"
        self.record = root / "record.json"
        self.answer = root / "answer.txt"
        self.bin.mkdir()
        (self.work / "a dir").mkdir(parents = True)
        (self.work / "file one").write_text("")
        responder = root / "responder.py"
        responder.write_text(_RESPONDER, encoding = "utf-8")
        if sys.platform == "win32":
            (self.bin / f"{FAKE}.cmd").write_text(f'@"{sys.executable}" "{responder}" %*\n', encoding = "utf-8")
        else:
            shim = self.bin / FAKE
            shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{responder}" "$@"\n', encoding = "utf-8")
            shim.chmod(0o755)
        self.answers(CANNED)

    def answers(self, text: str) -> None:
        """What the fake app prints on its next request."""
        self.answer.write_text(text, encoding = "utf-8", newline = "")

    def script(self, shell: str) -> Path:
        """The shell's script for the fake app, in a file."""
        path = self.work.parent / f"script.{shell}"
        path.write_text(script_for(shell, FAKE), encoding = "utf-8", newline = "")
        return path

    def env(self) -> dict[str, str]:
        """The shells' environment: the fake app first on `PATH`, and where it records and reads."""
        env = dict(os.environ)
        for name in ("KREMY_COMPLETE", "_KREMY_COMPLETE_WORDS"):
            env.pop(name, None)
        env["PATH"] = os.pathsep.join([str(self.bin), env.get("PATH", "")])
        env["FAKE_RECORD"] = str(self.record)
        env["FAKE_ANSWER"] = str(self.answer)
        return env

    def asked(self) -> tuple[str, str]:
        """The request the fake app received last, and its words, one a line."""
        request, words = json.loads(self.record.read_text(encoding = "utf-8"))
        return request, words

    def run(self, argv: list[str]) -> str:
        """`argv` run in the working folder, its output."""
        if self.record.exists():
            self.record.unlink()
        done = subprocess.run(
            argv,
            cwd = self.work,
            env = self.env(),
            capture_output = True,
            text = True,
            encoding = "utf-8",
            timeout = 60,
            )
        assert done.returncode == 0, done.stderr
        assert done.stderr == ""
        return done.stdout


#* bash: the registered function called with COMP_WORDS as bash splits them (at `=` and `:` too), COMPREPLY printed.

_BASH_DRIVER = r'''
source "$1"
COMP_LINE=$2
COMP_POINT=${#COMP_LINE}
shift 2
COMP_WORDS=("$@")
COMP_CWORD=$(( $# - 1 ))
_kremy_2d_demo_kremy_complete kremy-demo
for candidate in "${COMPREPLY[@]}"; do printf '%s\0' "$candidate"; done
printf 'leaked:%s%s' "${KREMY_COMPLETE-}" "${_KREMY_COMPLETE_WORDS-}"
'''

#* What bash gives each canned plain candidate when the word isn't quoted: escaped as bash reads it.
_BASH_PLAIN = ["deploy\\ now", "status", "http://x:1/a\\ b"]


def _bash(fake: Fake, line: str, *comp_words: str) -> list[str]:
    """The candidates bash's script offers for `line`, as bash splits it into `comp_words`."""
    script = str(fake.script("bash"))
    out = fake.run([_needs("bash"), "--norc", "--noprofile", "-c", _BASH_DRIVER, "_", script, line, *comp_words])
    *candidates, leaked = out.split("\0")
    assert leaked == "leaked:"
    return candidates


@_POSIX_ONLY
@pytest.mark.parametrize(
    ("line", "comp_words", "words", "candidates"),
    [
        ("kremy-demo dep", ["kremy-demo", "dep"], "dep", _BASH_PLAIN),
        ("kremy-demo dep ", ["kremy-demo", "dep", ""], "dep\n", [*_BASH_PLAIN, "a\\ dir/", "file\\ one"]),
        ("kremy-demo fi", ["kremy-demo", "fi"], "fi", [*_BASH_PLAIN, "file\\ one"]),
        #* readline replaces what follows the last `:`: the URL loses what is typed before it
        (
            "kremy-demo --url http://x:1",
            ["kremy-demo", "--url", "http", ":", "//x", ":", "1"],
            "--url\nhttp://x:1",
            ["deploy\\ now", "status", "1/a\\ b"],
            ),
        (
            "kremy-demo --url http:",
            ["kremy-demo", "--url", "http", ":"],
            "--url\nhttp:",
            ["deploy\\ now", "status", "//x:1/a\\ b"],
            ),
        ("kremy-demo a=b ", ["kremy-demo", "a", "=", "b", ""], "a=b\n", [*_BASH_PLAIN, "a\\ dir/", "file\\ one"]),
        ("kremy-demo a= b", ["kremy-demo", "a", "=", "b"], "a=\nb", _BASH_PLAIN),
        #* a quoted word is read as bash reads it; in an open quote, a candidate goes in as it is
        ("kremy-demo \"a b\" 'c", ["kremy-demo", '"a b"', "'c"], "a b\nc", ["deploy now", "status", "http://x:1/a b"]),
        ("kremy-demo a\\ b c", ["kremy-demo", "a\\ b", "c"], "a b\nc", _BASH_PLAIN),
        #* a word that could run something is passed as typed, never read
        ("kremy-demo \"$(x)\" c", ["kremy-demo", '"$(x)"', "c"], '"$(x)"\nc', _BASH_PLAIN),
        ],
    )
def test_bash_asks_for_the_words_and_offers_the_candidates(
    fake: Fake,
    line: str,
    comp_words: list[str],
    words: str,
    candidates: list[str],
    ) -> None:
    offered = _bash(fake, line, *comp_words)
    assert offered[:3] + sorted(offered[3:]) == candidates
    assert fake.asked() == ("bash_complete", words)


@_POSIX_ONLY
def test_bash_lists_directories_only_for_dir(fake: Fake) -> None:
    fake.answers("dir\t\t\n")
    assert _bash(fake, "kremy-demo ", "kremy-demo", "") == ["a\\ dir/"]


@_POSIX_ONLY
@pytest.mark.parametrize(("typed", "answer", "offered"), [
    ("http:", "http://x:1", "//x:1"),
    ("a:b@c:", "a:b@c:d", "d"),
    ("a@b@c", "a@b@cd", "@cd"),
    ("ana@", "ana@ex.org", "@ex.org"),
    ('"a:b', "a:bc", "a:bc"),
    ])
def test_bash_3_2_leaves_a_word_whole_and_replaces_its_end(fake: Fake, typed: str, answer: str, offered: str) -> None:
    #* macOS's bash: `:`, `=` and `@` don't split COMP_WORDS there. Its version is written in, whatever bash runs this.
    fake.answers(f"plain\t{answer}\t\n")
    script = fake.script("bash")
    script.write_text(script.read_text(encoding = "utf-8").replace("BASH_VERSINFO < 4", "3 < 4"), encoding = "utf-8")
    argv = [_needs("bash"), "--norc", "--noprofile", "-c", _BASH_DRIVER, "_", str(script), f"kremy-demo {typed}"]
    assert fake.run([*argv, "kremy-demo", typed]).split("\0")[:-1] == [offered]


@_POSIX_ONLY
def test_bash_offers_nothing_when_the_app_answers_nothing(fake: Fake) -> None:
    fake.answers("")
    assert _bash(fake, "kremy-demo fi", "kremy-demo", "fi") == []
    assert fake.asked() == ("bash_complete", "fi")


#* bash and zsh at a terminal: the line typed, TAB pressed, then the line run as `printf '%s\0' <line> > typed`, so
#* the words the shell reads from what the completion inserted are compared, quoting and all.


def _typed(fake: Fake, argv: list[str], setup: str, line: str) -> list[str]:
    """`line` typed into an interactive shell after `setup`, then TAB: the words of the line it leaves."""
    import pty                                      # POSIX only; the tests using it are skipped on Windows

    result = fake.work.parent / "typed"
    controller, terminal = pty.openpty()
    shell = subprocess.Popen(
        argv,
        cwd = fake.work,
        env = {**fake.env(), "TERM": "dumb", "ZDOTDIR": str(fake.work.parent)},
        stdin = terminal,
        stdout = terminal,
        stderr = terminal,
        start_new_session = True,
        )
    os.close(terminal)

    shown = bytearray()

    def drain(until: Callable[[], bool], seconds: float) -> None:
        end = time.monotonic() + seconds
        while not until() and time.monotonic() < end:
            if select.select([controller], [], [], 0.05)[0]:
                try:
                    shown.extend(os.read(controller, 65536))
                except OSError:
                    return

    try:
        #* the marker is printed only once the setup has run (the line echoed shows `kremy%s`)
        os.write(controller, setup.encode() + b"; printf 'kremy%s\\n' -ready\n")
        drain(lambda: b"kremy-ready" in shown, 10.0)
        os.write(controller, line.encode() + b"\t")
        drain(fake.record.exists, 10.0)
        drain(lambda: False, 0.3)
        #* Ctrl-A, the command put before the line, Ctrl-E, its output sent to a file, then a file saying it's done
        done = result.with_suffix(".done")
        os.write(controller, f"\x01printf '%s\\0' \x05 > '{result}'; : > '{done}'\n".encode())
        drain(done.exists, 10.0)
        os.write(controller, b"exit\n")
        drain(lambda: shell.poll() is not None, 5.0)
    finally:
        shell.kill()
        shell.wait()
        os.close(controller)
    assert result.exists(), "the shell never ran the completed line"
    return result.read_text(encoding = "utf-8").split("\0")[:-1]


@_POSIX_ONLY
@pytest.mark.parametrize(
    ("answer", "line", "words", "typed"),
    [
        ("plain\tdeploy now\tDeploy the app\n", "kremy-demo dep", "dep", ["kremy-demo", "deploy now"]),
        (
            "plain\thttp://x:1/a b\tA URL\n",
            "kremy-demo --url http:",
            "--url\nhttp:",
            ["kremy-demo", "--url", "http://x:1/a b"],
            ),
        ("plain\tq one\t\n", "kremy-demo \"q", "q", ["kremy-demo", "q one"]),
        ("file\t\t\n", "kremy-demo fi", "fi", ["kremy-demo", "file one"]),
        ("dir\t\t\n", "kremy-demo ", "", ["kremy-demo", "a dir/"]),
        ("", "kremy-demo fi", "fi", ["kremy-demo", "fi"]),
        ],
    )
def test_bash_at_a_terminal(fake: Fake, answer: str, line: str, words: str, typed: list[str]) -> None:
    fake.answers(answer)
    setup = f"bind 'set bell-style none'; source {fake.script('bash')}"
    assert _typed(fake, [_needs("bash"), "--norc", "--noprofile", "-i"], setup, line) == typed
    assert fake.asked() == ("bash_complete", words)


#* The left arrow, as Ctrl-B: the cursor put back inside the word before TAB.
_LEFT = "\x02"


@_POSIX_ONLY
@pytest.mark.parametrize(
    ("answer", "line", "words", "typed"),
    [
        #* a file with a `:` or a `=` in its name, which readline takes for the start of another word
        ("file\t\t\n", "kremy-demo co:l", "co:l", ["kremy-demo", "co:lon.txt"]),
        ("file\t\t\n", "kremy-demo ./eq=s", "./eq=s", ["kremy-demo", "./eq=sign.txt"]),
        ("file\t\t\n", "kremy-demo 'co:l", "co:l", ["kremy-demo", "co:lon.txt"]),
        ("file\t\t\n", "kremy-demo co\\:l", "co:l", ["kremy-demo", "co:lon.txt"]),
        #* an `@`, which readline replaces with what follows it
        ("file\t\t\n", "kremy-demo icon@2", "icon@2", ["kremy-demo", "icon@2x.png"]),
        ("plain\t@team one\t\n", "kremy-demo @t", "@t", ["kremy-demo", "@team one"]),
        ("plain\tana@ex.org\t\n", "kremy-demo ana@", "ana@", ["kremy-demo", "ana@ex.org"]),
        ("plain\ta:b@c:d\t\n", "kremy-demo a:b@c:", "a:b@c:", ["kremy-demo", "a:b@c:d"]),
        ("plain\ta@b@cd\t\n", "kremy-demo a@b@c", "a@b@c", ["kremy-demo", "a@b@cd"]),
        #* a quote opened inside the word
        ("file\t\t\n", 'kremy-demo sub"/in', "sub/in", ["kremy-demo", "sub/inner.txt"]),
        ("file\t\t\n", "kremy-demo sub'/in", "sub/in", ["kremy-demo", "sub/inner.txt"]),
        ("plain\tdeploy now\t\n", 'kremy-demo de"pl', "depl", ["kremy-demo", "deploy now"]),
        ("plain\tdeploy now\t\n", 'kremy-demo "de"pl', "depl", ["kremy-demo", "deploy now"]),
        ("plain\ta:b c\t\n", 'kremy-demo a:"b', "a:b", ["kremy-demo", "a:b c"]),
        #* a choice the shell would read otherwise in an open quote
        ("plain\tdo$HOME`x`\\\"q\t\n", 'kremy-demo "do', "do", ["kremy-demo", 'do$HOME`x`\\"q']),
        ("plain\tqu'ote $x\t\n", "kremy-demo 'qu", "qu", ["kremy-demo", "qu'ote $x"]),
        ("plain\tdo$HOME'x\t\n", "kremy-demo do", "do", ["kremy-demo", "do$HOME'x"]),
        #* the cursor inside the word: only what is before it is asked about
        ("plain\tdeploy\t\n", f"kremy-demo dex{_LEFT}", "de", ["kremy-demo", "deployx"]),
        ("plain\tb:cd\t\n", f"kremy-demo a b:cx y{_LEFT * 3}", "a\nb:c", ["kremy-demo", "a", "b:cdx", "y"]),
        ],
    )
def test_bash_at_a_terminal_with_the_hard_words(
    fake: Fake,
    answer: str,
    line: str,
    words: str,
    typed: list[str],
    ) -> None:
    for name in ("co:lon.txt", "eq=sign.txt", "icon@2x.png"):
        (fake.work / name).write_text("")
    (fake.work / "sub").mkdir()
    (fake.work / "sub" / "inner.txt").write_text("")
    fake.answers(answer)
    #* `set -u`, as some have it in their own shell: nothing the script reads may be unset.
    setup = f"bind 'set bell-style none'; set -u; source {fake.script('bash')}"
    assert _typed(fake, [_needs("bash"), "--norc", "--noprofile", "-i"], setup, line) == typed
    assert fake.asked() == ("bash_complete", words)


@_POSIX_ONLY
def test_two_commands_a_character_apart_have_a_function_each(fake: Fake) -> None:
    scripts = [fake.work / name for name in ("one", "two")]
    for path, command in zip(scripts, ("my-cli", "my_cli")):
        path.write_text(script_for("bash", command), encoding = "utf-8")
    out = fake.run([
        _needs("bash"), "--norc", "--noprofile", "-c", 'source "$1"; source "$2"; complete -p my-cli my_cli', "_",
        *map(str, scripts),
        ])
    assert [line.split("-F ")[1] for line in out.splitlines()] == [
        "_my_2d_cli_kremy_complete my-cli", "_my_cli_kremy_complete my_cli",
        ]


#* zsh: its syntax checked, then completed at a terminal (compinit loaded, nothing of the user's).


@_POSIX_ONLY
def test_zsh_reads_the_script(fake: Fake) -> None:
    fake.run([_needs("zsh"), "-n", str(fake.script("zsh"))])


@_POSIX_ONLY
@pytest.mark.parametrize(
    ("answer", "line", "words", "typed"),
    [
        ("plain\tdeploy now\tDeploy the app\n", "kremy-demo dep", "dep", ["kremy-demo", "deploy now"]),
        ("plain\tstatus\t\n", "kremy-demo \"a b\" st", "a b\nst", ["kremy-demo", "a b", "status"]),
        ("plain\thttp://x:1/a b\tA URL\n", "kremy-demo --url h", "--url\nh", ["kremy-demo", "--url", "http://x:1/a b"]),
        ("file\t\t\n", "kremy-demo fi", "fi", ["kremy-demo", "file one"]),
        ("dir\t\t\n", "kremy-demo ", "", ["kremy-demo", "a dir"]),
        ("", "kremy-demo fi", "fi", ["kremy-demo", "fi"]),
        ],
    )
def test_zsh_at_a_terminal(fake: Fake, answer: str, line: str, words: str, typed: list[str]) -> None:
    fake.answers(answer)
    setup = f"bindkey -e; unsetopt beep; autoload -U compinit; compinit -u -D; source {fake.script('zsh')}"
    assert _typed(fake, [_needs("zsh"), "-f", "-i"], setup, line) == typed
    assert fake.asked() == ("zsh_complete", words)


@_POSIX_ONLY
def test_zsh_with_the_cursor_inside_the_word(fake: Fake) -> None:
    fake.answers("plain\tdeploy\t\n")
    setup = (
        "bindkey -e; unsetopt beep; setopt complete_in_word; autoload -U compinit; compinit -u -D; "
        f"source {fake.script('zsh')}"
        )
    line = f"kremy-demo --x dey{_LEFT}"
    assert _typed(fake, [_needs("zsh"), "-f", "-i"], setup, line) == ["kremy-demo", "--x", "deploy"]
    assert fake.asked() == ("zsh_complete", "--x\nde")


#* fish: `complete -C` gives each candidate with its description, as fish lists them.

_FISH_DRIVER = """
source $argv[1]
complete -C $argv[2]
if set -q KREMY_COMPLETE; or set -q _KREMY_COMPLETE_WORDS
    echo leaked
end
"""


@_POSIX_ONLY
@pytest.mark.parametrize(
    ("line", "words", "candidates"),
    [
        ("kremy-demo dep", "dep", ["deploy now\tDeploy the app"]),
        (
            "kremy-demo ",
            "",
            ["a dir/", "deploy now\tDeploy the app", "file one", "http://x:1/a b\tA URL", "status"],
            ),
        ("kremy-demo --url http://x:1", "--url\nhttp://x:1", ["http://x:1/a b\tA URL"]),
        ("kremy-demo a=b \"x y\" 'st", "a=b\nx y\nst", ["status"]),
        ("kremy-demo a\\ b fi", "a b\nfi", ["file one"]),
        ],
    )
def test_fish_asks_for_the_words_and_offers_the_candidates(
    fake: Fake,
    line: str,
    words: str,
    candidates: list[str],
    ) -> None:
    out = fake.run([_needs("fish"), "--no-config", "-c", _FISH_DRIVER, str(fake.script("fish")), line])
    assert sorted(out.splitlines()) == candidates
    assert fake.asked() == ("fish_complete", words)


@_POSIX_ONLY
@pytest.mark.parametrize(
    ("answer", "line", "candidates"),
    [
        ("dir\t\t\n", "kremy-demo ", ["a dir/\tDirectory"]),
        ("", "kremy-demo fi", []),
        ],
    )
def test_fish_lists_directories_and_falls_back_to_nothing(
    fake: Fake,
    answer: str,
    line: str,
    candidates: list[str],
    ) -> None:
    fake.answers(answer)
    out = fake.run([_needs("fish"), "--no-config", "-c", _FISH_DRIVER, str(fake.script("fish")), line])
    assert out.splitlines() == candidates


#* A real kremy app, through bash: the script it prints, then TAB after its name.

_APP = '''#!{python}
from kremy import BaseApp, Main


class App(BaseApp):
    """A shop."""

    def deploy(self) -> None:
        """Deploy the shop."""

    def status(self) -> None:
        """Show the shop's status."""


Main(App)()
'''


@pytest.fixture
def app_on_path(tmp_path: Path) -> Iterator[dict[str, str]]:
    """`mycli`, a kremy app run from this checkout, first on `PATH`: the environment to run it in."""
    import kremy

    (tmp_path / "bin").mkdir()
    app = tmp_path / "bin" / "mycli"
    app.write_text(_APP.format(python = sys.executable), encoding = "utf-8")
    app.chmod(0o755)
    env = {name: value for name, value in os.environ.items() if name not in ("KREMY_COMPLETE", "_KREMY_COMPLETE_WORDS")}
    root = str(Path(kremy.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [root, env.get("PYTHONPATH", "")]))
    env["PATH"] = os.pathsep.join([str(tmp_path / "bin"), env.get("PATH", "")])
    yield env


@_POSIX_ONLY
def test_a_kremy_app_completes_its_commands_in_bash(tmp_path: Path, app_on_path: dict[str, str]) -> None:
    bash = _needs("bash")
    printed = subprocess.run(
        ["mycli"],
        env = {**app_on_path, "KREMY_COMPLETE": "bash"},
        capture_output = True,
        text = True,
        timeout = 60,
        )
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout == script_for("bash", "mycli")
    driver = (
        'eval "$1"; COMP_LINE="mycli "; COMP_POINT=6; COMP_WORDS=(mycli ""); COMP_CWORD=1; '
        '_mycli_kremy_complete mycli; printf "%s\\n" "${COMPREPLY[@]}"'
        )
    offered = subprocess.run(
        [bash, "--norc", "--noprofile", "-c", driver, "_", printed.stdout],
        env = app_on_path,
        cwd = tmp_path,
        capture_output = True,
        text = True,
        timeout = 60,
        )
    assert offered.returncode == 0, offered.stderr
    assert sorted(offered.stdout.splitlines()) == ["deploy", "status"]


if __name__ == "__main__":
    GOLDEN.mkdir(parents = True, exist_ok = True)
    for each in SHELLS:
        (GOLDEN / f"{each}.txt").write_text(script_for(each, "mycli"), encoding = "utf-8", newline = "")
