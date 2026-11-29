"""Reference notes as the door to the outside, and lists derived by queries (input-model, Reference
notes and link text; Query lists and tables): both rules warn and never refuse the build."""
from pathlib import Path
import re

import pytest

from obs.document import DocumentError, build_document
from test_vault import capability_reference

REFERENCES = "input-model#Reference notes and link text"
QUERIES = "input-model#Query lists and tables"
FILLED = "---\nderived_from: {template: requirements, version: \"2\"}\n---\n- [[chapter]]\n"


def _vault(root: Path, notes: dict[str, str]) -> Path:
    notes = {"manifest.md": "- [[chapter]]\n", **notes}
    for name, text in notes.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root / "manifest.md"


def _warnings(document: dict, rule: str) -> list[str]:
    return [diagnostic["message"] for diagnostic in document["diagnostics"] if f"({rule})" in diagnostic["message"]]


def _nodes(nodes: list[dict], kind: str) -> list[dict]:
    found = []
    for node in nodes:
        if node["type"] == kind:
            found.append(node)
        found.extend(_nodes(node["children"], kind))
    return found


def test_an_external_link_outside_a_reference_note_warns_naming_the_reference_note(tmp_path: Path) -> None:
    manifest = _vault(tmp_path, {"chapter.md": (
        "# Chapter\n\nSee https://example.com/spec and [the site](https://example.org/).\n\n"
        "Also <https://example.net/a>.\n\n`https://example.com/code` stays code.\n\n"
        "```text\nhttps://example.com/fence\n```\n"),
        "sources/site.md": "---\nurl: https://example.org/\ndescription: The site.\n---\n# Site\n"})

    document = build_document(manifest, capability_reference())

    warnings = _warnings(document, "external-link")
    assert [warning.split(": ")[0] for warning in warnings] == ["chapter.md:3", "chapter.md:3", "chapter.md:5"]
    assert all(REFERENCES in warning for warning in warnings)
    unknown, known, autolink = warnings
    assert "https://example.com/spec" in unknown and "url: https://example.com/spec" in unknown
    assert "[[sources/site]]" in known
    assert "https://example.net/a" in autolink


def test_a_reference_note_with_its_url_passes_and_a_link_to_it_carries_its_description_and_url(
        tmp_path: Path) -> None:
    manifest = _vault(tmp_path, {
        "chapter.md": "# Chapter\n\nRead [[site]].\n",
        "site.md": "---\ntitle: Site\nurl: https://example.org/\ndescription: The site.\n---\n# Site\n\nAt https://example.org/.\n"})

    document = build_document(manifest, capability_reference())

    assert _warnings(document, "external-link") == []
    [link] = [node for node in _nodes(document["chapters"][0]["content"], "wikilinks")]
    assert link["attrs"]["target"] == "site" and link["attrs"]["chapter"] is not None
    [site] = [record for record in document["records"] if record.get("path") == "site.md"]
    assert site["fields"]["url"] == "https://example.org/" and site["fields"]["description"] == "The site."
    linked = {resource["href"] for resource in document["links"]}
    assert "https://example.org/" in linked


BASE = "```base\nfilters: 'kind == \"item\"'\nviews:\n  - type: {kind}\n    order: [file.name, source]\n```\n"


def test_a_base_column_showing_an_external_url_of_a_plain_note_warns(tmp_path: Path) -> None:
    manifest = _vault(tmp_path, {
        "chapter.md": "# Chapter\n\n" + BASE.format(kind="table"),
        "items/plain.md": "---\nkind: item\nsource: \"[spec](https://example.com/spec)\"\n---\n# Plain\n",
        "items/door.md": "---\nkind: item\nurl: https://example.org/\nsource: https://example.org/\n---\n# Door\n"})

    document = build_document(manifest, capability_reference())

    [warning] = _warnings(document, "external-link")
    assert warning.startswith("chapter.md: base fence 1, views[0].order: source shows the external URL "
                              "https://example.com/spec of items/plain.md")
    assert REFERENCES in warning


def test_a_hand_written_list_or_table_in_a_template_controlled_note_warns(tmp_path: Path) -> None:
    body = "# Chapter\n\n- one\n- two\n  - nested\n\n> - quoted\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n"
    plain = build_document(_vault(tmp_path / "plain", {"chapter.md": body}), capability_reference())
    filled = build_document(_vault(tmp_path / "filled", {"manifest.md": FILLED, "chapter.md": body}),
                            capability_reference())

    assert _warnings(plain, "query-list") == _warnings(plain, "query-table") == []
    lists, tables = _warnings(filled, "query-list"), _warnings(filled, "query-table")
    assert [warning.split(": ")[0] for warning in lists] == ["chapter.md:3", "chapter.md:7"]
    assert [warning.split(": ")[0] for warning in tables] == ["chapter.md:9"]
    assert all(QUERIES in warning for warning in lists + tables)


def test_a_list_view_renders_the_notes_it_selects_as_a_list(tmp_path: Path) -> None:
    manifest = _vault(tmp_path, {
        "manifest.md": FILLED,
        "chapter.md": "# Chapter\n\n" + BASE.format(kind="list"),
        "items/one.md": "---\ntitle: One\nkind: item\nsource: first\n---\n# One\n",
        "items/two.md": "---\ntitle: Two\nkind: item\n---\n# Two\n"})

    document = build_document(manifest, capability_reference())

    assert _warnings(document, "query-list") == []
    content = document["chapters"][0]["content"]
    assert _nodes(content, "bases") == []
    [listed] = _nodes(content, "list")
    items = [[(node["type"], node["attrs"].get("label"), node.get("text")) for node in item["children"][0]["children"]]
             for item in listed["children"]]
    assert items == [[("wikilinks", "One", None), ("text", None, " — first")], [("wikilinks", "Two", None)]]
    assert all(node["attrs"]["chapter"] for node in _nodes(content, "wikilinks"))


@pytest.mark.parametrize(("views", "field"), [
    ("  - type: list\n    order: [file.name]\n  - type: table\n    order: [file.name]\n", "base fence 1, views"),
    ("  - type: list\n    order: [file.name]\n    obs: {records: tag}\n", "base fence 1, views[0].obs.records"),
])
def test_a_list_view_beside_a_table_view_or_over_other_records_is_an_input_error(
        tmp_path: Path, views: str, field: str) -> None:
    manifest = _vault(tmp_path, {"chapter.md": f"# Chapter\n\n```base\nviews:\n{views}```\n"})

    with pytest.raises(DocumentError, match=rf"^chapter\.md: {re.escape(field)}: .*{re.escape(QUERIES)}"):
        build_document(manifest, capability_reference())
