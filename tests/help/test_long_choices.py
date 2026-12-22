"""
A long choice cut down: a `Literal` or an `Enum` of more than six values, in the usage line and the help's type column
as many first values as the width leaves (the first two at least), then `...` and the last; in an error the first
five, `...`, the last, and the closest values when one is close.
"""
from enum import Enum
from typing import Annotated, Any, Literal

import pytest

from kremy import BaseApp, CommandGroup, Main, flag
from kremy.plugins import PluginCommand
from kremy.testing import Runner, plain_text, plugin_runner
from kremy._help import choice_values, type_wording
from kremy._drawing import cut_choices, fit_choices, fit_words
from kremy._scan import closest_values


REGIONS = tuple(f"region-{index:02}" for index in range(40))
Region = Literal[REGIONS]                                                   # type: ignore[valid-type]
type Place = Literal["north", "south"]
Zone = Enum("Zone", {f"Z{index:02}": f"zone-{index:02}" for index in range(40)})


def deploy(tag: str, *, region: Region = "region-00", zone: Zone = Zone.Z00, wait: int = 3) -> None:  # type: ignore
    """
    Deploy a release.

    Args:
        tag: The release.
        region: Where it goes.
        zone: Which zone.
        wait: How long to wait.
    """


def target(*, to: Region) -> None:                                         # type: ignore[valid-type]
    """Go somewhere."""


class Ship(CommandGroup):
    """Ship things."""
    region: Region = flag(default = "region-00", doc = "Where it goes.")    # type: ignore[valid-type]

    def run(self, *, zone: Zone) -> None:                                   # type: ignore[valid-type]
        """Run it."""


class Shop(BaseApp, groups = [Ship]):
    """The shop."""


class Ping(PluginCommand[Any]):
    """
    Ping a region.

    Args:
        region: Where to ping.
    """

    def __call__(self, *, region: Region) -> None: ...                     # type: ignore[valid-type]


FUNCTION = Runner(Main(deploy), program = "app")


# ── the rule ─────────────────────────────────────────────────────────────────────────────────

def test_a_choice_of_six_is_never_cut() -> None:
    six = [f"v{index}" for index in range(6)]
    assert cut_choices(six, join = " | ") == "v0 | v1 | v2 | v3 | v4 | v5"
    assert cut_choices(six, join = "|", width = 1) == "v0|v1|v2|v3|v4|v5"


def test_a_choice_of_seven_is_cut() -> None:
    seven = [f"v{index}" for index in range(7)]
    assert cut_choices(seven, join = " | ") == "v0 | v1 | v2 | v3 | v4 | ... | v6"
    assert cut_choices(seven, join = "|", width = 12) == "v0|v1|...|v6"


def test_without_a_width_the_first_five_the_last() -> None:
    assert cut_choices(REGIONS, join = " | ") == (
        "region-00 | region-01 | region-02 | region-03 | region-04 | ... | region-39"
        )
    assert cut_choices(REGIONS, join = "|") == "region-00|region-01|region-02|region-03|region-04|...|region-39"


@pytest.mark.parametrize(("width", "cut"), [
    (1, "region-00|region-01|...|region-39"),                               # the floor, at any width
    (33, "region-00|region-01|...|region-39"),
    (44, "region-00|region-01|region-02|...|region-39"),
    (64, "region-00|region-01|region-02|region-03|region-04|...|region-39"),
    (400, "|".join(REGIONS)),                                               # every value fits: none is cut
    ])
def test_with_a_width_as_many_first_values_as_fit(width: int, cut: str) -> None:
    assert cut_choices(REGIONS, join = "|", width = width) == cut


def test_a_choice_is_cut_where_it_is_drawn_beside_the_rest_of_its_text() -> None:
    marked = type_wording(Region, short = True, mark_long_choices = True)
    assert marked != "|".join(REGIONS)                                      # marked, until the width is known
    assert fit_choices(marked, 44) == "region-00|region-01|region-02|...|region-39"
    assert fit_choices(f"<to: {marked}>", 44) == "<to: region-00|region-01|...|region-39>"
    #* Laid out as rich wraps the line: the choice cut to what is left of its line, or given a line of its own.
    assert fit_words(f"app --to <{marked}> [--loud]", 44) == "app --to <region-00|region-01|...|region-39> [--loud]"
    assert fit_words(f"app --to <{marked}>", 60) == "app --to <region-00|region-01|region-02|...|region-39>"
    assert fit_words(f"app --to [--loud] <{marked}>", 40) == "app --to [--loud] <region-00|region-01|...|region-39>"
    assert fit_choices("int", 3) == "int"


def test_a_value_that_holds_a_mark_of_a_long_choice_is_shown() -> None:
    values = ("a\ue002b", "c\ue003d", "3", "4", "5", "6", "7")
    marked = type_wording(Literal[values], short = True, mark_long_choices = True)          # type: ignore[valid-type]
    assert fit_choices(marked, 80) == "a\ue002b|c\ue003d|3|4|5|...|7"


def test_an_enum_is_cut_by_its_values() -> None:
    assert choice_values(Zone) == tuple(f"zone-{index:02}" for index in range(40))
    assert choice_values(Place) == ("north", "south")                       # through a type alias
    assert type_wording(Zone) == "zone-00 | zone-01 | zone-02 | zone-03 | zone-04 | ... | zone-39"


def test_a_union_is_cut_as_one_list() -> None:
    first, second = Literal[REGIONS[:20]], Literal[REGIONS[20:]]            # type: ignore[valid-type]
    expected = "region-00 | region-01 | region-02 | region-03 | region-04 | ... | region-39"
    assert type_wording(first | second) == expected                         # type: ignore[operator]
    assert type_wording(Region | None) == expected                          # type: ignore[operator]
    assert type_wording(Literal["a", "b", "c"] | Literal["d", "e", "f", "g"]) == "a | b | c | d | e | ... | g"
    assert type_wording(Literal["a", "b", "c"] | Literal["d", "e", "f"] | None) == "a | b | c | d | e | f"


def test_the_closest_values_are_those_as_close_as_the_closest() -> None:
    assert closest_values("region-4", REGIONS, most = 3) == ["region-04", "region-14", "region-24"]
    assert closest_values("regoin-05", REGIONS, most = 3) == ["region-05"]
    assert closest_values("REGION-07", REGIONS, most = 3) == ["region-07"]
    assert closest_values("nowhere", REGIONS, most = 3) == []
    #* Every value as close as the best says nothing: none offered.
    assert closest_values("colour-x", [f"colour-{index}" for index in range(10)], most = 3) == []
    #* A value that shares the letters but not their order is no match, whatever else is: the ratio decides, not the quick ones.
    assert closest_values("region-4", ["r-e-g-i-o-n", "region-04"], most = 3) == ["region-04"]


def test_a_wide_value_takes_two_columns() -> None:
    #* Counted in the terminal's columns, as rich draws it: a wide character takes two.
    wide = [f"東京-{index:02}" for index in range(10)]
    assert cut_choices(wide, join = "|", width = 30) == "東京-00|東京-01|...|東京-09"


# ── the help, at three widths ────────────────────────────────────────────────────────────────

_HELP_120 = """\
usage: app <tag: text> [flags]

Deploy a release.

Arguments
  <tag>, --tag  text  The release. (required)

Flags
  --region  region-00 | region-01 | region-02 | region-03 | region-04 | ... | region-39  Where it goes.
                                                                                         (default: region-00)
  --zone    zone-00 | zone-01 | zone-02 | zone-03 | zone-04 | zone-05 | ... | zone-39    Which zone. (default: zone-00)
  --wait    int                                                                          How long to wait. (default: 3)
"""

_HELP_100 = """\
usage: app <tag: text> [flags]

Deploy a release.

Arguments
  <tag>, --tag  text  The release. (required)

Flags
  --region  region-00 | region-01 | region-02 | ... | region-39    Where it goes.
                                                                   (default: region-00)
  --zone    zone-00 | zone-01 | zone-02 | zone-03 | ... | zone-39  Which zone. (default: zone-00)
  --wait    int                                                    How long to wait. (default: 3)
"""

#* The floor (the first two, ..., the last) wider than its room: it wraps after a |, never cropped.
_HELP_40 = """\
usage: app <tag: text> [flags]

Deploy a release.

Arguments
  <tag>, --tag  text  The release.
                      (required)

Flags
  --region  region-00 |  Where it goes.
            region-01 |  (default:
            ... |        region-00)
            region-39
  --zone    zone-00 |    Which zone.
            zone-01 |    (default:
            ... |        zone-00)
            zone-39
  --wait    int          How long to
                         wait.
                         (default: 3)
"""


@pytest.mark.parametrize(("width", "expected"), [(120, _HELP_120), (100, _HELP_100), (40, _HELP_40)])
def test_the_help_cuts_a_long_choice_to_the_width(width: int, expected: str) -> None:
    result = FUNCTION.invoke("--help", width = width)
    assert (result.exit_code, result.stdout) == (0, expected)


@pytest.mark.parametrize(("width", "usage"), [
    (120, "usage: app --to <region-00|region-01|region-02|region-03|region-04|region-05|region-06|region-07|...|region-39>"),
    (80, "usage: app --to <region-00|region-01|region-02|region-03|...|region-39>"),
    #* The floor wider than the line: on a line of its own, folded, never cropped.
    (36, "usage: app --to\n       <region-00|region-01|...|regi\n       on-39>"),
    ])
def test_the_usage_line_cuts_a_long_choice_to_the_width(width: int, usage: str) -> None:
    result = Runner(Main(target), program = "app").invoke("--help", width = width)
    assert (result.exit_code, result.stdout) == (0, f"{usage}\n\nGo somewhere.\n\nFlags\n{_TO_ROWS[width]}")


_TO_ROWS = {
    120: "  --to  region-00 | region-01 | region-02 | region-03 | region-04 | region-05 | region-06 | ... | region-39  (required)\n",
    80: "  --to  region-00 | region-01 | region-02 | ... | region-39  (required)\n",
    36: "  --to  region-00 |       (required)\n        region-01 |\n        ... | region-39\n",
    }


def test_a_choice_of_six_is_whole_in_the_help_and_seven_is_cut() -> None:
    def six(*, pick: Literal["a1", "b2", "c3", "d4", "e5", "f6"]) -> None: ...
    def seven(*, pick: Literal["a1", "b2", "c3", "d4", "e5", "f6", "g7"]) -> None: ...

    assert Runner(Main(six), program = "app").invoke("--help", width = 50).stdout == """\
usage: app --pick <a1|b2|c3|d4|e5|f6>

Flags
  --pick  a1 | b2 | c3 | d4 | e5 | f6  (required)
"""
    #* Cut in the row, whole in the usage line, where every value fits.
    assert Runner(Main(seven), program = "app").invoke("--help", width = 50).stdout == """\
usage: app --pick <a1|b2|c3|d4|e5|f6|g7>

Flags
  --pick  a1 | b2 | c3 | d4 | ... | g7  (required)
"""


def test_a_group_s_help_cuts_its_choices() -> None:
    result = Runner(Main(Shop), program = "shop").invoke("ship run --help")
    assert (result.exit_code, result.stdout) == (0, """\
usage: shop ship run --zone <zone-00|zone-01|zone-02|zone-03|...|zone-39>
       [flags]

Run it.

Flags
  --zone  zone-00 | zone-01 | zone-02 | zone-03 | ... | zone-39  (required)

ship flags
  --region  region-00 | region-01 | ... | region-39  Where it goes.
                                                     (default: region-00)
""")


def test_a_plugin_s_help_cuts_its_choices() -> None:
    result = plugin_runner(Shop, [Ping]).invoke("ping --help", width = 100)
    assert (result.exit_code, result.stdout) == (0, """\
usage: app ping --region <region-00|region-01|region-02|region-03|region-04|region-05|...|region-39>

Ping a region.

Flags
  --region  region-00 | region-01 | region-02 | ... | region-39  Where to ping. (required)
""")


# ── the errors: a fixed count, the closest values ────────────────────────────────────────────

def test_an_error_lists_the_first_five_and_the_last() -> None:
    result = FUNCTION.invoke("v1 --zone nowhere --region region-4")
    assert (result.exit_code, result.stderr) == (2, """\
error: --region: "region-4" is not one of region-00 | region-01 | region-02 |
region-03 | region-04 | ... | region-39: did you mean region-04, region-14 or
region-24?
error: --zone: "nowhere" is not one of zone-00 | zone-01 | zone-02 | zone-03 |
zone-04 | ... | zone-39
usage: app <tag: text> [flags]
see: app --help
""")


def test_an_error_s_width_never_changes_its_count() -> None:
    #* An error goes to logs too: the same five at any width (only its usage line is cut to it).
    result = Runner(Main(target), program = "app").invoke("--to regoin-05", width = 200)
    assert (result.exit_code, result.stderr) == (2, """\
error: --to: "regoin-05" is not one of region-00 | region-01 | region-02 | region-03 | region-04 | ... | region-39: did you mean region-05?
usage: app --to <region-00|region-01|region-02|region-03|region-04|region-05|region-06|region-07|region-08|region-09|region-10|region-11|region-12|region-13|region-14|region-15|...|region-39>
see: app --help
""")


def test_a_missing_value_s_placeholder_is_cut_as_an_error_is() -> None:
    #* One shell word, read as its first choice when the line is read again.
    result = FUNCTION.invoke("v1 --region", width = 100)
    assert (result.exit_code, result.stderr) == (2, """\
error: --region needs a value
write: app v1 --region <region-00|region-01|region-02|region-03|region-04|...|region-39>
usage: app <tag: text> [flags]
see: app --help
""")


def test_a_group_s_error_offers_the_closest() -> None:
    result = Runner(Main(Shop), program = "shop").invoke("ship run --zone zone-5 --region nowhere")
    assert (result.exit_code, result.stderr) == (2, """\
error: --zone: "zone-5" is not one of zone-00 | zone-01 | zone-02 | zone-03 |
zone-04 | ... | zone-39: did you mean zone-05, zone-15 or zone-25?
error: --region: "nowhere" is not one of region-00 | region-01 | region-02 |
region-03 | region-04 | ... | region-39
usage: shop ship run --zone <zone-00|zone-01|zone-02|zone-03|...|zone-39>
       [flags]
see: shop ship run --help
""")


def test_a_plugin_s_error_offers_the_closest() -> None:
    result = plugin_runner(Shop, [Ping]).invoke("ping --region Region-07", width = 120)
    assert (result.exit_code, result.stderr) == (2, """\
error: --region: "Region-07" is not one of region-00 | region-01 | region-02 | region-03 | region-04 | ... | region-39:
did you mean region-07?
usage: app ping --region <region-00|region-01|region-02|region-03|region-04|region-05|region-06|region-07|...|region-39>
see: app ping --help
""")


def test_a_choice_shown_whole_offers_nothing_more() -> None:
    def seven(*, pick: Literal["a1", "b2", "c3", "d4", "e5", "f6", "g7"]) -> None: ...
    def six(*, pick: Literal["a1", "b2", "c3", "d4", "e5", "f6"]) -> None: ...

    #* Every value is in the sentence already: nothing to offer.
    result = Runner(Main(six), program = "app").invoke("--pick f66")
    assert (result.exit_code, result.stderr) == (2, """\
error: --pick: "f66" is not one of a1 | b2 | c3 | d4 | e5 | f6
usage: app --pick <a1|b2|c3|d4|e5|f6>
see: app --help
""")
    result = Runner(Main(seven), program = "app").invoke("--pick f66", width = 100)
    assert (result.exit_code, result.stderr) == (2, """\
error: --pick: "f66" is not one of a1 | b2 | c3 | d4 | e5 | ... | g7: did you mean f6?
usage: app --pick <a1|b2|c3|d4|e5|f6|g7>
see: app --help
""")


#* The usage line of a 40-value choice at a width of 200, as the errors below end.
_USAGE_200 = (
    "<region-00|region-01|region-02|region-03|region-04|region-05|region-06|region-07|region-08|region-09|region-10|"
    "region-11|region-12|region-13|region-14|region-15|...|region-39>"
    )


def test_a_union_s_error_is_cut_as_one_list() -> None:
    def maybe(*, to: Region | None = None) -> None: ...                    # type: ignore[valid-type]

    result = Runner(Main(maybe), program = "app").invoke("--to regoin-39", width = 200)
    assert (result.exit_code, result.stderr) == (2, (
        'error: --to: "regoin-39" is not one of region-00 | region-01 | region-02 | region-03 | region-04 | ... | '
        "region-39: did you mean region-39?\n"
        f"usage: app [--to {_USAGE_200}]\n"
        "see: app --help\n"
        ))


def test_an_annotated_choice_offers_the_closest() -> None:
    def tagged(*, to: Annotated[Region, "where"]) -> None: ...             # type: ignore[valid-type]

    result = Runner(Main(tagged), program = "app").invoke("--to regoin-05", width = 200)
    assert (result.exit_code, result.stderr) == (2, (
        'error: --to: "regoin-05" is not one of region-00 | region-01 | region-02 | region-03 | region-04 | ... | '
        "region-39: did you mean region-05?\n"
        f"usage: app --to {_USAGE_200}\n"
        "see: app --help\n"
        ))


def test_a_value_too_far_from_every_one_offers_none() -> None:
    #* Below difflib's cutoff (`reg` is half of `region-00`): nothing offered, the list alone.
    assert closest_values("reg", REGIONS, most = 3) == []
    result = Runner(Main(target), program = "app").invoke("--to reg", width = 200)
    assert (result.exit_code, result.stderr) == (2, (
        'error: --to: "reg" is not one of region-00 | region-01 | region-02 | region-03 | region-04 | ... | region-39\n'
        f"usage: app --to {_USAGE_200}\n"
        "see: app --help\n"
        ))


def test_a_list_s_item_offers_the_closest() -> None:
    def tour(*, stops: list[Region]) -> None: ...                          # type: ignore[valid-type]

    result = Runner(Main(tour), program = "app").invoke("--stops region-01 --stops regoin-02", width = 200)
    assert (result.exit_code, result.stderr) == (2, (
        'error: --stops (the second): "regoin-02" is not one of region-00 | region-01 | region-02 | region-03 | '
        "region-04 | ... | region-39: did you mean region-02?\n"
        f"usage: app --stops {_USAGE_200}...\n"
        "see: app --help\n"
        ))


def test_on_a_terminal_the_box_and_the_onion_take_their_room() -> None:
    cli = Runner(Main(target), program = "app")
    assert plain_text(cli.invoke("--help", width = 80, terminal = True).stdout) == """\
🧅 usage: app --to <region-00|region-01|region-02|region-03|...|region-39>

Go somewhere.

╭─ Flags ──────────────────────────────────────────────────────────────────────╮
│ --to  region-00 | region-01 | region-02 | ... | region-39  (required)        │
╰──────────────────────────────────────────────────────────────────────────────╯
"""
    assert plain_text(cli.invoke("--to x", width = 80, terminal = True).stderr) == """\
╭─ Error ──────────────────────────────────────────────────────────────────────╮
│ --to: "x" is not one of region-00 | region-01 | region-02 | region-03 |      │
│ region-04 | ... | region-39                                                  │
╰──────────────────────────────────────────────────────────────────────────────╯
🧅 usage: app --to <region-00|region-01|region-02|region-03|...|region-39>
🧅 see: app --help
"""


@pytest.mark.parametrize(("width", "drawn"), [
    #* 61: the usage line fits beside the onion, the row in the box; one column less and the row's choice wraps, its
    #* `(required)` whole.
    (61, """\
🧅 usage: app --to <region-00|region-01|...|region-39>

Go somewhere.

╭─ Flags ───────────────────────────────────────────────────╮
│ --to  region-00 | region-01 | ... | region-39  (required) │
╰───────────────────────────────────────────────────────────╯
"""),
    (60, """\
🧅 usage: app --to <region-00|region-01|...|region-39>

Go somewhere.

╭─ Flags ──────────────────────────────────────────────────╮
│ --to  region-00 | region-01 | ... |           (required) │
│       region-39                                          │
╰──────────────────────────────────────────────────────────╯
"""),
    ])
def test_on_a_terminal_the_choice_is_cut_to_the_room_the_box_and_the_onion_leave(width: int, drawn: str) -> None:
    result = Runner(Main(target), program = "app").invoke("--help", width = width, terminal = True)
    assert (result.exit_code, plain_text(result.stdout)) == (0, drawn)
