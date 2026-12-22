"""
`Main(..., version = ...)`: `--version` typed alone, anywhere before `--`, prints the version and gives 0, as `--help`
does; for a function app and a class app alike.
"""
from pathlib import Path
from typing import Any
import json
import sys

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag, from_distribution
from kremy._help import build_help_display
from kremy._spec import AppSpec
from kremy.testing import Runner
from cases.app_cases import app_with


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


@pytest.mark.parametrize("word", ["--help", "-h", "--help-all", "--help_all"])
def test_help_first_is_the_help(word: str) -> None:
    code, out, _ = run(Main(greet, version = "1.4.0"), [word, "--version"])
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


def test_kremy_debug_shows_the_traceback_of_a_version_that_can_t_be_read() -> None:
    cli = Main(greet, version = from_distribution("no-such-dist-xyz"))
    result = Runner(cli, program = "mycli").invoke("--version", env = {"KREMY_DEBUG": "1"})
    assert result.exit_code == 1 and "Traceback (most recent call last):" in result.stderr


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


class _Dist:
    """An installed distribution as `importlib.metadata` gives one: its name, its files, its `direct_url.json`."""

    def __init__(self, name: str, *, root: Path, files: tuple[str, ...] = (), editable: Path | None = None) -> None:
        from importlib.metadata import PackagePath

        self.metadata = {"Name": name}
        self.files = [PackagePath(file) for file in files]
        self._root, self._editable = root, editable

    def locate_file(self, path: object) -> Path:
        return self._root / str(path)

    def read_text(self, filename: str) -> str | None:
        if filename != "direct_url.json" or self._editable is None:
            return None
        return json.dumps({"url": self._editable.as_uri(), "dir_info": {"editable": True}})


def _installed(monkeypatch: pytest.MonkeyPatch, dists: list[_Dist], by_package: dict[str, list[str]]) -> None:
    """The environment as `importlib.metadata` reads it: these distributions, and the top-level map."""
    import importlib.metadata as metadata

    monkeypatch.setattr(metadata, "distributions", lambda: iter(dists))
    monkeypatch.setattr(metadata, "packages_distributions", lambda: by_package)
    monkeypatch.setattr(metadata, "version", lambda name: {dist.metadata["Name"]: "3.0.0" for dist in dists}[name])


def _module(monkeypatch: pytest.MonkeyPatch, name: str, file: Path) -> None:
    """A module of that name, loaded from that file."""
    import types

    loaded = types.ModuleType(name)
    loaded.__file__ = str(file)
    monkeypatch.setitem(sys.modules, name, loaded)


def test_an_editable_install_of_any_backend_is_found_by_its_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    #* hatchling, uv_build, flit and pdm write no top-level names for an editable install: the folder says it.
    _module(monkeypatch, "shop.app", tmp_path / "src" / "shop" / "app.py")
    _installed(monkeypatch, [_Dist("other", root = tmp_path / "x"), _Dist("shop-cli", root = tmp_path / "site", editable = tmp_path)], {})
    assert run(Main(_in_module("shop.app"), version = from_distribution()), ["--version"]) == (0, "mycli 3.0.0\n", "")


def test_a_namespace_package_is_found_by_the_file_its_distribution_installed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    #* Every acme-* distribution provides acme: the file says which one holds the app.
    site = tmp_path / "site"
    _module(monkeypatch, "acme.shop.cli", site / "acme" / "shop" / "cli.py")
    dists = [
        _Dist("acme-billing", root = site, files = ("acme/billing/cli.py",)),
        _Dist("acme-shop", root = site, files = ("acme/shop/__init__.py", "acme/shop/cli.py")),
        ]
    _installed(monkeypatch, dists, {"acme": ["acme-billing", "acme-shop"]})
    assert run(Main(_in_module("acme.shop.cli"), version = from_distribution()), ["--version"]) == (0, "mycli 3.0.0\n", "")


def test_an_app_run_with_python_m_is_found_by_its_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.machinery
    import types

    main = types.ModuleType("__main__")
    main.__spec__ = importlib.machinery.ModuleSpec("shop.__main__", None)
    monkeypatch.setitem(sys.modules, "__main__", main)
    _installed(monkeypatch, [], {"shop": ["shop-cli", "shop-cli"]})              # an editable install lists one twice
    import importlib.metadata as metadata
    monkeypatch.setattr(metadata, "version", lambda name: {"shop-cli": "2.1.0"}[name])
    assert run(Main(_in_module("__main__"), version = from_distribution()), ["--version"]) == (0, "mycli 2.1.0\n", "")


@pytest.mark.parametrize(("module", "by_package", "message"), [
    (
        "__main__",
        {},
        "Main(version = from_distribution()): _in_module.<locals>.hello is defined in a script that is no installed "
        'package, so its distribution can\'t be found. Name it: from_distribution("mycli")',
        ),
    (
        "shop.cli",
        {},
        "Main(version = from_distribution()): no installed distribution provides shop (_in_module.<locals>.hello is "
        "defined in it), so its version can't be read. Install the project (pip install -e .), or name its "
        'distribution: from_distribution("mycli")',
        ),
    (
        "shop.app",
        {"shop": ["shop-cli", "shop-core"]},
        "Main(version = from_distribution()): shop is provided by shop-cli and shop-core, so which version is meant is "
        'yours to say: from_distribution("shop-cli") or from_distribution("shop-core")',
        ),
    ])
def test_no_name_refused(monkeypatch: pytest.MonkeyPatch, module: str, by_package: dict[str, list[str]], message: str) -> None:
    import types

    monkeypatch.setitem(sys.modules, "__main__", types.ModuleType("__main__"))      # a script: no spec
    _installed(monkeypatch, [], by_package)
    code, out, err = run(Main(_in_module(module), version = from_distribution()), ["--version"])
    assert (code, out) == (1, "")
    assert err.splitlines()[0] == f"KremyDefinitionError: {message}"


def test_a_broken_environment_is_a_refusal_never_a_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.metadata as metadata

    def broken() -> object:
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

    monkeypatch.setattr(metadata, "distributions", broken)
    _module(monkeypatch, "shop.app", Path("/nowhere/shop/app.py"))
    code, out, err = run(Main(_in_module("shop.app"), version = from_distribution()), ["--version"])
    assert (code, out) == (1, "")
    assert err.splitlines()[0] == (
        "KremyDefinitionError: Main(version = from_distribution()): the installed packages' metadata can't be read "
        "(UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte). Name the "
        'distribution: from_distribution("mycli"), or give the version as text'
        )


def test_an_inferred_distribution_not_installed_quotes_what_was_written(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.metadata as metadata

    _installed(monkeypatch, [], {"shop": ["shop-cli"]})

    def missing(name: str) -> str:
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", missing)
    code, out, err = run(Main(_in_module("shop.app"), version = from_distribution()), ["--version"])
    assert (code, out) == (1, "")
    assert err.splitlines()[0] == (
        "KremyDefinitionError: Main(version = from_distribution()): the distribution shop-cli isn't installed, so its "
        "version can't be read. Install it (pip install -e .), or give the version as text"
        )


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
    from kremy._spec import build_function_spec

    function_help = build_help_display(build_function_spec(greet), program = "mycli", has_version = True)
    assert [row.name for row in function_help.flags] == ["--loud", "--version"]
    cli = Main(app_with(App, [Deploy]), version = "2.0")
    assert isinstance(cli._root, AppSpec)
    for path in ((), ("deploy",), ("deploy", "run")):
        shown = build_help_display(cli._root.node(path), program = "mycli", has_version = True)
        assert dict(shown.flag_groups)["Global flags"][-1].name == "--version", path
    assert [row.name for row in build_help_display(build_function_spec(greet), program = "mycli").flags] == ["--loud"]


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


def test_a_distribution_without_a_name_and_an_editable_one_elsewhere_are_passed_over(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    _module(monkeypatch, "shop.app", tmp_path / "src" / "shop" / "app.py")
    nameless = _Dist("", root = tmp_path / "x")
    elsewhere = _Dist("far-away", root = tmp_path / "y", editable = tmp_path / "other")       # an editable install, but not of this file
    holder = _Dist("shop-cli", root = tmp_path / "site", editable = tmp_path)
    _installed(monkeypatch, [nameless, elsewhere, holder], {})
    assert run(Main(_in_module("shop.app"), version = from_distribution()), ["--version"]) == (0, "mycli 3.0.0\n", "")


def test_a_package_installed_in_a_venv_inside_an_editable_project_is_its_own(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    #* The project's .venv is under its folder: the dependency installed there is the dependency's, not the project's.
    site = tmp_path / ".venv" / "lib" / "python3.14" / "site-packages"
    _module(monkeypatch, "billing.cli", site / "billing" / "cli.py")
    dists = [
        _Dist("shop-cli", root = site, editable = tmp_path),
        _Dist("billing", root = site, files = ("billing/__init__.py", "billing/cli.py")),
        ]
    _installed(monkeypatch, dists, {})
    assert run(Main(_in_module("billing.cli"), version = from_distribution()), ["--version"]) == (0, "mycli 3.0.0\n", "")


def test_a_file_under_a_venv_s_site_packages_never_belongs_to_the_project_around_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    #* A package installed with no file list (no RECORD) is found by its top-level name, never as the project's.
    site = tmp_path / ".venv" / "lib" / "python3.14" / "site-packages"
    _module(monkeypatch, "billing.cli", site / "billing" / "cli.py")
    _installed(monkeypatch, [_Dist("shop-cli", root = site, editable = tmp_path), _Dist("billing", root = site)], {"billing": ["billing"]})
    import importlib.metadata as metadata
    monkeypatch.setattr(metadata, "version", lambda name: {"shop-cli": "9.9.9", "billing": "3.0.0"}[name])
    assert run(Main(_in_module("billing.cli"), version = from_distribution()), ["--version"]) == (0, "mycli 3.0.0\n", "")
