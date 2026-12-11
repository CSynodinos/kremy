"""
`Main(..., version = ...)`: `--version` typed alone, anywhere before `--`, prints the version and gives 0, as `--help`
does; for a function app and a class app alike.
"""
from typing import Any
import sys

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag, from_distribution
from kremy._help import get_help_display
from kremy.testing import Runner
from app_cases import app_with


def greet(name: str, /, *, loud: bool = False) -> str:
    """Say hello."""
    return f"Hello {name}"


class App(BaseApp):
    verbose: bool = flag(default = False)

    def check(self) -> str:
        return "ok"


class Deploy(CommandGroup[App]):
    def run(self, tag: str, /) -> str:
        return tag


@pytest.fixture(autouse = True)
def _program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["mycli"])


def run(cli: Main, argv: list[str]) -> tuple[int, str, str]:
    result = Runner(cli, program = "mycli").invoke(argv)
    return result.exit_code, result.stdout, result.stderr


@pytest.mark.parametrize("argv", [
    ["--version"], ["Ana", "--version"], ["--version", "Ana", "--loud"], ["--version", "--help"], ["--loud", "--version", "x"],
    ["Ana", "extra", "words", "--version"],         # nothing else on the line is read
    ])
def test_a_function_app_s_version(argv: list[str]) -> None:
    assert run(Main(greet, version = "1.4.0"), argv) == (0, "mycli 1.4.0\n", "")


@pytest.mark.parametrize("argv", [["--version"], ["deploy", "--version"], ["deploy", "run", "v1", "--version"], ["zzz", "--version"]])
def test_a_class_app_s_version(argv: list[str]) -> None:
    assert run(Main(app_with(App, [Deploy]), version = "2.0"), argv) == (0, "mycli 2.0\n", "")


def test_help_first_is_the_help() -> None:
    code, out, _ = run(Main(greet, version = "1.4.0"), ["--help", "--version"])
    assert (code, out.startswith("usage: mycli <name: text>")) == (0, True)


def test_after_dashes_it_is_a_positional() -> None:
    assert run(Main(greet, version = "1.4.0"), ["--", "--version"]) == (0, "Hello --version\n", "")


def test_it_takes_no_value() -> None:
    code, out, err = run(Main(greet, version = "1.4.0"), ["Ana", "--version=1"])
    assert (code, out) == (2, "")
    assert err.splitlines()[:2] == ["error: --version takes no value", "write: mycli Ana --version"]


def test_without_a_version_it_is_the_app_s_to_use() -> None:
    def show(*, version: str = "") -> str:
        return f"version {version}"

    assert run(Main(show), ["--version", "3"]) == (0, "version 3\n", "")
    code, _, err = run(Main(greet), ["Ana", "--version"])
    assert (code, err.splitlines()[0]) == (2, "error: --version is not a flag of mycli")


def test_from_the_installed_distribution(capsys: pytest.CaptureFixture[str]) -> None:
    from importlib.metadata import version

    assert run(Main(greet, version = from_distribution("enforced")), ["--version"]) == (
        0, f"mycli {version('enforced')}\n", "",
        )


def test_a_distribution_that_isn_t_installed(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(Main(greet, version = from_distribution("no-such-dist-xyz")), ["--version"])
    assert (code, out) == (1, "")
    assert err.splitlines()[0] == (
        'KremyDefinitionError: Main(version = from_distribution("no-such-dist-xyz")): the distribution '
        "no-such-dist-xyz isn't installed, so its version can't be read. Install it (pip install -e .), or give the "
        "version as text"
        )


# ── from_distribution(): the distribution that holds the app ──────────────────────────────────

def _in_module(module: str) -> Any:
    """`greet`'s twin, defined (as far as Python can tell) in a module of that name."""
    def hello(name: str, /) -> str:
        """Say hello."""
        return f"Hello {name}"

    hello.__module__ = module
    return hello


@pytest.mark.parametrize("module", ["enforced", "enforced._validator._wrapping"])    # anywhere in the package
def test_no_name_reads_the_distribution_that_holds_the_app(module: str) -> None:
    from importlib.metadata import version

    cli = Main(_in_module(module), version = from_distribution())
    assert run(cli, ["--version"]) == (0, f"mycli {version('enforced')}\n", "")


def test_no_name_for_a_class_app_reads_its_class_s_package() -> None:
    from importlib.metadata import version

    app = app_with(App, [Deploy])
    app.__module__ = "enforced.cli"
    assert run(Main(app, version = from_distribution()), ["--version"]) == (0, f"mycli {version('enforced')}\n", "")


def test_a_package_listed_twice_by_one_distribution_is_one(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.metadata as metadata

    #* An editable install lists its package once per file that names it.
    monkeypatch.setattr(metadata, "packages_distributions", lambda: {"shop": ["shop-cli", "shop-cli"]})
    monkeypatch.setattr(metadata, "version", lambda name: {"shop-cli": "2.1.0"}[name])
    assert run(Main(_in_module("shop.app"), version = from_distribution()), ["--version"]) == (0, "mycli 2.1.0\n", "")


@pytest.mark.parametrize(("module", "found", "message"), [
    (
        "__main__",
        {},
        "Main(version = from_distribution()): _in_module.<locals>.hello is defined in the script that is run, which is "
        'no installed package, so its distribution can\'t be found. Name it: from_distribution("mycli")',
        ),
    (
        "no_such_pkg_xyz.cli",
        {},
        "Main(version = from_distribution()): the package no_such_pkg_xyz (_in_module.<locals>.hello is defined in it) "
        "isn't installed by any distribution, so its version can't be read. Install it (pip install -e .), or give "
        "the version as text",
        ),
    (
        "shop.app",
        {"shop": ["shop-cli", "shop-core"]},
        'Main(version = from_distribution()): the package shop is provided by shop-cli and shop-core, so which '
        'version is meant is yours to say: from_distribution("shop-cli")',
        ),
    ])
def test_no_name_refused(monkeypatch: pytest.MonkeyPatch, module: str, found: dict[str, list[str]], message: str) -> None:
    import importlib.metadata as metadata

    if found:
        monkeypatch.setattr(metadata, "packages_distributions", lambda: found)
    code, out, err = run(Main(_in_module(module), version = from_distribution()), ["--version"])
    assert (code, out) == (1, "")
    assert err.splitlines()[0] == f"KremyDefinitionError: {message}"


def test_a_run_never_reads_the_distribution(capsys: pytest.CaptureFixture[str]) -> None:
    #* Read only when --version is typed: an app with no such distribution still runs.
    assert run(Main(greet, version = from_distribution("no-such-dist-xyz")), ["Ana"]) == (0, "Hello Ana\n", "")


@pytest.mark.parametrize(("version", "message"), [
    ("", 'Main(version = ...) takes the version as text ("1.4.0"), or from_distribution("mycli") to read it from the '
         "installed package; got empty text"),
    (14, 'Main(version = ...) takes the version as text ("1.4.0"), or from_distribution("mycli") to read it from the '
         "installed package; got an object of type int"),
    #* A class is named as one, as everywhere else: never "an object of type type".
    (int, 'Main(version = ...) takes the version as text ("1.4.0"), or from_distribution("mycli") to read it from the '
          "installed package; got the class int"),
    ])
def test_a_version_refused(version: object, message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        Main(greet, version = version)                              # type: ignore[arg-type]
    assert str(caught.value) == message


def test_a_flag_typed_version_is_refused_when_the_app_has_one() -> None:
    def show(*, version: str = "") -> None: ...

    def named(version: str) -> None: ...

    class Versioned(CommandGroup[App]):
        version: str = ""

        def go(self) -> None: ...

    note = "would be typed --version, which kremy keeps for the app's version (Main(..., version = ...)). Rename it"
    for app, items, owner in ((show, None, "show"), (named, None, "named"), (App, [Versioned], "Versioned")):
        with pytest.raises(KremyDefinitionError) as caught:
            Main(app_with(app, items) if items is not None else app, version = "1")     # type: ignore[arg-type]
        assert str(caught.value) == f"{owner}: version {note}"


def test_the_help_lists_it_with_the_flags_typed_anywhere() -> None:
    from kremy._spec import get_function_spec

    function_help = get_help_display(get_function_spec(greet), program = "mycli", version = True)
    assert [row.name for row in function_help.flags] == ["--loud", "--version"]
    cli = Main(app_with(App, [Deploy]), version = "2.0")
    assert cli._app is not None
    for path in ((), ("deploy",), ("deploy", "run")):
        shown = get_help_display(cli._app.node(path), program = "mycli", version = True)
        assert dict(shown.flag_groups)["Global flags"][-1].name == "--version", path
    assert [row.name for row in get_help_display(get_function_spec(greet), program = "mycli").flags] == ["--loud"]


def test_a_class_app_s_command_named_version_is_no_flag() -> None:
    class Named(BaseApp):
        def version(self) -> str:
            return "the command"

    cli = Main(Named, version = "9")
    assert (run(cli, ["version"]), run(cli, ["--version"])) == (
        (0, "the command\n", ""), (0, "mycli 9\n", ""),
        )


@pytest.mark.parametrize("name", [3, "", "   ", ["mycli"]])          # None is no name: the app's distribution
def test_a_distribution_name_is_non_empty_text(name: Any) -> None:
    with pytest.raises(InvalidDataError) as caught:
        from_distribution(name)
    assert "name" in str(caught.value) and "<Function from_distribution>" in str(caught.value)
