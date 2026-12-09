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


ROOT = Path(__file__).resolve().parent.parent
#* A plan's file name, the plans' folder, an attribution. Built from parts, so this file doesn't match itself.
_FORBIDDEN = re.compile("PLAN" + "_" + "|" + "plans" + "/" + "|" + r"(?i:\bthe " + r"owner\b(?!s))")
_SKIPPED = frozenset({"CHANGELOG.md", "docs/changelog.md"})
#* The functions of the library and its tools whose `/` does something: (file, function), with why. A `/` is for an
#* app's command signature (which the library never has), a `**kwargs` beside it, or an overload called positionally.
_NEEDED_SLASH: dict[tuple[str, str], str] = {
    ("kremy/_classes.py", "flag"): "an overload called positionally: `@flag` above a class is caught, by place",
    }


def _tracked() -> list[str]:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    done = subprocess.run(["git", "ls-files"], cwd = ROOT, capture_output = True, text = True, check = True)
    return [name for name in done.stdout.splitlines() if name not in _SKIPPED]


def test_no_tracked_file_points_at_the_plans() -> None:
    found: list[str] = []
    for name in _tracked():
        path = ROOT / name
        if not path.is_file():
            continue                                    # deleted, not yet staged
        text = path.read_text(encoding = "utf-8", errors = "ignore")
        for number, line in enumerate(text.splitlines(), start = 1):
            found.extend(f"{name}:{number}: {match.group()}" for match in _FORBIDDEN.finditer(line))
    assert found == []


def test_no_needless_positional_only_marker() -> None:
    found: list[str] = []
    for name in _tracked():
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
