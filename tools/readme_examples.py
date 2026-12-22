"""
The examples of the README and of the site's pages, run: what `tests/whole/test_readme.py` checks, and what makes the
coloured images (as enforced's `tools/readme_examples.py`). The pages (`PAGES`) run in order, one after another, in one
folder: a page may run an app an earlier one wrote (`shop`, written by the class apps page, is run by the later ones).

Their fenced blocks, in order, after a marker (an HTML comment, which GitHub and PyPI don't show):

    <!-- file: greet -->         the ```python block after it is written to that file, an app run by the
                                ```console blocks below it (a name without .py is shown as an installed script)
    <!-- not run -->            the ```python block after it is only compiled (a fragment)
    <!-- test: test_x.py -->    the ```python block after it is written to that file, and each of its `test_`
                                functions called, in a fresh interpreter: one that fails is a failure
    <!-- install -->            the ```toml block after it, a pyproject.toml, is installed as its distribution: its
                                name, version and entry points, so a plugin is found as pip would leave it
    <!-- render: NAME -->       the ```console block after it is also drawn, coloured, as on a terminal:
                                assets/readme/NAME-light.svg and NAME-dark.svg
    <!-- holds: PATH -->        the block after it is what the file the commands above wrote holds, compared whole

A ```console block holds `$ command` lines, each followed by its exact output (plain, as in a log), compared
whole. Each command runs in a fresh interpreter, in one folder for all the pages, `COLUMNS` fixed. Every
```python block has a marker, and a marker misspelled or before another kind of block is a failure: an example that is
never run is one that may be wrong.

    python tools/readme_examples.py            write the images again
    python tools/readme_examples.py --check    only say what is wrong or out of date
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
import os
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
#* The README, then the site's pages in the order of `mkdocs.yml`'s nav: the order their examples build on each other.
PAGES = [README, *(ROOT / "docs" / f"{name}.md" for name in (
    "functions", "class-apps", "values", "errors", "output", "plugins", "completion", "testing",
    ))]
IMAGES = ROOT / "assets" / "readme"
#* The width every example is run at: a README's code block shows about this much on GitHub and on PyPI.
WIDTH = 80


# ── the blocks of a page ──────────────────────────────────────────────────────

@dataclass
class Block:
    kind: str                                   # python, toml, console, or another fence's language
    source: str
    line: int                                   # where the code starts in the page
    marks: dict[str, str] = field(default_factory = dict)


#* Each marker, and the kind of block it goes before (`None`: any).
_MARKERS: dict[str, str | None] = {
    "file": "python",
    "test": "python",
    "not run": "python",
    "install": "toml",
    "render": "console",
    "holds": None,
    }


def read_page(text: str) -> tuple[list[Block], list[str]]:
    """
    Every fenced block, with the markers just before it (HTML lines between them are skipped); and the page's mistakes,
    each naming its line: a marker there is none of, one before another kind of block or before none, a fence never
    closed. Skipped in silence, each would leave an example that is never run.
    """
    found: list[Block] = []
    mistakes: list[str] = []
    lines = text.splitlines()
    marks: dict[str, tuple[str, int]] = {}              # each marker's value and line

    def lost_marks() -> None:
        mistakes.extend(f"line {number}: <!-- {name} --> is before no block" for name, (_, number) in marks.items())
        marks.clear()

    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if (marker := re.fullmatch(r"<!--\s*([\w ]+?)\s*(?::\s*(\S+))?\s*-->", line)) is not None:
            if marker[1] in _MARKERS:
                marks[marker[1]] = (marker[2] or "", index + 1)
            else:
                mistakes.append(f"line {index + 1}: <!-- {marker[1]} --> is no marker: write one of {', '.join(_MARKERS)}")
        elif line.startswith("```") and len(line) > 3:
            kind = line[3:].strip()
            end = next((j for j in range(index + 1, len(lines)) if lines[j].strip() == "```"), None)
            if end is None:
                mistakes.append(f"line {index + 1}: the ```{kind} block is never closed")
                return found, mistakes
            for name, (_, number) in marks.items():
                if _MARKERS[name] not in (None, kind):
                    mistakes.append(f"line {number}: <!-- {name} --> goes before a {_MARKERS[name]} block, not a {kind} one")
            values = {name: value for name, (value, _) in marks.items()}
            found.append(Block(kind, "\n".join(lines[index + 1:end]), index + 2, values))
            marks.clear()
            index = end
        elif line and not line.startswith("<"):
            lost_marks()                                # a marker belongs to the block right after it
        index += 1
    lost_marks()
    return found, mistakes


def _without_carets(text: str) -> str:
    """A traceback without its caret lines (`^^^^`, `~~~^^^`): 3.12 draws them under a call, 3.13 and later don't."""
    return "\n".join(line for line in text.split("\n") if not re.fullmatch(r"\s*[\^~]+\s*", line))


def commands(block: Block) -> list[tuple[str, str]]:
    """A ```console block's `$ command` lines, each with the output under it."""
    found: list[tuple[str, list[str]]] = []
    for line in block.source.splitlines():
        if line.startswith("$ "):
            found.append((line[2:], []))
        elif found:
            found[-1][1].append(line)
    return [(command, "\n".join(output).rstrip()) for command, output in found]


# ── running them ─────────────────────────────────────────────────────────────

@dataclass
class CommandRun:
    block: Block
    command: str
    expected: str
    plain: str                                  # the output with colours off, as the page shows it
    coloured: str = ""                          # with colours on (a rendered block only)


@dataclass
class Outcome:
    runs: list[CommandRun] = field(default_factory = list)
    failures: list[str] = field(default_factory = list)


def run_pages(pages: list[Path] = PAGES, *, colours: bool = False) -> Outcome:
    """Every block of every page, in order: the apps written, the distributions installed, the commands run."""
    with tempfile.TemporaryDirectory() as folder:
        run = _Run(Path(folder), colours)
        for page in pages:
            found, mistakes = read_page(page.read_text(encoding = "utf-8"))
            run.outcome.failures += [f"{_page_name(page)} {mistake}" for mistake in mistakes]
            for block in found:
                run.block(block, f"{_page_name(page)} line {block.line}")
    return run.outcome


class _Run:
    """One run of the pages: its folder of apps, its installed distributions, and what came of it."""

    def __init__(self, folder: Path, colours: bool) -> None:
        #* Resolved: on macOS the temporary folder is a link (/var to /private/var), and a traceback names the real path.
        self.apps, self.site = Path(folder, "apps").resolve(), Path(folder, "site").resolve()
        self.apps.mkdir()
        self.site.mkdir()
        self.colours = colours
        self.outcome = Outcome()
        return

    def block(self, block: Block, where: str) -> None:
        """Do what a block asks, by its kind and its marker."""
        if block.kind == "python":
            self._python(block, where)
        elif "holds" in block.marks:
            self._holds(block, where)
        elif "install" in block.marks:
            _install(tomllib.loads(block.source), self.site)
        elif block.kind == "console":
            self._console(block, where)
        return

    def _python(self, block: Block, where: str) -> None:
        """An app or a test module, written to its file (and the test run); a fragment, only compiled."""
        try:
            compile(block.source, where, "exec", dont_inherit = True)
        except SyntaxError as error:
            self.outcome.failures.append(f"{where}: {error}")
            return
        name = block.marks.get("file") or block.marks.get("test")
        if name:
            (self.apps / name).write_text(block.source + "\n", encoding = "utf-8")
        elif "not run" not in block.marks:
            self.outcome.failures.append(
                f"{where}: a python block needs <!-- file: NAME -->, <!-- test: NAME --> or <!-- not run -->"
                )
        if "test" in block.marks and (failed := _run_tests(block.marks["test"], self.apps, self.site)):
            self.outcome.failures.append(f"{where}: {block.marks['test']} fails\n{failed}")
        return

    def _holds(self, block: Block, where: str) -> None:
        """What a file written by the commands above holds, compared whole."""
        path = self.apps / block.marks["holds"]
        held = path.read_text(encoding = "utf-8").rstrip() if path.is_file() else f"(no file {path.name})"
        if held != block.source.rstrip():
            self.outcome.failures.append(
                f"{where}: {block.marks['holds']}\n--- the page says:\n{block.source}\n--- it holds:\n{held}"
                )
        return

    def _console(self, block: Block, where: str) -> None:
        """Each `$ command`, run, and its output compared whole."""
        for command, expected in commands(block):
            plain = _run(command, self.apps, self.site, colour = False)
            done = CommandRun(block, command, expected, plain)
            if self.colours and "render" in block.marks:
                done.coloured = _run(command, self.apps, self.site, colour = True)
            if _without_carets(plain) != _without_carets(expected):
                self.outcome.failures.append(
                    f"{where}: $ {command}\n--- the page says:\n{expected}\n--- it prints:\n{plain}"
                    )
            self.outcome.runs.append(done)
        return


def _page_name(page: Path) -> str:
    """How a failure names its page: `README`, or the page's path from the project (`docs/values.md`)."""
    if page.name == "README.md":
        return "README"
    return page.relative_to(ROOT).as_posix() if page.is_relative_to(ROOT) else page.name


#* Each `test_` function of the module, called: no pytest, since a test of a kremy app needs no fixture.
_CALL_TESTS = """
import importlib, sys, traceback
module = importlib.import_module(sys.argv[1])
failed = 0
for name, test in vars(module).items():
    if name.startswith("test_") and callable(test):
        try:
            test()
        except Exception:
            failed += 1
            print(f"{name}:", traceback.format_exc(), sep = "\\n")
sys.exit(1 if failed else 0)
"""


def _path(apps: Path, site: Path) -> str:
    """
    Where an example imports from: its apps, the distributions installed for it, then the kremy beside this tool, so
    a checkout is run as it is, never another install of kremy.
    """
    return os.pathsep.join([str(apps), str(site), str(ROOT)])


def _clean_environment(apps: Path, site: Path) -> dict[str, str]:
    """The environment an example runs in, whatever the shell this tool is run from has set for its own programs."""
    kept_out = (
        "FORCE_COLOR", "NO_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE", "TERM", "COLORTERM", "COLUMNS", "LINES",
        "KREMY_DEBUG", "KREMY_COMPLETE",
        )
    env = {key: value for key, value in os.environ.items() if key not in kept_out}
    return env | {"PYTHONPATH": _path(apps, site), "PYTHONIOENCODING": "utf-8"}


def _run_tests(file: str, apps: Path, site: Path) -> str:
    """A test module's `test_` functions, called in a fresh interpreter: what failed, or nothing."""
    env = _clean_environment(apps, site)
    done = subprocess.run(
        [sys.executable, "-c", _CALL_TESTS, file.removesuffix(".py")],
        cwd = apps,
        env = env,
        stdout = subprocess.PIPE,
        stderr = subprocess.STDOUT,
        text = True,
        encoding = "utf-8",
        timeout = 60,
        )
    return "" if done.returncode == 0 else done.stdout.rstrip()


def _install(project: dict, site: Path) -> None:
    """A pyproject.toml's distribution, as pip leaves it: its metadata and entry points (its code is in the apps)."""
    name, version = project["project"]["name"], project["project"]["version"]
    info = site / f"{re.sub(r'[-.]+', '_', name)}-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n", encoding = "utf-8")
    groups = project["project"].get("entry-points", {})
    (info / "entry_points.txt").write_text(
        "".join(f"[{group}]\n" + "".join(f"{key} = {value}\n" for key, value in points.items()) + "\n"
                for group, points in groups.items()),
        encoding = "utf-8",
        )


def without_folder(output: str, folder: Path) -> str:
    """
    The output with the folder's path taken off the paths in it, as given and as resolved (a link: macOS's /var is
    /private/var), the longest first so neither is cut from inside the other.
    """
    for path in sorted({str(folder), str(folder.resolve())}, key = len, reverse = True):
        output = output.replace(f"{path}{os.sep}", "")
    return output


def _run(command: str, apps: Path, site: Path, *, colour: bool) -> str:
    """One `$ command`: `NAME=value` words set its environment, `python3 x.py` runs a script, `greet` the file."""
    words = shlex.split(command)
    env = _clean_environment(apps, site) | {"COLUMNS": str(WIDTH)}
    while words and re.fullmatch(r"[A-Z_]+=.*", words[0]):
        key, _, value = words.pop(0).partition("=")
        env[key] = value
    if colour:
        env |= {"FORCE_COLOR": "1", "TERM": "xterm"}
    script = words[1:] if words[0] in ("python3", "python") else words
    done = subprocess.run(
        [sys.executable, *script], cwd = apps, env = env, stdout = subprocess.PIPE, stderr = subprocess.STDOUT,
        text = True, encoding = "utf-8", timeout = 60,
        )
    #* A traceback names the script by its full path: here, the temporary folder's, so it is said as typed.
    output = without_folder(done.stdout, apps)
    return "\n".join(line.rstrip() for line in output.rstrip().splitlines())


# ── the images ───────────────────────────────────────────────────────────────

def _themes() -> dict[str, object]:
    """GitHub's palettes, light and dark (enforced's README uses the same), as rich's terminal themes."""
    from rich.terminal_theme import TerminalTheme

    #* black, red, green, yellow, blue, magenta, cyan, white: the bright ones the same, as kremy writes none.
    light = [(0x1f, 0x23, 0x28), (0xcf, 0x22, 0x2e), (0x11, 0x63, 0x29), (0x9a, 0x67, 0x00), (0x05, 0x50, 0xae),
             (0x82, 0x50, 0xdf), (0x1b, 0x7c, 0x83), (0x6e, 0x77, 0x81)]
    dark = [(0x48, 0x4f, 0x58), (0xff, 0x7b, 0x72), (0x7e, 0xe7, 0x87), (0xe3, 0xb3, 0x41), (0x79, 0xc0, 0xff),
            (0xd2, 0xa8, 0xff), (0x76, 0xe3, 0xea), (0xb1, 0xba, 0xc4)]
    return {
        "light": TerminalTheme((0xf6, 0xf8, 0xfa), (0x1f, 0x23, 0x28), light, light),
        "dark": TerminalTheme((0x0d, 0x11, 0x17), (0xe6, 0xed, 0xf3), dark, dark),
        }


def svg(runs: list[CommandRun], theme: str) -> str:
    """A rendered block's commands and their coloured output, drawn by rich as a terminal window."""
    from rich.console import Console
    from rich.text import Text

    console = Console(record = True, width = WIDTH, file = StringIO(), force_terminal = True, color_system = "standard")
    for index, one in enumerate(runs):
        if index:
            console.print()
        console.print(Text("$ ", style = "dim") + Text(one.command, style = "bold"))
        console.print(Text.from_ansi(one.coloured), soft_wrap = True)
    program = shlex.split(runs[0].command)
    title = next((word for word in program if not re.fullmatch(r"[A-Z_]+=.*", word)), "")
    return _drawn_onion(console.export_svg(title = title, theme = _themes()[theme]))  # type: ignore[arg-type]


#* The onion as rich writes it: a text of its own, two cells wide, before `usage:` and `see:`.
_ONION_TEXT = re.compile(r'<text [^>]*?x="([\d.]+)" y="([\d.]+)"[^>]*>\N{ONION}&#160;</text>')

#* An onion drawn in a 24 by 24 box: the bulb and its layers, the sprout, the roots.
_ONION_SHAPES = (
    '<path d="M12 6C6 9 3 14 6 19C8 22 16 22 18 19C21 14 18 9 12 6Z" fill="#d4934a" stroke="#8a5a24" '
    'stroke-width="1"/>'
    '<path d="M12 7C9 11 9 17 11 21M12 7C15 11 15 17 13 21" fill="none" stroke="#8a5a24" stroke-width="0.9"/>'
    '<path d="M12 6C11.5 4 11 2.5 9.5 1.5M12 6C12.5 4 13.5 2.6 15.5 2" fill="none" stroke="#4f9a3f" '
    'stroke-width="1.6" stroke-linecap="round"/>'
    '<path d="M10.2 21.4l-0.9 1.5M12 21.8v1.7M13.8 21.4l0.9 1.5" fill="none" stroke="#b9a27f" stroke-width="0.8" '
    'stroke-linecap="round"/>'
    )


def _drawn_onion(drawn: str) -> str:
    """
    The onion drawn as shapes, in place of its emoji: an SVG shown as an image (GitHub, an editor's preview) has no
    emoji font to fall back on, so the character would be drawn as nothing.
    """
    def shapes(match: re.Match[str]) -> str:
        x, y = float(match.group(1)), float(match.group(2))
        return f'<g transform="translate({x + 1:g} {y - 18:g}) scale(0.92)">{_ONION_SHAPES}</g>'

    return _ONION_TEXT.sub(shapes, drawn)


def images(pages: list[Path] = PAGES) -> tuple[dict[Path, str], list[str]]:
    """Every image the pages ask for (path -> SVG), and what didn't print as they say."""
    outcome = run_pages(pages, colours = True)
    by_name: dict[str, list[CommandRun]] = {}
    for one in outcome.runs:
        if "render" in one.block.marks:
            by_name.setdefault(one.block.marks["render"], []).append(one)
    made = {IMAGES / f"{name}-{theme}.svg": svg(runs, theme) for name, runs in by_name.items() for theme in ("light", "dark")}
    return made, outcome.failures


def main() -> None:
    check = "--check" in sys.argv
    made, failures = images()
    for failure in failures:
        print(failure, end = "\n\n")
    stale = [path for path, content in made.items() if not path.exists() or path.read_text(encoding = "utf-8") != content]
    unused = sorted(set(IMAGES.glob("*.svg")) - set(made))
    for path in unused:
        if not check:
            path.unlink()
        print(("unused: " if check else "removed: ") + str(path.relative_to(ROOT)))
    for path in stale:
        if not check:
            path.parent.mkdir(parents = True, exist_ok = True)
            path.write_text(made[path], encoding = "utf-8")
        print(("out of date: " if check else "written: ") + str(path.relative_to(ROOT)))
    if failures or (check and (stale or unused)):
        sys.exit(1)


if __name__ == "__main__":
    main()
