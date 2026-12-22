"""
What a run imports: rich, and kremy's help, only when something is displayed. A CLI is started for every command:
one that runs never pays for the help.

Each check is a fresh interpreter, so nothing imported by the tests themselves counts.
"""
from pathlib import Path
import os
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


def _env() -> dict[str, str]:
    """The environment of a run: the kremy under test first on the path, never another install of it."""
    import kremy

    env = dict(os.environ)
    root = str(Path(kremy.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [root, env.get("PYTHONPATH", "")]))
    return env


def _run(tmp_path: Path, *argv: str) -> tuple[int, str, str]:
    script = tmp_path / "app.py"
    script.write_text(_APP)
    done = subprocess.run(
        args = [sys.executable, str(script), *argv],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
    return done.returncode, done.stdout, done.stderr.strip()


def test_import_kremy_loads_no_rich() -> None:
    code = "import sys, kremy; print([m for m in ('rich', 'kremy._help', 'kremy._errors.renderer') if m in sys.modules])"
    done = subprocess.run(
        args = [sys.executable, "-c", code],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
    assert (done.returncode, done.stdout) == (0, "[]\n")


def test_the_errors_package_loads_only_what_an_app_raises() -> None:
    #* Fail and UsageError are the package's start-up; a display is loaded when first asked for.
    code = (
        "import sys, kremy._errors as e; "
        "print(sorted(m for m in sys.modules if m.startswith('kremy._errors'))); "
        "e.ErrorDisplay; print('kremy._errors.displays' in sys.modules, 'rich' in sys.modules)"
        )
    done = subprocess.run(
        args = [sys.executable, "-c", code],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
    assert (done.returncode, done.stdout) == (0, "['kremy._errors', 'kremy._errors.failures']\nTrue False\n")


def test_import_kremy_loads_no_test_runner() -> None:
    code = "import sys, kremy; print('kremy.testing' in sys.modules)"
    done = subprocess.run(
        args = [sys.executable, "-c", code],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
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


def test_a_completion_request_loads_no_rich(tmp_path: Path) -> None:
    #* A TAB is answered from the spec: neither the help nor an error display, and kremy's completion only then.
    script = tmp_path / "app.py"
    script.write_text(_APP.replace('"kremy._errors.renderer")', '"kremy._errors.renderer", "kremy._completion")'))
    env = {**_env(), "KREMY_COMPLETE": "bash_complete", "_KREMY_COMPLETE_WORDS": "Ana\n-"}
    done = subprocess.run(
        args = [sys.executable, str(script)],
        capture_output = True,
        text = True,
        timeout = 60,
        env = env,
        )
    assert (done.returncode, done.stderr.strip()) == (0, "loaded: kremy._completion")


def test_a_command_that_runs_loads_no_completion(tmp_path: Path) -> None:
    script = tmp_path / "app.py"
    script.write_text(_APP.replace('"kremy._errors.renderer")', '"kremy._errors.renderer", "kremy._completion")'))
    done = subprocess.run(
        args = [sys.executable, str(script), "Ana"],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
    assert (done.returncode, done.stderr.strip()) == (0, "loaded: -")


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
    done = subprocess.run(
        args = [sys.executable, str(script), "Ana"],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
    assert (done.returncode, done.stderr.strip()) == (0, "loaded: -")


def test_a_class_app_that_runs_loads_no_rich(tmp_path: Path) -> None:
    script = tmp_path / "app.py"
    script.write_text(_CLASS_APP)
    done = subprocess.run(
        args = [sys.executable, str(script), "deploy", "run", "v1"],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
    assert (done.returncode, done.stdout, done.stderr.strip()) == (0, "run v1\n", "loaded: -")


def _python(code: str) -> tuple[int, str, str]:
    """A fresh interpreter running `code`: its exit code, stdout and stderr."""
    done = subprocess.run(
        args = [sys.executable, "-c", code],
        capture_output = True,
        text = True,
        timeout = 60,
        env = _env(),
        )
    return done.returncode, done.stdout, done.stderr


def test_dir_lists_every_public_name_before_any_is_imported() -> None:
    #* A fresh interpreter: nothing imported yet, yet dir() lists them all (`Main` is listed, not loaded).
    code = "import kremy; print(set(kremy.__all__) <= set(dir(kremy)), 'Main' in vars(kremy))"
    assert _python(code) == (0, "True False\n", "")


def test_a_kind_imported_after_an_app_was_built_is_still_read() -> None:
    #* What is read from text is never frozen at a first look: uuid, first loaded after an app was built.
    code = (
        "from kremy import Main\n"
        "def a(name: str) -> str: return name\n"
        "Main(a)\n"
        "from uuid import UUID\n"
        "def b(*, id: UUID) -> str: return str(id)\n"
        "print(Main(b)(['--id', '12345678-1234-5678-1234-567812345678']))\n"
        )
    assert _python(code) == (0, "12345678-1234-5678-1234-567812345678\n0\n", "")


def test_every_public_name_is_its_module_s() -> None:
    #* `kremy` imports each name from its module when first asked for: the same object, and `from kremy import *` too.
    import importlib
    import kremy
    for name in kremy.__all__:
        module = importlib.import_module(kremy._MODULE_OF[name], "kremy")  # pyright: ignore[reportPrivateUsage]
        assert getattr(kremy, name) is getattr(module, name), name
    namespace: dict[str, object] = {}
    exec("from kremy import *", namespace)
    assert sorted(name for name in namespace if name != "__builtins__") == sorted(kremy.__all__)
    assert set(kremy.__all__) <= set(dir(kremy))


def test_a_name_kremy_has_none_of_is_an_attribute_error() -> None:
    import kremy
    with pytest.raises(AttributeError) as caught:
        getattr(kremy, "NoSuchName")
    assert str(caught.value) == "module 'kremy' has no attribute 'NoSuchName'"


def test_every_public_name_is_listed_where_it_is_imported_from() -> None:
    import kremy
    assert sorted(kremy._MODULE_OF) == sorted(kremy.__all__)  # pyright: ignore[reportPrivateUsage]
