"""
`Fail` and `UsageError`: an app ends a command on purpose. `Fail` is `error: <message>`, exit 1, no traceback (with
`KREMY_DEBUG`, the traceback too); `UsageError` is a command-line mistake only the app can see, worded as kremy's
own: `error:`, the usage line, `see:`, exit 2.
"""
from datetime import date
from typing import Any
import sys

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, CommandGroup, Fail, Main, UsageError, flag
from kremy._errors import FailDisplay
from kremy.testing import Runner, plain_text
from cases.app_cases import app_with


@pytest.fixture(autouse = True)
def _posix_forms(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """
    The messages as on Linux and macOS (`python3 app.py`, shlex's quoting): Windows' forms are tested by name. Not for a
    test with `tmp_path`: pytest reads `sys.platform` to make its folders, and would call `os.getuid` on Windows.
    """
    if "tmp_path" in request.fixturenames:
        return
    monkeypatch.setattr(sys, "platform", "linux")


@pytest.fixture(autouse = True)
def _program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["app.py"])
    monkeypatch.delenv("KREMY_DEBUG", raising = False)


def run(cli: Main, argv: list[str]) -> tuple[int, str, str]:
    result = Runner(cli, program = "app.py").invoke(argv)
    return result.exit_code, result.stdout, result.stderr


def deploy(release: str, /) -> str:
    """Deploy a release."""
    if release != "v1.4":
        raise Fail(f"release {release} not found")
    return f"deployed {release}"


def report(*, since: date, until: date) -> str:
    """Report what happened between two dates."""
    if since > until:
        raise UsageError("--since is after --until: swap them")
    return f"{since} to {until}"


def test_fail_is_its_message_and_1() -> None:
    assert run(Main(deploy), ["v9"]) == (1, "", "error: release v9 not found\n")
    assert run(Main(deploy), ["v1.4"]) == (0, "deployed v1.4\n", "")


def test_fail_with_debug_shows_its_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KREMY_DEBUG", "1")
    code, out, err = run(Main(deploy), ["v9"])
    assert (code, out) == (1, "")
    assert err.startswith("error: release v9 not found\n\nTraceback (most recent call last):\n")
    assert err.endswith("kremy.Fail: release v9 not found\n")


def test_usage_error_is_worded_as_kremy_s_own() -> None:
    assert run(Main(report), ["--since", "2026-12-07", "--until", "2026-12-01"]) == (
        2,
        "",
        "error: --since is after --until: swap them\n"
        "usage: python3 app.py --since <date> --until <date>\n"
        "see: python3 app.py --help\n",
        )


async def wait(seconds: int, /) -> None:
    """Wait, or refuse to."""
    raise Fail(f"won't wait {seconds}s")


def test_fail_from_an_async_command() -> None:
    assert run(Main(wait), ["3"]) == (1, "", "error: won't wait 3s\n")


class App(BaseApp):
    verbose: bool = flag(default = False)

    def report(self, *, since: date, until: date) -> str:
        raise UsageError("--since is after --until: swap them")


class Deploy(CommandGroup[App]):
    def run(self, release: str, /) -> str:
        raise Fail(f"release {release} not found")


def test_a_class_app_fails_and_refuses_too() -> None:
    cli = Main(app_with(App, [Deploy]))
    assert run(cli, ["deploy", "run", "v9"]) == (1, "", "error: release v9 not found\n")
    assert run(cli, ["report", "--since", "2026-12-07", "--until", "2026-12-01"]) == (
        2,
        "",
        "error: --since is after --until: swap them\n"
        "usage: python3 app.py report --since <date> --until <date> [--verbose]\n"
        "see: python3 app.py report --help\n",
        )


def test_a_fail_s_box_on_a_terminal() -> None:
    assert FailDisplay(message = "release v9 not found").render(width = 40, colour = False) == (
        "error: release v9 not found\n"
        )
    boxed = FailDisplay(message = "release v9 not found").render(width = 40, colour = True)
    assert boxed.splitlines()[0].startswith("\x1b[1;31m╭─\x1b[0m\x1b[1;31m Error \x1b[0m")
    assert "release v9 not found" in boxed.splitlines()[1]


def test_fail_and_usage_error_are_kremy_s() -> None:
    assert (Fail.__module__, UsageError.__module__) == ("kremy", "kremy")
    assert Fail("x").message == "x" and isinstance(UsageError("y"), Exception)


# ── what the app passes in: enforced checks the message ───────────────────────────────────────

@pytest.mark.parametrize("kind", [Fail, UsageError])
@pytest.mark.parametrize("message", [3, None, ["a"], "", "   "])
def test_a_failure_s_message_is_non_empty_text(kind: type[Exception], message: Any) -> None:
    with pytest.raises(InvalidDataError) as caught:
        kind(message)
    assert "message" in str(caught.value) and kind.__name__ in str(caught.value)


@pytest.mark.parametrize("kind", [Fail, UsageError])
def test_a_failure_still_carries_its_message_and_pickles(kind: type[Fail | UsageError]) -> None:
    import pickle

    failure = pickle.loads(pickle.dumps(kind("release v9 not found")))
    assert (type(failure), failure.message, str(failure)) == (kind, "release v9 not found", "release v9 not found")


def test_a_command_that_raises_a_failure_with_no_text_is_the_app_s_bug(capsys: pytest.CaptureFixture[str]) -> None:
    def deploy() -> str:
        raise Fail("")

    assert Main(deploy)([]) == 1
    out, err = capsys.readouterr()
    assert out == "" and "InvalidDataError" in err and not err.startswith("error:")


def _failing(error: type[Fail] | type[UsageError], message: str) -> Main:
    def command() -> None:
        raise error(message)

    return Main(command)


_CONTROLS = "a\x1b]0;evil\x07b\x9bc"


@pytest.mark.parametrize(("error", "message", "shown"), [
    (Fail, "first\nsecond", "error: first\nsecond\n"),
    (Fail, "first\r\nsecond", "error: first\nsecond\n"),
    (Fail, _CONTROLS, "error: a\\x1b]0;evil\\x07b\\x9bc\n"),
    (UsageError, "first\nsecond", "error: first\nsecond\nusage: python3 app.py\nsee: python3 app.py --help\n"),
    (UsageError, _CONTROLS,
     "error: a\\x1b]0;evil\\x07b\\x9bc\nusage: python3 app.py\nsee: python3 app.py --help\n"),
    ])
def test_an_app_s_message_keeps_its_lines_and_sends_no_code(
    error: type[Fail] | type[UsageError],
    message: str,
    shown: str,
    ) -> None:
    assert run(_failing(error, message), [])[2] == shown


def test_a_failure_s_box_and_traceback_send_no_code_either(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KREMY_DEBUG", "1")
    boxed = plain_text(Runner(_failing(Fail, _CONTROLS), program = "app.py").invoke([], terminal = True).stderr)
    assert "a\\x1b]0;evil\\x07b\\x9bc" in boxed.splitlines()[1]
    assert boxed.splitlines()[-1] == "kremy.Fail: a\\x1b]0;evil\\x07b\\x9bc"
