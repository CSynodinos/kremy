"""
The building blocks of a class app (`PLAN_classes.md`, C1): `flag()`, `BaseApp`, `CommandGroup`, `Command`.
"""
from dataclasses import fields
from pathlib import Path
from typing import ForwardRef
import shutil
import types
import subprocess
import sys

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, Command, CommandGroup, KremyDefinitionError, flag
from kremy._classes import FLAG_DOC, attach, class_name_keyword, declared_parent


class App(BaseApp):
    verbose: bool = flag(default = False, doc = "Print every step.")
    tags: list[str] = flag(default_factory = list, doc = "Repeat to add several.")
    token: str = flag(doc = "Required: there is no default.")
    port: int = 8080

    def check(self) -> None: ...


class Deploy(CommandGroup[App]):
    region: str = flag(default = "eu", doc = "Where to.")

    def run(self, tag: str, /) -> str:
        return f"{tag} {self.kremy.parent.token}"


class Later(CommandGroup["App"], name = "later"):
    pass


class Build(Command[App], name = "make"):
    fast: bool = False

    def __call__(self) -> None: ...


# ── flag() ───────────────────────────────────────────────────────────────────────────────────

def test_flags_are_keyword_only_fields_with_their_docs() -> None:
    found = [(f.name, f.kw_only, f.metadata.get(FLAG_DOC, "")) for f in fields(App)]
    assert found == [
        ("verbose", True, "Print every step."),
        ("tags", True, "Repeat to add several."),
        ("token", True, "Required: there is no default."),
        ("port", True, ""),
        ]


def test_a_flag_without_default_is_required_and_a_factory_runs_per_object() -> None:
    with pytest.raises(TypeError, match = "token"):
        App()                                                       # type: ignore[call-arg]
    first, second = App(token = "a"), App(token = "b")
    assert (first.verbose, first.tags, first.port) == (False, [], 8080)
    assert first.tags is not second.tags


def test_flag_takes_its_default_by_keyword_only() -> None:
    with pytest.raises(TypeError):
        flag(False)                                                 # type: ignore[misc]


def test_flag_takes_a_default_or_a_factory_not_both() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        flag(default = 1, default_factory = list)                             # type: ignore[call-overload]
    assert str(caught.value) == "flag() takes a default or a default_factory, not both. Give one of them"


# ── Enforced: the Python side is checked too (question 1) ────────────────────────────────────

def test_an_object_built_or_assigned_from_python_is_checked() -> None:
    with pytest.raises(InvalidDataError):
        App(token = 3)                                              # type: ignore[arg-type]
    app = App(token = "t")
    with pytest.raises(InvalidDataError):
        app.port = "x"                                              # type: ignore[assignment]


def test_a_command_method_is_checked_when_python_calls_it() -> None:
    deploy = Deploy()
    attach(deploy, App(token = "t"))
    assert deploy.run("v1") == "v1 t"
    with pytest.raises(InvalidDataError):
        deploy.run(5)                                               # type: ignore[arg-type]


# ── class keywords: kremy's only (enforced's options are not its API) ────────────────────────

@pytest.mark.parametrize(("base", "keyword", "message"), [
    (BaseApp, "name", "X: name is not a class keyword of BaseApp; it takes plugins = ..."),
    (BaseApp, "check_return", "X: check_return is not a class keyword of BaseApp; it takes plugins = ..."),
    (CommandGroup[App], "coerce", "X: coerce is not a class keyword of CommandGroup; it takes name = ..."),
    (Command[App], "deep", "X: deep is not a class keyword of Command; it takes name = ..."),
    ])
def test_a_class_keyword_kremy_doesnt_take_is_refused(base: type, keyword: str, message: str) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        types.new_class("X", (base,), {keyword: True})
    assert str(caught.value) == message


def test_the_name_keyword_is_the_class_own() -> None:
    class Sub(Later):
        pass

    assert (class_name_keyword(Later), class_name_keyword(Build), class_name_keyword(Deploy)) == ("later", "make", None)
    assert class_name_keyword(Sub) is None                          # a subclass inherits no name


# ── self.kremy ───────────────────────────────────────────────────────────────────────────────

def test_kremy_parent_is_the_app_once_kremy_made_the_object() -> None:
    app, deploy = App(token = "t"), Deploy()
    attach(deploy, app)
    assert deploy.kremy.parent is app


def test_kremy_outside_a_run_says_so() -> None:
    with pytest.raises(AttributeError) as caught:
        Deploy().kremy
    assert str(caught.value) == "Deploy.kremy is set by kremy when a command runs, and this Deploy was made outside one"


def test_kremy_is_no_field() -> None:
    assert "kremy" not in {f.name for f in fields(Deploy)}


# ── the parent, as written ───────────────────────────────────────────────────────────────────

def test_the_declared_parent_as_written() -> None:
    class Bare(CommandGroup):                                       # type: ignore[type-arg]
        pass

    class Child(Deploy):
        pass

    assert declared_parent(Deploy) is App
    assert declared_parent(Build) is App
    assert declared_parent(Later) in ("App", ForwardRef("App"))
    assert declared_parent(Child) is App                            # through its base
    assert declared_parent(Bare) is None


# ── an editor reads them as intended ─────────────────────────────────────────────────────────

@pytest.mark.skipif(shutil.which("pyright") is None, reason = "pyright isn't installed")
def test_pyright_reads_the_classes_as_intended() -> None:
    check = Path(__file__).with_name("typing_check.py")
    done = subprocess.run(["pyright", str(check)], capture_output = True, text = True, timeout = 300)
    assert done.returncode == 0, done.stdout
    assert "0 errors" in done.stdout
