"""
What the parts of kremy answer where there is nothing to find or to read: `None` or empty, never a crash, so that a
message is shown with less in it rather than not at all.
"""
from collections.abc import Callable, Sequence
from dataclasses import make_dataclass
from enum import Enum
from typing import Annotated, Any, Protocol, TypedDict
import errno
import io
import os
import sys

import pytest

from kremy._completion.engine import _commands, _LineRead, _positional_values
from kremy._completion.values import values_of
from kremy._errors import RunContext
from kremy._errors.at_import import import_time_refusal
from kremy._errors.fix_lines import Edit, _value_word, apply_edits, values_fix_line
from kremy._errors.hidden_secrets import typed_value_with_secret_hidden
from kremy._printing.json_out import _places
from kremy._printing.returns import _why_unprintable
from kremy._run import streams
from kremy._run.program import program_file_name
from kremy._scan import ScannedCommand, UsageProblem
from kremy._spec import REQUIRED, KremyDefinitionError, build_function_spec
from kremy._spec.annotation_kinds import readable_annotation, transform_input
from kremy._spec.annotations import is_secret, without_alias
from kremy._spec.docstrings import arg_docs_from_docstring
from kremy._values.json_shape import _fields, _is_json, _made_from, _takes_text, _type_at
from kremy.models import ExistingDir


def pack(items: list[int], name: str = "") -> None: ...


_SPEC = build_function_spec(pack)


def _context(*argv: str, scanned: ScannedCommand | None = None) -> RunContext:
    return RunContext(argv = argv, program = "app", target = pack, spec = _SPEC, scanned = scanned)


def test_a_line_with_no_record_has_no_fix_line_and_hides_nothing() -> None:
    assert values_fix_line(_context("1,2"), _SPEC, ["items"], []) == ("", "")
    assert typed_value_with_secret_hidden(_context("1,2"), _SPEC, "items", None) is None


def test_a_value_not_where_the_record_says_has_no_fix_line() -> None:
    none = ScannedCommand(path = ())
    assert values_fix_line(_context("1,2", scanned = none), _SPEC, ["items"], []) == ("", "")
    assert typed_value_with_secret_hidden(_context("1,2", scanned = none), _SPEC, "items", None) is None
    named = ScannedCommand(path = (), positionals_by_name = {"items": "1,2"})
    assert _value_word(_context("1,2", scanned = named), _SPEC, "items", []) is None
    formed = ScannedCommand(path = (), positionals_by_name = {"items": "1,2"}, flag_forms = {"items": ["--items"]})
    assert _value_word(_context("--name", "x", scanned = formed), _SPEC, "items", []) is None


def test_two_edits_of_one_word_make_no_line() -> None:
    assert apply_edits(("a", "b"), [Edit(0, 2, ("x",)), Edit(1, 1, ("y",))]) is None


def test_a_line_not_at_a_group_or_a_command_completes_nothing_of_it() -> None:
    from kremy import BaseApp
    from kremy._app import build_app_spec

    class App(BaseApp):
        def go(self) -> None: ...

    app = build_app_spec(App)
    assert _commands(_LineRead(app = _SPEC, node = _SPEC), "") == []
    assert _positional_values(_LineRead(app = app, node = app), "") == []


def test_a_type_kremy_does_not_know_is_completed_as_files() -> None:
    assert values_of("later") == values_of(str)


def test_a_refusal_has_no_place_when_only_kremy_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("kremy._errors.at_import._NOT_THE_APP_S", tuple(
        str(frame.f_globals.get("__name__", "")).partition(".")[0] for frame in _frames()
        ) + ("kremy",))
    monkeypatch.setattr("kremy._errors.at_import.show_uncaught_refusals", lambda: None)
    assert import_time_refusal(KremyDefinitionError("no")).at is None


def _frames() -> list[Any]:
    frame, frames = sys._getframe(), []
    while frame is not None:
        frames.append(frame)
        frame = frame.f_back
    return frames


def test_a_value_that_holds_itself_ends_its_places() -> None:
    itself: list[object] = [1]
    itself.append(itself)
    assert list(_places(itself, "$", set())) == ["$", "$[0]", "$[1]"]


def test_what_is_no_type_is_not_called_unprintable() -> None:
    assert _why_unprintable("later", item = False) is None


@pytest.mark.usefixtures("posix_forms")
def test_a_program_s_name_given_by_hand_with_a_lone_quote() -> None:
    assert program_file_name("run its'") == "its'"


def test_the_developer_s_view_of_a_problem_and_of_a_marker() -> None:
    assert str(UsageProblem("unknown_flag", "--lod", _SPEC, fix = ("--load",))) == "unknown_flag: --lod (write --load)"
    assert repr(REQUIRED) == "REQUIRED"


type Same[T] = int
type Calls[**P] = Callable[P, int]


def test_annotations_that_hold_less_than_they_seem_to() -> None:
    assert without_alias(Same[str]) is int
    assert without_alias(Calls[[int]]) is not None
    assert transform_input(int) is None
    assert readable_annotation(Annotated[Sequence[int], "x"]) == Annotated[list[int] | Sequence[int], "x"]
    assert readable_annotation(dict[str, Sequence[int]]) == dict[str, Sequence[int]]
    assert is_secret(make_dataclass("Unread", [("x", "NotThere")])) is False


def test_an_args_section_that_starts_with_no_entry() -> None:
    assert arg_docs_from_docstring("Pack.\n\nArgs:\n    all of them\n    items (int): The items.") == {"items": "The items."}


class _Unchecked(Protocol):
    size: int


class _Mixed(Enum):
    A = 1
    B = "b"


class _Ratio(float): ...


class _Later(TypedDict):
    x: "NotThere"  # pyright: ignore[reportUndefinedVariable]  # noqa: F821


def test_json_types_that_can_t_be_told() -> None:
    assert _is_json(_Unchecked) is True
    assert (_made_from(_Mixed), _made_from(_Ratio)) == (object, float)
    assert (_takes_text(int | str), _takes_text(int | float)) == (True, False)
    assert _fields(_Later) == {}
    assert (_type_at(int, ["cpu"]), _type_at(dict, ["cpu"])) == (None, None)


def test_a_path_that_is_taken_has_no_refusal() -> None:
    assert ExistingDir.__kremy_refusal__(os.curdir) is None


# ── The standard streams ─────────────────────────────────────────────────────

class _Failing(io.StringIO):
    """A stream whose flush fails, with no descriptor."""

    def __init__(self, error: Exception) -> None:
        super().__init__()
        self._error = error

    def flush(self) -> None:
        raise self._error


def test_a_failure_that_is_no_broken_pipe_is_not_the_reader_s(monkeypatch: pytest.MonkeyPatch) -> None:
    full = OSError(errno.ENOSPC, "No space left on device")
    assert streams.reader_has_gone(full) is False
    monkeypatch.setattr(sys, "stdout", _Failing(full))
    monkeypatch.setattr(sys, "stderr", _Failing(ValueError("closed")))
    assert streams.flush_standard_streams() is False
    assert streams.reader_has_gone(BrokenPipeError(errno.EPIPE, "Broken pipe")) is False
    monkeypatch.setattr(sys, "stderr", _Failing(full))
    with pytest.raises(OSError, match = "No space left"):
        streams.write_to_stderr("x")


def test_a_reader_gone_from_a_stream_in_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = BrokenPipeError(errno.EPIPE, "Broken pipe")
    monkeypatch.setattr(sys, "stdout", _Failing(broken))
    monkeypatch.setattr(sys, "stderr", _Failing(broken))
    assert streams.flush_standard_streams() is True
    assert streams.reader_has_gone(broken) is True
    streams.write_to_stderr("x")
    monkeypatch.setattr(sys, "stderr", None)
    streams.write_to_stderr("x")


@pytest.mark.skipif(sys.platform == "win32", reason = "Windows can't be asked about a pipe")
def test_a_pipe_is_broken_for_the_end_that_writes_to_it_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    read_end, write_end = os.pipe()
    left_end, closed_end = os.pipe()
    os.close(read_end)
    os.close(closed_end)
    try:
        assert streams._broken_descriptors([write_end, left_end]) == [write_end]
        assert (streams._is_written_to(write_end), streams._is_written_to(left_end)) == (True, False)
    finally:
        os.close(write_end)
        os.close(left_end)
    import select

    monkeypatch.delattr(select, "poll")
    assert streams._broken_descriptors([1]) == []
