"""
The examples of the README and of the site's pages run, and print what they say (`tools/readme_examples.py`): every
app is written and every `$ command` run in a fresh interpreter, its whole output compared, and every file a page
says a run wrote holds what it says; the coloured images in `assets/readme` are what those commands print today, and
each is shown.
"""
from pathlib import Path
import importlib.util
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("readme_examples", ROOT / "tools" / "readme_examples.py")
examples = importlib.util.module_from_spec(_spec)                   # type: ignore[arg-type]
sys.modules["readme_examples"] = examples                           # its dataclasses look their module up
_spec.loader.exec_module(examples)                                  # type: ignore[union-attr]


#* The README shows what Linux and macOS print (`python3 app.py`, shlex's quoting), and its images are drawn there;
#* each example runs in an interpreter of its own, which no test can make print as another platform.
_AS_ON_LINUX = pytest.mark.skipif(sys.platform == "win32", reason = "the README shows Linux's output")


@pytest.fixture(scope = "module")
def made() -> tuple[dict[Path, str], list[str]]:
    #* One run of the whole README, colours too: each command is a fresh interpreter, so it is run once.
    return examples.images()


@_AS_ON_LINUX
def test_every_command_prints_what_the_readme_says(made: tuple[dict[Path, str], list[str]]) -> None:
    _, failures = made
    assert not failures, "\n\n".join(failures)


def test_the_pages_run_their_examples() -> None:
    found = [block for page in examples.PAGES for block in examples.read_page(page.read_text(encoding = "utf-8"))[0]]
    readme, _ = examples.read_page(examples.README.read_text(encoding = "utf-8"))
    assert sum(len(examples.commands(block)) for block in readme if block.kind == "console") >= 12
    assert sum(len(examples.commands(block)) for block in found if block.kind == "console") >= 60
    assert all({"file", "test", "not run"} & block.marks.keys() for block in found if block.kind == "python")
    assert any("test" in block.marks for block in found), "the test runner's example is never run"


def test_every_page_of_the_site_is_run() -> None:
    #* In the order of the site's menu, which its examples build on. The home page is the README.
    config = (ROOT / "mkdocs.yml").read_text(encoding = "utf-8")
    pages = re.findall(r"^  - [^:]+: ([\w-]+)\.md$", config, re.MULTILINE)
    assert pages[0] == "index" and pages[-1] == "changelog"
    assert [page.stem for page in examples.PAGES] == ["README", *pages[1:-1]]


@_AS_ON_LINUX
def test_the_images_are_what_the_examples_print(made: tuple[dict[Path, str], list[str]]) -> None:
    images, _ = made
    assert images, "no <!-- render: ... --> block"
    stale = [str(path.relative_to(ROOT)) for path, content in images.items()
             if not path.exists() or path.read_text(encoding = "utf-8") != content]
    assert not stale, f"run python tools/readme_examples.py: {stale}"
    text = "".join(page.read_text(encoding = "utf-8") for page in examples.PAGES)
    for path in images:
        assert f"https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/{path.name}" in text, (
            f"{path.name} is made but no page shows it"
            )


def test_a_wrong_output_is_caught(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        "<!-- file: hi -->\n```python\nfrom kremy import run\n\ndef hi() -> str:\n    return 'hi'\n\nrun(hi)\n```\n\n"
        "```console\n$ hi\nhello\n```\n"
        "\n```python\nprint('never marked')\n```\n",
        encoding = "utf-8",
        )
    failures = examples.run_pages([readme]).failures
    assert len(failures) == 2
    assert any(failure.startswith("README line 17: a python block needs") for failure in failures)
    assert any("--- the page says:\nhello\n--- it prints:\nhi" in failure for failure in failures)


def test_a_file_that_holds_something_else_is_caught(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        "<!-- file: note -->\n```python\nfrom pathlib import Path\nfrom kremy import run\n\n"
        "def note() -> None:\n    Path('out.txt').write_text('said\\n')\n\nrun(note)\n```\n\n"
        "```console\n$ note\n```\n\n<!-- holds: out.txt -->\n```text\nnot said\n```\n"
        "\n<!-- holds: missing.txt -->\n```text\nanything\n```\n",
        encoding = "utf-8",
        )
    assert examples.run_pages([readme]).failures == [
        "README line 18: out.txt\n--- the page says:\nnot said\n--- it holds:\nsaid",
        "README line 23: missing.txt\n--- the page says:\nanything\n--- it holds:\n(no file missing.txt)",
        ]


def test_a_marker_that_marks_nothing_is_caught(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        "<!-- instal -->\n```toml\n[project]\n```\n"
        "<!-- render: x -->\n```text\nplain\n```\n"
        "<!-- holds: out.txt -->\nwords between\n\n```text\nplain\n```\n"
        "<!-- file: app -->\n```python\nprint()\n",
        encoding = "utf-8",
        )
    assert examples.run_pages([readme]).failures == [
        "README line 1: <!-- instal --> is no marker: write one of file, test, not run, install, render, holds",
        "README line 5: <!-- render --> goes before a console block, not a text one",
        "README line 9: <!-- holds --> is before no block",
        "README line 16: the ```python block is never closed",
        ]


def test_an_example_runs_the_same_whatever_the_shell_has_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in (("KREMY_COMPLETE", "bash"), ("FORCE_COLOR", "1"), ("COLUMNS", "20"), ("KREMY_DEBUG", "1")):
        monkeypatch.setenv(name, value)
    readme = tmp_path / "README.md"
    app = "from kremy import run\n\ndef hi(name: str) -> str:\n    return name\n\nrun(hi)\n"
    readme.write_text(
        f"<!-- file: hi -->\n```python\n{app}```\n```console\n$ hi --nam a\n"
        "error: --nam is not a flag of hi\nwrite: hi --name a\nusage: hi <name: text>\nsee: hi --help\n```\n",
        encoding = "utf-8",
        )
    assert examples.run_pages([readme]).failures == []


def test_a_failing_test_is_caught(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        "<!-- test: test_x.py -->\n```python\ndef test_ok():\n    pass\n\n\ndef test_bad():\n    assert 1 == 2\n```\n",
        encoding = "utf-8",
        )
    [failure] = examples.run_pages([readme]).failures
    assert failure.startswith("README line 3: test_x.py fails\ntest_bad:\nTraceback (most recent call last):\n")
    assert failure.endswith("\nAssertionError")
    assert "test_ok" not in failure


def test_a_linked_temporary_folder_is_taken_off_in_both_forms(tmp_path: Path) -> None:
    #* macOS's temporary folder is a link (/var to /private/var): a traceback names the real path, the harness the link.
    real = tmp_path / "private" / "apps"
    real.mkdir(parents = True)
    link = tmp_path / "apps"
    try:
        link.symlink_to(real, target_is_directory = True)
    except OSError:
        pytest.skip("no symbolic links here")
    sep = examples.os.sep
    output = f'File "{real}{sep}fetch.py", line 3\nFile "{link}{sep}fetch.py", line 4\n'
    assert examples.without_folder(output, link) == 'File "fetch.py", line 3\nFile "fetch.py", line 4\n'


@pytest.mark.skipif(sys.platform == "win32", reason = "a POSIX path")
def test_the_resolved_folder_is_taken_off_whole_when_the_given_one_ends_it() -> None:
    #* /var/x/apps is the end of /private/var/x/apps: taken off first, it would leave /privatefetch.py.
    class Linked(type(Path())):
        def resolve(self, strict: bool = False) -> Path:
            return Path("/private" + str(self))

    output = 'File "/private/var/x/apps/fetch.py", line 3\n'
    assert examples.without_folder(output, Linked("/var/x/apps")) == 'File "fetch.py", line 3\n'


def test_every_public_name_is_on_a_page() -> None:
    import kremy
    import kremy.log
    import kremy.models

    text = "".join(page.read_text(encoding = "utf-8") for page in examples.PAGES)
    names = [
        *kremy.__all__,
        *kremy.models.__all__,
        *(name for name in kremy.log.__all__ if name != "logger"),
        "Runner", "plugin_runner", "plain_text", "PluginGroup", "PluginCommand",
        ]
    assert [name for name in names if not re.search(rf"\b{name}\b", text)] == []
