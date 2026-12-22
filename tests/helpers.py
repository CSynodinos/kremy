"""
What most test files need: a line run by an app, the text an app is refused with, and a fresh Python.
"""
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
import os
import subprocess
import sys

import pytest

from kremy import KremyDefinitionError, Main
from kremy._spec import AppSpec
from kremy.testing import Runner


ROOT = Path(__file__).resolve().parent.parent


def outcome(app: Any, line: str | Sequence[str], *, program: str = "app", **how: Any) -> tuple[int, str, str]:
    """
    The exit code, the output and the errors of one line.

    Args:
        app (Any): A `Runner` (its own program's name used), a `Main`, or the function or class `Main` is given.
        line (str | Sequence[str]): The words after the program's name, or the line as a shell splits it.
        program (str): The program's name, for an app that comes without a `Runner`.
        how (Any): `Runner.invoke`'s own arguments (`width`, `terminal`, `env`, `stdin`).
    """
    runner = app if isinstance(app, Runner) else Runner(app if isinstance(app, Main) else Main(app), program = program)
    result = runner.invoke(line, **how)
    return result.exit_code, result.stdout, result.stderr


def refusal(build: Callable[[], object]) -> str:
    """The whole text kremy refuses an app with, when `build` builds it."""
    with pytest.raises(KremyDefinitionError) as caught:
        build()
    return str(caught.value)


def app_spec(app: Any, **options: Any) -> AppSpec:
    """A class app as `Main` holds it, kremy's flags in it (`verbosity = True`...)."""
    spec = Main(app, **options)._root                       # pyright: ignore[reportPrivateUsage]
    assert isinstance(spec, AppSpec)
    return spec


def fresh_python(
    *arguments: str,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
    """A new interpreter run to its end (`"-c", code`, or a script and its words), this kremy in it whatever its folder."""
    path = os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH", "")]))
    return subprocess.run(
        [sys.executable, *arguments],
        capture_output = True,
        text = True,
        cwd = cwd,
        timeout = 60,
        env = {**os.environ, "PYTHONPATH": path, **(env or {})},
        )
