"""
A docstring's parts for the help, all of it but `Args:`: the summary, the description and the Google sections.
"""
from .display import HelpSection
from .._spec import ARG_HEADINGS, indent_of
from typing import Final
from collections.abc import Iterable
import textwrap


__all__ = [
    "docstring_parts",
    ]


def docstring_parts(doc: str) -> tuple[str, str, tuple[HelpSection, ...]]:
    """
    The help's parts of a docstring, all of it but `Args:`: the summary (its first paragraph), the description (the
    paragraphs up to the first section) and the sections, each empty when there is none.

    A section starts at a Google heading at the margin (`Returns:`; "Run it like this:" stays text) and runs to the
    next line at the margin; text at the margin after a section is a section with no title. A paragraph at the margin
    is joined into one line (rich wraps it); one with indented lines is kept as written.
    """
    head: list[str] = []
    parts: list[tuple[str, list[str]]] = []
    for line in doc.splitlines():
        heading = line.rstrip()[:-1] if line.rstrip().endswith(":") and indent_of(line) == 0 else ""
        if heading in _SECTION_HEADINGS:
            parts.append((heading, []))
        elif not parts:
            head.append(line)
        else:
            #* Back at the margin after a section: text of its own, shown in its place with no heading.
            if line.strip() and indent_of(line) == 0 and parts[-1][0]:
                parts.append(("", []))
            parts[-1][1].append(line)
    paragraphs = _paragraphs(head)
    sections: list[HelpSection] = []
    for title, lines in parts:
        if title in ARG_HEADINGS:
            continue                                        # its entries are the rows' docs
        verbatim = title in _VERBATIM_HEADINGS
        body = textwrap.dedent("\n".join(lines)).strip("\n")
        text = body.rstrip() if verbatim else "\n\n".join(_paragraphs(body.splitlines()))
        if text:
            sections.append(HelpSection(title = title, text = text, verbatim = verbatim))
    return (
        paragraphs[0] if paragraphs else "",
        "\n\n".join(paragraphs[1:]),
        tuple(sections),
        )


#* Google style's section headings (a line at the margin ending in `:`); any other such line is text.
_SECTION_HEADINGS: Final = frozenset({
    *ARG_HEADINGS, "Attributes", "Example", "Examples", "Keyword Args", "Keyword Arguments", "Methods", "Note",
    "Notes", "Other Parameters", "Raises", "References", "Return", "Returns", "See Also", "Todo", "Warning",
    "Warnings", "Warns", "Yield", "Yields",
    })
#* Shown as written: a command line in an example must stay copyable.
_VERBATIM_HEADINGS: Final = frozenset({"Example", "Examples"})


def _paragraphs(lines: Iterable[str]) -> list[str]:
    """
    Lines split at blank ones into paragraphs: one whose lines are all at the margin joined into one line (rich
    wraps it), one with an indented line kept as written (a list, a code block).
    """
    paragraphs: list[list[str]] = [[]]
    for line in lines:
        if line.strip():
            paragraphs[-1].append(line.rstrip())
        elif paragraphs[-1]:
            paragraphs.append([])
    return [
        " ".join(part.strip() for part in paragraph) if all(indent_of(part) == 0 for part in paragraph)
        else "\n".join(paragraph)
        for paragraph in paragraphs if paragraph
        ]
