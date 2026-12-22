"""
A `dict` flag, typed as KEY=VALUE pairs: repeatable, one pair a word, split at the first `=`; a key typed twice, a
word without `=` or without a key refused with its fix; the values read through enforced, a problem naming its key.
"""
from collections import OrderedDict, defaultdict
from collections.abc import Mapping
from typing import Annotated, Optional

import pytest
from enforced.data_types import SecretStr

from kremy import BaseApp, CommandGroup, Main, flag
from kremy._spec import build_function_spec, dict_types
from kremy._spec.annotation_kinds import flag_kind
from kremy.testing import Runner
from cases.app_cases import app_with
from helpers import refusal


def deploy(
    *,
    env: dict[str, str] = {},
    limit: dict[str, int] = {},
    bare: dict = {},
    ) -> str:
    """
    Deploy.

    Args:
        env: A variable; repeat to add several.
        limit: A limit.
    """
    return f"env={env} limit={limit} bare={bare}"


runner = Runner(Main(deploy), program = "app")


# ── the spec ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("annotation", "kind"), [
    (dict[str, str], "dict"),
    (dict[str, int], "dict"),
    (dict, "dict"),
    (dict[str, str] | None, "dict"),
    (Optional[dict[str, str]], "dict"),
    (Annotated[dict[str, str], "a note"], "dict"),
    (Annotated[dict[str, str] | None, "a note"], "dict"),
    (list[str], "list"),
    (str, "value"),
    (dict[str, str] | str, "value"),
    ])
def test_a_dict_is_a_dict_flag(annotation: object, kind: str) -> None:
    assert flag_kind(annotation) == kind


@pytest.mark.parametrize(("annotation", "types"), [
    (dict, (str, str)),                                             # a bare dict is text
    (dict[str, int], (str, int)),
    (dict[str, str] | None, (str, str)),
    (Annotated[dict[str, float], "a note"], (str, float)),
    ])
def test_a_dict_flag_s_types(annotation: object, types: tuple[object, object]) -> None:
    assert dict_types(annotation) == types


def test_the_spec_of_a_dict_flag() -> None:
    spec = build_function_spec(deploy)
    assert [(entry.name, entry.kind) for entry in spec.flags] == [("env", "dict"), ("limit", "dict"), ("bare", "dict")]


# ── refused when the app is built ────────────────────────────────────────────

def _refusal(source: str) -> str:
    namespace: dict[str, object] = {
        "defaultdict": defaultdict, "OrderedDict": OrderedDict, "Mapping": Mapping, "Pos": Pos,
        }
    exec(source, namespace)
    function = next(value for key, value in namespace.items() if callable(value) and key == "f")
    return refusal(lambda: build_function_spec(function))             # type: ignore[arg-type]


class Pos:
    pass


@pytest.mark.parametrize(("source", "message"), [
    (
        "def f(*, env: dict[int, str] = {}) -> None: ...",
        "f: env's keys are text, as typed on a command line. Write dict[str, str]",
        ),
    (
        "def f(*, limit: dict[int, float] = {}) -> None: ...",
        "f: limit's keys are text, as typed on a command line. Write dict[str, float]",
        ),
    (
        "def f(*, env: dict[str, list[str]] = {}) -> None: ...",
        "f: env's values are list[str], and KEY=VALUE has one value per key. Use dict[str, str]",
        ),
    (
        "def f(*, env: dict[str, set[int]] = {}) -> None: ...",
        "f: env's values are set[int], and KEY=VALUE has one value per key. Use dict[str, int]",
        ),
    (
        "def f(*, env: dict[str, dict[str, str]] = {}) -> None: ...",
        "f: env's values are dict[str, str], and KEY=VALUE has one value per key. Use dict[str, str]",
        ),
    (
        "def f(*, env: dict[str, Pos] = {}) -> None: ...",
        "f: env's values are a Pos, which no command line can type: no text is read as one. Make it a Transform[str, "
        "Pos] that builds one from the text, or give it a type read from text (text, a number, a path, a date, a "
        "duration, an Enum, a Literal)",
        ),
    (
        "def f(*, env: Mapping[str, str] = {}) -> None: ...",
        "f: env is a collections.abc.Mapping[str, str], and only a dict is typed on a command line, as KEY=VALUE "
        "pairs. Write env: dict[str, str], after *",
        ),
    (
        "def f(*, env: defaultdict[str, str] = defaultdict(str)) -> None: ...",
        "f: env is a collections.defaultdict[str, str], and only a dict is typed on a command line, as KEY=VALUE "
        "pairs. Write env: dict[str, str], after *",
        ),
    (
        "def f(*, env: OrderedDict[str, str] = OrderedDict()) -> None: ...",
        "f: env is a collections.OrderedDict[str, str], and only a dict is typed on a command line, as KEY=VALUE "
        "pairs. Write env: dict[str, str], after *",
        ),
    ])
def test_a_dict_flag_refused_when_written(source: str, message: str) -> None:
    assert _refusal(source) == message


@pytest.mark.parametrize(("source", "message"), [
    (
        "def f(env: dict[str, str], /) -> None: ...",
        "f: env is a dict, and only a flag is typed as KEY=VALUE pairs: a positional is one word each. Make it a "
        "flag: *, env: dict[str, str]",
        ),
    (
        "def f(env: dict[str, str] = {}) -> None: ...",
        "f: env is a dict, and only a flag is typed as KEY=VALUE pairs: a positional is one word each. Make it a "
        "flag: *, env: dict[str, str]",
        ),
    (
        "def f(*env: dict[str, str]) -> None: ...",
        "f: *env is a dict, and only a flag is typed as KEY=VALUE pairs: a positional is one word each. Make it a "
        "flag: *, env: dict[str, str]",
        ),
    ])
def test_a_dict_that_is_not_a_flag_is_refused(source: str, message: str) -> None:
    assert _refusal(source) == message


# ── typed ────────────────────────────────────────────────────────────────────

def test_pairs_in_the_order_typed() -> None:
    result = runner.invoke("--env REGION=eu --env DEBUG= --limit cpu=2 --env C=x=y")
    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == "env={'REGION': 'eu', 'DEBUG': '', 'C': 'x=y'} limit={'cpu': 2} bare={}\n"


def test_the_value_after_an_equals_sign() -> None:
    assert runner.invoke("--env=A=1 --limit=cpu=2").stdout == "env={'A': '1'} limit={'cpu': 2} bare={}\n"


def test_a_value_may_hold_spaces_and_signs() -> None:
    assert runner.invoke(["--env", "MSG=a b=c"]).stdout == "env={'MSG': 'a b=c'} limit={} bare={}\n"


def test_an_empty_value_is_the_empty_text() -> None:
    assert runner.invoke("--env A= --env B=").stdout == "env={'A': '', 'B': ''} limit={} bare={}\n"


def test_a_number_as_a_key_is_its_text() -> None:
    assert runner.invoke("--env 1=x --limit 2=3").stdout == "env={'1': 'x'} limit={'2': 3} bare={}\n"


def test_a_bare_dict_is_text() -> None:
    assert runner.invoke("--bare n=1").stdout == "env={} limit={} bare={'n': '1'}\n"


def test_nothing_typed_is_the_default_untouched_across_runs() -> None:
    def tagged(*, env: dict[str, str] = {}) -> str:
        env["seen"] = "yes"
        return ",".join(env)

    cli = Runner(Main(tagged))
    assert [cli.invoke([]).stdout, cli.invoke([]).stdout] == ["seen\n", "seen\n"]
    assert cli.invoke("--env A=1").stdout == "A,seen\n"


def test_a_default_with_pairs_and_a_dict_that_may_be_none() -> None:
    def tagged(*, env: dict[str, str] = {"A": "1"}, extra: dict[str, int] | None = None) -> str:
        return f"{env} {extra}"

    cli = Runner(Main(tagged))
    assert cli.invoke([]).stdout == "{'A': '1'} None\n"
    assert cli.invoke("--env B=2 --extra n=3").stdout == "{'B': '2'} {'n': 3}\n"


def test_a_short_name() -> None:
    def tagged(*, env: Annotated[dict[str, str], flag(short = "e")] = {}) -> str:
        return str(env)

    cli = Runner(Main(tagged), program = "app")
    assert cli.invoke("-e A=1 --env B=2").stdout == "{'A': '1', 'B': '2'}\n"
    assert cli.invoke("-e A=1 -e A=2").stderr.splitlines() == [
        'error: "A" is typed twice for -e: type it once',
        "usage: app [--env <KEY=VALUE>]...",
        "see: app --help",
        ]


# ── usage problems ───────────────────────────────────────────────────────────

_USAGE = (
    "usage: app [--env <KEY=VALUE>]... [--limit <KEY=int>]... [--bare <KEY=VALUE>]...\n"
    "see: app --help\n"
    )


def test_a_word_without_an_equals_sign() -> None:
    result = runner.invoke("--env REGION")
    assert (result.exit_code, result.stdout) == (2, "")
    assert result.stderr == (
        'error: --env needs KEY=VALUE: "REGION" has no =\n'
        "write: app --env REGION=VALUE\n"
        f"{_USAGE}"
        )


def test_a_word_without_a_key() -> None:
    result = runner.invoke("--env =eu")
    assert result.exit_code == 2
    assert result.stderr == f'error: --env needs a key before the =: "=eu"\nwrite: app --env KEY=eu\n{_USAGE}'


def test_a_key_typed_twice_has_no_fix_line() -> None:
    result = runner.invoke("--env A=1 --limit cpu=1 --env A=2")
    assert result.exit_code == 2
    assert result.stderr == (
        'error: "A" is typed twice for --env: type it once\n'
        f"{_USAGE}"
        )


def test_the_same_key_in_two_flags_is_fine() -> None:
    assert runner.invoke("--env A=1 --bare A=2").exit_code == 0


def test_a_pair_after_a_flag_is_a_missing_value() -> None:
    result = runner.invoke("--env --limit cpu=2")
    assert result.stderr == f"error: --env needs a value\nwrite: app --env <KEY=VALUE> --limit cpu=2\n{_USAGE}"


def test_a_missing_value_at_the_end() -> None:
    result = runner.invoke("--limit")
    assert result.stderr == f"error: --limit needs a value\nwrite: app --limit <KEY=int>\n{_USAGE}"


def test_every_problem_of_a_line_at_once() -> None:
    result = runner.invoke("--env REGION --env =x --env A=1 --env A=2 --lod")
    assert result.stderr == (
        'error: --env needs KEY=VALUE: "REGION" has no =\n'
        'error: --env needs a key before the =: "=x"\n'
        'error: "A" is typed twice for --env: type it once\n'
        "error: --lod is not a flag of app\n"
        f"{_USAGE}"
        )


# ── value problems name the key ──────────────────────────────────────────────

def test_a_value_problem_names_its_key() -> None:
    result = runner.invoke("--limit cpu=x --limit mem=3 --limit gpu=y")
    assert (result.exit_code, result.stdout) == (2, "")
    assert result.stderr == f'error: --limit cpu: "x" is not an int\nerror: --limit gpu: "y" is not an int\n{_USAGE}'


def test_a_pair_s_problem_names_the_form_typed() -> None:
    def tagged(*, limit: Annotated[dict[str, int], flag(short = "l")] = {}) -> str:
        return str(limit)

    result = Runner(Main(tagged)).invoke("-l a=1 --limit b=x -l c=y")
    assert result.stderr.splitlines() == [
        'error: --limit b: "x" is not an int',
        'error: -l c: "y" is not an int',
        "usage: app [--limit <KEY=int>]...",
        "see: app --help",
        ]


def test_a_secret_value_is_never_shown() -> None:
    def tagged(*, tokens: dict[str, SecretStr] = {"main": SecretStr("s3cret")}) -> str:
        return ",".join(tokens)

    app = Runner(Main(tagged))
    assert (app.invoke("--tokens a=1 --tokens b=2").stdout, app.invoke("").stdout) == ("a,b\n", "main\n")
    usage = "usage: app [--tokens <KEY=secret>]...\n"
    assert app.invoke("--tokens s3cret").stderr == (
        'error: --tokens needs KEY=VALUE: "<secret>" has no =\n'
        f"write: app --tokens <KEY=secret>\n{usage}see: app --help\n"
        )
    assert app.invoke("--tokens =s3cret").stderr == (
        'error: --tokens needs a key before the =: "=<secret>"\n'
        f"write: app --tokens <KEY=secret>\n{usage}see: app --help\n"
        )
    assert app.invoke("--help").stdout == f"{usage}\nFlags\n  --tokens  repeatable KEY=secret text\n"


def test_a_value_problem_with_another_flag_s_problem() -> None:
    def tagged(*, limit: dict[str, int] = {}, times: int = 1) -> str:
        return ""

    result = Runner(Main(tagged)).invoke("--limit cpu=x --times two")
    assert result.stderr.splitlines() == [
        'error: --limit cpu: "x" is not an int',
        'error: --times: "two" is not an int',
        "usage: app [--limit <KEY=int>]... [--times <int>]",
        "see: app --help",
        ]


def test_a_dict_flag_that_is_required() -> None:
    def tagged(*, env: dict[str, str]) -> str:
        return str(env)

    result = Runner(Main(tagged)).invoke([])
    assert result.stderr.splitlines() == [
        "error: app needs --env <KEY=VALUE>",
        "write: app --env <KEY=VALUE>",
        "usage: app --env <KEY=VALUE>...",
        "see: app --help",
        ]
    assert Runner(Main(tagged)).invoke("--env A=1").stdout == "{'A': '1'}\n"


def test_a_value_of_its_own_type() -> None:
    from datetime import timedelta

    def tagged(*, waits: dict[str, timedelta] = {}) -> str:
        return str(waits["a"])

    assert Runner(Main(tagged)).invoke("--waits a=90s").stdout == "0:01:30\n"
    assert Runner(Main(tagged)).invoke("--waits a=soon", width = 200).stderr == (
        'error: --waits a: "soon" is not a duration (30s, 5m, 1h30m): write it as "30s", "1h30m", "PT30S" or "0:00:30"\n'
        "usage: app [--waits <KEY=duration>]...\n"
        "see: app --help\n"
        )


# ── the help ─────────────────────────────────────────────────────────────────

def test_the_help_rows() -> None:
    assert runner.invoke("--help").stdout == (
        "usage: app [--env <KEY=VALUE>]... [--limit <KEY=int>]... [--bare <KEY=VALUE>]...\n"
        "\n"
        "Deploy.\n"
        "\n"
        "Flags\n"
        "  --env    repeatable KEY=VALUE  A variable; repeat to add several.\n"
        "  --limit  repeatable KEY=int    A limit.\n"
        "  --bare   repeatable KEY=VALUE\n"
        )


def test_the_help_shows_a_default_as_typed() -> None:
    def tagged(*, env: dict[str, str] = {"A": "1", "B": ""}, tokens: dict[str, SecretStr] = {}) -> str:
        return ""

    assert Runner(Main(tagged)).invoke("--help").stdout == (
        "usage: app [--env <KEY=VALUE>]... [--tokens <KEY=secret>]...\n"
        "\n"
        "Flags\n"
        "  --env     repeatable KEY=VALUE        (default: A=1, B=)\n"
        "  --tokens  repeatable KEY=secret text\n"
        )


# ── a class app ──────────────────────────────────────────────────────────────

class Shop(BaseApp):
    labels: dict[str, str] = flag(default_factory = dict, doc = "A label.")

    def info(self) -> str:
        return f"labels={self.labels}"


class Stock(CommandGroup[Shop]):
    limits: dict[str, int] = flag(default_factory = dict, doc = "A limit.", short = "l")

    def show(self) -> str:
        return f"limits={self.limits} labels={self.kremy.root.labels}"


shop = Runner(Main(app_with(Shop, [Stock])), program = "shop")


def test_a_dict_flag_of_the_app() -> None:
    assert shop.invoke("info --labels a=1 --labels b=2").stdout == "labels={'a': '1', 'b': '2'}\n"


def test_a_dict_flag_of_the_app_before_the_path_and_after() -> None:
    result = shop.invoke("--labels a=1 stock show --labels b=2 -l cpu=4")
    assert result.stdout == "limits={'cpu': 4} labels={'a': '1', 'b': '2'}\n"


def test_a_key_typed_before_and_after_the_path_is_twice() -> None:
    result = shop.invoke("--labels a=1 stock show --labels a=2")
    assert result.exit_code == 2
    assert result.stderr.splitlines() == [
        'error: "a" is typed twice for --labels: type it once',
        "usage: shop stock show [--limits <KEY=int>]... [--labels <KEY=VALUE>]...",
        "see: shop stock show --help",
        ]


def test_a_value_problem_of_a_group_s_flag() -> None:
    result = shop.invoke("stock show -l cpu=x")
    assert result.stderr.splitlines() == [
        'error: -l cpu: "x" is not an int',
        "usage: shop stock show [--limits <KEY=int>]... [--labels <KEY=VALUE>]...",
        "see: shop stock show --help",
        ]


def test_a_class_flag_refused_when_written() -> None:
    class Bad(BaseApp):
        counts: dict[int, str] = flag(default_factory = dict)

        def go(self) -> None: ...

    assert refusal(lambda: Main(Bad)) == "Bad: counts's keys are text, as typed on a command line. Write dict[str, str]"
