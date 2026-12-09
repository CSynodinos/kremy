"""
The README's examples run, and print what it says (`tools/readme_examples.py`): every app is
written and every `$ command` run in a fresh interpreter, its whole output compared; the coloured images in
`assets/readme` are what those commands print today, and each is shown.
"""
from pathlib import Path
import importlib.util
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


def test_the_readme_runs_its_examples() -> None:
    found = examples.blocks(examples.README.read_text(encoding = "utf-8"))
    assert sum(len(examples.commands(block)) for block in found if block.kind == "console") >= 15
    assert all({"file", "test", "not run"} & block.marks.keys() for block in found if block.kind == "python")
    assert any("test" in block.marks for block in found), "the test runner's example is never run"


@_AS_ON_LINUX
def test_the_images_are_what_the_examples_print(made: tuple[dict[Path, str], list[str]]) -> None:
    images, _ = made
    assert images, "no <!-- render: ... --> block"
    stale = [str(path.relative_to(ROOT)) for path, content in images.items()
             if not path.exists() or path.read_text(encoding = "utf-8") != content]
    assert not stale, f"run python tools/readme_examples.py: {stale}"
    text = examples.README.read_text(encoding = "utf-8")
    for path in images:
        assert f"https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/{path.name}" in text, (
            f"{path.name} is made but the README never shows it"
            )


def test_a_wrong_output_is_caught(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        "<!-- file: hi -->\n```python\nfrom kremy import run\n\ndef hi() -> str:\n    return 'hi'\n\nrun(hi)\n```\n\n"
        "```console\n$ hi\nhello\n```\n"
        "\n```python\nprint('never marked')\n```\n",
        encoding = "utf-8",
        )
    failures = examples.run_readme(readme).failures
    assert len(failures) == 2
    assert any(failure.startswith("README line 17: a python block needs") for failure in failures)
    assert any("--- the README says:\nhello\n--- it prints:\nhi" in failure for failure in failures)


def test_a_failing_test_is_caught(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        "<!-- test: test_x.py -->\n```python\ndef test_ok():\n    pass\n\n\ndef test_bad():\n    assert 1 == 2\n```\n",
        encoding = "utf-8",
        )
    [failure] = examples.run_readme(readme).failures
    assert failure.startswith("README line 3: test_x.py fails\ntest_bad:\nTraceback (most recent call last):\n")
    assert failure.endswith("\nAssertionError")
    assert "test_ok" not in failure
