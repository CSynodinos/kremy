"""
What kremy imports to start, and how long it takes: a CLI is started for every command.

The guard is the set of modules. Each kind of run, in a fresh interpreter, must not import what only another kind
needs: the help's drawing, the error displays, the class app's builder, the plugins' metadata, the standard library's
modules for flag types the app has none of. Counted beyond what `import enforced` alone imports: enforced reads every
value, and what it loads is its own. The times are a backstop, with a ceiling far above what a run takes:
`-m "not budget"` leaves them out on a loaded machine.
"""
from pathlib import Path
import json
import os
import shutil
import statistics
import subprocess
import sys

import pytest

import enforced
import kremy


#* What no run imports unless it needs it, each kind of run allowing some back (below). A module `import enforced`
#* loads itself (pathlib and datetime on some versions) is never counted.
_NEVER: frozenset[str] = frozenset({
    "rich",
    "kremy._drawing",
    "kremy._help",
    "kremy._errors.choose_display",
    "kremy._errors.error_displays",
    "kremy._errors.fixes",
    "kremy._errors.tracebacks",
    "kremy._errors.usage_problems",
    "kremy._errors.value_problems",
    "kremy._app",
    "kremy._classes",
    "kremy._completion",
    "kremy._hide",
    "kremy._kremy_env",
    "kremy._main_flags.log",
    "kremy._printing.echo",
    "kremy._printing.json_out",
    "kremy._printing.result_lines",
    "kremy._values.as_typed",
    "kremy._values.json_in",
    "kremy._values.text_transform",
    "kremy.display",
    "kremy.log",
    "kremy.models",
    "kremy.testing",
    "importlib.metadata",
    "asyncio",
    "datetime",
    "decimal",
    "difflib",
    "fractions",
    "ipaddress",
    "json",
    "logging",
    "pathlib",
    "shlex",
    "subprocess",
    "textwrap",
    "threading",
    "typing_extensions",
    "unicodedata",
    "uuid",
    })

#* What the help draws with, and words dates, paths and a `TextTransform`'s words with; `unicodedata` compiles the
#* onion's `\N{ONION}` when no .pyc is written yet.
_HELP: frozenset[str] = frozenset({
    "rich",
    "kremy._drawing",
    "kremy._help",
    "kremy._values.as_typed",
    "kremy._values.text_transform",
    "datetime",
    "pathlib",
    "textwrap",
    "unicodedata",
    })

if sys.version_info < (3, 13):
    _HELP |= {"ipaddress"}                              # pathlib's own import there, through urllib.parse

#* What a wrong line is shown with: the help's, and the error displays.
_ERROR: frozenset[str] = _HELP | {
    "kremy._errors.choose_display",
    "kremy._errors.error_displays",
    "kremy._errors.fixes",
    "kremy._errors.tracebacks",
    "kremy._errors.usage_problems",
    "kremy._errors.value_problems",
    "kremy._kremy_env",
    "difflib",
    "shlex",
    "unicodedata",
    }

#* What a class app is built with.
_CLASS: frozenset[str] = frozenset({"kremy._app", "kremy._classes", "typing_extensions"})

#* What a completion request is answered with: the completion package, nothing of the help or the error displays (a
#* TAB is pressed often, and waited for).
_COMPLETION: frozenset[str] = frozenset({"kremy._completion"})

_FUNCTION_APP = '''
from kremy import Main

def greet(name: str, times: int = 1, /, *, loud: bool = False) -> str:
    """Say hello to NAME."""
    return " ".join([f"Hello {name}"] * times)

cli = Main(greet, version = "1.0")
'''

_CLASS_APP = '''
from kremy import BaseApp, CommandGroup, Main, flag

class Deploy(CommandGroup["App"]):
    """Deploy the shop."""
    def run(self, tag: str, /, *, region: str = "eu") -> str:
        """Deploy a tag."""
        return f"run {tag}"

class App(BaseApp, groups = [Deploy]):
    verbose: bool = flag(default = False)

cli = Main(App)
'''

#* The script around an app: `import enforced` and its data types (kremy's own types, `Fail`'s message and a secret,
#* are enforced's: since 0.5.2 they load apart from `import enforced`, with `decimal` and `fractions`), then the app
#* built and run on the line given, timed from after them (the interpreter's start and enforced's are not kremy's),
#* then what kremy added, as JSON on stderr.
_SCRIPT = '''
import sys, time
import enforced
import enforced.data_types
before = set(sys.modules)
start = time.perf_counter()
{app}
code = cli(sys.argv[1:])
took = (time.perf_counter() - start) * 1000
added = sorted(set(sys.modules) - before)
import json
print(json.dumps({{"code": code, "added": added, "ms": took}}), file = sys.stderr)
'''


def _env() -> dict[str, str]:
    """The environment of a run: the kremy under test first on the path, never another install of it."""
    import kremy

    env = dict(os.environ)
    root = str(Path(kremy.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [root, env.get("PYTHONPATH", "")]))
    return env


def _run(
    tmp_path: Path,
    app: str,
    *argv: str,
    packages: Path | None = None,
    variables: dict[str, str] | None = None,
    ) -> dict[str, object]:
    """
    A run of an app in a fresh interpreter: its exit code, the modules it added to enforced's, its time in ms.
    `packages`: a folder kremy and enforced are imported from instead; `variables`: environment variables set for it.
    """
    script = tmp_path / "app.py"
    script.write_text(_SCRIPT.format(app = app))
    env = _env()
    env.update(variables or {})
    if packages is not None:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(packages), env.get("PYTHONPATH", "")]))
    done = subprocess.run(
        [sys.executable, str(script), *argv],
        capture_output = True,
        text = True,
        timeout = 60,
        env = env,
        )
    report: dict[str, object] = json.loads(done.stderr.strip().splitlines()[-1])
    return report


def _unexpected(report: dict[str, object], allowed: frozenset[str] = frozenset()) -> list[str]:
    """The modules of `_NEVER` a run added, but those `allowed` (a module, or one of its submodules)."""
    added = report["added"]
    assert isinstance(added, list)
    return sorted(
        str(module) for module in added
        if any(module == never or str(module).startswith(f"{never}.") for never in _NEVER - allowed)
        )


def test_import_kremy_loads_nothing_else() -> None:
    #* Every name is imported from its module when first asked for: `import kremy` is the package alone.
    code = "import sys; before = set(sys.modules); import kremy; print(sorted(set(sys.modules) - before))"
    done = subprocess.run(
        args = [sys.executable, "-c", code],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
    assert (done.returncode, done.stdout) == (0, "['kremy']\n")


def test_a_function_app_that_runs_loads_only_what_it_runs_with(tmp_path: Path) -> None:
    report = _run(tmp_path, _FUNCTION_APP, "Ana", "2")
    assert (report["code"], _unexpected(report)) == (0, [])


def test_a_function_app_s_version_loads_only_what_it_runs_with(tmp_path: Path) -> None:
    report = _run(tmp_path, _FUNCTION_APP, "--version")
    assert (report["code"], _unexpected(report)) == (0, [])


def test_a_class_app_that_runs_loads_only_its_builder_more(tmp_path: Path) -> None:
    report = _run(tmp_path, _CLASS_APP, "deploy", "run", "v1", "--region", "us")
    assert (report["code"], _unexpected(report, _CLASS)) == (0, [])


@pytest.mark.parametrize("app", [_FUNCTION_APP, _CLASS_APP], ids = ["function", "class"])
def test_the_help_loads_no_error_display(tmp_path: Path, app: str) -> None:
    report = _run(tmp_path, app, "--help")
    assert (report["code"], _unexpected(report, _HELP | _CLASS)) == (0, [])


@pytest.mark.parametrize("app", [_FUNCTION_APP, _CLASS_APP], ids = ["function", "class"])
def test_a_wrong_line_loads_no_plugin_metadata(tmp_path: Path, app: str) -> None:
    report = _run(tmp_path, app, "--regoin", "eu")
    assert (report["code"], _unexpected(report, _ERROR | _CLASS)) == (2, [])


#* A completion request from bash's script: the words through the one being completed, one a line. Its program is
#* named as an installed command's: a script is never printed for `python3 app.py`.
_REQUEST: dict[str, str] = {"KREMY_COMPLETE": "bash_complete", "_KREMY_COMPLETE_WORDS": "--"}
_SCRIPT_REQUEST: dict[str, str] = {"KREMY_COMPLETE": "bash"}
_AS_A_COMMAND = "import sys\nsys.argv[0] = 'mycli'\n"


@pytest.mark.parametrize(
    ("app", "allowed"),
    [(_FUNCTION_APP, _COMPLETION), (_CLASS_APP, _COMPLETION | _CLASS)],
    ids = ["function", "class"],
    )
def test_a_completion_request_loads_only_the_completion_more(tmp_path: Path, app: str, allowed: frozenset[str]) -> None:
    report = _run(tmp_path, app, variables = _REQUEST)
    assert (report["code"], _unexpected(report, allowed)) == (0, [])


@pytest.mark.parametrize(
    ("app", "allowed"),
    [(_FUNCTION_APP, _COMPLETION), (_CLASS_APP, _COMPLETION | _CLASS)],
    ids = ["function", "class"],
    )
def test_a_script_request_loads_only_the_completion_more(tmp_path: Path, app: str, allowed: frozenset[str]) -> None:
    report = _run(tmp_path, _AS_A_COMMAND + app, variables = _SCRIPT_REQUEST)
    assert (report["code"], _unexpected(report, allowed)) == (0, [])


#* The ceilings, in ms, of kremy's share of a line (its modules imported, the app built and run), the .pyc files
#* written already: about ten times the slowest a developer's Linux machine takes (a run 8 to 11 ms, free-threaded
#* the most; the help 22 to 39 ms, rich's import the most of it, free-threaded the slowest), so that a slow or a
#* Windows runner passes. A module imported by mistake is the module tests' to catch; these catch kremy's own start-up
#* grown slow.
_CEILING_MS: dict[str, float] = {"run": 100.0, "help": 400.0, "complete": 100.0}


@pytest.fixture(scope = "module")
def packages(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """
    kremy and enforced copied to a temporary folder: timed where they are, a slow file system (a mounted drive) would
    be what is measured.
    """
    folder = tmp_path_factory.mktemp("packages")
    for package in (kremy, enforced):
        source = Path(str(package.__file__)).parent
        shutil.copytree(source, folder / source.name, ignore = shutil.ignore_patterns("__pycache__"))
    return folder


def _median_ms(tmp_path: Path, packages: Path, *argv: str, variables: dict[str, str] | None = None) -> float:
    """kremy's time for a line, median of five runs after one that writes the .pyc files."""
    _run(tmp_path, _FUNCTION_APP, *argv, packages = packages, variables = variables)
    times = [_run(tmp_path, _FUNCTION_APP, *argv, packages = packages, variables = variables)["ms"] for _ in range(5)]
    return statistics.median(float(str(ms)) for ms in times)


@pytest.mark.budget
@pytest.mark.parametrize(("line", "ceiling"), [("Ana", "run"), ("--help", "help")])
def test_a_line_starts_under_its_ceiling(tmp_path: Path, packages: Path, line: str, ceiling: str) -> None:
    took = _median_ms(tmp_path, packages, line)
    assert took < _CEILING_MS[ceiling], f"{line}: {took:.1f} ms of kremy's, over the ceiling of {_CEILING_MS[ceiling]} ms"


@pytest.mark.budget
def test_a_completion_request_starts_under_its_ceiling(tmp_path: Path, packages: Path) -> None:
    #* A run's ceiling: a TAB that costs more than a run is felt.
    took = _median_ms(tmp_path, packages, variables = _REQUEST)
    ceiling = _CEILING_MS["complete"]
    assert took < ceiling, f"a request: {took:.1f} ms of kremy's, over the ceiling of {ceiling} ms"
