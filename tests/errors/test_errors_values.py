"""
`kremy._errors.value_problems`: a value problem worded, in the help's words; the hint of a word typed by place; an Enum
read by its value.
"""
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum, IntEnum, IntFlag, auto
from itertools import combinations, permutations
from typing import Annotated, Literal
from uuid import UUID
import random

import pytest
from enforced import Check
from enforced.data_types import Port, SecretStr

from kremy import Main, TextTransform, flag
from kremy.testing import Runner
from kremy._values.bind import ValueProblems, bind_parameters
from kremy._errors import RunContext, WordedProblem, value_problem_line
from kremy._errors.value_problems import _as_a, _ordinal
from kremy._help import type_wording
from kremy._scan import UsageProblem, scan_commandspec
from kremy._spec import CommandSpec, KremyDefinitionError, build_function_spec
from cases.errors_cases import PROGRAM, copy, Region, deploy, display_of
from helpers import refusal


def value_lines(fn: Callable[..., object], argv: list[str]) -> list[str]:
    spec = build_function_spec(fn)
    scanned = scan_commandspec(spec, argv)
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scanned)
    context = RunContext(argv = tuple(argv), program = PROGRAM, target = spec.target, spec = spec, scanned = scanned)
    return [value_problem_line(problem, context).text for problem in caught.value.problems]


def test_value_problems_worded_in_the_help_s_words() -> None:
    argv = [
        "v1", "two", "--token", "t", "--region", "mars", "--port", "99999", "-n", "0", "--mail", "x",
        "--when", "17/10", "--wait", "5", "--tags", "1", "--tags", "x", "--style", "c",
        ]
    assert value_lines(deploy, argv) == [
        #* typed by place where a --token is taken: it may be the secret
        "<times>: the value typed is not an int",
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


def test_a_required_flag_is_said_as_a_positional_is() -> None:
    assert value_lines(deploy, ["v1"]) == ["app.py needs --token <text>"]



def _send(
    name: str,
    /,
    *files: str,
    token: SecretStr,
    retries: Annotated[int, flag(short = "r")],
    port: Port = Port(80),
    ) -> None: ...


def _sizes(sizes: list[int], *, token: str) -> None: ...


@pytest.mark.usefixtures("posix_forms")
@pytest.mark.parametrize("command, argv, expected", [
    #* only flags are missing: all in one sentence, and one line writes them all
    (_send, ["Ana"], [
        "error: app needs --token <secret> and --retries <int>",
        "write: app Ana --token <secret> --retries <int>",
        ]),
    (_send, ["Ana", "--token", "x"], ["error: app needs --retries <int>", "write: app Ana --token <secret> --retries <int>"]),
    (_send, ["Ana", "--token=x", "--", "-a"], [
        "error: app needs --retries <int>",
        "write: app Ana --token=<secret> --retries <int> -- -a",                # a flag: before the --
        ]),
    #* a positional too: named together, unless the flag was typed, in any of its forms
    (_send, [], [
        "error: app needs <name>, --token <secret> and --retries <int>",
        "write: app <name> --token <secret> --retries <int>",
        ]),
    (_send, ["--token=x"], [
        "error: app needs <name> and --retries <int>",
        "write: app --token=<secret> <name> --retries <int>",
        ]),
    (_send, ["-r", "3"], ["error: app needs <name> and --token <secret>", "write: app -r 3 <name> --token <secret>"]),
    #* another value is wrong: the line would be refused again, so it isn't written
    (_send, ["Ana", "--token", "x", "--port", "y"], [
        "error: app needs --retries <int>",
        'error: --port: "y" is not a port (1-65535)',
        ]),
    #* ... unless one line fixes both
    (_sizes, ["1,2"], [
        'error: <sizes>: "1,2" is not a list: write it in brackets, items split by commas',
        "error: app needs --token <text>",
        "write: app '[1,2]' --token <text>",
        ]),
    ])
def test_a_missing_flag_is_named_and_written(
    command: Callable[..., None],
    argv: list[str],
    expected: list[str],
    ) -> None:
    result = Runner(Main(command)).invoke(argv, width = 200)
    assert result.exit_code == 2
    usage = "<sizes: [int,...]> --token <text>" if command is _sizes else (
        "<name: text> [<files: text>...] --token <secret> --retries <int> [--port <port>]"
        )
    assert result.stderr.splitlines() == [*expected, f"usage: app {usage}", "see: app --help"]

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
     ("PositiveInt[int]", "a PositiveInt[int]"), ("UUID", "a UUID"), ("URL[text]", "a URL[text]"), ("User", "a User"),
     ("Universe", "a Universe"), ("Uninstaller", "an Uninstaller"), ("Uncle", "an Uncle"), ("UPath", "a UPath")],
    )
def test_a_type_as_the_end_of_a_sentence(wording: str, said: str) -> None:
    assert _as_a(wording) == said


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
    scanned = scan_commandspec(build_function_spec(copy), argv)
    assert scanned.positionals_by_place == placed
    #* *args takes the words after those
    assert scanned.words_by_place[len(scanned.positionals_by_place):] == rest


def test_the_trap_s_hint() -> None:
    def greet(name: str, times: int = 1) -> None: ...

    assert value_lines(greet, ["Ana", "--name", "Bo"]) == [
        '<times>: "Ana" is not an int ("Ana" was typed by place, and filled <times> because --name was typed by name)'
        ]
    #* named itself, or nothing named before it: no hint
    assert value_lines(greet, ["--times", "x", "Ana"]) == ['--times: "x" is not an int']
    assert value_lines(greet, ["Ana", "x"]) == ['<times>: "x" is not an int']


def test_the_hint_names_every_positional_named_before_in_the_order_typed() -> None:
    def three(a: int, b: int, c: int, d: int) -> None: ...

    assert value_lines(three, ["-b", "1", "-a", "2", "w", "z"]) == [
        '<c>: "w" is not an int ("w" was typed by place, and filled <c> because -b and -a were typed by name)',
        '<d>: "z" is not an int ("z" was typed by place, and filled <d> because -b and -a were typed by name)',
        ]


def test_the_hint_of_a_secret_never_shows_it() -> None:
    def login(user: str, token: Annotated[SecretStr, Check(lambda value: len(value) > 8)]) -> None: ...

    assert value_lines(login, ["--user", "ana", "hunter2"]) == [
        "<token>: the value typed is not secret text: failed check len(value) > 8 (it was typed by place, and filled "
        "<token> because --user was typed by name)"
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
            line += f' ("{word}" was typed by place, and filled <{name}> because {names} {verb} typed by name)'
        lines.append(line)
    for index, word in enumerate(words[len(open_slots):]):
        lines.append(f'<rest> ({_ordinal(index)}): "{word}" is not an int')
    return lines


def _check_arrangement(
    spec: CommandSpec,
    named_order: list[str],
    count_placed: int,
    rng: random.Random,
    ) -> bool:
    """Type one arrangement, its flags shuffled among the words; False when the scanner refuses it (too few, many)."""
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
    context = RunContext(argv = tuple(argv), program = PROGRAM, target = spec.target, spec = spec, scanned = scanned)
    if not expected:
        bind_parameters(spec, scanned)
        return True
    with pytest.raises(ValueProblems) as caught:
        bind_parameters(spec, scanned)
    got = [value_problem_line(problem, context).text for problem in caught.value.problems]
    assert got == expected, f"def f({spec.target.__code__.co_varnames}): {argv}"
    #* deterministic: the same line, the same hint, every time
    again = [value_problem_line(problem, context).text for problem in caught.value.problems]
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
            spec = build_function_spec(namespace["f"])  # type: ignore[arg-type]
        except (SyntaxError, KremyDefinitionError):
            continue                    # no Python (a default before a required one), or refused by the spec
        nameable = [p.name for p in spec.positionals if p.form]
        for size in range(len(nameable) + 1):
            for chosen in combinations(nameable, size):
                #* every order typed for up to three named; one shuffled order past that (5! orders is the same rule)
                orders = list(permutations(chosen)) if size <= 3 else [tuple(rng.sample(chosen, size))]
                for order in orders:
                    for placed in range(count + 3):
                        checked += _check_arrangement(spec, list(order), placed, rng)
    assert checked > 0


@pytest.mark.parametrize("seed", range(60))
def test_the_hint_on_random_signatures(seed: int) -> None:
    rng = random.Random(seed)
    signatures = _signatures()
    for _ in range(20):
        namespace: dict[str, object] = {}
        try:
            exec(f"def f({rng.choice(signatures)}) -> None: ...", namespace)
            spec = build_function_spec(namespace["f"])  # type: ignore[arg-type]
        except (SyntaxError, KremyDefinitionError):
            continue
        nameable = [p.name for p in spec.positionals if p.form]
        named = rng.sample(nameable, rng.randint(0, len(nameable)))
        _check_arrangement(spec, named, rng.randint(0, 6), rng)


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
    assert refusal(lambda: build_function_spec(namespace["f"])) == message  # type: ignore[arg-type]


def test_an_enum_of_text_or_numbers_is_accepted() -> None:
    #* numbers are read by their text (enforced>=0.2.2)
    def f(level: Level = Level.LOW, *, region: Region = Region.EU, levels: list[Level] = []) -> None: ...

    build_function_spec(f)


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
        assert (cli(argv), capsys.readouterr().err.splitlines()) == (2, [
            first,
            "usage: app <rank: 1|2> [--mixed <a|2>] [--ranks <1|2>]...",
            "see: app --help",
            ])


def test_a_reason_s_own_verdict_is_not_said_twice() -> None:
    #* enforced's reason for a duration starts with its own verdict ("not a duration: ..."): kremy's sentence has said
    #* it, so only what follows is kept.
    from kremy._errors.value_problems import _reason_after_verdict

    def wait(*, every: timedelta = timedelta(hours = 1)) -> None: ...

    assert display_of(wait, ["--every", "soon"]).problems == (WordedProblem(
        '--every: "soon" is not a duration (30s, 5m, 1h30m): write it as "30s", "1h30m", "PT30S" or "0:00:30"',
        ),)
    assert _reason_after_verdict("not a duration") == "not a duration"                  # nothing after it: kept
    assert _reason_after_verdict("must be between 1 and 65535") == "must be between 1 and 65535"


Colour = Annotated[Literal["red", "blue"], lambda colour: colour != "blue"]
type Shade = Literal["dark", "light"]


@pytest.mark.parametrize(("annotation", "expected"), [
    (Literal["auto"], "auto"),
    (Literal["auto"] | None, "auto"),
    (Colour, "one of red | blue"),
    (Shade, "one of dark | light"),
    (Literal["auto"] | int, "one of auto | int"),
    (UUID, "a UUID"),
    ])
def test_a_choice_is_named_by_its_values_alone(annotation: object, expected: str) -> None:
    def pick(value: str) -> None: ...

    pick.__annotations__["value"] = annotation
    assert value_lines(pick, ["x"]) == [f'<value>: "x" is not {expected}']


class Even(TextTransform[int]):
    """An even number."""

    @classmethod
    def transform(cls, raw: str) -> int:
        article = "an" if raw == "1" else "a"
        raise ValueError(f"not {article} even number: write 2")


@pytest.mark.parametrize("typed", ["1", "3"])
def test_a_reason_s_own_verdict_is_left_out(typed: str) -> None:
    def pick(value: Even) -> None: ...

    assert value_lines(pick, [typed]) == [f'<value>: "{typed}" is not an Even[text]: write 2']
