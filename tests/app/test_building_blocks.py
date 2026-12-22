"""
The building blocks of a class app: `flag()`, `BaseApp`, `CommandGroup`.
"""
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path
from typing import Any, ForwardRef
import os
import shutil
import types
import subprocess
import sys

import pytest
from enforced import InvalidDataError

from kremy import AppParent, BaseApp, CommandGroup, KremyDefinitionError, flag
from kremy._classes import FLAG_DOC, attach, class_name_keyword, declared_generic


class App(BaseApp):
    verbose: bool = flag(default = False, doc = "Print every step.")
    tags: list[str] = flag(default_factory = list, doc = "Repeat to add several.")
    token: str = flag(doc = "Required: there is no default.")
    port: int = 8080

    def check(self) -> None: ...


class Deploy(CommandGroup[App]):
    region: str = flag(default = "eu", doc = "Where to.")

    def run(self, tag: str, /) -> str:
        return f"{tag} {self.kremy.root.token}"


class Later(CommandGroup["App"], name = "later"):
    pass


class Build(CommandGroup[App], name = "make"):
    def site(self, *, fast: bool = False) -> None: ...


class Canary(CommandGroup[App, Deploy]):
    def start(self) -> None: ...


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


# ── Enforced: the Python side is checked too ──────────────────────────────────────────────────

def test_an_object_built_or_assigned_from_python_is_checked() -> None:
    with pytest.raises(InvalidDataError):
        App(token = 3)                                              # type: ignore[arg-type]
    app = App(token = "t")
    with pytest.raises(InvalidDataError):
        app.port = "x"                                              # type: ignore[assignment]


def test_an_attribute_given_in_code_is_never_parsed_from_text() -> None:
    #* Only a value typed on the command line is parsed: in code, "8080" for an int is a mistake.
    with pytest.raises(InvalidDataError):
        App(token = "t", port = "8080")                             # type: ignore[arg-type]
    app = App(token = "t")
    with pytest.raises(InvalidDataError):
        app.port = "8080"                                           # type: ignore[assignment]


def test_a_command_method_is_checked_when_python_calls_it() -> None:
    deploy = Deploy()
    attach(deploy, App(token = "t"))
    assert deploy.run("v1") == "v1 t"
    with pytest.raises(InvalidDataError):
        deploy.run(5)                                               # type: ignore[arg-type]


# ── class keywords: kremy's only (enforced's options are not its API) ────────────────────────

@pytest.mark.parametrize(("base", "keyword", "message"), [
    (BaseApp, "name", "X: name is not a class keyword of BaseApp; it takes groups = [...] and plugins = ..."),
    (BaseApp, "check_return", "X: check_return is not a class keyword of BaseApp; it takes groups = [...] and plugins = ..."),
    (
        CommandGroup[App],
        "coerce",
        "X: coerce is not a class keyword of CommandGroup; it takes name = ... and groups = [...]",
        ),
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

def test_kremy_root_is_the_app_once_kremy_made_the_object() -> None:
    app, deploy = App(token = "t"), Deploy()
    attach(app, app)
    attach(deploy, app)
    assert deploy.kremy.root is app
    assert app.kremy.root is app                                    # the app's root is itself


def test_kremy_parent_is_none_directly_under_the_app() -> None:
    app, deploy = App(token = "t"), Deploy()
    attach(deploy, app)
    assert (deploy.kremy.root, deploy.kremy.parent) == (app, None)


def test_kremy_parent_is_the_group_above() -> None:
    app, deploy, canary = App(token = "t"), Deploy(), Canary()
    attach(canary, app, deploy)
    assert (canary.kremy.root, canary.kremy.parent) == (app, deploy)


@pytest.mark.parametrize(("make", "name"), [(lambda: Deploy(), "Deploy"), (lambda: App(token = "t"), "App")])
def test_kremy_outside_a_run_says_so(make: Callable[[], object], name: str) -> None:
    with pytest.raises(AttributeError) as caught:
        getattr(make(), "kremy")
    assert str(caught.value) == f"{name}.kremy is set by kremy when a command runs, and this {name} was made outside one"


def test_kremy_is_no_field() -> None:
    assert "kremy" not in {f.name for f in fields(Deploy)}


# ── the generic, as written ──────────────────────────────────────────────────────────────────

def test_the_declared_generic_as_written() -> None:
    class Bare(CommandGroup):
        pass

    class Child(Deploy):
        pass

    class Under(CommandGroup[App, Deploy]):
        pass

    assert declared_generic(Deploy) == (App, None)                  # the app only: directly under it
    assert declared_generic(Canary) == (App, Deploy)
    assert declared_generic(Later) in (("App", None), (ForwardRef("App"), None))
    assert declared_generic(Child) == (App, None)                   # through its base
    assert declared_generic(Under) == (App, Deploy)
    assert declared_generic(Bare) is None                           # no generic: says nothing


AppGroup = CommandGroup[App, AppParent]                     # a template, as an app writes one: at the top


def test_the_declared_generic_through_templates() -> None:
    class Top(AppGroup):
        pass

    class Nested(AppGroup[Top]):
        pass

    class Template(AppGroup[AppParent]):
        pass

    class FromTemplate(Template):
        pass

    class NestedFromTemplate(Template[Top]):
        pass

    assert declared_generic(Top) == (App, None)
    assert declared_generic(Nested) == (App, Top)
    assert declared_generic(FromTemplate) == (App, None)
    assert declared_generic(NestedFromTemplate) == (App, Top)


# ── an editor reads them as intended ─────────────────────────────────────────────────────────

@pytest.mark.skipif(shutil.which("pyright") is None, reason = "pyright isn't installed")
def test_pyright_reads_the_classes_as_intended() -> None:
    check = Path(__file__).resolve().parents[1] / "typing_check.py"
    #* PYTHON_GIL is for a free-threaded Python: pyright runs a python of its own, and any other refuses to start with it.
    env = {name: value for name, value in os.environ.items() if name != "PYTHON_GIL"}
    done = subprocess.run(["pyright", str(check)], capture_output = True, text = True, timeout = 300, env = env)
    assert done.returncode == 0, done.stdout
    assert "0 errors" in done.stdout


@pytest.mark.parametrize("arguments", [{"short": 5}, {"short": None}, {"doc": 3}, {"default_factory": 3}])
def test_flag_s_arguments_are_checked_by_enforced(arguments: dict[str, Any]) -> None:
    with pytest.raises(InvalidDataError) as caught:
        flag(**arguments)
    assert next(iter(arguments)) in str(caught.value) and "<Function flag>" in str(caught.value)


def test_no_factory_is_none_and_leaves_the_flag_required() -> None:
    class Needs(BaseApp):
        token: str = flag(default_factory = None)                  # type: ignore[call-overload]

    with pytest.raises(TypeError):
        Needs()                                                    # type: ignore[call-arg]


def test_a_class_that_is_no_group_declares_no_generic() -> None:
    class Plain:
        pass

    assert declared_generic(Plain) is None
