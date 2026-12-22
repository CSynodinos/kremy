"""
No output holds a secret typed by a flag of the app, whatever else is wrong with the line: the flag's form misspelled, its
value glued to it, after a `:`, or apart from its `=`, other words before and after it.
"""
import pytest

pytest.importorskip("hypothesis")

from collections.abc import Callable
from typing import Annotated

from hypothesis import given, strategies as st

from kremy import BaseApp, CommandGroup, Main, flag
from kremy.models import SecretStr
from kremy.testing import Runner


SECRET = "S3CRET"


def login(user: str = "", *, token: SecretStr = SecretStr(""), n: Annotated[int, flag(short = "n")] = 1) -> None:
    """Log in."""


class Vault(CommandGroup):
    """The vault."""

    def put(self, name: str, *, token: Annotated[SecretStr, flag(short = "t")] = SecretStr("")) -> None:
        """Put a key."""

    def run(self, times: int = 1) -> None:
        """Run."""


class Keeper(BaseApp, groups = [Vault]):
    """The app."""
    quiet: bool = False

    def go(self) -> None:
        """Go."""


#* How a secret is typed after its flag: (the flag's form, the value) to the words.
FORMS: list[Callable[[str, str], list[str]]] = [
    lambda form, value: [form, value],
    lambda form, value: [f"{form}={value}"],
    lambda form, value: [f"{form}:{value}"],
    lambda form, value: [f"{form}{value}"],
    lambda form, value: [f"{form}=", value],
    lambda form, value: [form, "=", value],
    lambda form, value: [form[1:], value],
    lambda form, value: [form.replace("k", ""), value],
    lambda form, value: [f"{form.replace('k', '')}={value}"],
    ]
VALUES = st.sampled_from([SECRET, f"-{SECRET}", f"my_{SECRET}", f"a {SECRET}", f"[{SECRET}]", f":{SECRET}"])
WORDS = st.lists(
    st.sampled_from(["a", "2", "-3", "--n", "-n5x", "--nn", "-x", "--zzz", "--help", "go", "goo", "vault", "valt", "put", "run"]),
    max_size = 4,
    )


@pytest.mark.fuzz
@pytest.mark.parametrize("app", [login, Keeper])
@given(before = WORDS, after = WORDS, form = st.sampled_from(FORMS), value = VALUES)
def test_no_output_holds_a_secret(
    app: Callable[..., object] | type[BaseApp],
    before: list[str],
    after: list[str],
    form: Callable[[str, str], list[str]],
    value: str,
    ) -> None:
    argv = [*before, *form("--token", value), *after]
    result = Runner(Main(app), program = "app").invoke(argv)
    assert SECRET not in result.output, f"{argv!r}:\n{result.output}"
