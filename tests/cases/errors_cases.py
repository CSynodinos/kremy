"""
What the error tests share: the app they read lines against, and how a problem is worded for a test.
"""
from collections.abc import Callable
from datetime import date, timedelta
from enum import Enum
from typing import Literal

from enforced.data_types import Email, Port, PositiveInt, SecretStr

from kremy._values.bind import ValueProblems, bind_parameters
from kremy._errors import ErrorDisplay, RunContext, display_for
from kremy._scan import UsageProblem, scan_commandspec
from kremy._spec import build_function_spec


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


def ship(tag: str, region: str = "us", count: str = "1", /) -> None: ...


def none() -> None: ...


def tagged(*, env: dict[str, str] = {}) -> None: ...


def cluster(src: str, *, q: bool = False, n: int = 1) -> None: ...


#* (the function, argv) -> (the kind, the sentence, the fix line)
USAGE_CASES: list[tuple[Callable[..., object], list[str], str, str, str]] = [
    (greet, ["Ana", "--lod"], "unknown_flag",
     "--lod is not a flag of app.py", "python3 app.py Ana --loud"),
    #* a value typed after = is kept, whatever it holds
    (greet, ["Ana", "-region=eu or us"], "dash_count",
     "-region is a word, so it takes two dashes", "python3 app.py Ana '--region=eu or us'"),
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
     "-dry_run is a word, so it takes two dashes", "python3 app.py Ana --dry-run"),
    (cluster, ["x", "-qn", "3"], "bundled_value", "-qn: -n takes a value, so it is a word of its own", "python3 app.py x -q -n 3"),
    (greet, ["Ana", "-n5k"], "glued_value", "-n5k: a flag's value is a word of its own", "python3 app.py Ana -n 5k"),
    (greet, ["Ana", "-n-5"], "glued_value", "-n-5: a flag's value is a word of its own", "python3 app.py Ana -n -5"),
    #* ... with two dashes too: the value as typed, its `_` and its `=` kept
    (greet, ["Ana", "--n5"], "glued_value", "--n5: a flag's value is a word of its own", "python3 app.py Ana -n 5"),
    (greet, ["Ana", "--n1_000"], "glued_value",
     "--n1_000: a flag's value is a word of its own", "python3 app.py Ana -n 1_000"),
    (greet, ["Ana", "--n5=3"], "glued_value", "--n5=3: a flag's value is a word of its own", "python3 app.py Ana -n 5=3"),
    (greet, ["Ana", "--loud=yes"], "switch_value",
     "--loud is a switch: typing it sets it, so it takes no value", "python3 app.py Ana --loud"),
    (greet, ["Ana", "--dry_run=yes"], "switch_value",
     "--dry_run is a switch: typing it sets it, so it takes no value", "python3 app.py Ana --dry-run"),
    (greet, ["--help=x"], "help_value", "--help takes no value", "python3 app.py --help"),
    (greet, ["Ana", "-h=x"], "help_value", "-h takes no value", "python3 app.py Ana -h"),
    #* the value is the user's to choose: a placeholder where it goes, as the help writes one
    (greet, ["Ana", "--region"], "missing_value", "--region needs a value", "python3 app.py Ana --region <eu|us>"),
    (greet, ["Ana", "-n", "--loud"], "missing_value", "-n needs a value", "python3 app.py Ana -n <int> --loud"),
    (greet, ["Ana", "-n", "1", "-n", "2"], "given_twice", "-n is typed twice: type it once", ""),
    (greet, ["Ana", "--from", "a", "--from_", "b"], "given_twice", "--from_ is typed twice: type it once", ""),
    (greet, [], "too_few", "app.py needs <name>", "python3 app.py <name>"),
    (greet, ["--loud"], "too_few", "app.py needs <name>", "python3 app.py --loud <name>"),
    (copy, ["--dest", "b"], "too_few", "app.py needs <src>", "python3 app.py --dest b <src>"),
    (greet, ["Ana", "2", "x"], "too_many",
     'app.py takes at most 2 arguments (<name>, <times>): "x" is one too many', ""),
    (none, ["x"], "too_many", 'app.py takes no arguments: "x" is one too many', ""),
    #* in its place by position: the value goes where that positional's slot is
    (greet, ["--name", "Ana"], "positional_as_flag", "<name> is typed by place, never by name", "python3 app.py Ana"),
    (greet, ["--times", "2", "Ana"], "positional_as_flag",
     "<times> is typed by place, never by name", "python3 app.py Ana 2"),
    (greet, ["Ana", "--times=3"], "positional_as_flag",
     "<times> is typed by place, never by name", "python3 app.py Ana 3"),
    #* ... and before a `--` that ends the line
    (greet, ["--name", "Ana", "--loud", "--"], "positional_as_flag",
     "<name> is typed by place, never by name", "python3 app.py --loud Ana --"),
    (greet, ["--times", "2", "--", "-a"], "positional_as_flag",
     "<times> is typed by place, never by name", "python3 app.py -- -a 2"),
    #* ... no line when one before it isn't typed: by place the value would be that one's; nor for a -- as the value
    (ship, ["app", "--count", "3"], "positional_as_flag", "<count> is typed by place, never by name", ""),
    (ship, ["app", "eu", "--count", "3"], "positional_as_flag",
     "<count> is typed by place, never by name", "python3 app.py app eu 3"),
    (greet, ["--name=--"], "positional_as_flag", "<name> is typed by place, never by name", ""),
    (copy, ["a", "--rest", "z", "b"], "positional_as_flag",
     "<rest> is typed by place, never by name", "python3 app.py a b z"),
    #* ... *args after every word typed by place, before the flags after them
    (copy, ["a", "--rest", "z", "-v"], "positional_as_flag",
     "<rest> is typed by place, never by name", "python3 app.py a z -v"),
    #* a dict flag's word is KEY=VALUE: the fix keeps the key typed, in the word it was typed in
    (tagged, ["--env", "REGION"], "pair_no_equals",
     '--env needs KEY=VALUE: "REGION" has no =', "python3 app.py --env REGION=VALUE"),
    (tagged, ["--env=REGION"], "pair_no_equals",
     '--env needs KEY=VALUE: "REGION" has no =', "python3 app.py --env=REGION=VALUE"),
    (tagged, ["--env", "=eu"], "pair_no_key",
     '--env needs a key before the =: "=eu"', "python3 app.py --env KEY=eu"),
    (tagged, ["--env", "A=1", "--env", "A=2"], "pair_key_twice", '"A" is typed twice for --env: type it once', ""),
    (tagged, ["--env"], "missing_value", "--env needs a value", "python3 app.py --env <KEY=VALUE>"),
    ]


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


def display_of(fn: Callable[..., object], argv: list[str]) -> ErrorDisplay:
    spec = build_function_spec(fn)
    scanned = None
    try:
        scanned = scan_commandspec(spec, argv)
        bind_parameters(spec, scanned)
    except (UsageProblem, ValueProblems) as problem:
        context = RunContext(argv = tuple(argv), program = PROGRAM, target = fn, spec = spec, scanned = scanned)
        display = display_for(problem, context)
        assert isinstance(display, ErrorDisplay)
        return display
    raise AssertionError(f"{argv} went through")
