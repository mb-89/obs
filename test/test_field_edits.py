"""Choice editors and committed field edits (capabilities/property-editors, Options; input-model, Answers).

Reader: whoever changes a property editor's options or how ``obs-document --answers`` checks a
reader's field edits.

A property-editor fence with ``options`` is a choice: its field takes one of them. An answers
file's ``edits`` are checked against the note's property editors; the Document carries each
checked edit on the editor's node, and the core never writes the vault.
"""
import json
from pathlib import Path

import pytest

from obs.document import DocumentError, build_document, main
from test_vault import capability_reference

OPTIONS_OWNER = "capabilities/property-editors"
ANSWERS_OWNER = "input-model#Answers"
CHOICE = "```property-editor\nversion: 1\nfield: state\nlabel: State\nmaxLength: 6\noptions: [open, active, done]\n```\n"
TEXT = "```property-editor\nversion: 1\nfield: summary\nlabel: Summary\nmaxLength: 8\n```\n"


def _vault(root: Path, state: str = "open", choice: str = CHOICE) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "manifest.md").write_text("- [[items/item]]\n- [[plain]]\n", encoding="utf-8")
    (root / "items").mkdir(exist_ok=True)
    (root / "items" / "item.md").write_text(
        f"---\nstate: {state}\nsummary: Short\n---\n# Item\n\n{choice}\n{TEXT}", encoding="utf-8")
    (root / "plain.md").write_text("---\nstate: open\n---\n# Plain\n\nNo editor.\n", encoding="utf-8")
    return root / "manifest.md"


def _editors(document: dict) -> dict[str, dict]:
    return {node["attrs"]["spec"]["field"]: node for chapter in document["chapters"]
            for node in chapter["content"] if node["type"] == "property-editors"}


def _answered(tmp_path: Path, edits: list[dict], verdicts: list | None = None) -> dict:
    manifest = _vault(tmp_path / "vault")
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"verdicts": verdicts or [], "edits": edits}), encoding="utf-8")
    document = tmp_path / "document.json"
    assert main(["--source", str(manifest), "--document", str(document), "--answers", str(answers)]) == 0
    return json.loads(document.read_text(encoding="utf-8"))


def _edit(value: str = "done", field: str = "state", note: str = "items/item.md") -> dict:
    return {"note": note, "field": field, "value": value}


def test_a_choice_editor_carries_its_options_and_its_note(tmp_path: Path) -> None:
    document = build_document(_vault(tmp_path), capability_reference())

    editors = _editors(document)
    assert editors["state"]["attrs"]["spec"]["options"] == ["open", "active", "done"]
    assert {node["attrs"]["note"] for node in editors.values()} == {"items/item.md"}
    assert all("edit" not in node["attrs"] for node in editors.values())


@pytest.mark.parametrize(("state", "choice", "field"), [
    ("closed", CHOICE, "field"),
    ("open", CHOICE.replace("[open, active, done]", "[open, finished]"), "options[1]"),
    ("open", CHOICE.replace("[open, active, done]", "[]"), "options"),
    ("open", CHOICE.replace("[open, active, done]", "[open, open]"), "options"),
    ("open", CHOICE.replace("[open, active, done]", "[open, 1]"), "options[1]"),
    ("open", CHOICE.replace("[open, active, done]", "[" + ", ".join(f"o{n}" for n in range(51)) + "]"), "options"),
], ids=["value outside", "option too long", "empty", "repeated", "not text", "more than 50"])
def test_a_choice_editor_the_core_refuses_names_the_note_the_field_and_the_owner(
    tmp_path: Path, state: str, choice: str, field: str,
) -> None:
    with pytest.raises(DocumentError) as failure:
        build_document(_vault(tmp_path, state, choice), capability_reference())

    message = str(failure.value)
    assert message.startswith(f"{tmp_path / 'items' / 'item.md'}: property-editor fence 1, {field}"), message
    assert OPTIONS_OWNER in message


def test_a_checked_edit_is_on_its_editors_node_and_the_vault_is_unchanged(tmp_path: Path) -> None:
    edits = [_edit("done"), _edit("Changed", "summary")]

    editors = _editors(_answered(tmp_path, edits))

    assert editors["state"]["attrs"]["edit"] == edits[0]
    assert editors["summary"]["attrs"]["edit"] == edits[1]
    assert "state: open\n" in (tmp_path / "vault" / "items" / "item.md").read_text(encoding="utf-8")


def test_an_answers_file_of_edits_alone_needs_no_verdicts(tmp_path: Path) -> None:
    manifest = _vault(tmp_path / "vault")
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"edits": [_edit()]}), encoding="utf-8")

    assert main(["--source", str(manifest), "--document", str(tmp_path / "d.json"), "--answers", str(answers)]) == 0


@pytest.mark.parametrize(("edits", "field"), [
    ([_edit(note="plain.md")], "edits[0].note"),
    ([_edit(note="missing.md")], "edits[0].note"),
    ([_edit(field="title")], "edits[0].field"),
    ([_edit("closed")], "edits[0].value"),
    ([_edit("Too long a summary", "summary")], "edits[0].value"),
    ([_edit(), _edit("active")], "edits[1].field"),
    ([{"note": "items/item.md", "field": "state", "value": 1}], "edits[0].value"),
    ([{"note": "items/item.md", "field": "state"}], "edits[0].value"),
    ([{**_edit(), "extra": True}], "edits[0].extra"),
], ids=["no editor in note", "no such note", "no editor for field", "outside options", "too long", "twice",
        "not text", "no value", "unknown key"])
def test_an_edit_the_core_refuses_names_the_answers_file_the_field_and_the_owner(
    tmp_path: Path, edits: list, field: str,
) -> None:
    with pytest.raises(SystemExit) as failure:
        _answered(tmp_path, edits)

    message = str(failure.value)
    assert message.startswith(f"obs-document: {tmp_path / 'answers.json'}: {field}:"), message
    assert ANSWERS_OWNER in message
