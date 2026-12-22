"""
`@flags`: a class of flags to mix into the app or a group, checked where it is written; a flag's doc from
`flag(doc = ...)`, else its class's `Args:`.
"""
from dataclasses import dataclass, fields
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any, Protocol

import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag, flags
from kremy._app import read_flag_fields
from kremy._spec import UNANNOTATED
from kremy.testing import Runner
from cases.app_cases import app_with
from helpers import fresh_python, refusal


@flags
class Retries:
    """
    How a step is retried.

    Args:
        retries: How often to retry.
        patience: Seconds between tries (the field's own doc wins).
    """
    retries: int = 0
    patience: float = flag(default = 1.5, doc = "Seconds to wait.", short = "p")
    _used: int = 0

    def _attempts(self) -> str:                         # a private helper stays
        return f"{1 + self.retries} attempts"


class App(BaseApp):
    def ping(self) -> str:
        return "pong"


class Deploy(Retries, CommandGroup[App]):
    def run(self) -> str:
        return f"{self.retries} {self.patience} ({self._attempts()})"


class Backup(Retries, CommandGroup[App]):
    def now(self) -> str:
        return f"backup {self.retries}"


runner = Runner(Main(app_with(App, [Deploy, Backup])), program = "app")


# ── a mixin of flags ─────────────────────────────────────────────────────────

def test_the_flags_of_a_mixin_are_the_group_s_flags() -> None:
    assert runner.invoke("deploy run --retries 3 -p 2").stdout == "3 2.0 (4 attempts)\n"
    assert runner.invoke("backup now --retries 1").stdout == "backup 1\n"
    assert runner.invoke("deploy run").stdout == "0 1.5 (1 attempts)\n"


def test_each_group_has_them_and_the_app_has_not() -> None:
    assert "--retries" in runner.invoke("backup --help").stdout
    assert runner.invoke("ping --retries 2").stderr.splitlines() == [
        'error: --retries is a flag of "app deploy" and "app backup", not of "app ping"',
        "usage: app ping",
        "see: app ping --help",
        ]


def test_a_flag_s_value_is_checked() -> None:
    assert runner.invoke("deploy run --retries many").stderr.splitlines() == [
        'error: --retries: "many" is not an int',
        "usage: app deploy run [--retries <int>] [--patience <number>]",
        "see: app deploy run --help",
        ]


def test_a_flag_s_doc_is_its_own_else_the_class_s_args() -> None:
    help_text = runner.invoke("deploy --help").stdout
    assert "--retries       int     How often to retry. (default: 0)\n" in help_text
    assert "-p, --patience  number  Seconds to wait. (default: 1.5)\n" in help_text


def test_a_class_app_s_own_docstring_documents_its_flags_too() -> None:
    class Shop(BaseApp):
        """
        A shop.

        Args:
            verbose: Print every step.
        """
        verbose: bool = False

        def go(self) -> str:
            return "x"

    assert "Print every step." in Runner(Main(Shop)).invoke("--help").stdout


def test_a_plain_dataclass_mixin_is_documented_by_its_args_too() -> None:
    @dataclass(kw_only = True)
    class Timeouts:
        """
        Waits.

        Args:
            timeout: How long to wait.
        """
        timeout: timedelta = timedelta(seconds = 2)

    class Probe(Timeouts, CommandGroup[App]):
        def check(self) -> str:
            return "x"

    assert "How long to wait." in Runner(Main(app_with(App, [Probe])), program = "app").invoke("probe --help").stdout


def test_the_class_is_a_keyword_only_dataclass() -> None:
    assert [f.name for f in fields(Retries)] == ["retries", "patience", "_used"]
    assert Retries(retries = 2).retries == 2
    with pytest.raises(TypeError):
        Retries(2)                                              # type: ignore[misc]


def test_a_value_given_in_code_is_checked_by_enforced() -> None:
    from enforced import InvalidDataError

    with pytest.raises(InvalidDataError) as caught:
        Retries(retries = "x")                                  # type: ignore[arg-type]
    assert "parameter retries" in str(caught.value)
    kept = Retries()
    with pytest.raises(InvalidDataError):
        kept.retries = "x"                                      # type: ignore[assignment]
    with pytest.raises(InvalidDataError):
        Retries(retries = "3")                                  # type: ignore[arg-type]  # text is never parsed in code

    @flags
    class Pairs:
        env: dict[str, int] = flag(default_factory = dict)
        tags: list[int] = flag(default_factory = list)

    with pytest.raises(InvalidDataError):
        Pairs(env = {"a": "b"})                                 # type: ignore[dict-item]  # the items too
    with pytest.raises(InvalidDataError):
        Pairs(tags = [1, "x"])                                  # type: ignore[list-item]


def test_its_docstring_is_kept() -> None:
    assert (Retries.__doc__ or "").lstrip().startswith("How a step is retried.")


def test_a_plain_keyword_dataclass_mixin_is_still_accepted() -> None:
    @dataclass(kw_only = True)
    class Timeouts:
        timeout: timedelta = timedelta(seconds = 2)

    class Probe(Timeouts, CommandGroup[App]):
        def check(self) -> str:
            return str(self.timeout.total_seconds())

    assert Runner(Main(app_with(App, [Probe]))).invoke("probe check --timeout 5s").stdout == "5.0\n"


def test_a_mixin_declared_before_its_type_is_read_when_mixed_in() -> None:
    @flags
    class Later:
        mode: "Mode" = flag(default = None)                     # type: ignore[assignment]  # defined below

    class Mode:
        pass

    assert [f.name for f in fields(Later)] == ["mode"]


# ── refused where it is written ──────────────────────────────────────────────

def _refused(source: str) -> KremyDefinitionError:
    namespace: dict[str, Any] = {
        "flags": flags, "flag": flag, "BaseApp": BaseApp, "CommandGroup": CommandGroup,
        "Annotated": Annotated, "Retries": Retries,
        }
    with pytest.raises(KremyDefinitionError) as caught:
        exec(source, namespace)
    return caught.value


@pytest.mark.parametrize(("source", "message"), [
    (
        "@flags\nclass Bad:\n    n: int = 0\n    def go(self): ...\n",
        "Bad has a method, go(): a @flags class holds flags only. Put the method in a plain class and mix both in",
        ),
    (
        "@flags\nclass Bad:\n    n: int = 0\n    @property\n    def go(self): ...\n",
        "Bad has a method, go: a @flags class holds flags only. Put the method in a plain class and mix both in",
        ),
    (
        "@flags\nclass Bad:\n    n: int = 0\n    @classmethod\n    def go(cls): ...\n",
        "Bad has a method, go(): a @flags class holds flags only. Put the method in a plain class and mix both in",
        ),
    (
        "@flags\nclass More(Retries):\n    extra: int = 0\n",
        "More inherits from the @flags class Retries: write More's own flags only, and mix both into the group "
        "(class Deploy(Retries, More, CommandGroup[App]))",
        ),
    (
        "@flags\nclass Bad:\n    env: dict[int, str] = flag(default_factory = dict)\n",
        "Bad: env's keys are text, as typed on a command line. Write dict[str, str]",
        ),
    (
        "@flags\nclass Bad:\n    n: set = 3\n",
        "Bad: the default of n doesn't fit its annotation: expected type: 'set', got type 'int'. Fix the default",
        ),
    (
        "@flags\nclass Bad:\n    switch: bool = True\n",
        "Bad: switch is a switch, and a switch's default must be False (typing it always sets True): no_switch: bool "
        "= False",
        ),
    (
        "@flags\nclass Bad:\n    help: str = ''\n",
        "Bad: help would be typed --help, which kremy keeps for the help. Rename it",
        ),
    (
        "@flags\nclass Bad:\n    a: int = flag(default = 0, short = 'x')\n"
        "    b: int = flag(default = 0, short = 'x')\n",
        "Bad: a and b would both be typed -x. Rename one of them",
        ),
    (
        "@flags\nclass Bad(BaseApp):\n    n: int = 0\n",
        "Bad is a kremy class, and @flags is for the plain class whose flags it mixes in: remove @flags",
        ),
    ])
def test_a_flags_class_is_refused_where_it_is_written(source: str, message: str) -> None:
    refusal = _refused(source)
    assert str(refusal) == message
    assert refusal.about is not None and refusal.about.__name__ in {"Bad", "More"}      # its line is the one shown


def test_flag_above_a_class_says_flags() -> None:
    refusal = _refused("@flag\nclass Retries2:\n    n: int = 0\n")
    assert str(refusal) == "flag declares one flag; a class of flags is written @flags: @flags above class Retries2"


def test_flags_above_something_that_is_no_class() -> None:
    assert refusal(lambda: flags(print)) == "@flags goes above a class: @flags above class Retries"  # type: ignore[type-var]


def test_flag_given_anything_else_by_place_is_a_type_error() -> None:
    with pytest.raises(TypeError, match = "flag\\(\\) takes every argument by keyword"):
        flag(False)                                             # type: ignore[call-overload]


# ── the seam every kind of flag set is read through ──────────────────────────

def test_flag_fields_gives_what_the_class_layer_reads() -> None:
    hints = {"retries": int, "patience": float, "_used": int}
    found = {field.name: field for field in read_flag_fields(Retries, hints)}
    assert (found["retries"].annotation, found["retries"].default, found["retries"].doc) == (
        int, 0, "How often to retry."
        )
    assert (found["patience"].default, found["patience"].doc, found["patience"].short) == (1.5, "Seconds to wait.", "p")
    assert found["_used"].default is None and found["_used"].doc == ""          # private: only that it has a default
    assert read_flag_fields(Retries, {})[0].annotation is UNANNOTATED


def test_a_mixin_under_a_protocol_is_no_protocol_whatever_its_bases_do() -> None:
    #* Quiet's __init_subclass__ stops at itself, so Protocol's never says that Sized is a plain class.
    class Quiet:
        def __init_subclass__(cls) -> None: ...

    class Named(Protocol):
        def name(self) -> str: ...

    class Sized(Quiet, Named):
        size: int = 3

    class Ship(CommandGroup, Sized):
        def run(self) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        Main(app_with(App, [Ship]))
    assert str(caught.value) == (
        "Ship.size is a flag of Sized, a mixin that isn't a dataclass, so Ship can't take its flags. Write @flags above "
        "class Sized. If it is no flag, name it _size, or write size: ClassVar[...] in Ship"
        )
    assert caught.value.about is Sized


@pytest.mark.parametrize(("decorated", "message"), [
    (
        "@flags\nclass Retries:\n    n: int = 0\n    def go(self): ...\n",
        "Retries has a method, go(): a @flags class holds flags only. Put the method in a plain class and mix both in",
        ),
    (
        "@flag\nclass Retries:\n    n: int = 0\n",
        "flag declares one flag; a class of flags is written @flags: @flags above class Retries",
        ),
    ])
def test_a_refusal_at_import_shows_as_run_shows_one(tmp_path: Path, decorated: str, message: str) -> None:

    script = tmp_path / "app.py"
    script.write_text(f"from kremy import flag, flags\n\n\n{decorated}")
    done = fresh_python(str(script), cwd = tmp_path)
    line = 4
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr == f"KremyDefinitionError: {message}\n  at app.py:{line}, in Retries\n"
