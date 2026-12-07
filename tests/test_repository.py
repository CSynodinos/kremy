"""
What the public repository holds: nothing points at the plans, which live outside it. Every file git tracks is read
(but the CHANGELOG, whose history may name them); none names a plan file or says who decided what.
"""
from pathlib import Path
import re
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parent.parent
#* A plan's file name, the plans' folder, an attribution. Built from parts, so this file doesn't match itself.
_FORBIDDEN = re.compile("PLAN" + "_" + "|" + "plans" + "/" + "|" + r"(?i:\bthe " + r"owner\b(?!s))")
_SKIPPED = frozenset({"CHANGELOG.md", "docs/changelog.md"})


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
