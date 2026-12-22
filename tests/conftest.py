"""
The budgets of the fuzz and soak tests. `pytest` runs both small (the `ci` profile, a few hundred soak rounds);
`pytest --fuzz deep -m fuzz` and `pytest --soak 20000 -m soak` go hard. `-m "not fuzz and not soak"` leaves them out;
`-m "not budget"` leaves out the start-up times (`startup/test_startup_budget.py`).
The fuzz tests need Hypothesis (the `dev` extra); without it they are skipped, and the rest runs.
"""
from collections.abc import Iterator
from importlib.metadata import requires, version
from pathlib import Path
import sys

from packaging.requirements import Requirement
import pytest

try:
    from hypothesis import HealthCheck, settings
except ImportError:                                     # the fuzz tests skip themselves (pytest.importorskip)
    settings = None
else:
    #* ci: the same examples every run, so a pull request never goes red on an old bug by chance.
    settings.register_profile(
        "ci",
        max_examples = 150,
        deadline = None,
        derandomize = True,
        suppress_health_check = [HealthCheck.too_slow],
        )
    #* deep and night: new examples every run, and the blob that replays a failure printed with it.
    settings.register_profile(
        "deep",
        max_examples = 5_000,
        deadline = None,
        print_blob = True,
        suppress_health_check = [HealthCheck.too_slow],
        )
    settings.register_profile(
        "night",
        max_examples = 100_000,
        deadline = None,
        print_blob = True,
        suppress_health_check = list(HealthCheck),
        )


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--fuzz", default = "ci", choices = ["ci", "deep", "night"], help = "how hard the fuzz tests try")
    parser.addoption("--soak", default = 300, type = int, help = "how many rounds each soak test runs")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "fuzz: a fuzz test (its budget set by --fuzz)")
    config.addinivalue_line("markers", "soak: a soak test (its rounds set by --soak)")
    config.addinivalue_line("markers", "budget: a start-up time under its ceiling (left out on a loaded machine)")
    if settings is not None:
        settings.load_profile(str(config.getoption("--fuzz")))
    _refuse_a_dependency_older_than_kremy_asks()


def _refuse_a_dependency_older_than_kremy_asks() -> None:
    """Stop the run in an environment kremy couldn't be installed in: its results would say nothing of kremy's."""
    for text in requires("kremy-cli") or ():
        wanted = Requirement(text)
        if wanted.marker is not None and not wanted.marker.evaluate({"extra": ""}):
            continue
        installed = version(wanted.name)
        if not wanted.specifier.contains(installed, prereleases = True):
            raise pytest.UsageError(
                f"{wanted.name} {installed} is installed, and kremy needs {wanted.specifier}: "
                "pip install -e \".[dev]\""
                )


#* What a shell or a CI service may set that changes what kremy, or rich, prints.
_DISPLAY_VARIABLES = (
    "CLICOLOR", "CLICOLOR_FORCE", "COLUMNS", "FORCE_COLOR", "KREMY_COMPLETE", "KREMY_DEBUG", "LINES", "NO_COLOR",
    "TTY_COMPATIBLE", "TTY_INTERACTIVE",
    )


@pytest.fixture(scope = "session", autouse = True)
def _the_same_environment_everywhere() -> Iterator[None]:
    """The tests, and the programs they start, never read how the developer's terminal is set, nor where pytest ran."""
    with pytest.MonkeyPatch.context() as patch:
        for name in _DISPLAY_VARIABLES:
            patch.delenv(name, raising = False)
        patch.chdir(Path(__file__).parent.parent)
        yield


@pytest.fixture(autouse = True)
def _the_program_s_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """What kremy reads the program's name from, put back after each test (a file may set its own)."""
    monkeypatch.setattr(sys, "argv", ["app"])


@pytest.fixture
def app_py(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app started as a script: `python3 app.py`."""
    monkeypatch.setattr(sys, "argv", ["app.py"])


@pytest.fixture
def posix_forms(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """
    The messages as on Linux and macOS (`python3 app.py`, shlex's quoting): Windows' forms are tested by name. Not for a
    test with `tmp_path`: pytest reads `sys.platform` to make its folders, and would call `os.getuid` on Windows.
    """
    if "tmp_path" in request.fixturenames:
        return
    monkeypatch.setattr(sys, "platform", "linux")


@pytest.fixture
def soak_rounds(request: pytest.FixtureRequest) -> int:
    """How many rounds a soak test runs (`--soak`)."""
    return int(str(request.config.getoption("--soak")))
