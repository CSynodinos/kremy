"""
`kremy._errors`: what kremy prints when a command line is wrong, a usage problem worded.

Each kind's sentence and fix line, asserted whole; every fix line works (scanned back, it is accepted); every rule in
every position, several mistakes at once. Values: `errors/test_errors_values.py`; the displays: `errors/test_errors_displays.py`;
tracebacks and places: `errors/test_errors_tracebacks.py`.
"""
from collections.abc import Callable
import random
import shlex
import sys

import pytest

from kremy import Main
from kremy._errors import Placeholder, RunContext, WordedProblem, usage_problem_line
from kremy._errors.fixes import _shell_join
from kremy._scan import UsageProblem, scan_commandspec
from kremy._spec import build_function_spec
from kremy.testing import Runner
from cases.errors_cases import PROGRAM, greet, USAGE_CASES, display_of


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
        scan_commandspec(build_function_spec(fn), argv)
    return caught.value, RunContext(argv = tuple(argv), program = PROGRAM, target = fn)


def worded(fn: Callable[..., object], argv: list[str]) -> WordedProblem:
    problem, context = problem_of(fn, argv)
    return usage_problem_line(problem, context)


@pytest.mark.parametrize(
    ("fn", "argv", "kind", "text", "fix"),
    USAGE_CASES,
    ids = [f"{case[2]}:{' '.join(case[1]) or '(nothing)'}" for case in USAGE_CASES],
    )
def test_usage_problem_worded(fn: Callable[..., object], argv: list[str], kind: str, text: str, fix: str) -> None:
    problem, context = problem_of(fn, argv)
    assert problem.kind == kind
    assert usage_problem_line(problem, context) == WordedProblem(text, fix)


def test_a_flag_too_early_made_by_hand_is_looked_for_in_the_line() -> None:
    spec = build_function_spec(greet)
    problem = UsageProblem(kind = "flag_too_early", word = "--loud", node = spec)
    context = RunContext(argv = ("--loud", "Ana"), program = PROGRAM, target = greet)
    assert usage_problem_line(problem, context) == WordedProblem(
        "--loud must come after the command", "python3 app.py Ana --loud"
        )


def test_every_kind_has_a_case() -> None:
    #* The function app's kinds (a dict flag's three included); the five path kinds wait for the class app.
    assert {case[2] for case in USAGE_CASES} == {
        "unknown_flag", "dash_count", "bundled_value", "glued_value", "switch_value", "help_value", "missing_value",
        "given_twice", "too_few", "too_many", "positional_as_flag", "pair_no_equals", "pair_no_key", "pair_key_twice",
        }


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
    scanned = scan_commandspec(build_function_spec(fn), [_SAMPLES.get(word, word) for word in words])
    assert not scanned.help


def test_a_word_in_the_place_of_a_misspelled_flag_s_guess_is_not_one_too_many() -> None:
    #* --nope is near --name, which may not be what was meant: Ana is then the name, and nothing is wrong with it.
    def one(name: str) -> None: ...

    def stderr(*argv: str) -> str:
        return Runner(Main(one), program = "app").invoke(list(argv)).stderr

    tail = "usage: app <name: text>\nsee: app --help\n"
    unknown = "error: --nope is not a flag of app\n"
    assert stderr("Ana", "--nope") == unknown + tail
    assert stderr("Ana", "--nope=x") == unknown + tail
    #* One word more than the names there are is one too many whatever was meant.
    assert stderr("Ana", "Bo", "--nope") == (
        'error: app takes at most 1 argument (<name>): "Bo" is one too many\n' + unknown + tail
        )
    #* Typed by its own name, it is no guess.
    assert stderr("Ana", "--name", "Bo") == (
        'error: app takes at most 1 argument (<name>): "Ana" is one too many\n' + tail
        )


def test_a_help_fix_gives_the_help() -> None:
    for argv in (["--help=x"], ["Ana", "-h=x"]):
        line = worded(greet, argv)
        assert scan_commandspec(build_function_spec(greet), shlex.split(line.fix)[2:]).help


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


def test_on_windows_a_control_character_is_a_placeholder(monkeypatch: pytest.MonkeyPatch) -> None:
    #* No Windows shell types one in a word: shown escaped, to be replaced by hand, the line still one line.
    monkeypatch.setattr(sys, "platform", "win32")
    assert _shell_join(["a\nb ", "--loud"]) == "<a\\nb\\u2028> --loud"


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


TOOL = build_function_spec(tool)

#* A bad word, the problem it gives wherever it is typed, and the word its fix writes in its place.
RULES: list[tuple[str, str, list[str]]] = [
    ("--regoin=us", "unknown_flag", ["--region=us"]),
    ("--dryrun", "unknown_flag", ["--dry-run"]),
    ("--v", "dash_count", ["-v"]),
    ("-region=us", "dash_count", ["--region=us"]),
    ("-dry-run", "dash_count", ["--dry-run"]),
    ("-n5k", "glued_value", ["-n", "5k"]),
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
    assert scan_commandspec(TOOL, argv).words_by_place == ("a", "b", word)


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
    #* A misspelled value flag typed with no value: its fix has the value's placeholder, so it reads clean.
    (["a", "--tims"], ["error: --tims is not a flag of app", "write: app a --times <int>"]),
    #* ... and another fix's placeholder after it is never read as that value.
    (["--tims"], ["error: --tims is not a flag of app", "error: app needs <name>", "write: app --times <int> <name>"]),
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
