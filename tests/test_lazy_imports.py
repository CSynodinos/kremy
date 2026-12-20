"""
An app written with lazy imports (3.15): a group's generic named as text, and its commands' annotations, read through
names still lazy when `Main` builds; `__lazy_modules__` too. Each is a fresh interpreter, the app's package written for
it: `lazy` is a syntax error before 3.15.
"""
from pathlib import Path
import subprocess
import sys

import pytest


pytestmark = pytest.mark.skipif(sys.version_info < (3, 15), reason = "lazy imports are 3.15's")


_FILES = {
    "shop/__init__.py": "",
    "shop/kinds.py": '''
from enum import Enum


class Region(Enum):
    eu = "eu"
    us = "us"
''',
    "shop/deploy.py": '''
lazy from shop.main import Shop
lazy from shop.kinds import Region
from kremy import CommandGroup


class Deploy(CommandGroup["Shop"]):
    """Deploy the shop."""

    def run(self, where: Region, *, force: bool = False) -> str:
        """Deploy it somewhere."""
        assert isinstance(self.kremy.root, Shop)
        return f"{self.kremy.root.name} to {where.value}, forced: {force}"
''',
    "shop/status.py": '''
__lazy_modules__ = ["shop.main", "shop.kinds"]
from shop.main import Shop
from shop.kinds import Region
from kremy import CommandGroup


class Status(CommandGroup["Shop"]):
    """The shop's status."""

    def show(self, where: Region) -> str:
        """Show it."""
        assert isinstance(self.kremy.root, Shop)
        return f"{self.kremy.root.name} in {where.value}: up"
''',
    "shop/main.py": '''
from kremy import BaseApp
from shop.deploy import Deploy
from shop.status import Status


class Shop(BaseApp, groups = [Deploy, Status]):
    """A shop."""

    name: str = "acme"
''',
    "app.py": '''
import sys
import shop.main
from kremy import Main

deploy, status = sys.modules["shop.deploy"], sys.modules["shop.status"]
lazy = [
    f"{module.__name__.removeprefix('shop.')}.{name}"
    for module, name in ((deploy, "Shop"), (deploy, "Region"), (status, "Shop"), (status, "Region"))
    if type(vars(module)[name]).__name__ == "lazy_import"
    ]
print("lazy before Main:", ", ".join(lazy))
app = Main(shop.main.Shop)
sys.exit(app(sys.argv[1:]))
''',
    }


def _run(tmp_path: Path, *argv: str) -> tuple[int, str, str]:
    for name, text in _FILES.items():
        (tmp_path / name).parent.mkdir(exist_ok = True)
        (tmp_path / name).write_text(text)
    done = subprocess.run(
        [sys.executable, "app.py", *argv],
        capture_output = True,
        text = True,
        cwd = tmp_path,
        timeout = 60,
        )
    return done.returncode, done.stdout, done.stderr


def test_a_lazy_name_in_a_generic_or_an_annotation_is_read_when_main_builds(tmp_path: Path) -> None:
    assert _run(tmp_path, "deploy", "run", "eu", "--force") == (
        0, "lazy before Main: deploy.Shop, deploy.Region, status.Shop, status.Region\nacme to eu, forced: True\n", ""
        )


def test_a_name_in_lazy_modules_is_read_when_main_builds(tmp_path: Path) -> None:
    assert _run(tmp_path, "--name", "corner", "status", "show", "us") == (
        0, "lazy before Main: deploy.Shop, deploy.Region, status.Shop, status.Region\ncorner in us: up\n", ""
        )


def test_a_value_checked_against_a_lazily_imported_enum(tmp_path: Path) -> None:
    python = "python" if sys.platform == "win32" else "python3"
    assert _run(tmp_path, "deploy", "run", "nowhere") == (
        2,
        "lazy before Main: deploy.Shop, deploy.Region, status.Shop, status.Region\n",
        'error: <where>: "nowhere" is not one of eu | us\n'
        f"usage: {python} app.py deploy run <where: eu|us> [--force] [--name <text>]\n"
        f"see: {python} app.py deploy run --help\n",
        )
