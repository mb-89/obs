import json
import re
from pathlib import Path

from jsonschema import ValidationError
import pytest

from obs.document import STRUCTURAL_NODE_TYPES, DocumentError, build_document
from obs.figure import FIGURE_KINDS

from schemas import capability_reference, validate


ROOT = Path(__file__).parents[1]
INPUT_CAPABILITY_GAPS: frozenset[str] = frozenset({"extensions"})
"""Capabilities no input syntax yields yet; capabilities/extensions owns why."""


def without_ids(value: object) -> object:
    """``value`` without its block node ids, which test_node_ids.py covers (input-model#Block node ids)."""
    if isinstance(value, dict):
        return {key: without_ids(item) for key, item in value.items() if key != "id" or "type" not in value}
    return [without_ids(item) for item in value] if isinstance(value, list) else value


def node_types(document: dict[str, object], bodies: bool = True) -> set[str]:
    """Every node type in the Document; without ``bodies``, not the type of a figure's body node,
    which is the figure's kind (document.schema.json, figures), though still the types inside it."""
    def descend(node: dict[str, object], body: bool = False):
        if bodies or not body:
            yield node["type"]
        for child in node["children"]:
            yield from descend(child, node["type"] == "figures")

    def chapters(items: list[dict[str, object]]):
        for chapter in items:
            for node in chapter["content"]:
                yield from descend(node)
            yield from chapters(chapter["children"])

    return {
        *[kind for node in document["manifest"]["abstract"] for kind in descend(node)],
        *chapters(document["chapters"]),
    }


def recognized_capability_document(tmp_path) -> dict[str, object]:
    return build_document(recognized_capability_vault(tmp_path) / "manifest.md", capability_reference(),
                          execute_commands=True)


def recognized_capability_vault(tmp_path) -> Path:
    vault = tmp_path / "recognized"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "target.md").write_text("# Target\n", encoding="utf-8")
    (vault / "chapter.md").write_text(
        "# Chapter\n\nBefore [[target#Heading|Label]] ![[target]] #mark/risk/watch.\n\n"
        "> [!warning] Be careful\n> Callout body.\n\n"
        "```base\nviews: []\n```\n\n```figure\nversion: 1\nkind: svg\ncaption: Diagram\ncontent: '<svg xmlns=\"http://www.w3.org/2000/svg\"/>'\n```\n\n```cmd\necho example\n```\n",
        encoding="utf-8",
    )
    return vault


def additional_capability_document(tmp_path) -> dict[str, object]:
    return build_document(additional_capability_vault(tmp_path) / "manifest.md", capability_reference(),
                          execute_commands=True)


def additional_capability_vault(tmp_path) -> Path:
    vault = tmp_path / "additional"
    vault.mkdir()
    (vault / "manifest.md").write_text(
        "---\ntitle: Fixture\nderived_from: {template: fixture, version: \"1\"}\n---\n- [[chapter]]\n",
        encoding="utf-8",
    )
    (vault / "register.base").write_text(
        "views:\n  - type: table\n    name: Open\n    order: [file.name]\n", encoding="utf-8",
    )
    (vault / "source.csv").write_text("value\n1\n", encoding="utf-8")
    (vault / "chapter.md").write_text(
        "---\nkind: quantity\naliases: [coverage]\nsource: '[[manifest]]'\nquery: {where: []}\n"
        "obs: {document: false}\n"
        "reference: https://example.test/source\n---\n"
        "![Source](source.csv)\n\n![[register.base#Open]]\n\n"
        "```cards\nversion: 1\ncards: [{title: Coverage, body: Current state.}]\n```\n\n"
        "||| 1:2\nClaim.\n|||\nEvidence.\n|||\n\n"
        "```figure\nversion: 1\nkind: plot\ncontent: "
        '{"schemaVersion": 1, "id": "comparison", "data": {"traces": [{"x": [0], "y": [0]}]}, '
        '"panels": [{"id": "overview", '
        '"bounds": {"x": 0, "y": 0, "width": 1, "height": 1}, '
        '"grid": {"row": 0, "column": 0, "rowSpan": 1, "columnSpan": 1}, '
        '"axes": [{"id": "time", "scale": "linear", "limits": {"minimum": 0, "maximum": 1}, '
        '"label": "Time"}]}], '
        '"provenance": {"command": ["generate-figure"]}}\n'
        "```\n\n"
        "```property-editor\nversion: 1\nfield: source\nlabel: Source\n```\n\n"
        "```mermaid\ngraph LR\n  Open --> Done\n```\n\n"
        "```plantuml\n@startuml\nOpen -> Done\n@enduml\n```\n\n"
        "```figure\nversion: 1\nkind: equations\ncontent: {equations: y = a*x, "
        "variables: {x: {default: 0, range: [0, 1]}, a: {default: 2}, y: {}}, plot: {x: x, y: y}}\n```\n\n"
        "```pugh\ncriteria: [{key: cost, weight: 1, better: lower}]\n"
        "candidates: [{key: now, values: {cost: 2}}, {key: new, values: {cost: 1}}]\n```\n\n"
        "```figure\nversion: 1\nkind: timeline\ncontent: {records: {where: [{field: kind, equals: event}]}, "
        "date: when, lane: team, today: 2026-11-16}\n```\n",
        encoding="utf-8",
    )
    return vault


def test_core_parses_a_vault_into_semantic_document_json(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text(
        "---\ntitle: Fixture vault\n---\n- [[chapter|Chapter]]\n",
        encoding="utf-8",
    )
    (vault / "chapter.md").write_text(
        "---\nkind: finding\n---\n# Heading\n\nA [reference](https://example.test/reference).\n\n"
        "![Diagram](diagram.svg)\n\n```text\nliteral\n```\n",
        encoding="utf-8",
    )
    (vault / "diagram.svg").write_text("<svg/>", encoding="utf-8")

    document = build_document(vault / "manifest.md", capability_reference())

    validate(document, json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(
        encoding="utf-8",
    )))
    assert document["manifest"] == {
        "title": "Fixture vault", "path": "manifest.md", "metadata": {"title": "Fixture vault"},
        "abstract": [
            {"type": "markdown-frontmatter", "attrs": {"metadata": {"title": "Fixture vault"}}, "children": [
                {"type": "field", "attrs": {"name": "title"}, "children": [
                    {"type": "text", "attrs": {}, "children": [], "text": "Fixture vault"},
                ]},
            ]},
            {"type": "manifest", "attrs": {}, "children": []},
        ],
    }
    chapter = document["chapters"][0]
    assert chapter["metadata"] == {"kind": "finding"}
    assert [node["type"] for node in chapter["content"]] == [
        "markdown-frontmatter", "chapter-inclusion", "markdown", "section", "paragraph",
        "paragraph", "code",
    ]
    assert document["links"] == [{
        "id": "reference", "href": "https://example.test/reference", "label": "reference",
    }]
    assert document["assets"] == [{
        "id": "diagram", "href": "diagram.svg", "mediaType": "image/svg+xml",
        "path": "diagram.svg", "data": "PHN2Zy8+",
    }]
    assert all(node["type"] != "html" for node in chapter["content"])


def test_core_places_recognized_capabilities_in_content_nodes(tmp_path) -> None:
    document = recognized_capability_document(tmp_path)
    content = document["chapters"][0]["content"]

    assert [node["type"] for node in content] == [
        "chapter-inclusion", "markdown", "section", "paragraph", "embeds", "paragraph", "callouts", "bases",
        "figures", "command-fences",
    ]
    assert content[3]["children"][1] == {
        "type": "wikilinks",
        "attrs": {"target": "target", "chapter": "target", "heading": "Heading", "label": "Label"},
        "children": [],
    }
    assert without_ids(content[4]) == {
        "type": "embeds", "attrs": {"target": "target", "chapter": "target"}, "children": [],
    }
    assert content[5]["children"][1] == {
        "type": "marks", "attrs": {"category": "risk", "id": "watch"}, "children": [],
    }
    assert content[6]["attrs"] == {"kind": "warning", "title": [_text("Be careful")]}
    assert without_ids(content[6]["children"]) == [{
        "type": "paragraph", "attrs": {},
        "children": [{"type": "text", "attrs": {}, "children": [], "text": "Callout body."}],
    }]
    assert content[7]["attrs"] == {"source": "views: []\n", "spec": {"views": []}}
    assert content[8]["attrs"]["kind"] == "svg"
    assert content[8]["children"] == [{"type": "svg", "attrs": {"svg": '<svg xmlns="http://www.w3.org/2000/svg"/>'},
                                       "children": []}]
    assert content[9]["attrs"] == {"source": "echo example\n", "output": "example\n"}
    assert set(document["capabilities"]) == {
        "bases", "callouts", "chapter-inclusion", "command-fences", "embeds", "figures",
        "manifest", "markdown", "marks", "wikilinks",
    }


def test_a_vault_whose_only_special_syntax_is_a_callout_uses_callouts_not_extensions(
    tmp_path,
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "chapter.md").write_text("> [!warning] Check the limits\n> Body.\n", encoding="utf-8")

    document = build_document(vault / "manifest.md", capability_reference())

    assert "callouts" in document["capabilities"]
    assert "extensions" not in document["capabilities"]
    assert "extensions" not in node_types(document)


def test_a_callout_body_arrives_as_parsed_nodes_like_chapter_content(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "target.md").write_text("# Target\n", encoding="utf-8")
    (vault / "chapter.md").write_text(
        "> [!warning] Check the limits\n"
        "> Read *carefully*, see [[target|Target]] and [site](https://example.test).\n"
        ">\n> - item `one`\n>\n"
        "> > [!note] Inner\n> > Nested body.\n",
        encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())

    validate(document, json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(
        encoding="utf-8",
    )))
    [callout] = [node for node in document["chapters"][0]["content"] if node["type"] == "callouts"]
    assert callout["attrs"] == {"kind": "warning", "title": [_text("Check the limits")]}
    paragraph, listing, nested = callout["children"]
    assert without_ids(paragraph) == {"type": "paragraph", "attrs": {}, "children": [
        {"type": "text", "attrs": {}, "children": [], "text": "Read "},
        {"type": "emphasis", "attrs": {}, "children": [
            {"type": "text", "attrs": {}, "children": [], "text": "carefully"},
        ]},
        {"type": "text", "attrs": {}, "children": [], "text": ", see "},
        {"type": "wikilinks", "attrs": {
            "target": "target", "chapter": "target", "heading": "", "label": "Target",
        }, "children": []},
        {"type": "text", "attrs": {}, "children": [], "text": " and "},
        {"type": "text", "attrs": {"link": "site"}, "children": [], "text": "site"},
        {"type": "text", "attrs": {}, "children": [], "text": "."},
    ]}
    assert listing["type"] == "list"
    assert listing["children"][0]["children"][0]["children"][1] == {
        "type": "code", "attrs": {}, "children": [], "text": "one",
    }
    assert without_ids(nested) == {"type": "callouts", "attrs": {"kind": "note", "title": [_text("Inner")]}, "children": [
        {"type": "paragraph", "attrs": {}, "children": [
            {"type": "text", "attrs": {}, "children": [], "text": "Nested body."},
        ]},
    ]}
    assert {"callouts", "wikilinks"} <= set(document["capabilities"])
    assert {"id": "site", "href": "https://example.test", "label": "site"} in document["links"]


def test_a_card_body_arrives_as_parsed_nodes_with_its_capability_fences(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "target.md").write_text("---\nstatus: open\n---\n# Target\n", encoding="utf-8")
    inner_cards = '{"version": 1, "cards": [{"title": "Inner", "body": "Nested body."}]}'
    body = (
        "See [[target|Target]].\n\n"
        "```base\nfilters: 'status == \"open\"'\nviews: []\n```\n\n"
        "```cmd\necho card\n```\n\n"
        "```figure\nversion: 1\nkind: svg\ncaption: Diagram\ncontent: '<svg xmlns=\"http://www.w3.org/2000/svg\"/>'\n```\n\n"
        f"```cards\n{inner_cards}\n```\n\n"
        "```property-editor\nversion: 1\nfield: status\nlabel: Status\n```\n"
    )
    cards = {"version": 1, "cards": [
        {"title": "First", "body": body},
        {"title": "Second", "body": "Plain text."},
    ]}
    (vault / "chapter.md").write_text(
        f"```cards\n{json.dumps(cards)}\n```\n", encoding="utf-8",
    )
    document = build_document(vault / "manifest.md", capability_reference(), execute_commands=True)

    validate(document, json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(
        encoding="utf-8",
    )))
    [node] = [node for node in document["chapters"][0]["content"] if node["type"] == "cards-metrics"]
    assert node["attrs"]["spec"] == cards
    first, second = node["children"]
    assert first["type"] == second["type"] == "document"
    assert first["attrs"] == {"title": [_text("First")], "labels": []}
    assert second["attrs"] == {"title": [_text("Second")], "labels": []}
    assert [child["type"] for child in first["children"]] == [
        "paragraph", "bases", "command-fences", "figures", "cards-metrics", "property-editors",
    ]
    assert first["children"][0]["children"][1]["attrs"]["chapter"] == "target"
    assert without_ids(first["children"][4]["children"][0]["children"]) == [
        {"type": "paragraph", "attrs": {}, "children": [
            {"type": "text", "attrs": {}, "children": [], "text": "Nested body."},
        ]},
    ]
    assert without_ids(second["children"]) == [{"type": "paragraph", "attrs": {}, "children": [
        {"type": "text", "attrs": {}, "children": [], "text": "Plain text."},
    ]}]
    assert {
        "bases", "command-fences", "figures", "cards-metrics", "property-editors", "wikilinks",
    } <= set(document["capabilities"])
    assert "target" in [chapter["id"] for chapter in document["chapters"]]


def test_a_cards_document_node_holds_only_card_body_documents() -> None:
    schema = json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(encoding="utf-8"))
    node_schema = {"$defs": schema["$defs"], "$ref": "#/$defs/node"}
    body = {"type": "document", "attrs": {"title": [], "labels": []}, "children": []}
    node = {"type": "cards-metrics", "attrs": {"source": "", "spec": {}}, "children": [body]}
    validate(node, node_schema)
    with pytest.raises(ValidationError):
        validate({**node, "children": [{**body, "type": "paragraph"}]}, node_schema)


def test_a_callout_document_node_has_only_kind_and_title_attrs() -> None:
    schema = json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(encoding="utf-8"))
    node_schema = {"$defs": schema["$defs"], "$ref": "#/$defs/node"}
    node = {"type": "callouts", "attrs": {"kind": "warning", "title": []}, "children": []}
    validate(node, node_schema)
    with pytest.raises(ValidationError):
        validate({**node, "attrs": {"kind": "warning"}}, node_schema)
    with pytest.raises(ValidationError):
        validate({**node, "attrs": {**node["attrs"], "body": "x"}}, node_schema)


def test_core_marks_silent_command_fences_as_non_rendering_producers(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "chapter.md").write_text(
        "```cmd silent\nproduce-file\n```\n", encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())

    assert without_ids(document["chapters"][0]["content"][-1]) == {
        "type": "command-fences",
        "attrs": {"source": "produce-file\n", "silent": True},
        "children": [],
    }


# Draws diagrams: runs in the diagram tests' group (test/test_diagram_figures.py says why).
@pytest.mark.xdist_group("test/test_diagram_figures.py")
def test_core_emits_data_only_nodes_for_additional_input_capabilities(tmp_path) -> None:
    document = additional_capability_document(tmp_path)
    nodes = document["chapters"][0]["content"]
    emitted = [
        node for parent in nodes
        for node in (parent["children"] if parent["type"] == "paragraph" else [parent])
    ]

    assert [node["type"] for node in emitted] == [
        "markdown-frontmatter", "profiles", "quantities", "queries", "count-query",
        "references", "chapter-inclusion", "markdown", "attachments", "registers",
        "cards-metrics", "columns", "figures", "property-editors", "figures", "figures", "figures", "figures", "figures",
    ]
    assert without_ids(emitted[11]) == {"type": "columns", "attrs": {"weights": [1, 2]}, "children": [
        {"type": "document", "attrs": {}, "children": [paragraph]} for paragraph in (
            {"type": "paragraph", "attrs": {}, "children": [_text("Claim.")]},
            {"type": "paragraph", "attrs": {}, "children": [_text("Evidence.")]})]}
    assert emitted[-7]["children"][0]["attrs"]["descriptor"]["id"] == "comparison"
    assert [node["attrs"]["kind"] for node in emitted[-5:]] == ["mermaid", "plantuml", "equations", "pugh", "timeline"]
    assert emitted[-6]["attrs"] == {
        "source": "version: 1\nfield: source\nlabel: Source\n",
        "spec": {"version": 1, "field": "source", "label": "Source"}, "writes": ["source"], "note": "chapter.md",
    }
    assert {
        "attachments", "cards-metrics", "columns", "count-query", "figures",
        "markdown-frontmatter", "mermaid", "plantuml", "profiles", "property-editors", "pugh-decisions",
        "quantities", "queries", "references", "registers", "timeline-figures",
    } <= set(document["capabilities"])


def register_vault(tmp_path, embed: str = "![[x.base#Open points]]") -> Path:
    vault = tmp_path / "registers"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "chapter.md").write_text(f"# Chapter\n\n{embed}\n", encoding="utf-8")
    (vault / "x.base").write_text(
        "filters: 'kind == \"point\"'\n"
        "views:\n"
        "  - type: table\n    name: All points\n    order: [file.name]\n"
        "  - type: table\n    name: Open points\n    filters: 'status == \"open\"'\n"
        "    order: [file.name, status]\n"
        "  - type: table\n    name: Marked\n    order: [label]\n    obs: {records: tag}\n",
        encoding="utf-8",
    )
    for name, status in (("a-point", "open"), ("b-point", "closed"), ("c-point", "Open")):
        (vault / f"{name}.md").write_text(f"---\nkind: point\nstatus: {status}\n---\n", encoding="utf-8")
    (vault / "d-point.md").write_text(
        "---\nkind: point\nstatus: open\nignored: true\n---\n", encoding="utf-8",
    )
    (vault / "other.md").write_text("---\nstatus: open\n---\n", encoding="utf-8")
    return vault


def _registers(document: dict[str, object]) -> list[dict[str, object]]:
    return [node for node in document["chapters"][0]["content"] if node["type"] == "registers"]


def _authored(document: dict[str, object]) -> list[dict[str, object]]:
    """The first chapter's nodes from its heading on, without the nodes the core adds before it."""
    content = document["chapters"][0]["content"]
    return content[[node["type"] for node in content].index("section"):]


def _shape(nodes: list[dict[str, object]]) -> list[object]:
    """Each node's type, a paragraph's as its children's types and texts."""
    return [
        [(child["type"], child.get("text")) for child in node["children"]] if node["type"] == "paragraph"
        else node["type"] for node in nodes
    ]


@pytest.mark.parametrize(("body", "shape"), [
    ("Text ![[x.base]] more", [[("text", "Text ")], "registers", [("text", " more")]]),
    ("Text\n![[x.base]]\nmore", [[("text", "Text"), ("text", " ")], "registers",
                                 [("text", " "), ("text", "more")]]),
    ("![[x.base]]", ["registers"]),
    ("Before ![[a-point]] ![[x.base]] after", [[("text", "Before ")], "embeds", "registers", [("text", " after")]]),
    ("- Item ![[x.base]] tail", ["list"]),
])
def test_a_block_node_inside_a_paragraph_splits_it_into_siblings(tmp_path, body: str, shape: list[object]) -> None:
    document = build_document(register_vault(tmp_path, body) / "manifest.md", capability_reference())
    content = _authored(document)

    assert _shape(content) == ["section", *shape]
    if body.startswith("- "):
        [item] = content[1]["children"]
        assert _shape(item["children"]) == [[("text", "Item ")], "registers", [("text", " tail")]]


def test_an_asset_embed_stays_inside_its_paragraph(tmp_path) -> None:
    vault = register_vault(tmp_path, "Text ![[figure.svg]] more")
    (vault / "figure.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")

    document = build_document(vault / "manifest.md", capability_reference())

    [_, paragraph] = _authored(document)
    assert [child["type"] for child in paragraph["children"]] == ["text", "embeds", "text"]


def test_a_paragraph_child_is_checked_against_the_block_node_schema_only_where_its_type_keys_a_branch(
        monkeypatch) -> None:
    """document.schema.json ($defs/blockNode) decides which of a paragraph's children are block
    nodes; a child whose type keys none of its branches cannot be one, so the parse does not run
    the schema on it (most children are text), and it decides every child as the schema does."""
    from jsonschema import Draft202012Validator

    from obs import vault

    schema = json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(encoding="utf-8"))
    standard = Draft202012Validator({**schema["$defs"]["blockNode"], "$defs": schema["$defs"]})
    types = sorted({*STRUCTURAL_NODE_TYPES, *(item["id"] for item in capability_reference()["capabilities"])})
    children = [*({"type": kind, "attrs": {}, "children": []} for kind in types),
                {"type": "embeds", "attrs": {"asset": "a"}, "children": []}, {"type": 1}, {"attrs": {}}]
    checked, real = [], vault._block_node()

    class Recording:
        def is_valid(self, node):
            checked.append(node.get("type"))
            return real.is_valid(node)

    monkeypatch.setattr(vault, "_block_node", Recording)

    assert [vault._is_block(child) for child in children] == [standard.is_valid(child) for child in children]
    assert sorted(set(checked)) == sorted({"embeds", *(kind for kind in types if standard.is_valid(
        {"type": kind, "attrs": {}, "children": []}))})


def test_a_register_embed_carries_the_base_definition_and_its_view_rows(tmp_path) -> None:
    document = build_document(register_vault(tmp_path) / "manifest.md", capability_reference())

    validate(document, json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(
        encoding="utf-8",
    )))
    [register] = _registers(document)
    assert register["attrs"]["target"] == "x.base"
    assert register["attrs"]["heading"] == "Open points"
    assert register["attrs"]["base"]["filters"] == 'kind == "point"'
    assert [view["name"] for view in register["attrs"]["base"]["views"]] == [
        "All points", "Open points", "Marked",
    ]
    assert register["attrs"]["view"] == 1
    assert register["attrs"]["rows"] == [
        ["a-point", "b-point", "c-point"], ["a-point", "c-point"], [],
    ]
    records = {record["id"] for record in document["records"]}
    assert {identifier for rows in register["attrs"]["rows"] if rows for identifier in rows} <= records


def test_a_register_embed_without_a_view_embeds_all_views(tmp_path) -> None:
    document = build_document(
        register_vault(tmp_path, "![[x.base]]") / "manifest.md", capability_reference(),
    )

    [register] = _registers(document)
    assert register["attrs"]["heading"] == ""
    assert register["attrs"]["view"] is None
    assert register["attrs"]["rows"][0] == ["a-point", "b-point", "c-point"]


@pytest.mark.parametrize(("embed", "message"), [
    ("![[x.base#Closed]]", r"Register view does not exist in chapter\.md: !\[\[x\.base#Closed\]\] "
     r"names no view of x\.base; name one of: All points, Open points, Marked\."),
    ("![[missing.base#Open]]", r"Base does not exist in chapter\.md: !\[\[missing\.base#Open\]\] matches no "
     r"vault file; create missing\.base in the vault or embed the vault path of an existing \.base file\."),
])
def test_a_register_embed_that_does_not_resolve_names_the_note_and_the_remedy(
    tmp_path, embed: str, message: str,
) -> None:
    with pytest.raises(DocumentError, match=message):
        build_document(register_vault(tmp_path, embed) / "manifest.md", capability_reference())


def test_a_bare_base_name_embeds_the_one_vault_file_it_matches(tmp_path) -> None:
    vault = register_vault(tmp_path)
    (vault / "bases").mkdir()
    (vault / "x.base").rename(vault / "bases" / "x.base")

    document = build_document(vault / "manifest.md", capability_reference())

    [register] = _registers(document)
    assert register["attrs"]["view"] == 1
    assert register["attrs"]["rows"][1] == ["a-point", "c-point"]


def test_a_bare_base_name_that_matches_two_files_names_both_and_the_remedy(tmp_path) -> None:
    vault = register_vault(tmp_path)
    for folder in ("a", "b"):
        (vault / folder).mkdir()
        (vault / folder / "x.base").write_text((vault / "x.base").read_text(encoding="utf-8"), encoding="utf-8")
    (vault / "x.base").unlink()

    with pytest.raises(DocumentError) as raised:
        build_document(vault / "manifest.md", capability_reference())

    message = str(raised.value)
    assert "in chapter.md: ![[x.base#Open points]]" in message
    assert "a/x.base, b/x.base" in message
    assert "vault path" in message


def test_each_view_selects_its_own_members(tmp_path) -> None:
    vault = register_vault(tmp_path, "![[x.base]]")
    (vault / "x.base").write_text(
        "filters: 'kind == \"point\"'\n"
        "views:\n"
        "  - type: table\n    name: First\n    order: [file.name]\n"
        "    obs:\n      members:\n        - path: b-point.md\n        - path: a-point.md\n"
        "  - type: table\n    name: Second\n    order: [file.name]\n"
        "    obs:\n      members:\n        - path: c-point.md\n"
        "  - type: table\n    name: All\n    order: [file.name]\n",
        encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())

    [register] = _registers(document)
    assert register["attrs"]["rows"] == [["b-point", "a-point"], ["c-point"], ["a-point", "b-point", "c-point"]]


def test_a_view_with_members_yields_its_rows_in_member_order(tmp_path) -> None:
    """generic-tables: the members' order is the view's initial row order, which the core emits."""
    vault = register_vault(tmp_path, "![[x.base]]")
    (vault / "x.base").write_text(
        "views:\n  - type: table\n    order: [file.name]\n    obs:\n      members:\n"
        "        - path: c-point.md\n        - path: a-point.md\n        - path: b-point.md\n"
        "  - type: table\n    order: [label]\n    obs:\n      records: tag\n      members:\n"
        "        - path: c-point.md\n        - path: a-point.md\n",
        encoding="utf-8",
    )
    for name in ("a-point", "c-point"):
        (vault / f"{name}.md").write_text(f"---\nkind: point\n---\nRisk. #mark/risk/{name[0]}\n", encoding="utf-8")

    [register] = _registers(build_document(vault / "manifest.md", capability_reference()))

    assert register["attrs"]["rows"] == [["c-point", "a-point", "b-point"],
                                         ["tag-c-point-risk-c", "tag-a-point-risk-a"]]


@pytest.mark.parametrize("entries", [
    ["a-point.md", "missing.md"],
    ["a-point.md", "a-point.md"],
    ["a-point.md", "../outside.md"],
    ["a-point.md", "/abs/a-point.md"],
    ["a-point.md", "a-point"],
])
@pytest.mark.parametrize("embedded", [True, False])
def test_a_bad_member_path_names_the_note_the_view_the_entry_and_the_remedy(tmp_path, entries, embedded) -> None:
    """generic-tables: missing, duplicate, absolute or vault-escaping member paths are input errors."""
    vault = register_vault(tmp_path, "![[x.base]]")
    (tmp_path / "outside.md").write_text("Outside.\n", encoding="utf-8")
    members = "".join(f"        - path: {entry}\n" for entry in entries)
    base = ("views:\n  - type: table\n    name: All\n    order: [file.name]\n"
            "  - type: table\n    name: Chosen\n    order: [file.name]\n    obs:\n      members:\n" + members)
    if embedded:
        (vault / "x.base").write_text(base, encoding="utf-8")
    else:
        (vault / "chapter.md").write_text(f"# Chapter\n\n```base\n{base}```\n", encoding="utf-8")

    with pytest.raises(DocumentError) as raised:
        build_document(vault / "manifest.md", capability_reference())

    message = str(raised.value)
    owner, place = (vault / "x.base", "") if embedded else (vault / "chapter.md", "base fence 1, ")
    assert message.startswith(f"{owner}: {place}views[1].obs.members[1].path: "), message
    assert "Chosen" in message and entries[1] in message
    assert "; see capabilities/bases." in message


def test_member_paths_that_resolve_to_vault_notes_build(tmp_path) -> None:
    vault = register_vault(tmp_path, "![[x.base]]")
    (vault / "sub").mkdir()
    (vault / "sub" / "e-point.md").write_text("---\nkind: point\n---\n", encoding="utf-8")
    (vault / "x.base").write_text(
        "views:\n  - type: table\n    order: [file.name]\n    obs:\n      members:\n"
        "        - path: sub/e-point.md\n        - path: a-point.md\n", encoding="utf-8",
    )

    [register] = _registers(build_document(vault / "manifest.md", capability_reference()))

    assert sorted(register["attrs"]["rows"][0]) == ["a-point", "sub-e-point"]


@pytest.mark.parametrize(("note", "text", "field"), [
    ("chapter.md", "# Chapter\n\n```base\nobs:\n  members:\n    - path: a-point.md\n"
     "views:\n  - type: table\n    order: [file.name]\n```\n", "base fence 1, obs.members"),
    ("x.base", "obs:\n  members:\n    - path: a-point.md\n"
     "views:\n  - type: table\n    order: [file.name]\n", "obs.members"),
])
def test_base_level_members_fail_naming_the_note_and_the_remedy(tmp_path, note: str, text: str, field: str) -> None:
    vault = register_vault(tmp_path, "![[x.base]]")
    (vault / note).write_text(text, encoding="utf-8")

    with pytest.raises(DocumentError) as raised:
        build_document(vault / "manifest.md", capability_reference())

    message = str(raised.value)
    assert message.startswith(f"{vault / note}: {field}: "), message
    assert "; see capabilities/bases." in message


def test_an_invalid_register_base_names_the_embedding_note_and_the_remedy(tmp_path) -> None:
    vault = register_vault(tmp_path)
    (vault / "x.base").write_text("views:\n  - type: table\n", encoding="utf-8")

    with pytest.raises(DocumentError, match=(
        r"^.*x\.base: views\[0\]\.order: is missing\. Add order; see capabilities/bases\. "
        r"chapter\.md embeds it as x\.base\.$"
    )):
        build_document(vault / "manifest.md", capability_reference())


def test_core_resolves_link_and_embed_targets_to_chapter_ids(tmp_path) -> None:
    vault = tmp_path / "vault"
    (vault / "part").mkdir(parents=True)
    (vault / "manifest.md").write_text("- [[intro]]\n- [[part/details]]\n", encoding="utf-8")
    (vault / "outside.md").write_text("Outside.\n", encoding="utf-8")
    (vault / "part" / "details.md").write_text("Details.\n", encoding="utf-8")
    (vault / "intro.md").write_text(
        "[[details#Part|Read]] ![[part/details]] [[outside]] ![[outside]] [[missing]]\n",
        encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())
    nodes = [
        node for block in document["chapters"][0]["content"] for node in (block["children"] if block["type"] == "paragraph" else [block])
        if node["type"] in {"wikilinks", "embeds"}
    ]

    assert [(node["type"], node["attrs"]["chapter"]) for node in nodes] == [
        ("wikilinks", "part-details"), ("embeds", "part-details"),
        ("wikilinks", "outside"), ("embeds", "outside"), ("wikilinks", None),
    ]


def test_spec_document_wikilinks_name_their_included_chapter(spec_document) -> None:
    document = spec_document
    manifest = (ROOT / "spec" / "manifest.md").read_text(encoding="utf-8")
    listed = {
        target: re.sub(r"[^a-z0-9]+", "-", target.lower()).strip("-")
        for target in re.findall(r"^ *- \[\[([^\]|]+)", manifest, re.MULTILINE)
    }

    def listed_chapter(target: str) -> str | None:
        """The listed chapter a link names: by its path, or by note name when it has no folder."""
        if "/" in target:
            return listed.get(target)
        return next((chapter for path, chapter in listed.items() if Path(path).name == target), None)

    def links(nodes: list[dict[str, object]]):
        for node in nodes:
            if node["type"] in {"wikilinks", "embeds"}:
                yield node["attrs"]
            yield from links(node["children"])

    def chapters(items: list[dict[str, object]]):
        for chapter in items:
            yield from ((chapter["id"], attrs) for attrs in links(chapter["content"]))
            yield from chapters(chapter["children"])

    resolved = list(chapters(document["chapters"]))
    included = [attrs for _, attrs in resolved if listed_chapter(attrs["target"])]
    assert included
    assert all(attrs["chapter"] == listed_chapter(attrs["target"]) for attrs in included)
    own = [(chapter, attrs) for chapter, attrs in resolved if not attrs["target"]]
    assert own, "the spec links a heading of its own note ([[#Heading]])"
    assert all(attrs["chapter"] == chapter for chapter, attrs in own)
    unlisted = {chapter["id"] for chapter in document["chapters"] if chapter.get("toc") is False}
    assert all(
        attrs["chapter"] in unlisted | {"home"}
        for _, attrs in resolved if attrs["target"] and not listed_chapter(attrs["target"])
    )


# Draws diagrams: runs in the diagram tests' group (test/test_diagram_figures.py says why).
@pytest.mark.xdist_group("test/test_diagram_figures.py")
def test_core_parses_the_spec_vault_as_neutral_document(tmp_path, spec_document) -> None:
    reference = capability_reference()
    document = spec_document
    structural = STRUCTURAL_NODE_TYPES
    references = {item["id"] for item in reference["capabilities"]}
    types = node_types(document)
    assert node_types(document, bodies=False) <= structural | references
    assert {"wikilinks", "bases", "command-fences", "marks"} <= types
    assert set(document["capabilities"]) <= references
    # A figure kind's body carries its capability's contract (a plot's descriptor), named by the kind.
    carried = {figure.capability for kind, figure in FIGURE_KINDS.items() if figure.capability and kind in types}
    assert set(document["capabilities"]) == (types & references) | carried
    coverage = json.loads((ROOT / "spec" / "capabilities" / "coverage.json").read_text(
        encoding="utf-8",
    ))["sections"]
    input_ids = {
        item["id"] for item in reference["capabilities"]
        if coverage[item["source"].removesuffix("]]").split("#", 1)[1]] == "input"
    }
    recognized, additional = recognized_capability_document(tmp_path), additional_capability_document(tmp_path)
    # A capability is emitted as a node type, or, like figure-descriptor and equation-figures, as
    # a contract a node's body carries (a plot figure's descriptor, an equation figure's body),
    # which the Document's capabilities list.
    emitted = types | node_types(recognized) | node_types(additional) | (
        set(recognized["capabilities"]) | set(additional["capabilities"])
    )
    assert input_ids <= emitted | INPUT_CAPABILITY_GAPS
    assert INPUT_CAPABILITY_GAPS == {"extensions"}
    assert not INPUT_CAPABILITY_GAPS & emitted
    with pytest.raises(AssertionError):
        assert input_ids <= (emitted - {"attachments"}) | INPUT_CAPABILITY_GAPS
    assert "html" not in types


def test_a_callout_nested_under_a_list_item_is_a_callout_of_that_item(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "chapter.md").write_text(
        "- Item\n\n  > [!warning] Risk\n  > Body.\n\n  ```text\n  literal\n  ```\n"
        "- > [!note]\n  > Marked item.\n",
        encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())

    validate(document, json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(
        encoding="utf-8",
    )))
    [listing] = [node for node in document["chapters"][0]["content"] if node["type"] == "list"]
    first, second = listing["children"]
    assert [child["type"] for child in first["children"]] == ["paragraph", "callouts", "code"]
    assert without_ids(first["children"][1]) == {
        "type": "callouts", "attrs": {"kind": "warning", "title": [_text("Risk")]}, "children": [
            {"type": "paragraph", "attrs": {}, "children": [
                {"type": "text", "attrs": {}, "children": [], "text": "Body."},
            ]},
        ],
    }
    assert without_ids(second["children"]) == [{
        "type": "callouts", "attrs": {"kind": "note", "title": [_text("Note")]}, "children": [
            {"type": "paragraph", "attrs": {}, "children": [
                {"type": "text", "attrs": {}, "children": [], "text": "Marked item."},
            ]},
        ],
    }]
    assert "callouts" in document["capabilities"]


def test_a_list_keeps_whether_it_was_authored_tight_or_loose(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "chapter.md").write_text(
        "- tight one\n- tight two\n\nText.\n\n1. loose one\n\n2. loose two\n", encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())

    validate(document, json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(
        encoding="utf-8",
    )))
    lists = [node["attrs"] for node in document["chapters"][0]["content"] if node["type"] == "list"]
    assert lists == [{"ordered": False, "tight": True}, {"ordered": True, "tight": False}]


INLINE_SOURCE = "A *em* **strong** ~~gone~~ `code` $x^2$ [link](https://example.test)"
"""One of each inline mark the input model supports; INLINE_NODES is what it becomes."""


def _text(text: str, **attrs: str) -> dict[str, object]:
    return {"type": "text", "attrs": attrs, "children": [], "text": text}


INLINE_NODES = [
    _text("A "),
    {"type": "emphasis", "attrs": {}, "children": [_text("em")]},
    _text(" "),
    {"type": "strong", "attrs": {}, "children": [_text("strong")]},
    _text(" "),
    {"type": "strikethrough", "attrs": {}, "children": [_text("gone")]},
    _text(" "),
    {"type": "code", "attrs": {}, "children": [], "text": "code"},
    _text(" "),
    {"type": "math", "attrs": {"display": False}, "children": [], "text": "x^2"},
    _text(" "),
    _text("link", link="link"),
]


def test_inline_marks_arrive_as_inline_nodes_in_every_context(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    cards = {"version": 1, "cards": [{"title": "Card", "body": INLINE_SOURCE}]}
    (vault / "chapter.md").write_text(
        f"---\nsummary: '{INLINE_SOURCE}'\n---\n# {INLINE_SOURCE}\n\n{INLINE_SOURCE}\n\n"
        f"- {INLINE_SOURCE}\n\n> [!note] Title\n> {INLINE_SOURCE}\n\n> {INLINE_SOURCE}\n\n"
        f"| Head |\n|:---:|\n| {INLINE_SOURCE} |\n\n```cards\n{json.dumps(cards)}\n```\n\n"
        "$$\nE = mc^2\n$$\n",
        encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())

    validate(document, json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(
        encoding="utf-8",
    )))
    content = {}
    for node in document["chapters"][0]["content"]:
        content.setdefault(node["type"], node)
    assert content["markdown-frontmatter"]["children"] == [
        {"type": "field", "attrs": {"name": "summary"}, "children": INLINE_NODES},
    ]
    assert content["section"]["children"] == INLINE_NODES
    assert content["paragraph"]["children"] == INLINE_NODES
    assert content["list"]["children"][0]["children"][0]["children"] == INLINE_NODES
    assert content["callouts"]["children"][0]["children"] == INLINE_NODES
    assert without_ids(content["quote"]) == {"type": "quote", "attrs": {}, "children": [
        {"type": "paragraph", "attrs": {}, "children": INLINE_NODES},
    ]}
    assert without_ids(content["table"]) == {"type": "table", "attrs": {}, "children": [
        {"type": "table-row", "attrs": {}, "children": [
            {"type": "table-cell", "attrs": {"header": True, "align": "center"}, "children": [
                _text("Head"),
            ]},
        ]},
        {"type": "table-row", "attrs": {}, "children": [
            {"type": "table-cell", "attrs": {"header": False, "align": "center"}, "children": INLINE_NODES},
        ]},
    ]}
    assert content["cards-metrics"]["children"][0]["children"][0]["children"] == INLINE_NODES
    assert without_ids(content["math"]) == {
        "type": "math", "attrs": {"display": True}, "children": [], "text": "E = mc^2",
    }


def test_a_manifest_metadata_value_arrives_as_inline_nodes_by_field_path(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text(
        "---\ntitle: Fixture\nproduct: {name: '*Name*'}\ncontributors: ['**One**', 2]\n"
        "date: 2026-11-05\n---\n- [[chapter]]\n",
        encoding="utf-8",
    )
    (vault / "chapter.md").write_text("Body.\n", encoding="utf-8")

    document = build_document(vault / "manifest.md", capability_reference())

    [frontmatter] = [
        node for node in document["manifest"]["abstract"] if node["type"] == "markdown-frontmatter"
    ]
    assert frontmatter["children"] == [
        {"type": "field", "attrs": {"name": "title"}, "children": [_text("Fixture")]},
        {"type": "field", "attrs": {"name": "product.name"}, "children": [
            {"type": "emphasis", "attrs": {}, "children": [_text("Name")]},
        ]},
        {"type": "field", "attrs": {"name": "contributors.0"}, "children": [
            {"type": "strong", "attrs": {}, "children": [_text("One")]},
        ]},
    ]


class _EveryCapability(set):
    """A capability set that admits every id, so the core emits every capability it can."""

    def __contains__(self, item: object) -> bool:
        return True

    def __bool__(self) -> bool:
        return True


def test_every_capability_the_core_emits_has_a_capability_note(tmp_path) -> None:
    from obs.vault import build_document as parse_vault

    emitted = set()
    for vault in (recognized_capability_vault(tmp_path), additional_capability_vault(tmp_path)):
        emitted |= set(parse_vault(vault / "manifest.md", _EveryCapability(),
                                   execute_commands=True)["capabilities"])
    notes = {item["id"] for item in capability_reference()["capabilities"]}

    assert "property-editors" in emitted
    assert emitted - notes == set()


def test_a_thematic_break_yields_a_rule_node(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "chapter.md").write_text(
        "Before.\n\n---\n\nBetween.\n\n***\n\n___\n\n> Quoted.\n>\n> ---\n",
        encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())

    validate(document, json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(
        encoding="utf-8",
    )))
    rule = {"type": "rule", "attrs": {}, "children": []}
    content = document["chapters"][0]["content"][2:]
    assert [node["type"] for node in content] == [
        "paragraph", "rule", "paragraph", "rule", "rule", "quote",
    ]
    assert without_ids(content[1]) == rule
    assert without_ids(content[-1]["children"][-1]) == rule
    assert "rule" in STRUCTURAL_NODE_TYPES


def test_a_rule_document_node_has_no_attrs_and_no_children() -> None:
    schema = json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(encoding="utf-8"))
    node_schema = {"$defs": schema["$defs"], "$ref": "#/$defs/node"}
    validate({"type": "rule", "attrs": {}, "children": []}, node_schema)
    with pytest.raises(ValidationError):
        validate({"type": "rule", "attrs": {"style": "dashed"}, "children": []}, node_schema)
    with pytest.raises(ValidationError):
        validate({"type": "rule", "attrs": {}, "children": [
            {"type": "text", "attrs": {}, "children": [], "text": "x"},
        ]}, node_schema)


def test_an_untitled_callout_is_titled_by_its_capitalized_keyword(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (vault / "chapter.md").write_text(
        "> [!note]\n> Body.\n\n> [!faq]-\n> Alias.\n\n> [!warning] Authored\n\n"
        "> [!important]\n> Key takeaway.\n\n> [!TIP]\n",
        encoding="utf-8",
    )

    document = build_document(vault / "manifest.md", capability_reference())

    assert [
        node["attrs"] for node in document["chapters"][0]["content"] if node["type"] == "callouts"
    ] == [
        {"kind": "note", "title": [_text("Note")]},
        {"kind": "question", "title": [_text("Faq")]},
        {"kind": "warning", "title": [_text("Authored")]},
        {"kind": "important", "title": []},
        {"kind": "tip", "title": [_text("Tip")]},
    ]


RECORD_TYPES = json.loads((ROOT / "src" / "obs" / "document.schema.json").read_text(encoding="utf-8"))[
    "$defs"]["record"]["properties"]["type"]["enum"]
"""The record types a Base view can select (capabilities/registers, Document node)."""


def projection_vault(tmp_path) -> Path:
    vault = tmp_path / "projections"
    vault.mkdir()
    (vault / "manifest.md").write_text(
        "---\ntitle: Projections\nstatus: draft\n"
        "history:\n  - {version: '1', author: Ann, change: First}\n---\n"
        "- [[registers]]\n  - [[part|Part one]]\n",
        encoding="utf-8",
    )
    (vault / "registers.md").write_text("# Registers\n\n![[x.base]]\n", encoding="utf-8")
    (vault / "part.md").write_text(
        "---\nowner: Ann\n---\n# Part\n\nCheck it. #mark/risk/check_it\n\n## Plan\n\nstatus:: open\n", encoding="utf-8",
    )
    (vault / "term.md").write_text(
        "---\nkind: glossary\nterm: Datum\ndefinition: A reference.\nowner: Ann\n---\n", encoding="utf-8",
    )
    (vault / "hidden-term.md").write_text(
        "---\nkind: glossary\nterm: Hidden\ndefinition: Never.\nowner: Ann\nignored: true\n---\n",
        encoding="utf-8",
    )
    filters = {
        "note": 'file.name == "term"', "chapter": 'owner == "Ann"', "tag": 'type == "risk"',
        "glossary": 'owner == "Ann"', "documentMetadata": 'key == "status"',
        "documentHistory": 'author == "Ann"', "block": 'status == "open"',
    }
    (vault / "x.base").write_text("views:\n" + "".join(
        f"  - type: table\n    name: {kind}\n    filters: '{filters[kind].replace(chr(39), chr(39) * 2)}'\n"
        f"    order: [file.name]\n    obs: {{records: {kind}}}\n"
        for kind in RECORD_TYPES
    ), encoding="utf-8")
    return vault


def test_every_record_type_yields_records_and_rows_of_its_type(tmp_path) -> None:
    document = build_document(projection_vault(tmp_path) / "manifest.md", capability_reference())

    records = {record["id"]: record for record in document["records"]}
    [register] = [
        node for chapter in document["chapters"] for node in chapter["content"] if node["type"] == "registers"
    ]
    rows = dict(zip((view["name"] for view in register["attrs"]["base"]["views"]), register["attrs"]["rows"]))
    assert list(rows) == RECORD_TYPES
    for kind, selected in rows.items():
        assert selected, kind
        assert {records[identifier]["type"] for identifier in selected} == {kind}
    assert [records[identifier]["fields"] for identifier in rows["chapter"]] == [
        {"chapter": "Part one", "title": "Part one", "depth": "1", "slug": "part", "sourcePath": "part.md"},
    ]
    assert [records[identifier]["fields"] for identifier in rows["tag"]] == [
        {"sourcePath": "part.md", "type": "risk", "label": "check_it", "text": "Check it.", "source": "Part one"},
    ]
    assert [records[identifier]["fields"]["term"] for identifier in rows["glossary"]] == ["Datum"]
    assert [records[identifier]["fields"] for identifier in rows["documentMetadata"]] == [
        {"key": "status", "value": "draft"},
    ]
    assert [records[identifier]["fields"] for identifier in rows["documentHistory"]] == [
        {"version": "1", "author": "Ann", "change": "First", "date": ""},
    ]
    assert [records[identifier]["fields"] for identifier in rows["block"]] == [{"owner": "Ann", "status": "open"}]


def test_a_glossary_row_a_view_selects_includes_its_note_and_ids_are_stable(tmp_path) -> None:
    manifest = projection_vault(tmp_path) / "manifest.md"
    document = build_document(manifest, capability_reference())

    assert "term" in [chapter["id"] for chapter in document["chapters"]]
    assert "hidden-term" not in [chapter["id"] for chapter in document["chapters"]]
    assert [record["id"] for record in document["records"]] == [
        record["id"] for record in build_document(manifest, capability_reference())["records"]
    ]
    assert {record["note"]: record["id"] for record in document["records"] if record["type"] == "glossary"} == {
        "hidden-term": "glossary-hidden-term", "term": "glossary-term",
    }


@pytest.mark.parametrize("value", ["2026-13-02", "2026-02-30", "2026-11-16 25:00:00"])
def test_an_unquoted_impossible_date_or_time_names_the_note_its_line_and_the_remedy(tmp_path, value) -> None:
    from obs.document import main

    (tmp_path / "manifest.md").write_text("- [[dated]]\n", encoding="utf-8")
    (tmp_path / "dated.md").write_text(f"---\ntitle: Dated\nwhen: {value}\n---\nBody.\n", encoding="utf-8")

    with pytest.raises(SystemExit) as raised:
        main(["--source", str(tmp_path / "manifest.md"), "--document", str(tmp_path / "out.json")])

    message = str(raised.value.code)
    assert f"{tmp_path / 'dated.md'}" in message
    assert "line 3" in message
    assert "quote the value" in message


@pytest.mark.parametrize("line", ["summary: done: yes", "note: to\x07day", "when: 2026-13-02"],
                         ids=["broken-yaml", "control-character", "impossible-date"])
def test_a_frontmatter_error_names_the_line_an_editor_shows(tmp_path, line) -> None:
    from obs.document import main

    (tmp_path / "manifest.md").write_text("- [[faulty]]\n", encoding="utf-8")
    (tmp_path / "faulty.md").write_text(f"---\ntitle: Faulty\nstatus: draft\n{line}\n---\nBody.\n", encoding="utf-8")

    with pytest.raises(SystemExit) as raised:
        main(["--source", str(tmp_path / "manifest.md"), "--document", str(tmp_path / "out.json")])

    message = str(raised.value.code)
    assert f"{tmp_path / 'faulty.md'}" in message
    assert re.search(r"\bline 4\b", message)
    if "\x07" in line:
        assert "position" not in message


def test_an_unquoted_valid_date_still_loads_as_a_date(tmp_path) -> None:
    import datetime

    from obs.note import read_note

    (tmp_path / "dated.md").write_text("---\nwhen: 2026-11-16\n---\nBody.\n", encoding="utf-8")

    assert read_note(tmp_path / "dated.md").metadata["when"] == datetime.date(2026, 11, 16)


def _embed_vault(tmp_path, chapter: str, target: str) -> Path:
    """A vault whose chapter m1 holds ``chapter`` and whose note vision, a child chapter, holds ``target``."""
    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    (vault / "manifest.md").write_text("- [[m1]]\n  - [[vision]]\n", encoding="utf-8")
    (vault / "m1.md").write_text(chapter, encoding="utf-8")
    (vault / "vision.md").write_text(target, encoding="utf-8")
    return vault


VISION = ("# Vision\n\nThe statement. ^statement\n\n## Pitch\n\nFor owners.\n\n- One.\n- Two. ^two\n\n"
          "### Detail\n\nDetail.\n\n## Later\n\nLater.\n")


def test_a_fragment_embed_keeps_its_heading_and_names_the_node_it_shows(tmp_path) -> None:
    vault = _embed_vault(tmp_path, "# M1\n\n![[vision#^statement]]\n\n![[vision#Pitch]]\n\n![[vision#^two]]\n\n"
                         "![[vision]]\n\n![[vision#detail]]\n", VISION)

    document = build_document(vault / "manifest.md", capability_reference())
    m1 = document["chapters"][0]
    vision = m1["children"][0]["content"]
    sections = {node["children"][0]["text"]: node["id"] for node in vision if node["type"] == "section"}
    item = next(node for node in vision if node["type"] == "list")["children"][1]

    assert [node["attrs"] for node in m1["content"] if node["type"] == "embeds"] == [
        {"target": "vision", "chapter": "vision", "heading": "^statement", "block": "statement"},
        {"target": "vision", "chapter": "vision", "heading": "Pitch", "block": sections["Pitch"]},
        {"target": "vision", "chapter": "vision", "heading": "^two", "block": item["id"]},
        {"target": "vision", "chapter": "vision"},  # A whole-note embed is as before.
        {"target": "vision", "chapter": "vision", "heading": "detail", "block": sections["Detail"]},
    ]
    assert item["id"] == "two"


@pytest.mark.parametrize(("embed", "candidates"), [
    ("vision#^nothere", "^statement, ^two"),
    ("vision#No such heading", "Vision, Pitch, Detail, Later"),
])
def test_an_embed_of_a_missing_block_or_heading_names_the_note_and_the_candidates(
        tmp_path, embed: str, candidates: str) -> None:
    vault = _embed_vault(tmp_path, f"# M1\n\n![[{embed}]]\n", VISION)

    with pytest.raises(DocumentError) as raised:
        build_document(vault / "manifest.md", capability_reference())

    message = str(raised.value)
    assert message.startswith(f"m1.md: embed ![[{embed}]]: ")
    assert candidates in message and message.endswith("see capabilities/embeds.")


def test_an_embed_of_a_note_without_block_ids_says_how_to_add_one(tmp_path) -> None:
    vault = _embed_vault(tmp_path, "# M1\n\n![[vision#^any]]\n", "# Vision\n\nText.\n")

    with pytest.raises(DocumentError) as raised:
        build_document(vault / "manifest.md", capability_reference())

    message = str(raised.value)
    assert message.startswith("m1.md: embed ![[vision#^any]]: ") and "^name" in message
    assert message.endswith("see capabilities/embeds.")


def test_embeds_that_show_each_other_stop_the_build(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[a]]\n- [[b]]\n- [[c]]\n", encoding="utf-8")
    (vault / "a.md").write_text("# A\n\n## Part A\n\n![[b#Part B]]\n", encoding="utf-8")
    (vault / "b.md").write_text("# B\n\n## Part B\n\n![[a#Part A]]\n", encoding="utf-8")
    (vault / "c.md").write_text("# C\n\nShown. ^shown\n\n![[a#Part A]]\n", encoding="utf-8")

    with pytest.raises(DocumentError) as raised:
        build_document(vault / "manifest.md", capability_reference())

    message = str(raised.value)
    assert message.startswith("a.md: embed ![[b#Part B]]: ")
    assert message.index("b.md: ![[a#Part A]]") < message.index("a.md: ![[b#Part B]]", 1)
    assert message.endswith("see capabilities/embeds.")


def test_an_embed_inside_a_shown_block_that_closes_no_cycle_builds(tmp_path) -> None:
    vault = _embed_vault(tmp_path, "# M1\n\n## Shown\n\n![[vision#^statement]]\n\n![[m1#Shown]]\n",
                         VISION)

    with pytest.raises(DocumentError, match=r"^m1\.md: embed ") as raised:  # The section shows itself.
        build_document(vault / "manifest.md", capability_reference())
    assert str(raised.value).endswith("see capabilities/embeds.")

    vault = _embed_vault(tmp_path / "other", "# M1\n\n## Shown\n\n![[vision#^statement]]\n\n## Next\n\n"
                         "![[m1#Shown]]\n", VISION)
    document = build_document(vault / "manifest.md", capability_reference())
    assert [node["attrs"].get("heading") for node in document["chapters"][0]["content"]
            if node["type"] == "embeds"] == ["^statement", "Shown"]


BOTTOM_LINE_NOTES = {
    "manifest.md": "---\ntitle: Probe\n---\n\n- [[product|Product]]\n  - [[vision|Vision]]\n  - [[plan|Plan]]\n"
                   "    - [[step|Step]]\n- [[other|Other]]\n\nAbstract prose.\n\n> [!bluf]\n> The probe in one sentence.\n",
    "product.md": "# Product\n\nIntro prose.\n\n> [!bluf]\n> The product in one sentence; see "
                  "[[vision#^statement|the vision statement]].\n>\n> ![[vision#^statement]]\n\nMore product prose.\n",
    "vision.md": "# Vision\n\n> [!BLUF]- Why it matters\n> Vision lead, for every [[other#Owner|owner]].\n>\n"
                 "> Vision second paragraph.\n\nThe vision statement, written once. ^statement\n",
    "plan.md": "# Plan\n\n## Steps\n\n> [!bluf]\n> Plan lead.\n\nPlan body.\n",
    "step.md": "# Step\n\n> [!bluf]\n> Step lead.\n",
    "other.md": "# Other\n\n## Owner\n\nThe person who decides; see [[aside]].\n",
    "aside.md": "# Aside\n\n> [!bluf]\n> Aside lead.\n",
}
"""The bottom-line probe vault: Product holds Vision and Plan, Plan holds Step; Other has no bottom line,
and Aside, which only Other links to, is no TOC chapter (input-model#Bottom lines)."""


def _bottom_line_vault(tmp_path, **notes: str) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    for name, text in {**BOTTOM_LINE_NOTES, **notes}.items():
        (vault / name).write_text(text, encoding="utf-8")
    return vault


def _all_chapters(chapters: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    return {key: value for chapter in chapters
            for key, value in [(chapter["id"], chapter), *_all_chapters(chapter["children"]).items()]}


def test_a_bluf_callout_is_the_bottom_line_and_names_its_lead(tmp_path) -> None:
    document = build_document(_bottom_line_vault(tmp_path) / "manifest.md", capability_reference())

    chapters = _all_chapters(document["chapters"])
    for name, title in (("product", "Bottom line"), ("vision", "Why it matters"), ("plan", "Bottom line"),
                        ("step", "Bottom line"), ("aside", "Bottom line")):
        [callout] = [node for node in chapters[name]["content"]
                     if node["type"] == "callouts" and node["attrs"]["kind"] == "bluf"]
        assert callout["attrs"]["title"] == [_text(title)]
        assert chapters[name]["bottomLine"] == {"callout": callout["id"], "lead": callout["children"][0]["id"]}
        assert callout["children"][0]["type"] == "paragraph"
    [callout] = [node for node in document["manifest"]["abstract"] if node["type"] == "callouts"]
    assert document["manifest"]["bottomLine"] == {"callout": callout["id"], "lead": callout["children"][0]["id"]}
    assert "bottomLine" not in chapters["other"]
    types = [node["type"] for node in chapters["plan"]["content"]]
    assert types.index("callouts") > [index for index, kind in enumerate(types) if kind == "section"][1]
    assert "[!bluf]" not in json.dumps(document)


def test_a_chapter_without_a_bluf_callout_carries_no_bottom_line(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[chapter]]\n\n> [!important]\n> Key.\n", encoding="utf-8")
    (vault / "chapter.md").write_text("# Chapter\n\n> [!note]\n> Body.\n", encoding="utf-8")

    document = build_document(vault / "manifest.md", capability_reference())

    assert "bottomLine" not in document["manifest"] and "bottomLine" not in document["chapters"][0]


def _refusal(tmp_path, note: str, text: str) -> str:
    with pytest.raises(DocumentError) as error:
        build_document(_bottom_line_vault(tmp_path, **{note: text}) / "manifest.md", capability_reference())
    return str(error.value)


def test_two_bluf_callouts_in_one_note_name_both_lines(tmp_path) -> None:
    message = _refusal(tmp_path, "vision.md", "# Vision\n\n> [!bluf] Why it matters\n> Vision lead.\n\n"
                       "The vision statement. ^statement\n\n> [!bluf]\n> A second one.\n")

    assert message.startswith("vision.md: [!bluf] callouts, lines 3 and 8: ")
    assert message.endswith("see input-model#Bottom lines.")


@pytest.mark.parametrize(("note", "text", "field", "inside"), [
    ("other.md", "# Other\n\n## Owner\n\nThe person who decides.\n\n- An item\n\n  > [!bluf]\n  > Inside the item.\n",
     "[!bluf] callout, line 9", "list item"),
    ("other.md", "# Other\n\n> Quoted.\n>\n> > [!bluf]\n> > Inside the quote.\n", "[!bluf] callout, line 5", "quote"),
    ("other.md", "# Other\n\n> [!note]\n> > [!bluf]\n> > Inside the callout.\n", "[!bluf] callout, line 4",
     "callout"),
    ("other.md", '# Other\n\n```cards\n{"version": 1, "cards": [{"title": "One", "body": "> [!bluf]\\n> In a card."}]}'
     '\n```\n',
     "[!bluf] callout, cards fence 1", "card"),
    ("step.md", "# Step\n\n> [!bluf] Step lead.\n", "[!bluf] callout, line 3", None),
    ("step.md", "# Step\n\n> [!bluf]\n> - A list first.\n", "[!bluf] callout, line 3", None),
])
def test_a_bluf_callout_inside_a_block_or_without_a_first_paragraph_is_refused(
        tmp_path, note: str, text: str, field: str, inside: str | None) -> None:
    message = _refusal(tmp_path, note, text)

    assert message.startswith(f"{note}: {field}: ")
    assert message.endswith("see input-model#Bottom lines.")
    if inside is not None:
        assert f"inside a {inside}," in message
