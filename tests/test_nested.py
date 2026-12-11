"""
Apps nested to any depth: a group lists the groups and command classes under it (`commands = [...]`), `Main`'s list
holds the top; the generic is optional and only types `self.kremy` (`root`, and `parent`, the group above), and one that
disagrees with where the class is placed is refused. Paths, help, problems and flags work at every level, up to the
app's `depth` (3 unless `Main(..., depth = ...)` says, at most 8).
"""
from collections.abc import Iterator
from typing import Any, Protocol

import pytest
from enforced import InvalidDataError

from kremy import AppParent, BaseApp, Command, CommandGroup, KremyDefinitionError, Main, flag, hide, hide_flags
from kremy._app import Plugin, build_app_spec
from kremy.testing import Runner


made: list[str] = []                                # entered and left, in order


class Shop(BaseApp):
    """Ship the shop."""
    user: str = flag(default = "ana", doc = "Who ships.")

    def status(self) -> str:
        """Say what is deployed."""
        return "all good"

    def __enter__(self) -> None:
        made.append("enter Shop")

    def __exit__(self, *exc: object) -> None:
        made.append("leave Shop")


ShopGroup = CommandGroup[Shop, AppParent]
ShopCommand = Command[Shop, AppParent]


class Promote(ShopGroup["Canary"], commands = [lambda: Step]):   # a factory: Step is defined below
    """Widen a canary."""
    step: int = flag(default = 5, doc = "Percent more at each step.")


class Step(ShopCommand[Promote], name = "run"):
    """Take the next step."""

    def __call__(self, *, wait: bool = False) -> str:
        promote = self.kremy.parent
        canary = promote.kremy.parent
        deploy = canary.kremy.parent
        return (
            f"step {promote.step} of {canary.percent}% in {deploy.region} by {self.kremy.root.user} "
            f"(verbose {self.kremy.verbose}, wait {wait})"
            )


class Canary(ShopGroup["Deploy"], commands = [Promote]):
    """Send a release to part of the servers first."""
    percent: int = flag(default = 10, doc = "How much of the traffic.")

    def start(self) -> str:
        """Start a canary."""
        return f"canary of {self.percent}% in {self.kremy.parent.region}"

    def __enter__(self) -> None:
        made.append("enter Canary")

    def __exit__(self, *exc: object) -> None:
        made.append("leave Canary")


class Rollback(ShopCommand["Deploy"]):
    """Put the previous release back."""

    def __call__(self, steps: int = 1, /) -> str:
        return f"rolled back {steps}"


class Deploy(ShopGroup, commands = [Canary, Rollback]):
    """Put a release on the servers."""
    region: str = flag(default = "eu", doc = "Where to deploy.")

    def plan(self) -> str:
        """Show what a deploy would do."""
        return f"plan for {self.region}, parent {self.kremy.parent}"

    def __enter__(self) -> None:
        made.append("enter Deploy")

    def __exit__(self, *exc: object) -> None:
        made.append("leave Deploy")


class Db(CommandGroup, commands = [lambda: Migrate]):              # no generic: placed where it is listed
    """The database."""


class Migrate(CommandGroup):
    """Move the schema."""
    dry_run: bool = flag(default = False, doc = "Change nothing.")

    def up(self) -> str:
        """Apply the next migration."""
        return f"up (dry run {self.dry_run}, under {type(self.kremy.parent).__name__})"


shop = Runner(Main(Shop, [Deploy, Db], depth = 4, verbosity = True), program = "shop")


def _out(argv: str) -> tuple[int, str, str]:
    result = shop.invoke(argv)
    return result.exit_code, result.stdout, result.stderr


def _refused(app: Any, items: list[Any] | None = None, **options: Any) -> str:
    with pytest.raises(KremyDefinitionError) as caught:
        Main(app, items, **options)
    return str(caught.value)


# ── run at every level ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("argv", "printed"), [
    ("status", "all good\n"),
    ("deploy plan", "plan for eu, parent None\n"),          # directly under the app: no parent
    ("deploy rollback 2", "rolled back 2\n"),               # a Command class in a group
    ("deploy canary start", "canary of 10% in eu\n"),
    ("deploy canary start --percent 20 --region us", "canary of 20% in us\n"),     # every level's flag, at the end
    ("deploy canary promote run", "step 5 of 10% in eu by ana (verbose 0, wait False)\n"),
    (
        "deploy canary promote run --step 7 --percent 30 --region us --wait -vv --user bo",
        "step 7 of 30% in us by bo (verbose 2, wait True)\n",
        ),
    #* The app's flags, before the path.
    ("--user bo -v deploy canary promote run", "step 5 of 10% in eu by bo (verbose 1, wait False)\n"),
    ("db migrate up --dry-run", "up (dry run True, under Db)\n"),
    ])
def test_a_command_at_any_level_runs_with_every_level_s_flags(argv: str, printed: str) -> None:
    assert _out(argv) == (0, printed, "")


def test_each_level_is_entered_in_order_and_left_after_the_command() -> None:
    made.clear()
    assert _out("deploy canary start") == (0, "canary of 10% in eu\n", "")
    assert made == ["enter Shop", "enter Deploy", "enter Canary", "leave Canary", "leave Deploy", "leave Shop"]


# ── the help at every level ─────────────────────────────────────────────────────────────────

def test_a_group_of_groups_lists_its_commands_and_groups() -> None:
    assert _out("deploy --help") == (0, "\n".join([
        "usage: shop deploy <command> [--region <text>] [--user <text>] [--verbose]",
        "",
        "Put a release on the servers.",
        "",
        "Commands",
        "  plan        Show what a deploy would do.",
        "  canary      Send a release to part of the servers first.",
        "  rollback    Put the previous release back.",
        "",
        "Flags",
        "  --region  text  Where to deploy. (default: eu)",
        "",
        "Global flags",
        "  --user         text  Who ships. (default: ana)",
        "  -v, --verbose        Print more: -v, -vv, -vvv or --verbose, each one more.",
        "",
        ]), "")


def test_the_flags_of_each_level_are_headed_by_the_path_that_reaches_it() -> None:
    assert _out("deploy canary promote run --help") == (0, "\n".join([
        "usage: shop deploy canary promote run [flags]",
        "",
        "Take the next step.",
        "",
        "Flags",
        "  --wait",
        "",
        "deploy canary promote flags",
        "  --step  int  Percent more at each step. (default: 5)",
        "",
        "deploy canary flags",
        "  --percent  int  How much of the traffic. (default: 10)",
        "",
        "deploy flags",
        "  --region  text  Where to deploy. (default: eu)",
        "",
        "Global flags",
        "  --user         text  Who ships. (default: ana)",
        "  -v, --verbose        Print more: -v, -vv, -vvv or --verbose, each one more.",
        "",
        ]), "")


# ── a wrong line at every level ─────────────────────────────────────────────────────────────

def _problem(argv: str, *lines: str) -> None:
    code, out, err = _out(argv)
    assert (code, out, err.splitlines()) == (2, "", list(lines))


def test_a_nested_group_needs_a_command() -> None:
    _problem(
        "deploy canary",
        'error: "shop deploy canary" needs a command: start, promote',
        "write: shop deploy canary <start|promote>",
        "usage: shop deploy canary <command> [flags]",
        "see: shop deploy canary --help",
        )


def test_a_misspelled_nested_group_is_read_on_as_the_closest() -> None:
    _problem(
        "deploy canary promot run",
        'error: "promot" is not a command of "shop deploy canary"',
        "write: shop deploy canary promote run",
        "usage: shop deploy canary <command> [flags]",
        "see: shop deploy canary --help",
        )


def test_a_group_s_flag_between_the_path_s_words_is_moved_after_the_command() -> None:
    _problem(
        "deploy canary --region us promote run",
        "error: --region must come after the command",
        "write: shop deploy canary promote run --region us",
        "usage: shop deploy canary <command> [flags]",
        "see: shop deploy canary --help",
        )


def test_a_flag_of_a_nested_group_typed_on_a_sibling_names_its_owner() -> None:
    _problem(
        "deploy canary start --step 3",
        'error: --step is a flag of "shop deploy canary promote", not of',
        '"shop deploy canary start"',
        "usage: shop deploy canary start [flags]",
        "see: shop deploy canary start --help",
        )


@pytest.mark.parametrize(("argv", "owner"), [
    ("--dry-run deploy canary start", "shop db migrate"),               # before the path
    ("deploy --dry-run canary start", "shop db migrate"),               # between its words
    ("deploy --step 3 canary start", "shop deploy canary promote"),     # a flag with a value
    ])
def test_a_flag_of_another_branch_typed_before_the_command_names_its_owner(argv: str, owner: str) -> None:
    flag_word = argv.split()[1] if argv.startswith("deploy") else argv.split()[0]
    _problem(
        argv,
        f'error: {flag_word} is a flag of "{owner}", not of',
        '"shop deploy canary start"',
        "usage: shop deploy canary start [flags]",
        "see: shop deploy canary start --help",
        )


def test_a_value_problem_of_a_nested_group_s_flag() -> None:
    _problem(
        "deploy canary promote run --percent lots",
        'error: --percent: "lots" is not an int',
        "usage: shop deploy canary promote run [flags]",
        "see: shop deploy canary promote run --help",
        )


# ── the depth ───────────────────────────────────────────────────────────────────────────────

def test_deeper_than_the_default_depth_is_refused_with_its_path() -> None:
    assert _refused(Shop, [Deploy]) == (
        "Step is 4 levels below Shop (deploy canary promote run); the limit is 3: flatten it, or set "
        "Main(Shop, [...], depth = 4)"
        )


def test_a_method_too_deep_is_named_by_its_class() -> None:
    assert _refused(Shop, [Db], depth = 2) == (
        "Migrate.up is 3 levels below Shop (db migrate up); the limit is 2: flatten it, or set "
        "Main(Shop, [...], depth = 3)"
        )


def test_a_group_too_deep_is_refused_before_anything_under_it_is_made() -> None:
    assert _refused(Shop, [Deploy], depth = 2) == (
        "Promote is 3 levels below Shop (deploy canary promote); the limit is 2: flatten it, or set "
        "Main(Shop, [...], depth = 3)"
        )


def test_a_factory_that_makes_a_new_group_each_time_stops_at_the_depth() -> None:
    def endless() -> type:
        class Again(CommandGroup, commands = [endless]):
            def go(self) -> None: ...

        return Again

    assert _refused(Shop, [endless()]) == (
        "Again is 4 levels below Shop (again again again again); the limit is 3: flatten it, or set "
        "Main(Shop, [...], depth = 4)"
        )


@pytest.mark.parametrize("depth", [0, 9, -1])
def test_a_depth_out_of_range_is_refused(depth: int) -> None:
    assert _refused(Shop, [Db], depth = depth) == (
        f"Main(..., depth = {depth}): the depth counts a command's words, from 1 to 8. Give one in that range"
        )


def test_a_depth_that_is_no_int_is_refused_by_enforced() -> None:
    with pytest.raises(InvalidDataError) as caught:
        Main(Shop, [Db], depth = "deep")                            # type: ignore[arg-type]
    assert "depth" in str(caught.value)


def test_past_the_deepest_kremy_reads_only_flattening_helps() -> None:
    def go(self: object) -> str:
        return "deep"

    #* Eight groups, g1 holding g2 ... holding g8, whose method go is the ninth word.
    inner: type = type("G8", (CommandGroup,), {"go": go})
    for level in range(7, 0, -1):
        inner = type(f"G{level}", (CommandGroup,), {}, commands = [inner])
    assert _refused(Shop, [inner], depth = 8) == (
        "go is 9 levels below Shop (g1 g2 g3 g4 g5 g6 g7 g8 go); the limit is 8: flatten it"
        )


def test_depth_one_is_the_app_s_own_commands_only() -> None:
    class Flat(BaseApp):
        def go(self) -> str:
            return "go"

    class Make(Command):
        def __call__(self) -> str:
            return "made"

    class Group(CommandGroup):
        def run(self) -> None: ...

    assert Runner(Main(Flat, [Make], depth = 1), program = "flat").invoke("make").stdout == "made\n"
    assert _refused(Flat, [Group], depth = 1) == (
        "Group.run is 2 levels below Flat (group run); the limit is 1: flatten it, or set Main(Flat, [...], depth = 2)"
        )


# ── where a class goes ──────────────────────────────────────────────────────────────────────

def test_a_class_whose_generic_puts_it_directly_under_the_app_is_refused_nested() -> None:
    class Inner(CommandGroup[Shop]):
        def go(self) -> None: ...

    class Outer(CommandGroup[Shop], commands = [Inner]):
        def stop(self) -> None: ...

    assert _refused(Shop, [Outer]) == (
        "Inner is in Outer's commands, and its generic puts it directly under the app: "
        "class Inner(CommandGroup[Shop, Outer])"
        )


def test_a_class_whose_generic_puts_it_under_a_group_is_refused_at_the_top() -> None:
    assert _refused(Shop, [Canary]) == (
        "Canary's generic puts it under Deploy, and it is in Main's list, directly under the app. List it in "
        "Deploy's commands = [...], or write class Canary(CommandGroup[Shop])"
        )


def test_a_class_whose_generic_names_another_group_is_refused() -> None:
    class Lost(ShopCommand[Deploy]):
        def __call__(self) -> None: ...

    class Elsewhere(ShopGroup, commands = [Lost]):
        def go(self) -> None: ...

    assert _refused(Shop, [Elsewhere]) == (
        "Lost's generic puts it under Deploy, and it is in Elsewhere's commands: class Lost(Command[Shop, Elsewhere])"
        )


def test_a_class_listed_twice_is_refused() -> None:
    class Twice(CommandGroup):
        def go(self) -> None: ...

    class One(CommandGroup, commands = [Twice]):
        def stop(self) -> None: ...

    assert _refused(Shop, [One, Twice]) == (
        "Twice is listed twice: in One's commands and in Main's list. A class is in one place: list it once"
    )


def test_a_command_holds_no_other() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        class Leaf(Command, commands = [Db]):                       # pyright: ignore
            def __call__(self) -> None: ...
    assert str(caught.value) == (
        "Leaf is a Command, which is one command and holds no other: remove commands = [...], or make Leaf a "
        "CommandGroup"
        )


def test_commands_must_be_a_list() -> None:
    class Odd(CommandGroup, commands = Db):                         # type: ignore[arg-type]
        def go(self) -> None: ...

    assert _refused(Shop, [Odd]) == (
        "Odd: commands = the class Db must list the groups and Command classes in it: "
        "class Odd(CommandGroup, commands = [Canary])"
        )


def test_an_item_of_commands_is_refused_as_an_item_of_main_s_list_is() -> None:
    def boom() -> type:
        raise RuntimeError("no config")

    class Odd(CommandGroup, commands = [boom]):
        def go(self) -> None: ...

    assert _refused(Shop, [Odd]) == "Odd's commands, item 1: boom() raised RuntimeError: no config"


def test_a_method_and_a_nested_class_of_one_name_are_refused() -> None:
    class Start(Command):
        def __call__(self) -> None: ...

    class Odd(CommandGroup, commands = [Start]):
        def start(self) -> None: ...

    assert _refused(Shop, [Odd]) == (
        "Odd: the command start is both Odd.start and the command Start. Rename one of them (a group or a Command "
        "class takes name = ...)"
        )


def test_a_group_of_groups_needs_no_method_but_an_empty_one_is_refused() -> None:
    class Empty(CommandGroup, commands = []):
        pass

    assert _refused(Shop, [Empty]) == (
        "Empty has no commands: a group holds at least one (a public method, or a class in commands = [...])"
        )
    assert list(build_app_spec(Shop, [Db]).commands) == ["status", "db"]


def test_a_class_defined_inside_a_group_is_refused_with_where_to_list_it() -> None:
    class Odd(CommandGroup):
        class Inner(CommandGroup):
            def go(self) -> None: ...

        def go(self) -> None: ...

    assert _refused(Shop, [Odd]) == (
        "Odd.Inner is a class inside Odd: define it beside Odd, and list it in Odd's commands = [...]"
        )


def test_a_flag_typed_the_same_at_two_levels_is_refused() -> None:
    class Inner(CommandGroup):
        region: str = "us"

        def go(self) -> None: ...

    class Outer(CommandGroup, commands = [Inner]):
        region: str = "eu"

    assert _refused(Shop, [Outer]) == "--region is declared by Outer and by Inner. Rename one of them"


def test_a_group_named_verbose_is_refused_at_any_depth() -> None:
    class Verbose(CommandGroup):
        def go(self) -> None: ...

    class Outer(CommandGroup, commands = [Verbose]):
        def stop(self) -> None: ...

    assert _refused(Shop, [Outer], verbosity = True) == (
        "Verbose: a group named verbose clashes with --verbose, which kremy keeps for verbosity "
        "(Main(..., verbosity = True)). Rename it, or leave verbosity off"
        )


# ── plugins stay one class ──────────────────────────────────────────────────────────────────

def test_a_plugin_that_lists_commands_is_disabled() -> None:
    found = Plugin(name = "deploy", distribution = "shop_deploy", loaded = Deploy)
    spec = build_app_spec(Shop, [Db], plugins = [found])
    assert [(plugin.name, plugin.reason) for plugin in spec.broken] == [(
        "deploy",
        "Deploy has commands = [...], and a plugin is one group or one Command: its group can't hold others",
        )]


# ── where a class goes: the rest ────────────────────────────────────────────────────────────

def test_a_group_listing_its_own_ancestor_is_a_class_listed_twice() -> None:
    class Up(CommandGroup, commands = [lambda: Down]):
        def go(self) -> None: ...

    class Down(CommandGroup, commands = [Up]):
        def stop(self) -> None: ...

    assert _refused(Shop, [Up]) == (
        "Up is listed twice: in Main's list and in Down's commands. A class is in one place: list it once"
        )


def test_one_class_in_two_groups_is_refused() -> None:
    class Shared(CommandGroup):
        def go(self) -> None: ...

    class First(CommandGroup, commands = [Shared]):
        pass

    class Second(CommandGroup, commands = [Shared]):
        pass

    assert _refused(Shop, [First, Second]) == (
        "Shared is listed twice: in First's commands and in Second's commands. A class is in one place: list it once"
        )


def test_a_class_listed_twice_in_one_list() -> None:
    class Twice(CommandGroup):
        def go(self) -> None: ...

    assert _refused(Shop, [Twice, Twice]) == (
        "Twice is listed twice in Main's list. A class is in one place: list it once"
        )


def test_a_generic_naming_the_app_as_the_parent_is_refused() -> None:
    class Odd(CommandGroup[Shop, Shop]):
        def go(self) -> None: ...

    assert _refused(Shop, [Odd]) == (
        "Odd's generic names the app, Shop, as its parent, and a class directly under the app names none: "
        "class Odd(CommandGroup[Shop])"
        )


def test_a_generic_naming_a_command_as_the_parent_is_refused() -> None:
    class Leaf(Command[Shop]):
        def __call__(self) -> None: ...

    class Odd(CommandGroup[Shop, Leaf]):
        def go(self) -> None: ...

    assert _refused(Shop, [Odd]) == (
        "Odd's generic names Leaf as its parent, and Leaf is a Command, which holds no other: "
        "class Odd(CommandGroup[Shop])"
        )


def test_a_protocol_parent_is_any_group_that_fits_it() -> None:
    class HasRegion(Protocol):
        region: str

    class Fits(Command[Shop, HasRegion]):
        def __call__(self) -> str:
            return self.kremy.parent.region

    class Lacks(Command[Shop, HasRegion]):
        def __call__(self) -> None: ...

    class Here(CommandGroup, commands = [Fits]):
        region: str = "eu"

    class Bare(CommandGroup, commands = [Lacks]):
        def go(self) -> None: ...

    assert Runner(Main(Shop, [Here]), program = "shop").invoke("here fits").stdout == "eu\n"
    assert _refused(Shop, [Bare]) == (
        "Lacks's generic names HasRegion as its parent, which needs region: Bare, the group it is in, doesn't have it"
        )
    assert _refused(Shop, [Fits]) == (
        "Fits's generic puts it under a group that fits HasRegion, and it is in Main's list, directly under the app: "
        "list it in that group's commands = [...], or write class Fits(Command[Shop])"
        )


def test_a_parent_placed_may_be_a_subclass_of_the_one_named() -> None:
    class Base(CommandGroup[Shop]):
        region: str = "eu"

    class Leaf(Command[Shop, Base]):
        def __call__(self) -> str:
            return self.kremy.parent.region

    class Derived(Base, commands = [Leaf]):
        pass

    assert Runner(Main(Shop, [Derived]), program = "shop").invoke("derived leaf").stdout == "eu\n"


def test_a_generic_parent_that_can_t_be_read_is_refused() -> None:
    class Odd(CommandGroup[Shop, "os.Nope"]):                        # type: ignore[name-defined]  # noqa: F821
        def go(self) -> None: ...

    assert _refused(Shop, [Odd]) == (
        "Odd's generic names os.Nope, which can't be found where Odd is defined. Import it there"
        )


def test_a_subclass_of_a_group_holds_what_the_group_holds() -> None:
    class Twin(CommandGroup):
        def go(self) -> str:
            return "twin"

    class Base(CommandGroup, commands = [Twin]):
        def stop(self) -> None: ...

    class Sub(Base):
        pass

    assert list(build_app_spec(Shop, [Sub]).node(("sub",)).commands) == ["stop", "twin"]   # type: ignore[union-attr]


class HasUser(Protocol):
    user: str


UserGroup = CommandGroup[HasUser, AppParent]                        # a template whose root is a Protocol


def test_a_protocol_root_works_through_a_template() -> None:
    class Who(UserGroup):
        def me(self) -> str:
            return self.kremy.root.user

    assert Runner(Main(Shop, [Who]), program = "shop").invoke("who me").stdout == "ana\n"


# ── plugins ─────────────────────────────────────────────────────────────────────────────────

def test_a_plugin_built_on_the_app_s_template_is_added() -> None:
    class Cache(ShopGroup):
        def clear(self) -> str:
            return f"cleared by {self.kremy.root.user}"

    spec = build_app_spec(Shop, [Db], plugins = [Plugin(name = "cache", distribution = "shop_cache", loaded = Cache)])
    assert (list(spec.commands), spec.broken) == (["status", "db", "cache"], ())


def test_a_plugin_whose_generic_names_a_group_is_disabled() -> None:
    class Inside(ShopCommand[Deploy]):
        def __call__(self) -> None: ...

    spec = build_app_spec(Shop, [Db], plugins = [Plugin(name = "inside", distribution = "shop_in", loaded = Inside)])
    assert [plugin.reason for plugin in spec.broken] == [
        "Inside's generic puts it under Deploy, and a plugin goes directly under the app: class Inside(Command[Shop])",
        ]


def test_a_plugin_listed_in_the_app_s_tree_too_is_disabled() -> None:
    spec = build_app_spec(Shop, [Db], plugins = [Plugin(name = "mig", distribution = "shop_mig", loaded = Migrate)])
    assert [plugin.reason for plugin in spec.broken] == [
        'Migrate is listed twice: in Db\'s commands and in plugin "mig" (shop_mig). A class is in one place: list it '
        "once",
        ]


# ── depth through run, and a function app ───────────────────────────────────────────────────

def test_run_takes_the_depth(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from kremy import run

    monkeypatch.setattr("sys.argv", ["shop", "deploy", "canary", "promote", "run"])
    with pytest.raises(SystemExit) as caught:
        run(Shop, [Deploy], depth = 4)
    assert (caught.value.code, capsys.readouterr().out) == (0, "step 5 of 10% in eu by ana (verbose 0, wait False)\n")


def test_a_function_app_takes_no_depth() -> None:
    def greet(name: str, /) -> str:
        return name

    assert _refused(greet, depth = 2) == (
        "Main(greet, depth = 2): the depth is for a class app's nested groups; a function is a single command. "
        "Remove it"
        )


# ── kremy's flags, results and hidden things at depth ───────────────────────────────────────

class Deep(BaseApp):
    def status(self) -> None: ...


class Report(CommandGroup):
    """Reports."""

    async def later(self) -> str:
        """An async command."""
        return "awaited"

    def lines(self) -> Iterator[str]:
        """A generator."""
        yield "one"
        yield "two"


@hide
class Secret(CommandGroup):
    """Not listed."""

    def peek(self) -> str:
        return "peeked"


class Keeper(Command):
    """A command class that opens and closes."""

    def __enter__(self) -> None:
        made.append("enter Keeper")

    def __exit__(self, *exc: object) -> None:
        made.append("leave Keeper")

    def __call__(self) -> str:
        made.append("run Keeper")
        return "kept"


@hide_flags("trace")
class Tools(CommandGroup, commands = [Report, Secret, Keeper]):
    """Tools."""
    trace: bool = False


deep = Runner(Main(Deep, [Tools], version = "1.0"), program = "deep")


@pytest.mark.parametrize(("argv", "printed"), [
    ("tools report later", "awaited\n"),
    ("tools report lines", "one\ntwo\n"),
    ("tools secret peek", "peeked\n"),                          # a hidden group, nested: typed as any
    ("tools report lines --trace", "one\ntwo\n"),               # a hidden flag of the group above
    ("tools report later --version", "deep 1.0\n"),             # --version anywhere on a nested path
    ])
def test_results_versions_and_hidden_things_at_depth(argv: str, printed: str) -> None:
    result = deep.invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, printed, "")


def test_a_command_class_at_depth_is_entered_after_its_groups() -> None:
    made.clear()
    assert deep.invoke("tools keeper").stdout == "kept\n"
    assert made == ["enter Keeper", "run Keeper", "leave Keeper"]


def test_the_help_of_a_nested_group_lists_neither_a_hidden_group_nor_a_hidden_flag() -> None:
    result = deep.invoke("tools --help")
    assert (result.exit_code, result.stdout, result.stderr) == (0, "\n".join([
        "usage: deep tools <command>",
        "",
        "Tools.",
        "",
        "Commands",
        "  report    Reports.",
        "  keeper    A command class that opens and closes.",
        "",
        "Global flags",
        "  --version    Print the version.",
        "",
        ]), "")


def test_a_command_or_a_flag_named_verbose_is_refused_at_any_depth() -> None:
    class Verbose(Command):
        def __call__(self) -> None: ...

    class Loud(CommandGroup):
        def go(self, *, verbose: bool = False) -> None: ...

    class Outer(CommandGroup, commands = [Verbose]):
        pass

    class Other(CommandGroup, commands = [Loud]):
        pass

    assert _refused(Shop, [Outer], verbosity = True) == (
        "Verbose: a command named verbose clashes with --verbose, which kremy keeps for verbosity "
        "(Main(..., verbosity = True)). Rename it, or leave verbosity off"
        )
    assert _refused(Shop, [Other], verbosity = True) == (
        "Loud.go: verbose would be typed --verbose or -v, which kremy keeps for verbosity "
        "(Main(..., verbosity = True)). Rename it, or leave verbosity off"
        )


# ── a parent left to Any: no forward reference, nothing checked of the parent ───────────────

class AnyLeaf(CommandGroup[Shop, Any]):               # defined before the group that lists it
    def go(self) -> str:
        return f"{self.kremy.find(AnyMid).label} {self.kremy.root.user}"


class AnyMid(CommandGroup[Shop, Any], commands = [AnyLeaf]):
    label: str = flag(default = "mid")


class AnyTop(CommandGroup[Shop, Any]):                # Any directly under the app too
    def go(self) -> str:
        return type(self.kremy.parent).__name__


def test_a_parent_left_to_any_is_placed_where_it_is_listed_without_a_forward_reference() -> None:
    app = Runner(Main(Shop, [AnyMid, AnyTop]), program = "shop")
    assert app.invoke("anymid anyleaf go --label x").stdout == "x ana\n"
    assert app.invoke("anytop go").stdout == "NoneType\n"


def test_a_plugin_may_leave_its_parent_to_any() -> None:
    spec = build_app_spec(Shop, [], plugins = [Plugin(name = "top", distribution = "shop_top", loaded = AnyTop)])
    assert list(spec.commands) == ["status", "anytop"]
