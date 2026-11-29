"""The reference-door and query-list lints: an external link outside a reference note, and a
hand-written list or table in a template-controlled note, are warnings that never refuse the build
(input-model, Reference notes and link text; Query lists and tables)."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import re

from markdown_it.token import Token

REFERENCES = "input-model#Reference notes and link text"
QUERIES = "input-model#Query lists and tables"

EXTERNAL_URL = re.compile(r"https?://[^\s<>]*[^\s<>.,;:!?'\")\]]", re.IGNORECASE)
"""A bare http(s) URL, without the punctuation that ends a sentence around it."""


def reference_remedy(url: str, references: Mapping[str, str]) -> str:
    """Link the reference note whose ``url`` is ``url``, else create one."""
    name = references.get(url.rstrip("/"))
    if name is not None:
        return f"Link the reference note [[{name}]] instead; see {REFERENCES}."
    return f"Create a reference note with url: {url} and link it instead; see {REFERENCES}."


def external_urls(text: str) -> list[str]:
    """The external URLs a text holds, plain or as a Markdown link's target."""
    return [match[0] for match in EXTERNAL_URL.finditer(text)]


def _links(tokens: Sequence[Token]) -> Iterator[tuple[int | None, str]]:
    """Each external link of the inline text, with its 0-based body line: a link's or autolink's
    http(s) target, else a bare URL in plain text; code is no inline text."""
    for token in tokens:
        if token.type != "inline":
            continue
        line = token.map[0] if token.map else None
        inside = False
        for child in token.children or []:
            if child.type in {"softbreak", "hardbreak"} and line is not None:
                line += 1
            elif child.type == "link_open":
                href = child.attrGet("href") or ""
                inside = True
                if EXTERNAL_URL.match(href):
                    yield line, href
            elif child.type == "link_close":
                inside = False
            elif child.type == "text" and not inside:
                for url in external_urls(child.content):
                    yield line, url


def external_link_warnings(tokens: Sequence[Token], line: Callable[[int], int | None],
                           references: Mapping[str, str]) -> list[tuple[int | None, str]]:
    """The external links of a note without a ``url`` field: its line and the message."""
    return [(None if body_line is None else line(body_line),
             f"external link {url} outside a reference note (external-link). {reference_remedy(url, references)}")
            for body_line, url in _links(tokens)]


def hand_written_warnings(tokens: Sequence[Token],
                          line: Callable[[int], int | None]) -> list[tuple[int | None, str]]:
    """Each outermost list and each table of a template-controlled note: its line and the message."""
    found: list[tuple[int | None, str]] = []
    depth = 0
    for token in tokens:
        if token.type in {"bullet_list_open", "ordered_list_open"}:
            if depth == 0:
                found.append((line(token.map[0]) if token.map else None,
                              "hand-written list in a template-controlled note (query-list). Render it from "
                              f"notes with a base fence of a list view; see {QUERIES}."))
            depth += 1
        elif token.type in {"bullet_list_close", "ordered_list_close"}:
            depth -= 1
        elif token.type == "table_open":
            found.append((line(token.map[0]) if token.map else None,
                          "hand-written table in a template-controlled note (query-table). Render it from "
                          f"notes with a base fence of a table view; see {QUERIES}."))
    return found
