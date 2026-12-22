"""
`--version`: kremy's flag when an app gives a version (`Main(..., version = "1.4.0")`, or
`from_distribution("mycli")`, or `from_distribution()` for the distribution that holds the app), typed alone, anywhere
before `--`; no flag of the app may be typed so.
"""
from .._scan import UsageProblem
from .._scan.words import VERSION, help_asked
from .._spec import AppSpec, CommandSpec, Flag, KremyDefinitionError, Positional, describe_object
from dataclasses import dataclass
from typing import TYPE_CHECKING
from enforced import validate
from enforced.data_types import NonEmptyStr

if TYPE_CHECKING:
    from .kept import KeptFlag


__all__ = [
    "FromDistribution",
    "asks_for_version",
    "check_version_option",
    "distribution_of",
    "from_distribution",
    "kept_version",
    "refuse_version_value",
    "version_text",
    ]


@dataclass(frozen = True, slots = True)
class FromDistribution:
    """
    A version read from an installed distribution's metadata, only when `--version` is typed: a run never pays for
    reading it. Made by `from_distribution`.

    Args:
        name (str | None): The distribution's name, as `pip` knows it (`mycli`); `None` for the one that provides the
            package the app is defined in.
    """
    name: str | None


@validate
def from_distribution(name: NonEmptyStr | None = None) -> FromDistribution:
    """
    The version of an installed distribution, for `Main(..., version = from_distribution("mycli"))`: read from its
    metadata when `--version` is typed, so the version is written once, in `pyproject.toml`.

    Without a name, it is the distribution that provides the package the app is defined in: the top-level package of
    the app's class (or function), wherever in the package it is, never the file that calls `run`. An app defined in a
    package other than the one you ship (a shared `shop_core` in the `shop-cli` distribution) gets that package's
    distribution: name yours then.

    Args:
        name (NonEmptyStr | None): The distribution's name (`mycli`); `None` to find it from the app.

    Returns:
        FromDistribution: What `Main` reads the version from.

    Raises:
        InvalidDataError: A name that isn't text, or is empty or only whitespace (enforced checks it).
    """
    return FromDistribution(name)


def distribution_of(app: object) -> str:
    """
    The installed distribution that provides the package an app is defined in, for `from_distribution()`: read when
    `--version` is typed. Found by the app's module file first (a file a distribution installed, or the folder of an
    editable install), so an editable install of any build backend and a namespace package are found; else by its
    top-level package's name.

    Args:
        app (object): The app's class or function.

    Raises:
        KremyDefinitionError: The app is defined in a script that is no package; no installed distribution provides
            it, or several do; the installed packages' metadata can't be read.
    """
    import inspect
    import sys

    target = inspect.unwrap(app) if callable(app) else app
    module = str(getattr(target, "__module__", "") or "")
    name = str(getattr(target, "__qualname__", getattr(target, "__name__", "the app")))
    called = "Main(version = from_distribution())"
    loaded = sys.modules.get(module)
    if module == "__main__":
        #* `python -m shop` runs shop/__main__.py as __main__: its spec still says which package it is.
        spec = getattr(loaded, "__spec__", None)
        module = str(getattr(spec, "name", "") or "")
    if not module or module == "__main__":
        raise KremyDefinitionError(
            f"{called}: {name} is defined in a script that is no installed package, so its distribution can't be "
            'found. Name it: from_distribution("mycli")'
            )
    package = module.partition(".")[0]
    file = getattr(loaded, "__file__", None)
    try:
        found = _distributions_with(file) if isinstance(file, str) else []
        if not found:
            from importlib.metadata import packages_distributions

            found = packages_distributions().get(package, [])
    except Exception as error:                          # a broken environment: never a traceback for --version
        raise KremyDefinitionError(
            f"{called}: the installed packages' metadata can't be read ({type(error).__name__}: {error}). Name the "
            'distribution: from_distribution("mycli"), or give the version as text'
            ) from None
    found = list(dict.fromkeys(entry for entry in found if entry))      # an editable install lists one twice
    if not found:
        raise KremyDefinitionError(
            f"{called}: no installed distribution provides {package} ({name} is defined in it), so its version "
            'can\'t be read. Install the project (pip install -e .), or name its distribution: from_distribution("mycli")'
            )
    if len(found) > 1:
        listed = ", ".join(found[:-1]) + f" and {found[-1]}"
        choices = " or ".join(f'from_distribution("{entry}")' for entry in found)
        raise KremyDefinitionError(
            f"{called}: {package} is provided by {listed}, so which version is meant is yours to say: {choices}"
            )
    return found[0]


def _distributions_with(file: str) -> list[str]:
    """
    The installed distributions a module file belongs to: those that installed that very file; only when none did,
    those whose editable install points at a folder holding it (`direct_url.json`, which every build backend writes).
    A file under `site-packages` was installed, never edited in place: a virtual environment inside a project's folder
    doesn't make its packages the project's.
    """
    import json
    from importlib.metadata import distributions
    from pathlib import Path
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    wanted = Path(file).resolve()
    installed: list[str] = []
    editable: list[str] = []
    for dist in distributions():
        dist_name = dist.metadata["Name"]
        if not dist_name:
            continue
        files = dist.files or []
        if any(entry.name == wanted.name and Path(str(dist.locate_file(entry))).resolve() == wanted for entry in files):
            installed.append(dist_name)
            continue
        direct = dist.read_text("direct_url.json")
        if not direct:
            continue
        data = json.loads(direct)
        url = str(data.get("url", ""))
        if data.get("dir_info", {}).get("editable") and url.startswith("file:"):
            #* A file URL's path is not a path on Windows (`/C:/work/shop`): url2pathname makes it one, and unquotes it.
            root = Path(url2pathname(urlparse(url).path)).resolve()
            if wanted.is_relative_to(root) and not _installed_under(wanted.relative_to(root).parts):
                editable.append(dist_name)
    return installed or editable


def _installed_under(parts: tuple[str, ...]) -> bool:
    """Whether a path (its parts, under an editable project's folder) is in a folder packages are installed to."""
    return any(part.lower() in ("site-packages", "dist-packages") for part in parts)


def check_version_option(version: object) -> None:
    """
    `Main`'s `version`: text that says something, `from_distribution(...)`, or `None`.

    Raises:
        KremyDefinitionError: Anything else, or empty text.
    """
    if version is None or isinstance(version, FromDistribution) or (isinstance(version, str) and version.strip()):
        return
    given = "empty text" if isinstance(version, str) else describe_object(version)
    raise KremyDefinitionError(
        'Main(version = ...) takes the version as text ("1.4.0"), or from_distribution("mycli") to read it from the '
        f"installed package; got {given}"
        )


def kept_version(kept_for: str = "the app's version (Main(..., version = ...))") -> "KeptFlag":
    """What an app with a version, or a plugin, keeps for kremy: `--version`, typed alone, anywhere before `--`."""
    from .kept import KeptFlag                          # only for an app with a version, or a plugin

    def clash(entry: Flag | Positional) -> str | None:
        if entry.form != VERSION:
            return None
        return f"{entry.name} would be typed --version, which kremy keeps for {kept_for}. Rename it"

    return KeptFlag(clash)


def version_text(version: str | FromDistribution, app: object) -> str:
    """
    The version of an app (its class or function), read from its distribution when it is given so.

    Raises:
        KremyDefinitionError: The distribution can't be told, or isn't installed: the developer's to fix.
    """
    if isinstance(version, str):
        return version
    from importlib.metadata import PackageNotFoundError, version as installed

    name = version.name if version.name is not None else distribution_of(app)
    try:
        return installed(name)
    except PackageNotFoundError:
        written = f'"{name}"' if version.name is not None else ""
        raise KremyDefinitionError(
            f"Main(version = from_distribution({written})): the distribution {name} isn't installed, so its version "
            "can't be read. Install it (pip install -e .), or give the version as text"
            ) from None


def asks_for_version(argv: list[str]) -> bool:
    """Whether `--version` is typed before `--`, ahead of any help word (the first of them wins)."""
    end = argv.index("--") if "--" in argv else len(argv)
    asked = next((word for word in argv[:end] if word == VERSION or help_asked([word])), None)
    return asked == VERSION


def refuse_version_value(argv: list[str], spec: CommandSpec | AppSpec) -> None:
    """
    `--version=x` before `--`, refused as `--help=x` is: it takes no value.

    Raises:
        UsageProblem: For the first one.
    """
    end = argv.index("--") if "--" in argv else len(argv)
    for word in argv[:end]:
        if word.startswith(f"{VERSION}="):
            raise UsageProblem("help_value", word, spec, fix = VERSION)
    return
