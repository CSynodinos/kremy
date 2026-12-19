"""
Class apps of any shape: groups in groups to four command words, each group with its commands, made as an app is
written (`class Deploy(CommandGroup, groups = [...])`). Every path runs its own command and no other, every group's help
lists what is under it, and a path one mistake away is a usage error whose fix reads clean (`fuzzing.oracles`) and,
with nothing left to choose, runs a command of the app.
"""
import pytest

pytest.importorskip("hypothesis")

from collections.abc import Callable
from dataclasses import dataclass, field
import re
import shlex
import sys
import types

from hypothesis import assume, given, strategies as st

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag
from kremy.testing import Runner
from fuzzing.apps import CALLS
from fuzzing.oracles import check_run


WORDS = ["alpha", "beta", "gamma", "delta", "sync", "build", "push", "pull", "clean", "show", "stop", "list"]
DEPTH = 4


@dataclass
class Tree:
    """A group (or the app): its commands' words and the groups under it, each with its word."""
    commands: list[str]
    groups: dict[str, "Tree"] = field(default_factory = dict)


def trees(depth: int = 1) -> st.SearchStrategy[Tree]:
    """A tree whose words are unique at each level; groups nest while there are command words left (`DEPTH`)."""
    @st.composite
    def tree(draw: st.DrawFn) -> Tree:
        words = draw(st.lists(st.sampled_from(WORDS), min_size = 1, max_size = 5, unique = True))
        cut = draw(st.integers(min_value = 1, max_value = len(words)))
        commands, group_words = words[:cut], words[cut:] if depth < DEPTH else []
        return Tree(commands, {word: draw(trees(depth + 1)) for word in group_words})

    return tree()


#* Each group's level (1 for a group under the app): its flag is `--n<level>`, unique along any path.
_LEVEL_OF: dict[type, int] = {}


def _command(path: str) -> Callable[..., None]:
    def command(self: object, value: int = 0) -> None:
        """
        Record what reached it.

        Args:
            value: A number, typed by place.
        """
        levels: list[int] = []
        layer = self
        while isinstance(layer, CommandGroup):
            levels.append(getattr(layer, f"n{_LEVEL_OF[type(layer)]}"))
            layer = layer.kremy.parent
        CALLS.append((path, {"value": value, "levels": tuple(levels)}))
        return

    return command


def _build(tree: Tree, word: str, path: tuple[str, ...], base: type) -> type:
    """
    The class of a group (or the app, at no path), its groups built first, as an app is written; a group has a flag of
    its level, `--n1` to `--n3`, and each command a positional.
    """
    groups = [_build(sub, sub_word, (*path, sub_word), CommandGroup) for sub_word, sub in tree.groups.items()]

    name = word.capitalize() or "App"

    def body(namespace: dict[str, object]) -> None:
        namespace["__doc__"] = f"The {word or 'app'}."
        if path:
            namespace["__annotations__"] = {f"n{len(path)}": int}
            namespace[f"n{len(path)}"] = flag(default = 0, doc = f"A number of level {len(path)}.")
        for command in tree.commands:
            method = _command(" ".join((*path, command)))
            method.__name__, method.__qualname__ = command, f"{name}.{command}"          # as a method written in it
            namespace[command] = method
        return

    keywords = {"groups": groups} if groups else {}
    built = types.new_class(name, (base,), keywords, body)
    _LEVEL_OF[built] = len(path)
    return built


def _paths(tree: Tree, path: tuple[str, ...] = ()) -> tuple[list[tuple[str, ...]], list[tuple[str, ...]]]:
    """Every command's path, and every group's."""
    commands = [(*path, command) for command in tree.commands]
    groups: list[tuple[str, ...]] = []
    for word, sub in tree.groups.items():
        sub_commands, sub_groups = _paths(sub, (*path, word))
        commands += sub_commands
        groups += [(*path, word), *sub_groups]
    return commands, groups


@pytest.mark.fuzz
@given(tree = trees(), data = st.data())
def test_every_path_runs_its_command_and_a_near_one_is_fixed(tree: Tree, data: st.DataObject) -> None:
    cli = Main(_build(tree, "", (), BaseApp), depth = DEPTH)
    runner = Runner(cli, program = "app")
    commands, groups = _paths(tree)
    for path in commands:
        #* The command's value by place, and each group's flag on its path, after the path in any order.
        value = data.draw(st.integers(min_value = -9, max_value = 99))
        levels = tuple(data.draw(st.integers(min_value = 0, max_value = 99)) for _ in path[:-1])
        flags = data.draw(st.permutations([[f"--n{level}", str(number)] for level, number in enumerate(levels, 1)]))
        argv = [*path, str(value), *[word for pair in flags for word in pair]]
        CALLS.clear()
        result = runner.invoke(argv)
        expected = [(" ".join(path), {"value": value, "levels": levels[::-1]})]
        assert (result.exit_code, result.output, CALLS) == (0, "", expected), f"{argv}:\n{result.output}"
    for path in [(), *groups]:
        help_text = runner.invoke([*path, "--help"]).output
        node = tree
        for word in path:
            node = node.groups[word]
        for word in (*node.commands, *node.groups):
            assert f"  {word} " in help_text, f"{word} missing from the help of {path}:\n{help_text}"
    #* One mistake: a word misspelled, dropped or doubled.
    path = list(data.draw(st.sampled_from(commands)))
    at = data.draw(st.integers(min_value = 0, max_value = len(path) - 1))
    word = path[at]
    mistake = data.draw(st.sampled_from([word[1:], word[:-1] + word[-1] * 2, word[1] + word[0] + word[2:], ""]))
    near = [*path[:at], *([mistake] if mistake else []), *path[at + 1:]]
    result = check_run(cli, near, program = "app")
    fixes = [line.removeprefix("write: ") for line in result.stderr.splitlines() if line.startswith("write: ")]
    if fixes and "<" not in fixes[0] and sys.platform != "win32":
        CALLS.clear()
        fixed = runner.invoke(shlex.split(fixes[0])[1:])
        #* It runs a command, or the words left after the command it names are values it refuses (`gamma beta alpha`
        #* fixed as `gamma delta alpha`: alpha is delta's value, no int): the line reads clean, only a value is wrong.
        errors = [line for line in fixed.stderr.splitlines() if line.startswith("error: ")]
        ran = (fixed.exit_code, len(CALLS)) == (0, 1)
        refused_a_value = fixed.exit_code == 2 and all(re.match(r"error: (<value>|--n\d): ", line) for line in errors)
        assert ran or refused_a_value, f"{near} was fixed as {fixes[0]}:\n{fixed.output}"


@pytest.mark.fuzz
@given(tree = trees())
def test_a_tree_deeper_than_its_depth_is_refused(tree: Tree) -> None:
    commands, _ = _paths(tree)
    deepest = max(len(path) for path in commands)
    assume(deepest >= 2)
    limit = deepest - 1
    path = next(path for path in commands if len(path) > limit)            # the first one too deep, as declared
    with pytest.raises(KremyDefinitionError) as refused:
        Main(_build(tree, "", (), BaseApp), depth = limit)
    owner = path[-2].capitalize()
    assert str(refused.value) == (
        f"{owner}.{path[-1]} is {len(path)} levels below App ({' '.join(path)}); the limit is {limit}: flatten it, or "
        f"set Main(App, depth = {deepest})"
        )
