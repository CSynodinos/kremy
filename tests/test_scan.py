"""
`kremy._scan`: what a command line typed, as text (`PLAN_function_app.md`, M2).

The valid side, and which problem each wrong line raises. The problems' wording is Slice 2: here each one is checked
by its kind, the word it was found at and its fix.
"""
import random

import pytest

from kremy._scan import ScannedCommand, UsageProblem, scan_commandspec
from kremy._spec import CommandSpec, get_function_spec


def deploy(
    tag: str,
    target: str = "prod",
    /,
    *,
    dry_run: bool = False,
    verbose: bool = False,
    q: bool = False,
    region: str = "eu",
    n: int = 1,
    tags: list[str] = [],
    from_: str = "",
    ) -> None: ...


def show(*services: str, port: int = 8080) -> None: ...


DEPLOY = get_function_spec(deploy)
SHOW = get_function_spec(show)


def scanned(*positionals: str, **flags: object) -> ScannedCommand:
    return ScannedCommand(command_sequence = (), positionals = positionals, flags = flags)  # type: ignore[arg-type]


# ── the valid side ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["v1"], scanned("v1")),
        (["v1", "staging"], scanned("v1", "staging")),
        #* flags anywhere: first, last, between positionals
        (["--dry-run", "v1"], scanned("v1", dry_run = True)),
        (["v1", "--dry-run"], scanned("v1", dry_run = True)),
        (["v1", "--region", "us", "staging"], scanned("v1", "staging", region = "us")),
        #* a value after = or as the next word; = with nothing is the empty text
        (["v1", "--region=us"], scanned("v1", region = "us")),
        (["v1", "--region="], scanned("v1", region = "")),
        (["v1", "--region=a=b"], scanned("v1", region = "a=b")),
        (["v1", "-n", "3"], scanned("v1", n = "3")),
        (["v1", "-n=3"], scanned("v1", n = "3")),
        #* both spellings of a name, and the trailing _ of from_
        (["v1", "--dry_run"], scanned("v1", dry_run = True)),
        (["v1", "--from", "x"], scanned("v1", from_ = "x")),
        (["v1", "--from_", "x"], scanned("v1", from_ = "x")),
        #* a list flag gathers in the order typed, either spelling
        (["v1", "--tags", "a", "--tags=b", "--tags", "c"], scanned("v1", tags = ["a", "b", "c"])),
        #* several switches, each alone
        (["v1", "-q", "--verbose", "--dry-run"], scanned("v1", q = True, verbose = True, dry_run = True)),
        #* a negative number is a value, never a flag: as a positional and as a flag's next word
        (["-5"], scanned("-5")),
        (["-.5", "-1e3"], scanned("-.5", "-1e3")),
        (["v1", "-n", "-3"], scanned("v1", n = "-3")),
        #* a value that starts with a dash is written with =
        (["v1", "--region=-x"], scanned("v1", region = "-x")),
        #* - alone is a positional (stdin)
        (["-"], scanned("-")),
        #* after --, every word is a positional, --help included
        (["--", "--dry-run"], scanned("--dry-run")),
        (["v1", "--", "-x"], scanned("v1", "-x")),
        (["--", "--help", "x"], scanned("--help", "x")),
        (["v1", "--", "--"], scanned("v1", "--")),
        ],
    )
def test_valid_lines(argv: list[str], expected: ScannedCommand) -> None:
    assert scan_commandspec(DEPLOY, argv) == expected


@pytest.mark.parametrize(
    "argv",
    [
        ["--help"],
        ["-h"],
        ["v1", "--help"],
        ["--help", "v1", "too", "many"],
        ["--nonsense", "-h"],
        ["--region", "--help"],
        ],
    )
def test_help_anywhere_before_double_dash(argv: list[str]) -> None:
    assert scan_commandspec(DEPLOY, argv) == ScannedCommand(command_sequence = (), help = True)


def test_variadic_takes_any_number() -> None:
    assert scan_commandspec(SHOW, []) == ScannedCommand(command_sequence = ())
    assert scan_commandspec(SHOW, ["web", "--port", "1", "api", "db"]) == ScannedCommand(
        command_sequence = (),
        positionals = ("web", "api", "db"),
        flags = {"port": "1"},
        )


def test_only_typed_flags_are_in_scanned() -> None:
    #* Defaults are the value step's (M3): the scanner never reads one.
    assert scan_commandspec(DEPLOY, ["v1"]).flags == {}


# ── which problem each wrong line raises ──────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("argv", "kind", "word", "fix"),
    [
        (["v1", "--regoin", "eu"], "unknown_flag", "--regoin", "--region"),
        (["v1", "--dry-rnu"], "unknown_flag", "--dry-rnu", "--dry-run or --dry_run"),
        (["v1", "--zzzzzz"], "unknown_flag", "--zzzzzz", ""),
        (["v1", "--n", "3"], "dash_count", "--n", "-n"),
        (["v1", "-region", "eu"], "dash_count", "-region", "--region"),
        (["v1", "-dry_run"], "dash_count", "-dry_run", "--dry-run or --dry_run"),
        #* the fix keeps a value given after = (not for a switch: it takes none)
        (["v1", "--n=3"], "dash_count", "--n=3", "-n=3"),
        (["v1", "--n="], "dash_count", "--n=", "-n="),
        (["v1", "-region=eu"], "dash_count", "-region=eu", "--region=eu"),
        (["v1", "-region=a=b"], "dash_count", "-region=a=b", "--region=a=b"),
        (["v1", "-from_=x"], "dash_count", "-from_=x", "--from=x or --from_=x"),
        (["v1", "-dry_run=yes"], "dash_count", "-dry_run=yes", "--dry-run or --dry_run"),
        (["v1", "--q=1"], "dash_count", "--q=1", "-q"),
        (["v1", "-qn"], "bundled", "-qn", "-q -n"),
        (["v1", "-n3"], "glued_value", "-n3", "-n 3"),
        (["v1", "--dry-run=yes"], "switch_value", "--dry-run=yes", "--dry-run or --dry_run"),
        (["v1", "-q="], "switch_value", "-q=", "-q"),
        (["v1", "--region"], "missing_value", "--region", "--region=VALUE"),
        (["v1", "--region", "--verbose"], "missing_value", "--region", "--region=VALUE"),
        (["v1", "--region", "--"], "missing_value", "--region", "--region=VALUE"),
        (["v1", "--region", "eu", "--region", "us"], "given_twice", "--region", "--region"),
        (["v1", "--dry-run", "--dry_run"], "given_twice", "--dry_run", "--dry-run or --dry_run"),
        (["v1", "--from", "a", "--from_", "b"], "given_twice", "--from_", "--from or --from_"),
        ([], "too_few", "", "TAG"),
        (["v1", "staging", "extra"], "too_many", "extra", ""),
        (["--tag", "v1"], "positional_as_flag", "--tag", ""),
        ],
    )
def test_problem(argv: list[str], kind: str, word: str, fix: str) -> None:
    with pytest.raises(UsageProblem) as caught:
        scan_commandspec(DEPLOY, argv)
    assert (caught.value.kind, caught.value.word, caught.value.fix) == (kind, word, fix)
    assert caught.value.spec is DEPLOY


def test_bundled_switches() -> None:
    def tool(*, v: bool = False, q: bool = False) -> None: ...

    with pytest.raises(UsageProblem) as caught:
        scan_commandspec(get_function_spec(tool), ["-vq"])
    assert (caught.value.kind, caught.value.fix) == ("bundled", "-v -q")


def test_first_problem_stops_the_scan() -> None:
    #* After a word it can't place, the rest would be guesswork.
    with pytest.raises(UsageProblem) as caught:
        scan_commandspec(DEPLOY, ["v1", "--regoin", "eu", "--n", "3"])
    assert caught.value.kind == "unknown_flag"


# ── round trips ───────────────────────────────────────────────────────────────────────────────

_NAMES = ["alpha", "beta", "dry_run", "x", "y", "n", "long_name_here", "from_"]


def _random_command(rng: random.Random) -> CommandSpec:
    """A function with random positionals and flags, made by exec: the spec is built as for any app."""
    names = rng.sample(_NAMES, k = rng.randint(0, len(_NAMES)))
    split = rng.randint(0, len(names))
    positional_names, flag_names = names[:split], names[split:]
    positionals = [f"p_{name.rstrip('_')}: str" for name in positional_names]
    variadic = ["*rest: str"] if rng.random() < 0.5 else []
    kinds = {name: rng.choice(["bool", "str", "list[str]"]) for name in flag_names}
    defaults = {"bool": "False", "str": '""', "list[str]": "[]"}
    flags = [f"{name}: {kind} = {defaults[kind]}" for name, kind in kinds.items()]
    head = ", ".join(positionals) + (", /" if positionals else "")
    tail = ", ".join(variadic or (["*"] if flags else [])) + (", " if flags else "") + ", ".join(flags)
    signature = ", ".join(part for part in (head, tail) if part)
    namespace: dict[str, object] = {}
    exec(f"def command({signature}) -> None: ...", namespace)
    return get_function_spec(namespace["command"])  # type: ignore[arg-type]


def _random_call(spec: CommandSpec, rng: random.Random) -> tuple[list[str], ScannedCommand]:
    """A valid call, written as argv with the flags shuffled among the positionals, each value in either form."""
    fixed = [p for p in spec.positionals if not p.variadic]
    words = [rng.choice(["a", "b1", "-5", "x y"]) for _ in fixed]
    if len(fixed) < len(spec.positionals):
        words += [rng.choice(["r", "-1"]) for _ in range(rng.randint(0, 3))]
    chunks: list[list[str]] = [[word] for word in words]
    #* Each flag chunk with what it gives: a list's items are gathered in the order the shuffled chunks end up in.
    given: dict[int, tuple[str, str]] = {}
    flags: dict[str, object] = {}
    for flag in spec.flags:
        typed = rng.choice([flag.form, f"--{flag.name}"]) if len(flag.form) > 2 else flag.form
        if flag.kind == "switch":
            if rng.random() < 0.5:
                flags[flag.name] = True
                chunks.append([typed])
            continue
        for _ in range(rng.randint(0, 3) if flag.kind == "list" else rng.randint(0, 1)):
            value = rng.choice(["v", "", "-2", "a=b", "-dash"])
            #* A value that starts with a dash (and isn't a number) can only be written with =.
            if value.startswith("-dash") or value == "" or rng.random() < 0.5:
                chunk = [f"{typed}={value}"]
            else:
                chunk = [typed, value]
            chunks.append(chunk)
            if flag.kind == "list":
                given[id(chunk)] = (flag.name, value)
            else:
                flags[flag.name] = value
    #* Shuffle the flags among the positionals, keeping the positionals in order.
    positional_chunks = chunks[:len(words)]
    flag_chunks = chunks[len(words):]
    rng.shuffle(flag_chunks)
    merged: list[list[str]] = []
    for chunk in positional_chunks:
        merged.append(chunk)
    for chunk in flag_chunks:
        merged.insert(rng.randint(0, len(merged)), chunk)
    for chunk in merged:
        if id(chunk) in given:
            name, value = given[id(chunk)]
            flags.setdefault(name, []).append(value)  # type: ignore[union-attr]
    argv = [word for chunk in merged for word in chunk]
    return argv, ScannedCommand(command_sequence = (), positionals = tuple(words), flags = flags)  # type: ignore[arg-type]


@pytest.mark.parametrize("seed", range(300))
def test_round_trip(seed: int) -> None:
    rng = random.Random(seed)
    spec = _random_command(rng)
    argv, expected = _random_call(spec, rng)
    assert scan_commandspec(spec, argv) == expected, f"seed {seed}: {argv}"


@pytest.mark.parametrize(
    "argv",
    [
        ["v1", "--n", "3"],
        ["v1", "--n=3"],
        ["v1", "-region", "eu"],
        ["v1", "-region=eu"],
        ["v1", "-dry_run"],
        ["v1", "-dry_run=yes"],
        ["v1", "-from_=x"],
        ["v1", "--q=1"],
        ],
    )
def test_dash_count_fix_is_accepted(argv: list[str]) -> None:
    #* A message can't promise what the scanner refuses: each spelling the fix offers, put in place of the word typed.
    with pytest.raises(UsageProblem) as caught:
        scan_commandspec(DEPLOY, argv)
    problem = caught.value
    assert problem.kind == "dash_count"
    for spelling in problem.fix.split(" or "):
        fixed = [spelling if word == problem.word else word for word in argv]
        scan_commandspec(DEPLOY, fixed)
