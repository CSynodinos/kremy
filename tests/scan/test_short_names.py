"""
Short names: `flag(short = "v")` on an attribute, `Annotated[bool, flag(short = "l")]` in a signature. `-v` is typed
as well as `--verbose`, the help shows `-v, --verbose`, and a mistake's fix keeps the form typed. Checked when `Main`
builds: one letter, not `h`, unique along the path, never on a positional typed by place only.
"""
from typing import Annotated
import sys

import pytest
from enforced import Check

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag
from kremy._help import build_help_display
from kremy._spec import AppSpec, build_function_spec
from kremy.testing import Runner
from cases.app_cases import app_with


@pytest.fixture(autouse = True)
def _program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["app"])


def greet(
    name: str,
    /,
    *,
    loud: Annotated[bool, flag(short = "l")] = False,
    times: Annotated[int, Check(lambda n: n > 0), flag(short = "t")] = 1,
    ) -> str:
    """
    Greet.

    Args:
        loud: Shout.
        times: How many times.
    """
    text = " ".join([f"Hello {name}"] * times)
    return text.upper() if loud else text


def person(name: Annotated[str, flag(short = "n")], *, polite: bool = False) -> str:
    return f"{'Dear ' if polite else ''}{name}"


def run(cli: Main, argv: list[str]) -> tuple[int, str, str]:
    result = Runner(cli, program = "app").invoke(argv)
    return result.exit_code, result.stdout, result.stderr


def test_a_short_name_is_typed_as_the_long_one() -> None:
    cli = Main(greet)
    assert run(cli, ["Ana", "-l", "-t", "2"]) == (0, "HELLO ANA HELLO ANA\n", "")
    assert run(cli, ["Ana", "--loud", "--times=2"]) == (0, "HELLO ANA HELLO ANA\n", "")
    assert run(Main(person), ["-n", "Ana", "--polite"]) == (0, "Dear Ana\n", "")


def test_the_marker_leaves_the_rest_of_the_annotation() -> None:
    spec = build_function_spec(greet)
    loud, times = spec.flags
    assert (loud.annotation, loud.kind, loud.short) == (bool, "switch", "l")      # still exactly bool: a switch
    assert times.short == "t"
    assert str(times.annotation).startswith("typing.Annotated[int, ")          # the check kept, the marker gone


def test_the_check_still_applies() -> None:
    code, _, err = run(Main(greet), ["Ana", "-t", "0"])
    assert (code, err.splitlines()[0]) == (2, 'error: -t: "0" is not an int: failed check n > 0')


def test_the_help_shows_both() -> None:
    display = build_help_display(build_function_spec(greet), program = "app")
    assert [row.name for row in display.flags] == ["-l, --loud", "-t, --times"]
    assert build_help_display(build_function_spec(person), program = "app").positionals[0].name == "<name>, -n, --name"
    assert display.usage == "app <name: text> [--loud] [--times <int>]"


@pytest.mark.parametrize(("argv", "expected"), [
    (["Ana", "-t"], "error: -t needs a value\nwrite: app Ana -t <int>"),
    (["Ana", "-l=yes"], "error: -l is a switch: typing it sets it, so it takes no value\nwrite: app Ana -l"),
    (["Ana", "--l"], "error: --l has one letter, so it takes one dash\nwrite: app Ana -l"),
    (["Ana", "--t=3"], "error: --t has one letter, so it takes one dash\nwrite: app Ana -t=3"),
    (["Ana", "-t5k"], "error: -t5k: a flag's value is a word of its own\nwrite: app Ana -t 5k"),
    (["Ana", "-l", "--loud"], "error: --loud is typed twice: type it once"),
    ])
def test_a_mistake_s_fix_keeps_the_form_typed(argv: list[str], expected: str) -> None:
    code, _, err = run(Main(greet), argv)
    assert code == 2
    assert "\n".join(err.splitlines()[:len(expected.splitlines())]) == expected


class App(BaseApp):
    verbose: bool = flag(default = False, doc = "Print every step.", short = "v")


class Deploy(CommandGroup[App]):
    region: str = flag(default = "eu", short = "r")

    def run(self, tag: str, /, *, dry_run: Annotated[bool, flag(short = "d")] = False) -> str:
        return f"{tag} {self.region} verbose={self.kremy.root.verbose} dry={dry_run}"


def test_a_class_app_s_short_names() -> None:
    cli = Main(app_with(App, [Deploy]))
    assert run(cli, ["-v", "deploy", "run", "v1", "-r", "us", "-d"]) == (0, "v1 us verbose=True dry=True\n", "")
    assert run(cli, ["deploy", "run", "v1", "-v"]) == (0, "v1 eu verbose=True dry=False\n", "")
    code, _, err = run(cli, ["-v", "deploy", "run", "v1", "--verbose"])
    assert (code, err.splitlines()[0]) == (2, "error: --verbose is typed twice: type it once")
    root = cli._root                                     # pyright: ignore[reportPrivateUsage]
    assert isinstance(root, AppSpec)
    rows = build_help_display(root.node(("deploy", "run")), program = "app")
    assert [row.name for row in rows.flags] == ["-d, --dry-run"]
    assert [[row.name for row in group] for _, group in rows.flag_groups] == [["-r, --region"], ["-v, --verbose"]]


def refused(make: object) -> str:
    with pytest.raises(KremyDefinitionError) as caught:
        if callable(make):
            make()
    return str(caught.value)


def test_a_short_name_refused() -> None:
    assert refused(lambda: flag(short = "vv")) == 'flag(short = "vv"): a short name is one letter, typed with one dash: short = "v"'
    assert refused(lambda: flag(short = "h")) == 'flag(short = "h"): -h is kremy\'s, for the help. Choose another letter'
    assert refused(lambda: flag(short = "1")) == 'flag(short = "1"): a short name is one letter, typed with one dash: short = "v"'

    def by_place(name: Annotated[str, flag(short = "n")], /) -> None: ...
    def clash(*, n: int = 1, number: Annotated[int, flag(short = "n")] = 2) -> None: ...
    def with_default(*, loud: Annotated[bool, flag(default = False, short = "l")] = False) -> None: ...
    def with_doc(*, loud: Annotated[bool, flag(doc = "Shout.", short = "l")] = False) -> None: ...

    assert refused(lambda: Main(by_place)) == (
        "by_place: name is typed by place only, so it takes no short name. Remove its flag(short = ...)"
        )
    assert refused(lambda: Main(clash)) == "clash: n and number would both be typed -n. Rename one of them"
    assert refused(lambda: Main(with_default)) == (
        "with_default: loud's flag() takes no default in a signature: the parameter's own is it (loud: ... = <default>)"
        )
    assert refused(lambda: Main(with_doc)) == (
        "with_doc: loud's flag() takes no doc in a signature: it is the docstring's Args: entry for loud"
        )


def test_a_short_name_is_unique_along_the_path() -> None:
    class Quiet(CommandGroup[App]):
        def go(self, *, very: Annotated[bool, flag(short = "v")] = False) -> None: ...

    class Twice(BaseApp):
        verbose: bool = flag(default = False, short = "v")
        vast: bool = flag(default = False, short = "v")

    assert refused(lambda: Main(app_with(App, [Quiet]))) == "-v is declared by App and by Quiet.go. Rename one of them"
    assert refused(lambda: Main(Twice)) == "Twice: verbose and vast would both be typed -v. Rename one of them"


class Shop(BaseApp):
    level: int = flag(default = 0, short = "l")


class Stock(CommandGroup[Shop]):
    def add(
        self,
        name: Annotated[str, flag(short = "n")] = "x",
        *,
        count: Annotated[int, flag(short = "c")] = 1,
        sizes: Annotated[list[int], flag(short = "s")] = [],
        token: Annotated[str, flag(short = "k")],
        ) -> str:
        return "added"


@pytest.mark.parametrize(("argv", "expected"), [
    (["stock", "add", "-k", "t", "-c", "x"], ['error: -c: "x" is not an int']),
    (["stock", "add", "-k", "t", "--count", "x"], ['error: --count: "x" is not an int']),
    (["-l", "x", "stock", "add", "-k", "t"], ['error: -l: "x" is not an int']),                # before the path
    (["stock", "add", "-k", "t", "-s", "x", "--sizes", "y"], [
        'error: -s (the first): "x" is not an int',
        'error: --sizes (the second): "y" is not an int',
        ]),
    (["stock", "add", "-c", "x"], ['error: -c: "x" is not an int', 'error: "app stock add" needs --token <text>']),   # nothing typed: long
    ])
def test_a_value_problem_names_the_form_typed(
    argv: list[str],
    expected: list[str],
    ) -> None:
    code, _, err = run(Main(app_with(Shop, [Stock])), argv)
    assert code == 2
    assert err.splitlines()[:len(expected)] == expected


def test_a_list_typed_before_and_after_the_path_keeps_each_form() -> None:
    class Tagged(BaseApp):
        tags: list[int] = flag(default_factory = list[int], short = "t")

        def go(self) -> str:
            return "gone"

    code, _, err = run(Main(Tagged), ["-t", "1", "go", "--tags", "x", "-t", "y"])
    assert code == 2
    assert err.splitlines()[:2] == [
        'error: --tags (the second): "x" is not an int',
        'error: -t (the third): "y" is not an int',
        ]


# ── a short name clashes across levels: the app's, a group's, a command's, a plugin's ─────────

class Global(BaseApp):
    quiet: bool = flag(default = False, short = "q")

    def ping(self) -> None: ...


class OneLetterGlobal(BaseApp):
    q: bool = False

    def ping(self, *, quiet: Annotated[bool, flag(short = "q")] = False) -> None: ...


def test_a_command_s_short_name_clashes_with_the_apps_one_letter_flag() -> None:
    assert refused(lambda: Main(OneLetterGlobal)) == (
        "-q is declared by OneLetterGlobal and by OneLetterGlobal.ping. Rename one of them"
        )


def test_a_group_s_short_name_clashes_with_the_apps() -> None:
    class Queue(CommandGroup[Global]):
        queue: bool = flag(default = False, short = "q")

        def run(self) -> None: ...

    assert refused(lambda: Main(app_with(Global, [Queue]))) == "-q is declared by Global and by Queue. Rename one of them"


def test_a_command_s_short_name_clashes_with_its_groups_one_letter_flag() -> None:
    class Tidy(CommandGroup[Global]):
        z: bool = False

        def run(self, *, zero: Annotated[bool, flag(short = "z")] = False) -> None: ...

    assert refused(lambda: Main(app_with(Global, [Tidy]))) == "-z is declared by Tidy and by Tidy.run. Rename one of them"


def test_a_group_method_s_short_name_clashes_with_the_apps() -> None:
    class Build(CommandGroup[Global]):
        def site(self, *, queue: Annotated[bool, flag(short = "q")] = False) -> None: ...

    assert refused(lambda: Main(app_with(Global, [Build]))) == (
        "-q is declared by Global and by Build.site. Rename one of them"
        )


def test_a_plugin_s_short_name_clashes_with_the_apps() -> None:
    from kremy._app import Plugin, build_app_spec
    from kremy.plugins import PluginGroup

    class Build(PluginGroup[Global]):
        def site(self, *, queue: Annotated[bool, flag(short = "q")] = False) -> None: ...

    spec = build_app_spec(Global, plugins = [Plugin(name = "build", distribution = "mycli_build", loaded = Build)])
    assert list(spec.children) == ["ping"]
    assert [(plugin.name, plugin.reason) for plugin in spec.disabled_plugins] == [
        ("build", '-q is declared by Global and by Build.site. Rename one of them'),
        ]


def test_the_same_short_name_in_branches_that_never_meet_is_fine() -> None:
    class Left(CommandGroup[Global]):
        def go(self, *, extra: Annotated[bool, flag(short = "x")] = False) -> str:
            return f"left {extra}"

    class Right(CommandGroup[Global]):
        def go(self, *, exact: Annotated[bool, flag(short = "x")] = False) -> str:
            return f"right {exact}"

    cli = Main(app_with(Global, [Left, Right]))
    assert run(cli, ["left", "go", "-x"]) == (0, "left True\n", "")
    assert run(cli, ["right", "go", "-x"]) == (0, "right True\n", "")


# ── every clash is reported, with every name that shares the form ─────────────────────────────

def test_three_names_sharing_a_short_name_are_all_named() -> None:
    def three(
        *,
        quiet: Annotated[bool, flag(short = "q")] = False,
        queue: Annotated[bool, flag(short = "q")] = False,
        quest: Annotated[bool, flag(short = "q")] = False,
        ) -> None: ...

    assert refused(lambda: Main(three)) == (
        "three: quiet, queue and quest would all be typed -q. Rename them, so each form is typed once"
        )


def test_every_form_that_clashes_is_reported_at_once() -> None:
    def two(
        *,
        quiet: Annotated[bool, flag(short = "q")] = False,
        queue: Annotated[bool, flag(short = "q")] = False,
        n: int = 1,
        number: Annotated[int, flag(short = "n")] = 2,
        ) -> None: ...

    assert refused(lambda: Main(two)) == (
        "two: quiet and queue would both be typed -q; n and number would both be typed -n. "
        "Rename them, so each form is typed once"
        )


def test_the_flags_of_a_class_are_reported_the_same_way() -> None:
    class Many(BaseApp):
        quiet: bool = flag(default = False, short = "q")
        queue: bool = flag(default = False, short = "q")
        quest: bool = flag(default = False, short = "q")

        def ping(self) -> None: ...

    assert refused(lambda: Main(Many)) == (
        "Many: quiet, queue and quest would all be typed -q. Rename them, so each form is typed once"
        )


def test_three_levels_sharing_a_short_name_are_all_named() -> None:
    class Mid(CommandGroup[Global]):
        queue: bool = flag(default = False, short = "q")

        def run(self, *, quest: Annotated[bool, flag(short = "q")] = False) -> None: ...

    assert refused(lambda: Main(app_with(Global, [Mid]))) == (
        "-q is declared by Global, by Mid and by Mid.run. Rename them, so each form is typed once"
        )


def test_a_one_letter_name_given_its_own_letter_is_typed_one_way() -> None:
    def tool(*, n: Annotated[bool, flag(short = "n")] = False) -> str:
        return str(n)

    cli = Main(tool)
    assert run(cli, ["-n"]) == (0, "True\n", "")
    assert [row.name for row in build_help_display(build_function_spec(tool), program = "app").flags] == ["-n"]
