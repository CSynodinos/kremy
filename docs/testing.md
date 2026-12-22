# Testing

Testing an app, and a plugin, with `kremy.testing.Runner`.

`kremy.testing.Runner` runs a command line as a user would type it, in the test's own process, and returns what
happened: the exit code and what was written to `stdout` and `stderr`. Keep `run(...)` under `if __name__ ==
"__main__":`, so a test can import the app without running it (here the app is written in the test, to stay short):

<!-- test: test_greet.py -->
```python
from kremy import Main
from kremy.testing import Runner, plain_text


def greet(name: str, /, *, times: int = 1) -> str:
    """Say hello."""
    return " ".join([f"Hello, {name}!"] * times)


runner = Runner(Main(greet), program = "greet")


def test_greet():
    result = runner.invoke(["Ana", "--times", "2"])
    assert result.exit_code == 0
    assert result.stdout == "Hello, Ana! Hello, Ana!\n"


def test_a_typo():
    result = runner.invoke("Ana --tims 2")                   # a text is split as a shell splits it
    assert result.exit_code == 2
    assert result.stderr.splitlines()[:2] == ["error: --tims is not a flag of greet", "write: greet Ana --times 2"]


def test_on_a_terminal():
    result = runner.invoke("Ana --tims 2", terminal = True, width = 60)
    assert plain_text(result.stderr).startswith("╭─ Error ─")    # boxed and coloured; plain_text() takes the colours out
```

For one run, `stdout`, `stderr`, `stdin` (`stdin = "Ana\n"`), the environment (`env = {"KREMY_DEBUG": "1"}`; a value
of `None` removes a variable) and the program's name are the run's own, and are put back afterwards. A run is a pipe
unless `terminal = True`: plain text, as a log shows it, whatever the shell running the tests has set. `result.output`
is both streams in the order they were written; `sys.exit(3)` in the app is the exit code 3. It needs no test
framework (pytest, `unittest` or a script), and it isn't thread-safe: the streams belong to the process.

**`strict = True` also checks what each command returns** against its return annotation, after the call (a generator's
items as they are printed): a command that returns `"5"` for `-> int` makes `invoke` raise enforced's
`InvalidDataError`, so the test fails. Only a run in the runner is checked; the app run from a terminal never pays for
it. A fixture parametrised on it runs every test both ways:

<!-- not run -->
```python
import pytest

from kremy import Main
from kremy.testing import Runner


def add(x: int, y: int) -> int:
    return x + y


@pytest.fixture(params = [False, True], ids = ["plain", "strict"])
def runner(request: pytest.FixtureRequest) -> Runner:
    return Runner(Main(add), strict = request.param)


def test_add(runner: Runner):
    assert runner.invoke("2 3").stdout == "5\n"
```

### Testing a plugin

`plugin_runner(App, [Plugin, ...])` gives a `Runner` for the app with those plugins added as their entry points would
add them, with nothing installed, so a plugin's tests need no packaging. Each is checked exactly as an installed one
is: `runner.disabled_plugins` lists the plugins the app disabled, each with the word it would be typed as and its
reason, so a test can assert that a plugin loads, or why it doesn't. A plugin is given as its class, a factory that
returns one, or
`(name, plugin)` when its entry point's name matters. `version`, `verbosity`, `log` and `depth` are `Main`'s, `program`
and `strict` the `Runner`'s.

<!-- test: test_plugin.py -->
```python
from typing import Protocol

from kremy import BaseApp
from kremy.plugins import PluginCommand
from kremy.testing import plugin_runner


class AppInterface(Protocol):                   # what the plugin needs of the app
    verbose: bool


class Ping(PluginCommand[AppInterface]):
    """Answer."""

    def __call__(self) -> str:
        return "pong" + (" (verbose)" if self.kremy.root.verbose else "")


class Shop(BaseApp):                            # a stand-in for the app the plugin is for
    verbose: bool = False

    def status(self) -> str:
        return "up"


def test_it_loads_and_runs():
    runner = plugin_runner(Shop, [Ping])
    assert runner.disabled_plugins == ()
    assert runner.invoke("--verbose ping").stdout == "pong (verbose)\n"
```
