"""
A docstring's parts for the help, all of it but `Args:`: the summary, the description and the Google sections.
"""
from .help_display import HelpSection
from .._spec import docstring_summary
from .._spec.docstrings import ARG_HEADINGS, docstring_paragraphs, indent_of, section_heading
from typing import Final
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
        heading = section_heading(line)
        if heading:
            parts.append((heading, []))
        elif not parts:
            head.append(line)
        else:
            #* Back at the margin after a section: text of its own, shown in its place with no heading.
            if line.strip() and indent_of(line) == 0 and parts[-1][0]:
                parts.append(("", []))
            parts[-1][1].append(line)
    sections: list[HelpSection] = []
    for title, lines in parts:
        if title in ARG_HEADINGS:
            continue                                        # its entries are the rows' docs
        verbatim = title in _VERBATIM_HEADINGS
        body = textwrap.dedent("\n".join(lines)).strip("\n")
        text = body.rstrip() if verbatim else "\n\n".join(docstring_paragraphs(body.splitlines()))
        if text:
            sections.append(HelpSection(title = title, text = text, verbatim = verbatim))
    return (
        docstring_summary(doc),
        "\n\n".join(docstring_paragraphs(head)[1:]),
        tuple(sections),
        )


#* Shown as written: a command line in an example must stay copyable.
_VERBATIM_HEADINGS: Final = frozenset({"Example", "Examples"})

