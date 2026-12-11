"""
`--version`: kremy's flag when an app gives a version (`Main(..., version = "1.4.0")`, or
`from_distribution("mycli")`), typed alone, anywhere before `--`; no flag of the app may be typed so.
"""
from .._scan import UsageProblem
from .._spec import AppSpec, CommandSpec, Flag, KremyDefinitionError, Positional, describe_object, function_label
from dataclasses import dataclass
from typing import Final
from enforced import validate
from enforced.data_types import NonEmptyStr


__all__ = [
    "FromDistribution",
    "asks_for_version",
    "check_version_free",
    "checked_version",
    "ensure_no_version_entries",
    "from_distribution",
    "refuse_version_value",
    ]


@dataclass(frozen = True, slots = True)
class FromDistribution:
    """
    A version read from an installed distribution's metadata, only when `--version` is typed: a run never pays for
    reading it. Made by `from_distribution`.

    Args:
        name (str): The distribution's name, as `pip` knows it (`mycli`).
    """
    name: str


@validate
def from_distribution(name: NonEmptyStr) -> FromDistribution:
    """
    The version of an installed distribution, for `Main(..., version = from_distribution("mycli"))`: read from its
    metadata when `--version` is typed, so the version is written once, in `pyproject.toml`.

    Args:
        name (NonEmptyStr): The distribution's name (`mycli`).

    Returns:
        FromDistribution: What `Main` reads the version from.

    Raises:
        InvalidDataError: A name that isn't text, or is empty or only whitespace (enforced checks it).
    """
    return FromDistribution(name)


#* `--version` is kremy's when an app gives a version: typed alone, anywhere before `--`.
_VERSION: Final = "--version"


def checked_version(version: object) -> str | FromDistribution | None:
    """
    `Main`'s `version`, checked: text that says something, `from_distribution(...)`, or `None`.

    Raises:
        KremyDefinitionError: Anything else, or empty text.
    """
    if version is None or isinstance(version, FromDistribution) or (isinstance(version, str) and version.strip()):
        return version
    given = "empty text" if isinstance(version, str) else describe_object(version)
    raise KremyDefinitionError(
        'Main(version = ...) takes the version as text ("1.4.0"), or from_distribution("mycli") to read it from the '
        f"installed package; got {given}"
        )


def check_version_free(spec: CommandSpec) -> None:
    """
    Refuse a flag, or a positional typed by name, that would be typed `--version` while the app has a version.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    ensure_no_version_entries((*spec.flags, *spec.positionals), function_label(spec.target))
    return


def ensure_no_version_entries(
    entries: tuple[Flag | Positional, ...],
    label: str,
    kept_for: str = "the app's version (Main(..., version = ...))",
    ) -> None:
    """`check_version_free` for flags and positionals; `label` names a positional's owner."""
    for entry in entries:
        if entry.form == _VERSION:
            owner = entry.owner if isinstance(entry, Flag) else label
            raise KremyDefinitionError(
                f"{owner}: {entry.name} would be typed --version, which kremy keeps for {kept_for}. Rename it"
                )
    return


def asks_for_version(argv: list[str]) -> bool:
    """Whether `--version` is typed before `--`, ahead of any help word (the first of them wins)."""
    end = argv.index("--") if "--" in argv else len(argv)
    asked = next((word for word in argv[:end] if word in (_VERSION, "--help", "-h", "--help-all")), None)
    return asked == _VERSION


def refuse_version_value(argv: list[str], spec: CommandSpec | AppSpec) -> None:
    """
    `--version=x` before `--`, refused as `--help=x` is: it takes no value.

    Raises:
        UsageProblem: For the first one.
    """
    end = argv.index("--") if "--" in argv else len(argv)
    for word in argv[:end]:
        if word.startswith(f"{_VERSION}="):
            raise UsageProblem("help_value", word, spec, fix = _VERSION)
    return
