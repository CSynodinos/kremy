"""
What a run imports: rich, and kremy's help, only when something is displayed. A CLI is started for every command:
one that runs never pays for the help.

Each check is a fresh interpreter, so nothing imported by the tests themselves counts.
"""
from pathlib import Path
import subprocess
import sys

import pytest


_APP = '''
import sys
from kremy import Main

def greet(name: str, times: int = 1, /, *, loud: bool = False) -> str:
    """Say hello to NAME."""
    return " ".join([f"Hello {name}"] * times)

code = Main(greet)(sys.argv[1:])
loaded = [module for module in ("rich", "kremy._help", "kremy._errors.renderer") if module in sys.modules]
print("loaded:", ",".join(loaded) or "-", file = sys.stderr)
sys.exit(code)
'''


def _run(tmp_path: Path, *argv: str) -> tuple[int, str, str]:
    script = tmp_path / "app.py"
    script.write_text(_APP)
    done = subprocess.run([sys.executable, str(script), *argv], capture_output = True, text = True, timeout = 60)
    return done.returncode, done.stdout, done.stderr.strip()


def test_import_kremy_loads_no_rich() -> None:
    code = "import sys, kremy; print([m for m in ('rich', 'kremy._help', 'kremy._errors.renderer') if m in sys.modules])"
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout) == (0, "[]\n")


def test_the_errors_package_loads_only_what_an_app_raises() -> None:
    #* Fail and UsageError are the package's start-up; a display is loaded when first asked for.
    code = (
        "import sys, kremy._errors as e; "
        "print(sorted(m for m in sys.modules if m.startswith('kremy._errors'))); "
        "e.ErrorDisplay; print('kremy._errors.displays' in sys.modules, 'rich' in sys.modules)"
        )
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout) == (0, "['kremy._errors', 'kremy._errors.failures']\nTrue False\n")


def test_import_kremy_loads_no_test_runner() -> None:
    code = "import sys, kremy; print('kremy.testing' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout) == (0, "False\n")


def test_a_command_that_runs_loads_no_rich(tmp_path: Path) -> None:
    assert _run(tmp_path, "Ana", "2") == (0, "Hello Ana Hello Ana\n", "loaded: -")


def test_a_usage_problem_loads_rich_for_its_display(tmp_path: Path) -> None:
    #* ErrorDisplay draws it: rich then, and the help's wording, which the errors share.
    code, _, err = _run(tmp_path, "Ana", "--regoin")
    assert (code, err.splitlines()[-1]) == (2, "loaded: rich,kremy._help,kremy._errors.renderer")
    assert err.splitlines()[0] == "error: --regoin is not a flag of app.py"


@pytest.mark.parametrize("word", ["--help", "-h"])
def test_the_help_loads_rich(tmp_path: Path, word: str) -> None:
    code, out, err = _run(tmp_path, word)
    assert (code, err) == (0, "loaded: rich,kremy._help")
    assert out.startswith("usage: ")


_CLASS_APP = '''
import sys
from kremy import BaseApp, CommandGroup, Main, flag

class Deploy(CommandGroup["App"]):
    def run(self, tag: str, /) -> str:
        return f"run {tag}"

class App(BaseApp, groups = [Deploy]):
    verbose: bool = flag(default = False)

code = Main(App)(sys.argv[1:])
loaded = [module for module in ("rich", "kremy._help", "kremy._errors.renderer", "kremy._app.plugins") if module in sys.modules]
print("loaded:", ",".join(loaded) or "-", file = sys.stderr)
sys.exit(code)
'''


def test_a_function_app_never_loads_the_class_app_s_builder(tmp_path: Path) -> None:
    script = tmp_path / "app.py"
    script.write_text(_APP.replace('loaded = [module for module in ("rich", "kremy._help", "kremy._errors.renderer")',
                                   'loaded = [module for module in ("rich", "kremy._help", "kremy._errors.renderer", "kremy._app")'))
    done = subprocess.run([sys.executable, str(script), "Ana"], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stderr.strip()) == (0, "loaded: -")


def test_a_class_app_that_runs_loads_no_rich(tmp_path: Path) -> None:
    script = tmp_path / "app.py"
    script.write_text(_CLASS_APP)
    done = subprocess.run([sys.executable, str(script), "deploy", "run", "v1"], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout, done.stderr.strip()) == (0, "run v1\n", "loaded: -")
