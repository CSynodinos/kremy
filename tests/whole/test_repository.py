"""
What the public repository holds: nothing points at the plans, which live outside it. Every file git tracks is read
(but the CHANGELOG, whose history may name them); none names a plan file or says who decided what.
"""
from pathlib import Path
import ast
import re
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
#* A plan's file name, the plans' folder, an attribution. Built from parts, so this file doesn't match itself.
_FORBIDDEN = re.compile("PLAN" + "_" + "|" + "plans" + "/" + "|" + r"(?i:\bthe " + r"owner\b(?!s))")
_FOLDERS = ("kremy", "tests", "tools", "docs", ".github")
#* A comment that dates what it says: the history is git's, and the CHANGELOG's.
_DATED_COMMENT = re.compile(r"#[^\"]*\(20\d\d-\d\d-\d\d\b")
_SKIPPED = frozenset({"CHANGELOG.md", "docs/changelog.md"})
#* The functions of the library and its tools whose `/` does something: (file, function), with why. A `/` is for an
#* app's command signature (which the library never has), a `**kwargs` beside it, or an overload called positionally.
_NEEDED_SLASH: dict[tuple[str, str], str] = {
    ("kremy/_classes.py", "flag"): "an overload called positionally: `@flag` above a class is caught, by place",
    }


def _public_files() -> list[str]:
    """Every file git tracks, and those of the public folders it doesn't track yet."""
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    names: list[str] = []
    for which in (["--cached"], ["--others", "--exclude-standard", *_FOLDERS]):
        done = subprocess.run(["git", "ls-files", *which], cwd = ROOT, capture_output = True, text = True, check = True)
        names += [name for name in done.stdout.splitlines() if name not in _SKIPPED]
    return names


def test_no_tracked_file_points_at_the_plans() -> None:
    found: list[str] = []
    for name in _public_files():
        path = ROOT / name
        if not path.is_file():
            continue                                    # deleted, not yet staged
        text = path.read_text(encoding = "utf-8", errors = "ignore")
        for number, line in enumerate(text.splitlines(), start = 1):
            found.extend(f"{name}:{number}: {match.group()}" for match in _FORBIDDEN.finditer(line))
            if path.suffix in (".py", ".yml") and (dated := _DATED_COMMENT.search(line)) is not None:
                found.append(f"{name}:{number}: {dated.group()}")
    assert found == []


def test_no_needless_positional_only_marker() -> None:
    found: list[str] = []
    for name in _public_files():
        if not name.endswith(".py") or not name.startswith(("kremy/", "tools/")):
            continue
        path = ROOT / name
        if not path.is_file():
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding = "utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.args.posonlyargs:
                if (name, node.name) not in _NEEDED_SLASH:
                    found.append(f"{name}:{node.lineno}: {node.name}")
    assert found == [], "a / that does nothing: remove it, or name the function in _NEEDED_SLASH with why"
