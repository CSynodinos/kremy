"""
How long kremy takes to start: `python -X importtime` on `import enforced` alone, on `import kremy` (the package
alone: each name is imported when first asked for), on `from kremy import Main` (what an app imports), and the wall
time of a small app that runs and of its `--help`. Not a test: a measure, run by hand (`startup/test_startup_budget.py` holds
the budget).

kremy and enforced are copied to a folder on the Linux disk first: read from `/mnt/d` (WSL's view of Windows), every
import is slowed by the file system, not by the code. rich comes from the venv, already on the Linux disk.

    python tests/import_time.py [--runs N]
"""
from pathlib import Path
import argparse
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

import enforced
import kremy


_APP = '''
import sys
from kremy import Main

def greet(name: str, times: int = 1, /, *, loud: bool = False) -> str:
    """Say hello to NAME."""
    return " ".join([f"Hello {name}"] * times)

Main(greet)()
'''


def _cumulative_us(python_code: str, module: str, folder: Path) -> int:
    """`module`'s cumulative import time in microseconds, from `-X importtime`, the copies first on the path."""
    code = f"import sys; sys.path.insert(0, {str(folder)!r}); {python_code}"
    done = subprocess.run([sys.executable, "-X", "importtime", "-c", code], capture_output = True, text = True, check = True)
    for line in done.stderr.splitlines():
        #* import time: self [us] | cumulative | imported package
        parts = [part.strip() for part in line.removeprefix("import time:").split("|")]
        if len(parts) == 3 and parts[2] == module:
            return int(parts[1])
    raise RuntimeError(f"{module} not in the import times of: {python_code}")


def _wall_ms(argv: list[str], folder: Path) -> float:
    """The wall time of a whole run, in milliseconds: the interpreter's own start included."""
    start = time.perf_counter()
    subprocess.run(
        [sys.executable, *argv],
        capture_output = True,
        check = True,
        env = {"PYTHONPATH": str(folder), "PATH": "/usr/bin:/bin"},
        )
    return (time.perf_counter() - start) * 1000


def main() -> None:
    parser = argparse.ArgumentParser(description = "kremy's start-up time")
    parser.add_argument("--runs", type = int, default = 9, help = "runs per figure; the median is shown")
    runs: int = parser.parse_args().runs

    with tempfile.TemporaryDirectory(prefix = "kremy-import-time-") as name:
        folder = Path(name)
        for package in (kremy, enforced):
            source = Path(package.__file__).parent  # type: ignore[arg-type]
            shutil.copytree(source, folder / source.name, ignore = shutil.ignore_patterns("__pycache__"))
        app = folder / "app.py"
        app.write_text(_APP)
        #* One run to write the .pyc files, never counted.
        _cumulative_us("import kremy", "kremy", folder)
        _wall_ms([str(app), "--help"], folder)

        figures = {
            "import enforced": statistics.median(_cumulative_us("import enforced", "enforced", folder) / 1000 for _ in range(runs)),
            "import kremy": statistics.median(_cumulative_us("import kremy", "kremy", folder) / 1000 for _ in range(runs)),
            #* Timed as the module it loads: `-X importtime` lists no import made by a package's `__getattr__`.
            "from kremy import Main": statistics.median(
                _cumulative_us("import kremy._run.main", "kremy._run.main", folder) / 1000 for _ in range(runs)
                ),
            "python -c pass": statistics.median(_wall_ms(["-c", "pass"], folder) for _ in range(runs)),
            "app.py Ana (a run)": statistics.median(_wall_ms([str(app), "Ana"], folder) for _ in range(runs)),
            "app.py --help": statistics.median(_wall_ms([str(app), "--help"], folder) for _ in range(runs)),
            }
    print(f"Python {sys.version.split()[0]}, median of {runs} runs")
    for label, value in figures.items():
        kind = "cumulative import" if label.startswith(("import", "from")) else "wall"
        print(f"  {label:<22} {value:7.1f} ms  ({kind})")


if __name__ == "__main__":
    main()
