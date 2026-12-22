"""
`self.kremy.find(Group)`: the nearest object above that is exactly that class, up to the app, typed as it. Asking for
its own class gives the object itself, with a warning; a class nothing above is, or only a subclass of it, is refused
with what is above.
"""
import pytest

from kremy import AppParent, BaseApp, CommandGroup, Main, flag
from kremy.testing import Runner


ShopGroup = CommandGroup["Shop", AppParent]               # the app named as text: it lists these groups below


class Promote(ShopGroup["Canary"]):
    def run(self) -> str:
        deploy, canary, shop = self.kremy.find(Deploy), self.kremy.find(Canary), self.kremy.find(Shop)
        return f"{deploy.region} {canary.percent} {shop.user}, root is {self.kremy.root is shop}"


class Canary(ShopGroup["Deploy"], groups = [Promote]):
    percent: int = flag(default = 10)

    def start(self) -> str:
        return f"{self.kremy.find(Deploy).region} {self.kremy.find(Shop).user}"

    def again(self) -> str:
        return str(self.kremy.find(Canary))                  # itself

    def audit(self) -> str:
        return str(self.kremy.find(Billing))                 # nowhere above


class Deploy(ShopGroup, groups = [Canary]):
    region: str = flag(default = "eu")

    def plan(self) -> str:
        return self.kremy.find(Shop).user                    # directly under the app: only the app is above


class Billing(ShopGroup):
    def pay(self) -> str:
        return "paid"


class Base(ShopGroup):
    pass


class Sub(Base, groups = [lambda: Leaf]):
    def go(self) -> str:
        return "went"


class Leaf(ShopGroup[Sub]):
    def go(self) -> str:
        return str(self.kremy.find(Base))                    # Sub is a Base, but it is not exactly one


class Shop(BaseApp, groups = [Deploy, Billing, Sub]):
    user: str = flag(default = "ana")

    def status(self) -> str:
        return f"user {self.kremy.find(Shop).user}"          # the app asks for itself

    def lost(self) -> str:
        return str(self.kremy.find(Deploy))                  # nothing is above the app


shop = Runner(Main(Shop, depth = 4), program = "shop")


def _out(argv: str) -> tuple[int, str, str]:
    result = shop.invoke(argv)
    return result.exit_code, result.stdout, result.stderr


@pytest.mark.parametrize(("argv", "printed"), [
    ("deploy plan", "ana\n"),
    ("deploy canary start --region us --user bo", "us bo\n"),
    ("deploy canary promote run --region us --percent 20", "us 20 ana, root is True\n"),
    ])
def test_find_gives_the_group_above_by_its_class_however_far(argv: str, printed: str) -> None:
    assert _out(argv) == (0, printed, "")


def test_asking_for_its_own_class_warns_and_gives_the_object_itself() -> None:
    with pytest.warns(UserWarning) as warned:
        code, out, _ = _out("deploy canary again")
    assert code == 0 and out.startswith("Canary(")           # the object itself, printed
    assert [str(each.message) for each in warned] == [
        "Canary asked for a Canary above it, and that is itself: self.kremy.find(Canary) returns it. Remove the call, "
        "or ask for the group above Canary"
        ]


def test_the_app_asking_for_its_own_class_is_itself_too() -> None:
    with pytest.warns(UserWarning) as warned:
        assert _out("status") == (0, "user ana\n", "")
    assert [str(each.message) for each in warned] == [
        "Shop asked for a Shop above it, and that is itself: self.kremy.find(Shop) returns it. Remove the call, or "
        "ask for the group above Shop"
        ]


@pytest.mark.parametrize(("argv", "message", "place"), [
    (
        "deploy canary audit",
        "Canary asked for a Billing above it, and what is above it is Deploy, then Shop (the app last): ask for one "
        "of those, or put Canary under a Billing",
        "in audit",
        ),
    (
        "sub leaf go",
        "Leaf asked for a Base above it, and what is above it is Sub, then Shop (the app last): ask for one of "
        "those, or put Leaf under a Base",
        "in go",
        ),
    (
        "lost",
        "Shop asked for a Deploy above it, and the app has nothing above it: ask from a group under a Deploy",
        "in lost",
        ),
    ])
def test_a_class_that_is_not_above_is_refused_with_what_is(argv: str, message: str, place: str) -> None:
    code, out, err = _out(argv)
    first, second = err.splitlines()
    assert (code, out) == (1, "")
    assert first == f"KremyDefinitionError: {message}"
    assert second.startswith("  at ") and second.endswith(f", {place}") and "app/test_find.py:" in second
