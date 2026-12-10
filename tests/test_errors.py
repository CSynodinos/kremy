"""
`kremy._errors`: what kremy prints when something goes wrong.

The wording of usage problems (each kind's sentence and fix line, asserted whole; every fix line works: scanned back,
it is accepted), of value problems, the displays, `KREMY_DEBUG`, and every rule in every position.
"""
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum, IntEnum, IntFlag, auto
from itertools import combinations, permutations
from pathlib import Path
from typing import Annotated, Literal
import asyncio
import functools
import random
import re
import shlex
import subprocess
import sys

import pytest
from enforced import Check
from enforced.data_types import Email, Port, PositiveInt, SecretStr

from kremy import Main
from kremy.testing import Runner, plain_text
from kremy._bind import ValueProblems, bind_parameters
from kremy._errors import (
    ErrorDisplay,
    ErrorLine,
    LibTracebackDisplay,
    Placeholder,
    RunContext,
    TracebackDisplay,
    _app_traceback,
    _as_a,
    _definition_place,
    _ordinal,
    _shell_join,
    error_renderer,
    usage_problem_line,
    value_problem_line,
    )
from kremy._help import type_wording
from kremy._kremy_env import KremyEnv, _WARNED, env_flag
from kremy._scan import UsageProblem, scan_commandspec
from kremy._spec import KremyDefinitionError, get_function_spec


PROGRAM = "python3 app.py"


def greet(
    name: str,
    times: int = 1,
    /,
    *,
    loud: bool = False,
    region: Literal["eu", "us"] = "eu",
    dry_run: bool = False,
    n: int = 1,
    from_: str = "",
    ) -> None: ...


def copy(src: str, dest: str = "-", *rest: str, v: bool = False, q: bool = False, tag: list[str] = []) -> None: ...


def none() -> None: ...


def tagged(*, env: dict[str, str] = {}) -> None: ...


@pytest.fixture(autouse = True)
def _posix_forms(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """
    The messages as on Linux and macOS (`python3 app.py`, shlex's quoting): Windows' forms are tested by name. Not for a
    test with `tmp_path`: pytest reads `sys.platform` to make its folders, and would call `os.getuid` on Windows.
    """
    if "tmp_path" in request.fixturenames:
        return
    monkeypatch.setattr(sys, "platform", "linux")


def problem_of(fn: Callable[..., object], argv: list[str]) -> tuple[UsageProblem, RunContext]:
    with pytest.raises(UsageProblem) as caught:
        scan_commandspec(get_function_spec(fn), argv)
    return caught.value, RunContext(argv = tuple(argv), program = PROGRAM, target = fn)


def worded(fn: Callable[..., object], argv: list[str]) -> ErrorLine:
    problem, ctx = problem_of(fn, argv)
    return usage_problem_line(problem, ctx)


def cluster(src: str, *, q: bool = False, n: int = 1) -> None: ...


# ── each kind, worded ─────────────────────────────────────────────────────────────────────────

#* (the function, argv) -> (the kind, the sentence, the fix line)
USAGE_CASES: list[tuple[Callable[..., object], list[str], str, str, str]] = [
    (greet, ["Ana", "--lod"], "unknown_flag",
     "--lod is not a flag of app.py", "python3 app.py Ana --loud"),
    #* a value typed after = is kept; both spellings of a _ name offered, the fix writes the first
    (greet, ["Ana", "--regoin=us"], "unknown_flag",
     "--regoin is not a flag of app.py", "python3 app.py Ana --region=us"),
    (greet, ["Ana", "--dry-rnu"], "unknown_flag",
     "--dry-rnu is not a flag of app.py", "python3 app.py Ana --dry-run"),
    #* a switch takes no value: the one typed after = is dropped from the fix
    (greet, ["Ana", "--lod=x"], "unknown_flag",
     "--lod is not a flag of app.py", "python3 app.py Ana --loud"),
    (greet, ["Ana", "--zzz"], "unknown_flag", "--zzz is not a flag of app.py", ""),
    (greet, ["Ana", "--n", "3"], "dash_count",
     "--n has one letter, so it takes one dash", "python3 app.py Ana -n 3"),
    (greet, ["-region=us", "Ana"], "dash_count",
     "-region is a word, so it takes two dashes", "python3 app.py --region=us Ana"),
    (greet, ["Ana", "-dry_run"], "dash_count",
     "-dry-run is a word, so it takes two dashes", "python3 app.py Ana --dry-run"),
    (cluster, ["x", "-qn", "3"], "bundled_value", "-qn: -n takes a value, so it is a word of its own", "python3 app.py x -q -n 3"),
    (greet, ["Ana", "-n5"], "glued_value", "-n5: a flag's value is a word of its own", "python3 app.py Ana -n 5"),
    (greet, ["Ana", "-n-5"], "glued_value", "-n-5: a flag's value is a word of its own", "python3 app.py Ana -n -5"),
    (greet, ["Ana", "--loud=yes"], "switch_value",
     "--loud is a switch: typing it sets it, so it takes no value", "python3 app.py Ana --loud"),
    (greet, ["Ana", "--dry_run=yes"], "switch_value",
     "--dry-run is a switch: typing it sets it, so it takes no value", "python3 app.py Ana --dry-run"),
    (greet, ["--help=x"], "help_value", "--help takes no value", "python3 app.py --help"),
    (greet, ["Ana", "-h=x"], "help_value", "-h takes no value", "python3 app.py Ana -h"),
    #* the value is the user's to choose: a placeholder where it goes, as the help writes one
    (greet, ["Ana", "--region"], "missing_value", "--region needs a value", "python3 app.py Ana --region <eu|us>"),
    (greet, ["Ana", "-n", "--loud"], "missing_value", "-n needs a value", "python3 app.py Ana -n <int> --loud"),
    (greet, ["Ana", "-n", "1", "-n", "2"], "given_twice", "-n is given twice: type it once", ""),
    (greet, ["Ana", "--from", "a", "--from_", "b"], "given_twice", "--from is given twice: type it once", ""),
    (greet, [], "too_few", "app.py needs <name>", "python3 app.py <name>"),
    (greet, ["--loud"], "too_few", "app.py needs <name>", "python3 app.py --loud <name>"),
    (copy, ["--dest", "b"], "too_few", "app.py needs <src>", "python3 app.py --dest b <src>"),
    (greet, ["Ana", "2", "x"], "too_many",
     "app.py takes at most 2 positional arguments (<name>, <times>): x is one too many", ""),
    (none, ["x"], "too_many", "app.py takes no positional arguments: x is one too many", ""),
    #* in its place by position: the value goes where that positional's slot is
    (greet, ["--name", "Ana"], "positional_as_flag", "name is typed by place, never by name", "python3 app.py Ana"),
    (greet, ["--times", "2", "Ana"], "positional_as_flag",
     "times is typed by place, never by name", "python3 app.py Ana 2"),
    (greet, ["Ana", "--times=3"], "positional_as_flag",
     "times is typed by place, never by name", "python3 app.py Ana 3"),
    (copy, ["a", "--rest", "z", "b"], "positional_as_flag",
     "rest is typed by place, never by name", "python3 app.py a b z"),
    #* a dict flag's word is KEY=VALUE: the fix keeps the key typed, in the word it was typed in
    (tagged, ["--env", "REGION"], "pair_no_equals",
     '--env needs KEY=VALUE: "REGION" has no =', "python3 app.py --env REGION=VALUE"),
    (tagged, ["--env=REGION"], "pair_no_equals",
     '--env needs KEY=VALUE: "REGION" has no =', "python3 app.py --env=REGION=VALUE"),
    (tagged, ["--env", "=eu"], "pair_no_key",
     '--env needs a key before the =: "=eu"', "python3 app.py --env KEY=eu"),
    (tagged, ["--env", "A=1", "--env", "A=2"], "pair_key_twice", "--env gives A twice: type it once", ""),
    (tagged, ["--env"], "missing_value", "--env needs a value", "python3 app.py --env <KEY=VALUE>"),
    ]


@pytest.mark.parametrize(
    ("fn", "argv", "kind", "text", "fix"),
    USAGE_CASES,
    ids = [f"{case[2]}:{' '.join(case[1]) or '(nothing)'}" for case in USAGE_CASES],
    )
def test_usage_problem_worded(fn: Callable[..., object], argv: list[str], kind: str, text: str, fix: str) -> None:
    problem, ctx = problem_of(fn, argv)
    assert problem.kind == kind
    assert usage_problem_line(problem, ctx) == ErrorLine(text, fix)


def test_a_flag_too_early_made_by_hand_offers_the_line_it_holds() -> None:
    #* The scanner counts the words that move; a problem made without the count has only the whole line.
    spec = get_function_spec(greet)
    problem = UsageProblem(kind = "flag_too_early", word = "--loud", spec = spec, line = ("Ana", "--loud"))
    ctx = RunContext(argv = ("--loud", "Ana"), program = PROGRAM, target = greet)
    assert usage_problem_line(problem, ctx) == ErrorLine(
        "--loud must come after the command", "python3 app.py Ana --loud"
        )


def test_every_kind_has_a_case() -> None:
    #* The function app's kinds (a dict flag's three included); the five path kinds wait for the class app.
    assert {case[2] for case in USAGE_CASES} == {
        "unknown_flag", "dash_count", "bundled_value", "glued_value", "switch_value", "help_value", "missing_value",
        "given_twice", "too_few", "too_many", "positional_as_flag", "pair_no_equals", "pair_no_key", "pair_key_twice",
        }


# ── every fix works ───────────────────────────────────────────────────────────────────────────

#* A placeholder's stand-in: the value a user would type there.
_SAMPLES = {"<name>": "Ana", "<src>": "a.txt", "<eu|us>": "us", "<int>": "4", "<KEY=VALUE>": "A=1"}


_FIXED = [case for case in USAGE_CASES if case[4] and case[2] != "help_value"]


@pytest.mark.parametrize(
    ("fn", "argv", "fix"),
    [(case[0], case[1], case[4]) for case in _FIXED],
    ids = [f"{case[2]}:{' '.join(case[1]) or '(nothing)'}" for case in _FIXED],
    )
def test_every_fix_works(fn: Callable[..., object], argv: list[str], fix: str) -> None:
    #* A message can't promise what the scanner refuses: the fix line, its placeholders filled, is accepted whole.
    words = shlex.split(fix)[len(PROGRAM.split()):]
    scanned = scan_commandspec(get_function_spec(fn), [_SAMPLES.get(word, word) for word in words])
    assert not scanned.help


def test_a_help_fix_gives_the_help() -> None:
    for argv in (["--help=x"], ["Ana", "-h=x"]):
        line = worded(greet, argv)
        assert scan_commandspec(get_function_spec(greet), shlex.split(line.fix)[2:]).help


# ── the fix line is one the shell reads back ──────────────────────────────────────────────────

def test_a_fix_line_is_quoted_for_the_shell() -> None:
    line = worded(greet, ["it's a name", "--lod"])
    assert line.fix == "python3 app.py 'it'\"'\"'s a name' --loud"
    assert shlex.split(line.fix)[2:] == ["it's a name", "--loud"]


def test_a_value_with_spaces_stays_one_word() -> None:
    line = worded(greet, ["Ana", "--regoin=two words"])
    assert shlex.split(line.fix)[2:] == ["Ana", "--region=two words"]


def test_on_windows_the_line_is_quoted_for_cmd(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    assert _shell_join(["two words", "--loud", '"q"', Placeholder("<name>")]) == '"two words" --loud \\"q\\" <name>'


def test_a_placeholder_is_never_quoted() -> None:
    assert _shell_join([Placeholder("<eu|us>"), "a b"]) == "<eu|us> 'a b'"


def test_a_value_typed_like_a_placeholder_is_the_user_s() -> None:
    #* Marked by its type, never by its shape: <html> typed is quoted as any value.
    assert _shell_join(["<html>", Placeholder("<name>")]) == "'<html>' <name>"


def test_the_command_is_named_by_its_file() -> None:
    #* python3 -m mytool names mytool; a path names its file
    for program, named in (("python3 -m mytool", "mytool"), ("python3 tools/app.py", "app.py"), ("mycli", "mycli")):
        problem, _ = problem_of(greet, [])
        line = usage_problem_line(problem, RunContext(argv = (), program = program, target = greet))
        assert line.text == f"{named} needs <name>"
        assert line.fix == f"{program} <name>"


# ── the wording of value problems ─────────────────────────────────────────────────────────────


class Region(Enum):
    EU = "eu"
    US = "us"


def deploy(
    tag: str,
    times: int = 1,
    *,
    region: Region = Region.EU,
    port: Port = Port(80),
    n: PositiveInt = 1,
    mail: Email | None = None,
    when: date | None = None,
    wait: timedelta = timedelta(0),
    tags: list[int] = [],
    token: str,
    secret: SecretStr | None = None,
    style: Literal["a", "b"] = "a",
    ) -> None: ...


def value_lines(fn: Callable[..., object], argv: list[str]) -> list[str]:
    spec = get_function_spec(fn)
    scanned = scan_commandspec(spec, argv)
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scanned)
    ctx = RunContext(argv = tuple(argv), program = PROGRAM, target = fn, spec = spec, scanned = scanned)
    return [value_problem_line(problem, ctx).text for problem in caught.value.problems]


def test_value_problems_worded_in_the_help_s_words() -> None:
    argv = [
        "v1", "two", "--token", "t", "--region", "mars", "--port", "99999", "-n", "0", "--mail", "x",
        "--when", "17/10", "--wait", "5", "--tags", "1", "--tags", "x", "--style", "c",
        ]
    assert value_lines(deploy, argv) == [
        '<times>: "two" is not an int',
        #* never __main__.Region, Literal[...] or datetime.date: the help's wording
        '--region: "mars" is not one of eu | us',
        '--port: "99999" is not a port (1-65535): must be between 1 and 65535',
        '-n: "0" is not a PositiveInt[int]: failed check x > 0',
        "--mail: \"x\" is not an Email[text]: must contain exactly one '@'",
        '--when: "17/10" is not a date (2026-10-17)',
        '--wait: "5" is not a duration (30s, 5m, 1h30m): write it with a unit: "30s", "5m"',
        '--tags (the second): "x" is not an int',
        '--style: "c" is not one of a | b',
        ]


def test_a_required_flag_is_said_to_be_required() -> None:
    assert value_lines(deploy, ["v1"]) == ["--token is required"]


def test_a_secret_is_never_shown() -> None:
    def login(*, token: Annotated[SecretStr, Check(lambda value: len(value) > 8)]) -> None: ...

    lines = value_lines(login, ["--token", "hunter2"])
    assert lines == ["--token: the value typed is not secret text: failed check len(value) > 8"]
    assert "hunter2" not in " ".join(lines)


def test_an_item_of_args_by_its_place() -> None:
    def total(*numbers: int) -> None: ...

    assert value_lines(total, ["1", "x", "3", "y"]) == [
        '<numbers> (the second): "x" is not an int',
        '<numbers> (the fourth): "y" is not an int',
        ]


@pytest.mark.parametrize(
    ("index", "words"),
    [(0, "the first"), (1, "the second"), (19, "the twentieth"), (20, "the 21st"), (21, "the 22nd"), (22, "the 23rd"),
     (23, "the 24th"), (110, "the 111th"), (111, "the 112th"), (120, "the 121st")],
    )
def test_ordinal(index: int, words: str) -> None:
    assert _ordinal(index) == words


@pytest.mark.parametrize(
    ("wording", "said"),
    [("int", "an int"), ("number", "a number"), ("text", "text"), ("secret text", "secret text"),
     ("a port (1-65535)", "a port (1-65535)"), ("eu | us", "one of eu | us"), ("Email[text]", "an Email[text]"),
     ("PositiveInt[int]", "a PositiveInt[int]")],
    )
def test_a_type_as_the_end_of_a_sentence(wording: str, said: str) -> None:
    assert _as_a(wording) == said


# ── the record of which positional each word filled ───────────────────────────────────────────

@pytest.mark.parametrize(
    ("argv", "placed", "rest"),
    [
        (["a", "b", "c", "d"], {"src": "a", "dest": "b"}, ("c", "d")),
        (["--src", "a", "b", "c"], {"dest": "b"}, ("c",)),
        (["--dest", "b", "a"], {"src": "a"}, ()),
        (["a"], {"src": "a"}, ()),
        ],
    )
def test_the_scanner_records_what_each_word_filled(
    argv: list[str],
    placed: dict[str, str],
    rest: tuple[str, ...],
    ) -> None:
    scanned = scan_commandspec(get_function_spec(copy), argv)
    assert scanned.placed_positionals == placed
    #* *args takes the words after those
    assert scanned.positionals[len(scanned.placed_positionals):] == rest


# ── the trap's hint: fully deterministic, tested extensively ──────────────────────────────────

def test_the_trap_s_hint() -> None:
    def greet(name: str, times: int = 1) -> None: ...

    assert value_lines(greet, ["Ana", "--name", "Bo"]) == [
        '<times>: "Ana" is not an int (Ana was typed by place, and filled <times> because --name was given by name)'
        ]
    #* named itself, or nothing named before it: no hint
    assert value_lines(greet, ["--times", "x", "Ana"]) == ['--times: "x" is not an int']
    assert value_lines(greet, ["Ana", "x"]) == ['<times>: "x" is not an int']


def test_the_hint_names_every_positional_named_before_in_the_order_typed() -> None:
    def three(a: int, b: int, c: int, d: int) -> None: ...

    assert value_lines(three, ["-b", "1", "-a", "2", "w", "z"]) == [
        '<c>: "w" is not an int (w was typed by place, and filled <c> because -b and -a were given by name)',
        '<d>: "z" is not an int (z was typed by place, and filled <d> because -b and -a were given by name)',
        ]


def test_the_hint_of_a_secret_never_shows_it() -> None:
    def login(user: str, token: Annotated[SecretStr, Check(lambda value: len(value) > 8)]) -> None: ...

    assert value_lines(login, ["--user", "ana", "hunter2"]) == [
        "<token>: the value typed is not secret text: failed check len(value) > 8 (it was typed by place, and filled "
        "<token> because --user was given by name)"
        ]


def _signatures() -> list[str]:
    """
    Every signature of one to five int positionals: defaults on a tail, `/` at each place, `*args` or not, a plain
    switch at each place or none (what the spec refuses is left out by the caller).
    """
    found = []
    for count in range(1, 6):
        names = [f"p{index}" for index in range(count)]
        for defaults in range(count + 1):
            params = [
                f"{name}: int" + (" = 0" if index >= count - defaults else "") for index, name in enumerate(names)
                ]
            for slash in range(count + 1):
                for variadic in (False, True):
                    for switch in [None, *range(count + 1)]:
                        parts = list(params)
                        if switch is not None:
                            parts.insert(switch, "sw: bool = False")
                        if slash:
                            at = slash + (1 if switch is not None and switch < slash else 0)
                            parts.insert(at, "/")
                        if variadic:
                            parts.append("*rest: int")
                        found.append(", ".join(parts))
    return found


def _expected(spec_positionals: list[tuple[str, bool, bool]], named_order: list[str], words: list[str]) -> list[str]:
    """
    The lines a model of the rule gives, worked out apart from kremy: the words by place fill the positionals not
    named, in the signature's order; each filled one (its text is never an int) has a problem, with the hint naming
    the positionals before it named, in the order typed; the rest go to *args, each item a problem, no hint.

    Args:
        spec_positionals: (name, variadic, has a form) of each positional, in the signature's order.
        named_order: The positionals typed by name, in the order typed (their values are valid).
        words: The words typed by place.
    """
    fixed = [name for name, variadic, _ in spec_positionals if not variadic]
    open_slots = [name for name in fixed if name not in named_order]
    lines = []
    for name, word in zip(open_slots, words):
        before = fixed[:fixed.index(name)]
        hint_names = [f"--{named}" for named in named_order if named in before]
        line = f'<{name}>: "{word}" is not an int'
        if hint_names:
            names = hint_names[0] if len(hint_names) == 1 else f"{', '.join(hint_names[:-1])} and {hint_names[-1]}"
            verb = "was" if len(hint_names) == 1 else "were"
            line += f" ({word} was typed by place, and filled <{name}> because {names} {verb} given by name)"
        lines.append(line)
    for index, word in enumerate(words[len(open_slots):]):
        lines.append(f'<rest> ({_ordinal(index)}): "{word}" is not an int')
    return lines


def _check_arrangement(
    fn: Callable[..., object],
    named_order: list[str],
    count_placed: int,
    rng: random.Random,
    ) -> bool:
    """Type one arrangement, its flags shuffled among the words; False when the scanner refuses it (too few, many)."""
    spec = get_function_spec(fn)
    words = [f"w{index}" for index in range(count_placed)]
    chunks: list[list[str]] = [[word] for word in words]
    for name in named_order:
        chunks.insert(rng.randint(0, len(chunks)), [f"--{name}", "1"])
    #* The words by place keep their order among themselves; only the named chunks move among them.
    argv = [part for chunk in chunks for part in chunk]
    typed_named = [chunk[0][2:] for chunk in chunks if chunk[0].startswith("--")]
    try:
        scanned = scan_commandspec(spec, argv)
    except UsageProblem:
        return False
    expected = _expected([(p.name, p.variadic, bool(p.form)) for p in spec.positionals], typed_named, words)
    ctx = RunContext(argv = tuple(argv), program = PROGRAM, target = fn, spec = spec, scanned = scanned)
    if not expected:
        bind_parameters(spec, scanned)
        return True
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scanned)
    got = [value_problem_line(problem, ctx).text for problem in caught.value.problems]
    assert got == expected, f"def f({spec.target.__code__.co_varnames}): {argv}"
    #* deterministic: the same line, the same hint, every time
    again = [value_problem_line(problem, ctx).text for problem in caught.value.problems]
    assert again == got
    return True


@pytest.mark.parametrize("count", [1, 2, 3, 4, 5])
def test_the_hint_in_every_arrangement(count: int) -> None:
    rng = random.Random(count)
    checked = 0
    for signature in _signatures():
        if signature.count(": int") - signature.count("*rest") != count:
            continue
        namespace: dict[str, object] = {}
        try:
            exec(f"def f({signature}) -> None: ...", namespace)
            spec = get_function_spec(namespace["f"])  # type: ignore[arg-type]
        except (SyntaxError, KremyDefinitionError):
            continue                    # no Python (a default before a required one), or refused by the spec
        nameable = [p.name for p in spec.positionals if p.form]
        for size in range(len(nameable) + 1):
            for chosen in combinations(nameable, size):
                #* every order typed for up to three named; one shuffled order past that (5! orders is the same rule)
                orders = list(permutations(chosen)) if size <= 3 else [tuple(rng.sample(chosen, size))]
                for order in orders:
                    for placed in range(count + 3):
                        fn = namespace["f"]
                        checked += _check_arrangement(fn, list(order), placed, rng)  # type: ignore[arg-type]
    assert checked > 0


@pytest.mark.parametrize("seed", range(60))
def test_the_hint_on_random_signatures(seed: int) -> None:
    rng = random.Random(seed)
    signatures = _signatures()
    for _ in range(20):
        namespace: dict[str, object] = {}
        try:
            exec(f"def f({rng.choice(signatures)}) -> None: ...", namespace)
            spec = get_function_spec(namespace["f"])  # type: ignore[arg-type]
        except (SyntaxError, KremyDefinitionError):
            continue
        nameable = [p.name for p in spec.positionals if p.form]
        named = rng.sample(nameable, rng.randint(0, len(nameable)))
        _check_arrangement(namespace["f"], named, rng.randint(0, 6), rng)  # type: ignore[arg-type]


# ── ErrorDisplay ──────────────────────────────────────────────────────────────────────────────


def display_of(fn: Callable[..., object], argv: list[str]) -> ErrorDisplay:
    spec = get_function_spec(fn)
    scanned = None
    try:
        scanned = scan_commandspec(spec, argv)
        bind_parameters(spec, scanned)
    except (UsageProblem, ValueProblems) as problem:
        ctx = RunContext(argv = tuple(argv), program = PROGRAM, target = fn, spec = spec, scanned = scanned)
        display = error_renderer(problem, ctx)
        assert isinstance(display, ErrorDisplay)
        return display
    raise AssertionError(f"{argv} went through")


def test_a_usage_problem_s_display() -> None:
    assert display_of(greet, ["Ana", "--lod"]) == ErrorDisplay(
        problems = (ErrorLine("--lod is not a flag of app.py", "python3 app.py Ana --loud"),),
        usage = "python3 app.py <name: text> [<times: int>] [--loud] [--region <eu|us>] [--dry-run] [-n <int>] "
                "[--from <text>]",
        usage_short = "python3 app.py <name: text> [<times: int>] [flags]",
        program = PROGRAM,
        )
    assert display_of(greet, ["Ana", "--lod"]).exit_code == 2


def test_every_value_problem_in_one_display() -> None:
    display = display_of(greet, ["Ana", "two", "--region", "mars", "-n", "x"])
    assert display.problems == (
        ErrorLine('<times>: "two" is not an int'),
        ErrorLine('--region: "mars" is not one of eu | us'),
        ErrorLine('-n: "x" is not an int'),
        )


def test_rendered_plain() -> None:
    assert display_of(greet, ["Ana", "--lod"]).render(width = 100, colour = False) == (
        "error: --lod is not a flag of app.py\n"
        "write: python3 app.py Ana --loud\n"
        #* too long for 100 with every flag: [flags], as in the help
        "usage: python3 app.py <name: text> [<times: int>] [flags]\n"
        "see: python3 app.py --help\n"
        )
    assert display_of(greet, ["Ana", "--lod"]).render(width = 120, colour = False).splitlines()[2] == (
        "usage: python3 app.py <name: text> [<times: int>] [--loud] [--region <eu|us>] [--dry-run] [-n <int>] "
        "[--from <text>]"
        )


def test_rendered_narrow_the_usage_line_has_flags() -> None:
    rendered = display_of(greet, ["Ana", "two"]).render(width = 60, colour = False)
    assert rendered == (
        'error: <times>: "two" is not an int\n'
        "usage: python3 app.py <name: text> [<times: int>] [flags]\n"
        "see: python3 app.py --help\n"
        )


def test_a_fix_line_is_never_wrapped() -> None:
    #* copied whole, by a person or a log tool
    long_value = "x" * 70
    rendered = display_of(greet, ["Ana", f"--regoin={long_value}"]).render(width = 40, colour = False)
    assert f"write: python3 app.py Ana --region={long_value}\n" in rendered


def test_rendered_boxed_on_a_terminal() -> None:
    coloured = display_of(greet, ["Ana", "--lod"]).render(width = 70, colour = True)
    assert re.sub(r"\x1b\[[0-9;]*m", "", coloured) == (
        "╭─ Error ────────────────────────────────────────────────────────────╮\n"
        "│ --lod is not a flag of app.py                                      │\n"
        "│ write: python3 app.py Ana --loud                                   │\n"
        "╰────────────────────────────────────────────────────────────────────╯\n"
        "\N{ONION} usage: python3 app.py <name: text> [<times: int>] [flags]\n"       # kremy's onion: a terminal's
        "\N{ONION} see: python3 app.py --help\n"
        )


def test_a_fix_line_wider_than_the_box_goes_under_it_whole() -> None:
    #* inside, rich would wrap it; under the box the terminal does, and a copy keeps it one line
    coloured = display_of(greet, ["Ana", "--regoin=eu-west-1-long"]).render(width = 40, colour = True)
    assert re.sub(r"\x1b\[[0-9;]*m", "", coloured) == (
        "╭─ Error ──────────────────────────────╮\n"
        "│ --regoin is not a flag of app.py     │\n"
        "╰──────────────────────────────────────╯\n"
        "write: python3 app.py Ana --region=eu-west-1-long\n"
        "\N{ONION} usage: python3 app.py <name: text>\n"
        "          [<times: int>] [flags]\n"
        "\N{ONION} see: python3 app.py --help\n"
        )


def test_through_main_on_stderr_with_exit_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    result = Runner(Main(greet), program = "app.py").invoke(["Ana", "--lod"], width = 200)
    assert (result.exit_code, result.stdout) == (2, "")
    assert result.stderr.splitlines()[:2] == [
        "error: --lod is not a flag of app.py",
        "write: python3 app.py Ana --loud",
        ]


def test_through_main_boxed_on_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    result = Runner(Main(greet), program = "app.py").invoke(["Ana", "--lod"], terminal = True, width = 70)
    assert (result.exit_code, result.stdout) == (2, "")
    assert plain_text(result.stderr) == (
        "╭─ Error ────────────────────────────────────────────────────────────╮\n"
        "│ --lod is not a flag of app.py                                      │\n"
        "│ write: python3 app.py Ana --loud                                   │\n"
        "╰────────────────────────────────────────────────────────────────────╯\n"
        "\N{ONION} usage: python3 app.py <name: text> [<times: int>] [flags]\n"
        "\N{ONION} see: python3 app.py --help\n"
        )


#* Nothing of the stand-ins: no kind's code name, no Python type, no capitals for a positional.
_ERROR_LEAKS = (
    "unknown_flag", "dash_count", "too_few", "too_many", "given_twice", "positional_as_flag", "missing_value",
    "expected type", "got type", "__main__", "Literal[", "NoneType", "datetime.", "<class", "TIMES", "NAME",
    )


@pytest.mark.parametrize("case", USAGE_CASES, ids = [f"{c[2]}:{' '.join(c[1]) or '(nothing)'}" for c in USAGE_CASES])
def test_no_usage_error_shows_anything_python(case: tuple[Callable[..., object], list[str], str, str, str]) -> None:
    rendered = display_of(case[0], case[1]).render(width = 100, colour = False)
    assert [leak for leak in _ERROR_LEAKS if leak in rendered] == []


def test_no_value_error_shows_anything_python() -> None:
    argv = [
        "v1", "two", "--token", "t", "--region", "mars", "--port", "99999", "-n", "0", "--mail", "x",
        "--when", "17/10", "--wait", "5", "--tags", "1", "--tags", "x", "--style", "c",
        ]
    rendered = display_of(deploy, argv).render(width = 100, colour = False)
    assert [leak for leak in _ERROR_LEAKS if leak in rendered] == []


# ── KREMY_DEBUG, TracebackDisplay, LibTracebackDisplay, the Enum refusal ──────────────────────


@pytest.mark.parametrize(
    ("value", "on"),
    [("1", True), ("true", True), ("True", True), ("yes", True), ("0", False), ("false", False), ("no", False),
     ("", False), ("  ", False)],
    )
def test_env_flag_reads_enforced_s_spellings(value: str, on: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KREMY_DEBUG", value)
    assert env_flag(KremyEnv.DEBUG) is on


def test_env_flag_unset_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KREMY_DEBUG", raising = False)
    assert env_flag(KremyEnv.DEBUG) is False


def test_an_unreadable_flag_is_said_once_and_off(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ) -> None:
    monkeypatch.setenv("KREMY_DEBUG", "maybe")
    _WARNED.discard(KremyEnv.DEBUG)
    assert (env_flag(KremyEnv.DEBUG), env_flag(KremyEnv.DEBUG)) == (False, False)
    assert capsys.readouterr().err == (
        "kremy: KREMY_DEBUG=maybe is neither on nor off (write 1 or 0, true or false, yes or no): taken as off\n"
        )


def test_the_environment_variables_kremy_reads() -> None:
    #* one place lists them all
    assert {member.value for member in KremyEnv} == {"KREMY_DEBUG"}


def _raised(fn: Callable[..., object], *args: object) -> BaseException:
    try:
        Main(fn)  # built as the app is
        from kremy._entrypoint import _call
        from kremy._bind import BoundCall
        _call(get_function_spec(fn), BoundCall(args = args, kwargs = {}))
    except Exception as error:
        return error
    raise AssertionError("no exception")


def test_the_traceback_starts_at_the_app_s_function() -> None:
    def deep(n: int) -> None:
        raise RuntimeError(f"no {n}")

    def command(n: int) -> None:
        deep(n)

    text = _app_traceback(_raised(command, 3), command, debug = False)
    frames = [line for line in text.splitlines() if line.startswith('  File "')]
    assert [frame.rsplit(", in ", 1)[1] for frame in frames] == ["command", "deep"]
    assert text.splitlines()[-1] == "RuntimeError: no 3"


def test_with_debug_the_whole_traceback() -> None:
    def command() -> None:
        raise RuntimeError("x")

    text = _app_traceback(_raised(command), command, debug = True)
    assert "in _call" in text


def test_an_async_app_s_traceback_starts_at_its_coroutine() -> None:
    async def command() -> None:
        await asyncio.sleep(0)
        raise RuntimeError("async")

    text = _app_traceback(_raised(command), command, debug = False)
    frames = [line for line in text.splitlines() if line.startswith('  File "')]
    assert [frame.rsplit(", in ", 1)[1] for frame in frames] == ["command"]


def test_a_wrapped_app_s_traceback_starts_at_its_wrapper() -> None:
    def inner(n: int) -> None:
        raise RuntimeError("wrapped")

    @functools.wraps(inner)
    def command(*args: object) -> None:
        return inner(*args)  # type: ignore[arg-type]

    text = _app_traceback(_raised(command, 1), command, debug = False)
    frames = [line for line in text.splitlines() if line.startswith('  File "')]
    assert [frame.rsplit(", in ", 1)[1] for frame in frames] == ["command", "inner"]


def test_a_chained_exception_is_kept() -> None:
    def command() -> None:
        try:
            {}["key"]
        except KeyError as error:
            raise RuntimeError("lookup failed") from error

    text = _app_traceback(_raised(command), command, debug = False)
    assert "KeyError: 'key'" in text
    assert "The above exception was the direct cause of the following exception:" in text
    assert text.splitlines()[-1] == "RuntimeError: lookup failed"


def test_a_traceback_display_renders_its_text() -> None:
    assert TracebackDisplay("Traceback\nX: y").render() == "Traceback\nX: y\n"
    assert TracebackDisplay("Traceback\nX: y\n").exit_code == 1


def test_the_place_of_a_definition() -> None:
    def wait() -> None: ...

    here = Path(__file__).resolve().relative_to(Path.cwd().resolve()).as_posix()
    assert _definition_place(wait) == f"{here}:{wait.__code__.co_firstlineno}, in {wait.__qualname__}"
    #* nothing to name: a builtin, a partial, a callable object
    assert _definition_place(print) == ""
    assert _definition_place(functools.partial(wait)) == ""

    class Callable_:
        def __call__(self) -> None: ...

    assert _definition_place(Callable_()) == ""


def test_a_place_outside_the_working_directory_is_its_full_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    ) -> None:
    def wait() -> None: ...

    monkeypatch.chdir(tmp_path)
    line = wait.__code__.co_firstlineno
    assert _definition_place(wait) == f"{Path(__file__).resolve()}:{line}, in {wait.__qualname__}"


def test_a_refusal_rendered() -> None:
    display = LibTracebackDisplay(message = "wait: the default is wrong. Fix it", place = "app.py:5, in wait")
    assert display.exit_code == 1
    assert display.render(width = 30, colour = False) == (
        #* never wrapped: copied into an editor or a search
        "KremyDefinitionError: wait: the default is wrong. Fix it\n"
        "  at app.py:5, in wait\n"
        )
    assert display.render(width = 80, colour = True).startswith("\x1b[1;31mKremyDefinitionError:\x1b[0m wait:")


def test_a_refusal_with_debug_has_its_traceback() -> None:
    from kremy._errors import error_renderer

    def wait(*, seconds: int = "ten") -> None: ...  # type: ignore[assignment]

    with pytest.raises(KremyDefinitionError) as caught:
        Main(wait)
    ctx = RunContext(argv = (), program = PROGRAM, target = wait, debug = True)
    display = error_renderer(caught.value, ctx)
    assert isinstance(display, LibTracebackDisplay)
    assert display.traceback.startswith("Traceback (most recent call last):")
    assert display.traceback.rstrip().endswith(str(caught.value))
    plain = error_renderer(caught.value, RunContext(argv = (), program = PROGRAM, target = wait))
    assert isinstance(plain, LibTracebackDisplay) and plain.traceback == ""


class Level(Enum):
    LOW = 1
    HIGH = 2


class Pair(Enum):
    ORIGIN = (0, 0)


class Nothing(Enum):
    EMPTY = None


@pytest.mark.parametrize(
    ("annotation", "message"),
    [
        (Pair, "f: x is a Pair, whose member ORIGIN has the value (0, 0), which no command line can type. Give it a "
               "value of text or a number"),
        (Pair | None, "f: x is a Pair, whose member ORIGIN has the value (0, 0), which no command line can type. "
                      "Give it a value of text or a number"),
        (list[Nothing], "f: x is a Nothing, whose member EMPTY has the value None, which no command line can type. "
                        "Give it a value of text or a number"),
        (Annotated[Pair, "note"], "f: x is a Pair, whose member ORIGIN has the value (0, 0), which no command line "
                                  "can type. Give it a value of text or a number"),
        ],
    )
def test_an_enum_no_command_line_can_type_is_refused(annotation: object, message: str) -> None:
    namespace: dict[str, object] = {"annotation": annotation}
    exec("def f(*, x: annotation = None) -> None: ...", namespace)
    with pytest.raises(KremyDefinitionError) as caught:
        get_function_spec(namespace["f"])  # type: ignore[arg-type]
    assert str(caught.value) == message


def test_an_enum_of_text_or_numbers_is_accepted() -> None:
    #* numbers are read by their text (enforced>=0.2.2)
    def f(level: Level = Level.LOW, *, region: Region = Region.EU, levels: list[Level] = []) -> None: ...

    get_function_spec(f)


class Mode(Enum):
    FAST = auto()
    SLOW = auto()


class Mixed(Enum):
    A = "a"
    B = 2


class Switch(Enum):
    ON = True
    OFF = False


class Odd(Enum):
    RAW = b"ab"
    WAIT = timedelta(seconds = 90)
    DAY = date(2026, 1, 2)
    HALF = Decimal("0.5")


class Rank(IntEnum):
    LOW = 1
    HIGH = 2


class Perm(IntFlag):
    R = 1
    W = 2


@pytest.mark.parametrize(
    ("annotation", "listed"),
    [
        (Level, "1 | 2"), (Rank, "1 | 2"), (Mode, "1 | 2"), (Mixed, "a | 2"), (Switch, "True | False"),
        (Odd, "ab | 1m30s | 2026-01-02 | 0.5"), (Perm, "1 | 2"),
        ],
    )
def test_every_value_the_help_lists_is_typed_back_to_its_member(
    annotation: type[Enum], listed: str, capsys: pytest.CaptureFixture[str],
    ) -> None:
    #* enforced reads a member from the text of its value, whatever its type; the help lists each value as typed, so
    #* what it shows is what can be typed.
    namespace: dict[str, object] = {"annotation": annotation}
    exec("def f(x: annotation, /) -> str:\n    return x.name", namespace)
    cli = Main(namespace["f"])                                              # type: ignore[arg-type]
    assert type_wording(annotation) == listed
    for member, typed in zip(annotation, listed.split(" | "), strict = True):
        assert (cli([typed]), capsys.readouterr().out) == (0, f"{member.name}\n"), typed


def test_an_enum_read_by_value_only(capsys: pytest.CaptureFixture[str]) -> None:
    def f(rank: Rank, /, *, mixed: Mixed = Mixed.A, ranks: list[Rank] = []) -> str:
        return f"{rank!r} {mixed!r} {ranks!r}"

    cli = Main(f)
    assert (cli(["2", "--mixed", "2", "--ranks", "1", "--ranks", "2"]), capsys.readouterr().out) == (
        0, "<Rank.HIGH: 2> <Mixed.B: 2> [<Rank.LOW: 1>, <Rank.HIGH: 2>]\n",
        )
    #* By value only, never by name; 2.0 is no member's value of Mixed (it has no float member).
    for argv, first in (
        (["LOW"], 'error: <rank>: "LOW" is not one of 1 | 2'),
        (["3"], 'error: <rank>: "3" is not one of 1 | 2'),
        (["1", "--mixed", "2.0"], 'error: --mixed: "2.0" is not one of a | 2'),
        ):
        assert (cli(argv), capsys.readouterr().err.splitlines()[0]) == (2, first)


# ── in fresh interpreters: what a real run prints ─────────────────────────────────────────────

_CRASH = """
import sys
from kremy import Main

def command(n: int, /) -> None:
    raise RuntimeError(f"broke on {n}")

Main(command)()
"""

_REFUSED = """
from kremy import run

def wait(*, seconds: int = "ten") -> None: ...

run(wait)
"""


def _python(tmp_path: Path, source: str, *argv: str, debug: str | None = None) -> subprocess.CompletedProcess[str]:
    import os

    script = tmp_path / "app.py"
    script.write_text(source)
    env = {key: value for key, value in os.environ.items() if key not in ("KREMY_DEBUG", "FORCE_COLOR")}
    if debug is not None:
        env["KREMY_DEBUG"] = debug
    return subprocess.run(
        [sys.executable, str(script), *argv],
        capture_output = True,
        text = True,
        cwd = tmp_path,
        env = env,
        timeout = 60,
        )


def test_a_crash_s_first_frame_is_the_app_s(tmp_path: Path) -> None:
    done = _python(tmp_path, _CRASH, "5")
    lines = done.stderr.splitlines()
    assert (done.returncode, done.stdout) == (1, "")
    assert lines[:2] == ["Traceback (most recent call last):", f'  File "{tmp_path / "app.py"}", line 6, in command']
    assert lines[-1] == "RuntimeError: broke on 5"


def test_a_crash_with_kremy_debug_shows_kremy_s_frames(tmp_path: Path) -> None:
    done = _python(tmp_path, _CRASH, "5", debug = "1")
    assert done.returncode == 1
    assert "_entrypoint.py" in done.stderr
    assert done.stderr.splitlines()[-1] == "RuntimeError: broke on 5"


def test_a_refusal_names_its_file_and_line(tmp_path: Path) -> None:
    done = _python(tmp_path, _REFUSED)
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr.splitlines() == [
        "KremyDefinitionError: wait: the default of seconds doesn't fit its annotation: expected type: 'int', got "
        "type 'str'. Fix the default",
        "  at app.py:4, in wait",
        ]


def test_a_refusal_with_kremy_debug_has_its_traceback(tmp_path: Path) -> None:
    done = _python(tmp_path, _REFUSED, debug = "yes")
    assert done.returncode == 1
    assert "Traceback (most recent call last):" in done.stderr


# ── every rule in every position; every fix works there; random lines ─────────────────────────

def tool(
    src: str,
    dest: str = "-",
    /,
    *rest: str,
    v: bool = False,
    q: bool = False,
    n: int = 1,
    region: str = "eu",
    dry_run: bool = False,
    w: bool = False,
    level: int = 0,
    ) -> None: ...


TOOL = get_function_spec(tool)

#* A bad word, the problem it gives wherever it is typed, and the word its fix writes in its place.
RULES: list[tuple[str, str, list[str]]] = [
    ("--regoin=us", "unknown_flag", ["--region=us"]),
    ("--dryrun", "unknown_flag", ["--dry-run"]),
    ("--v", "dash_count", ["-v"]),
    ("-region=us", "dash_count", ["--region=us"]),
    ("-dry-run", "dash_count", ["--dry-run"]),
    ("-n5", "glued_value", ["-n", "5"]),
    ("--dry-run=yes", "switch_value", ["--dry-run"]),
    ("-v=1", "switch_value", ["-v"]),
    ("--src", "positional_as_flag", []),
    ]

#* A valid line, as chunks: the bad word goes between any two of them. Its flags are none a fix writes.
_CHUNKS: list[list[str]] = [["a"], ["-w"], ["b"], ["--level", "2"], ["c"]]


def _positions() -> list[int]:
    """Every place between the chunks: first, last, between positionals, between flags."""
    return list(range(len(_CHUNKS) + 1))


@pytest.mark.parametrize("position", _positions())
@pytest.mark.parametrize(("word", "kind", "fixed"), RULES, ids = [rule[0] for rule in RULES])
def test_every_rule_in_every_position(position: int, word: str, kind: str, fixed: list[str]) -> None:
    chunks = [*_CHUNKS[:position], [word], *_CHUNKS[position:]]
    argv = [part for chunk in chunks for part in chunk]
    with pytest.raises(UsageProblem) as caught:
        scan_commandspec(TOOL, argv)
    problem = caught.value
    assert (problem.kind, problem.word) == (kind, word)
    line = usage_problem_line(problem, RunContext(argv = tuple(argv), program = PROGRAM, target = tool))
    assert line.text                                       # a sentence, whatever the place
    if kind == "positional_as_flag":
        return                                             # its fix moves a value: tested with its own cases above
    #* every fix works here too: the fix line, scanned back, is accepted, and its word is the one expected
    words = shlex.split(line.fix)[len(PROGRAM.split()):]
    scan_commandspec(TOOL, words)
    assert words == [part for chunk in [*_CHUNKS[:position], fixed, *_CHUNKS[position:]] for part in chunk]


@pytest.mark.parametrize(("word", "kind", "fixed"), RULES, ids = [rule[0] for rule in RULES])
def test_after_double_dash_every_bad_word_is_a_positional(word: str, kind: str, fixed: list[str]) -> None:
    argv = ["a", "b", "--", word]
    assert scan_commandspec(TOOL, argv).positionals == ("a", "b", word)


@pytest.mark.parametrize(("word", "kind", "fixed"), RULES, ids = [rule[0] for rule in RULES])
@pytest.mark.parametrize("help_word", ["--help", "-h"])
def test_next_to_help_the_help_wins(word: str, kind: str, fixed: list[str], help_word: str) -> None:
    for argv in (["a", word, help_word], [help_word, word, "a"]):
        assert scan_commandspec(TOOL, argv).help


@pytest.mark.parametrize("position", [0, 2, 4])
def test_a_value_flag_with_no_value_in_every_position(position: int) -> None:
    #* followed by a flag, or last: it needs a value; the fix puts a placeholder where it goes
    for argv in ([*["a", "b"][:position], "-n", "-w", *["a", "b"][position:]], ["a", "b", "-n"]):
        with pytest.raises(UsageProblem) as caught:
            scan_commandspec(TOOL, argv)
        line = usage_problem_line(caught.value, RunContext(argv = tuple(argv), program = PROGRAM, target = tool))
        assert (caught.value.kind, line.text) == ("missing_value", "-n needs a value")
        words = [("4" if word == "<int>" else word) for word in shlex.split(line.fix)[len(PROGRAM.split()):]]
        scan_commandspec(TOOL, words)


#* Pieces that make the words the grammar cares about, as the scanner's own random test has them.
_PIECES = ["-", "--", "=", "n", "q", "v", "dry", "_", "run", "dry-run", "region", "src", "5", ".", "x", "help", "h", ""]


@pytest.mark.parametrize("seed", range(40))
def test_random_lines_are_worded_and_their_fix_moves_on(seed: int) -> None:
    #* Any problem a random line gives is worded (never an exception, never a code name), and its fix line never
    #* gives the same problem at the same word again: a fix always moves the line on.
    rng = random.Random(seed)
    for _ in range(200):
        argv = ["".join(rng.choice(_PIECES) for _ in range(rng.randint(0, 3))) for _ in range(rng.randint(0, 6))]
        try:
            scan_commandspec(TOOL, argv)
            continue
        except UsageProblem as problem:
            first = problem
        line = usage_problem_line(first, RunContext(argv = tuple(argv), program = PROGRAM, target = tool))
        assert line.text and first.kind not in line.text, argv
        if not line.fix or first.kind in ("positional_as_flag", "help_value"):
            continue
        words = [("1" if word.startswith("<") else word) for word in shlex.split(line.fix)[len(PROGRAM.split()):]]
        try:
            scan_commandspec(TOOL, words)
        except UsageProblem as again:
            assert (again.kind, again.word) != (first.kind, first.word), f"{argv} -> {words}"


def test_the_error_box_and_its_title_are_bold_red() -> None:
    #* bold as the help's boxes are, red as the problem it holds, its title too
    top = display_of(greet, ["Ana", "--lod"]).render(width = 70, colour = True).splitlines()[0]
    assert top.startswith("\x1b[1;31m╭─\x1b[0m\x1b[1;31m Error \x1b[0m")
    #* in a log, error: in the same bold red
    plain_label = display_of(greet, ["Ana", "--lod"]).render(width = 200, colour = True).splitlines()
    assert any(line.startswith("\x1b[1;31m") and "Error" in line for line in plain_label)


# ── every usage problem at once, --no-<switch>, the closest match ignores case ────────────────

def _run_lines(fn: Callable[..., object], argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, list[str]]:
    """A real run through Main (its fix lines read again, as a run reads them): the exit code and the error lines."""
    sys.argv = ["app"]
    code = Main(fn)(argv)
    lines = capsys.readouterr().err.splitlines()
    return code, [line for line in lines if not line.startswith(("usage:", "see:", "      "))]


def two_flags(name: str, *, times: int = 1, mode: str = "a", verbose: bool = False) -> None: ...


@pytest.mark.parametrize(("argv", "expected"), [
    #* The review's repro: both mistakes said; no write: line, since making both fixes gives --times twice.
    (["a", "--tims", "2", "--mdoe", "x", "--times", "z"],
     ["error: --tims is not a flag of app", "error: --mdoe is not a flag of app"]),
    #* Two mistakes, one write: line that makes both fixes.
    (["a", "--tims", "2", "--mdoe", "x"],
     ["error: --tims is not a flag of app", "error: --mdoe is not a flag of app", "write: app a --times 2 --mode x"]),
    #* A mistake and a missing positional: both, one line.
    (["--tims", "2"], ["error: --tims is not a flag of app", "error: app needs <name>", "write: app --times 2 <name>"]),
    #* A flag that is nobody's (no close one): its value can't be known, so reading stops there.
    (["a", "--zork", "2", "--tims", "3"], ["error: --zork is not a flag of app"]),
    #* A fix that would still fail (--times needs a value) is never shown.
    (["a", "--tims"], ["error: --tims is not a flag of app"]),
    #* A misspelled flag near a positional typed by name counts it as filled (no false
    #* "needs <name>"); a misspelled switch before a plain word stops reading (that word may be its value).
    (["--nme", "Ana"], ["error: --nme is not a flag of app", "write: app --name Ana"]),
    (["a", "--verbos", "yes"], ["error: --verbos is not a flag of app"]),
    #* --no-verbose for the switch --verbose: leave it out, never "write --verbose".
    (["a", "--no-verbose"], ["error: --verbose is a switch, off unless typed: leave it out", "write: app a"]),
    (["a", "--no_verbose", "--tims", "2"],
     ["error: --verbose is a switch, off unless typed: leave it out", "error: --tims is not a flag of app",
      "write: app a --times 2"]),
    #* The closest match ignores case; the names don't (--VERBOSE is refused, with its fix).
    (["a", "--VERBOSE", "--TIMES", "3"],
     ["error: --VERBOSE is not a flag of app", "error: --TIMES is not a flag of app", "write: app a --verbose --times 3"]),
    ])
def test_every_usage_problem_at_once(argv: list[str], expected: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert _run_lines(two_flags, argv, capsys) == (2, expected)


def test_a_negated_switch_that_is_itself_a_switch_stays_one(capsys: pytest.CaptureFixture[str]) -> None:
    def build(*, no_cache: bool = False) -> str:
        return f"no_cache={no_cache}"

    sys.argv = ["app"]
    assert Main(build)(["--no-cache"]) == 0
    assert capsys.readouterr().out == "no_cache=True\n"


_MULTI = [rule for rule in RULES if rule[1] != "positional_as_flag"]


@pytest.mark.parametrize("seed", range(40))
def test_several_mistakes_each_reported_and_a_write_line_always_scans_clean(
    seed: int, capsys: pytest.CaptureFixture[str],
    ) -> None:
    rng = random.Random(seed)
    words = rng.sample(_MULTI, rng.randint(2, 3))
    chunks = [list(chunk) for chunk in _CHUNKS]
    for word, _, _ in words:
        chunks.insert(rng.randint(0, len(chunks)), [word])
    argv = [part for chunk in chunks for part in chunk]
    code, lines = _run_lines(tool, argv, capsys)
    errors = [line for line in lines if line.startswith("error:")]
    fixes = [line for line in lines if line.startswith("write:")]
    assert code == 2
    #* Every mistake said, one line each; but reading stops after a misspelled switch followed by a plain word, whose
    #* meaning can't be known (it may be the value the user meant it to take): never a guess.
    stops = any(word == "--dryrun" and following != "--" and not following.startswith("-")
                for word, following in zip(argv, argv[1:]))
    assert (1 <= len(errors) <= len(words)) if stops else len(errors) == len(words), (argv, lines)
    assert len(fixes) <= 1 and (not fixes or lines[-1] == fixes[0]), (argv, lines)  # one write: line, last, if any
    for fix in fixes:
        fixed = shlex.split(fix.removeprefix("write: "))[1:]
        scan_commandspec(TOOL, fixed)                          # never a line that fails again


# ── a class app's traceback starts at the app's own line, never in enforced's wrapper ─────────

def _traceback_of(argv: list[str], capsys: pytest.CaptureFixture[str], *, debug: bool = False) -> list[str]:
    from kremy import BaseApp, flag

    class Boom(BaseApp):
        verbose: bool = flag(default = False)

        def boom(self) -> None:
            raise RuntimeError("boom")

        async def later(self) -> None:
            raise RuntimeError("async boom")

        def assign(self) -> None:
            self.verbose = "yes"                    # type: ignore[assignment]

    sys.argv = ["app"]
    import os
    if debug:
        os.environ["KREMY_DEBUG"] = "1"
    try:
        assert Main(Boom)(argv) == 1
    finally:
        os.environ.pop("KREMY_DEBUG", None)
    return capsys.readouterr().err.splitlines()


@pytest.mark.parametrize(("argv", "line"), [
    (["boom"], 'raise RuntimeError("boom")'),
    (["later"], 'raise RuntimeError("async boom")'),
    (["assign"], 'self.verbose = "yes"                    # type: ignore[assignment]'),
    ])
def test_a_class_app_s_traceback_starts_at_its_own_line(argv: list[str], line: str, capsys: pytest.CaptureFixture[str]) -> None:
    lines = _traceback_of(argv, capsys)
    assert lines[0] == "Traceback (most recent call last):"
    assert lines[1].startswith('  File "') and lines[1].endswith(f", in {argv[0]}") and __file__ in lines[1], lines
    assert lines[2].strip() == line
    assert "enforced wrapper" not in "\n".join(lines)


def test_kremy_debug_still_shows_every_frame(capsys: pytest.CaptureFixture[str]) -> None:
    text = "\n".join(_traceback_of(["boom"], capsys, debug = True))
    assert "<enforced wrapper>" in text and "_entrypoint.py" in text


def test_a_decorator_of_the_app_s_own_still_starts_the_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    import functools

    def logged(fn: Callable[..., object]) -> Callable[..., object]:
        @functools.wraps(fn)
        def wrapper(*args: object, **kwargs: object) -> object:
            return fn(*args, **kwargs)
        return wrapper

    @logged
    def crash(n: int, /) -> None:
        raise RuntimeError(f"broke on {n}")

    sys.argv = ["app"]
    assert Main(crash)(["5"]) == 1
    lines = capsys.readouterr().err.splitlines()
    assert lines[1].endswith(", in wrapper") and lines[-1] == "RuntimeError: broke on 5"


def test_a_reason_s_own_verdict_is_not_said_twice() -> None:
    #* enforced's reason for a duration starts with its own verdict ("not a duration: ..."): kremy's sentence has said
    #* it, so only what follows is kept.
    from datetime import timedelta
    from kremy._errors import _reason_after_verdict

    def wait(*, every: timedelta = timedelta(hours = 1)) -> None: ...

    assert display_of(wait, ["--every", "soon"]).problems == (ErrorLine(
        '--every: "soon" is not a duration (30s, 5m, 1h30m): write it as "30s", "1h30m", "PT30S" or "0:00:30"',
        ),)
    assert _reason_after_verdict("not a duration") == "not a duration"                  # nothing after it: kept
    assert _reason_after_verdict("must be between 1 and 65535") == "must be between 1 and 65535"


# ── what a fix line corrected, drawn bold ────────────────────────────────────

def test_the_words_a_fix_corrects_are_bold_on_a_terminal() -> None:
    from kremy import BaseApp, CommandGroup

    class App(BaseApp):
        pass

    class Report(CommandGroup[App]):
        def write(self, *, loud: bool = False) -> str:
            return "x"

    runner = Runner(Main(App, [Report]), program = "app")
    drawn = runner.invoke("reprt --help", terminal = True).stderr
    assert "app \x1b[1mreport\x1b[0m \x1b[1;36m--help\x1b[0m" in drawn                  # the command bold, --help as ever
    assert "│ write: app report --help " in plain_text(drawn)
    drawn = runner.invoke("report write --lod", terminal = True).stderr
    assert "\x1b[1;36m--loud\x1b[0m" in drawn and "\x1b[1m--loud" not in drawn.replace("\x1b[1;36m", "")
    assert runner.invoke("reprt --help").stderr.splitlines()[1] == "write: app report --help"   # a pipe: plain


@pytest.mark.parametrize(("typed", "fix", "changed"), [
    ("app reprt --help", "app report --help", ["report"]),
    ("app greet --lod 3", "app greet --loud 3", ["--loud"]),
    ("app --env REGION", "app --env REGION=<VALUE>", ["REGION=<VALUE>"]),
    ("app deploy", "app deploy <run|rollback>", ["<run|rollback>"]),
    ("app --region eu deploy run", "app deploy run --region eu", ["deploy", "run"]),     # a move: one side bold
    ("app", "app", []),
    ("", "app go", []),
    ])
def test_which_words_a_fix_changed(typed: str, fix: str, changed: list[str]) -> None:
    from kremy._errors import changed_words

    assert [fix[start:end] for start, end in changed_words(typed, fix)] == changed
