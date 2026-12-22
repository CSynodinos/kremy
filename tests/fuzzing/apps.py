"""
The apps the fuzz and soak tests run: as small as kremy allows, every kind of value a command line types, each
recording what it was given in `CALLS` so a test can compare it with what was typed. None of them ever fails: any
exit code but 0 is a wrong command line (2), or a bug.
"""
from typing import Annotated, Literal
from kremy import BaseApp, CommandGroup, echo, flag
from kremy.models import SecretStr


#* What the last runs were given, by command: cleared by each test before it runs.
CALLS: list[tuple[str, dict[str, object]]] = []

#* Every secret a fuzz test types holds this: it must never be found in what a run writes.
SECRET_MARK = "S3CR3T"

#* A secret by a name of the app's own: hidden as one annotated `SecretStr` is.
type Password = SecretStr


def tool(
    target: str,
    count: int = 1,
    *rest: str,
    name: str = "anon",
    level: Literal["low", "high"] = "low",
    tags: list[str] = [],
    ratio: float = 0.5,
    verbose: bool = False,
    key: Annotated[Password, flag(short = "k")] = SecretStr("none"),
    vault: dict[str, Password] = {},
    n: int = 0,
    q: bool = False,
    ) -> None:
    """
    A function app with a value of every kind.

    Args:
        target: What to work on.
        count: How many times.
        rest: More targets.
        name: Who asks.
        level: How hard.
        tags: A tag; repeat it for more.
        ratio: A fraction.
        verbose: Say more.
        key: The secret key.
        vault: Secrets by name, NAME=SECRET; repeat it for more.
        n: A number, by its short form.
        q: Quiet, by its short form.
    """
    CALLS.append(("tool", {
        "target": target, "count": count, "rest": rest, "name": name, "level": level, "tags": tags,
        "ratio": ratio, "verbose": verbose, "key": key.get_secret_value(),
        "vault": {name: secret.get_secret_value() for name, secret in vault.items()}, "n": n, "q": q,
        }))
    return


def lists(
    counts: list[int],
    point: tuple[int, str],
    /,
    names: set[str] = set(),
    modes: tuple[Literal["low", "high"], ...] = (),
    *,
    q: bool = False,
    ) -> None:
    """
    A function app whose positionals are typed in brackets (`[1,2]`): a list, a fixed-length tuple, a set and a tuple
    of choices, the last two by place or by name.

    Args:
        counts: Numbers, in brackets.
        point: A number and a text, in brackets.
        names: Texts, in brackets.
        modes: Choices, in brackets.
        q: Quiet.
    """
    CALLS.append(("lists", {"counts": counts, "point": point, "names": names, "modes": modes, "q": q}))
    return


class Canary(CommandGroup):
    """A canary release."""
    percent: int = flag(default = 10, doc = "How much of the traffic.")

    def promote(self, step: int = 1) -> None:
        """
        Promote the canary.

        Args:
            step: By how much.
        """
        CALLS.append(("deploy canary promote", {"percent": self.percent, "step": step}))
        return


class Deploy(CommandGroup, groups = [Canary]):
    """Deployments."""
    dry_run: bool = flag(default = False, doc = "Only say what would be done.")
    signing_key: SecretStr = flag(default = SecretStr("none"), doc = "The key to sign with.", short = "k")

    def run(self, target: str, replicas: int = 1) -> None:
        """
        Deploy a target.

        Args:
            target: What to deploy.
            replicas: How many copies.
        """
        CALLS.append(("deploy run", {"target": target, "replicas": replicas, "dry_run": self.dry_run}))
        return

    def rollback(self, version: int) -> None:
        """
        Go back to a version.

        Args:
            version: Which one.
        """
        CALLS.append(("deploy rollback", {"version": version}))
        return

    def scale(self, sizes: list[int], pair: tuple[int, str] = (0, "none")) -> None:
        """
        Scale to sizes.

        Args:
            sizes: The sizes, in brackets.
            pair: A size and a name, in brackets.
        """
        CALLS.append(("deploy scale", {"sizes": sizes, "pair": pair}))
        return

    def unlock(self, password: Password, *, tries: int = 1) -> None:
        """
        Unlock with a password.

        Args:
            password: The password, typed by place.
            tries: How many times.
        """
        CALLS.append(("deploy unlock", {"password": password.get_secret_value(), "tries": tries}))
        return


class Shop(BaseApp, groups = [Deploy]):
    """A class app with a group in a group, global flags, and a secret."""
    region: Literal["eu", "us"] = flag(default = "eu", doc = "Where.")
    loud: bool = flag(default = False, short = "l", doc = "Say more.")
    token: SecretStr = flag(default = SecretStr("none"), doc = "The token.")

    def status(self) -> None:
        """Show the status."""
        echo(f"status of {self.region}")
        CALLS.append(("status", {"region": self.region, "loud": self.loud, "token": self.token.get_secret_value()}))
        return
