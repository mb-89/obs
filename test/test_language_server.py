"""The language server, obs-lsp (spec/design_input/cli.md, Language server): over its stdio door, in
process, an open or changed note gets obs's parse warnings as diagnostics on their lines."""
import io
import json
from pathlib import Path

from obs import lsp

PREFIX = "---\nstatus: draft\n---\n# Chapter\n\n"
LONG = PREFIX + "word " * 81 + "\n"
SHORT = PREFIX + "word " * 10 + "\n"


def _vault(tmp_path: Path, chapter: str = SHORT) -> Path:
    (tmp_path / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (tmp_path / "chapter.md").write_text(chapter, encoding="utf-8")
    return tmp_path / "chapter.md"


def _frame(message: dict[str, object]) -> bytes:
    body = json.dumps(message).encode("utf-8")
    return f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body


def _messages(data: bytes) -> list[dict[str, object]]:
    messages, stream = [], io.BytesIO(data)
    while (message := lsp.read_message(stream)) is not None:
        messages.append(message)
    return messages


def _session(*notifications: dict[str, object]) -> tuple[int, list[dict[str, object]]]:
    """Serve an initialize, the notifications, a shutdown and an exit; the exit code and every
    message the server wrote."""
    given = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"capabilities": {}}},
             {"jsonrpc": "2.0", "method": "initialized", "params": {}}, *notifications,
             {"jsonrpc": "2.0", "id": 2, "method": "shutdown"}, {"jsonrpc": "2.0", "method": "exit"}]
    written = io.BytesIO()
    code = lsp.serve(io.BytesIO(b"".join(_frame(message) for message in given)), written)
    return code, _messages(written.getvalue())


def _open(note: Path, text: str) -> dict[str, object]:
    return {"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {
        "uri": note.as_uri(), "languageId": "markdown", "version": 1, "text": text}}}


def _change(note: Path, version: int, text: str) -> dict[str, object]:
    return {"jsonrpc": "2.0", "method": "textDocument/didChange", "params": {
        "textDocument": {"uri": note.as_uri(), "version": version}, "contentChanges": [{"text": text}]}}


def _published(messages: list[dict[str, object]]) -> list[dict[str, object]]:
    return [message["params"] for message in messages if message.get("method") == "textDocument/publishDiagnostics"]


def test_an_opened_note_gets_each_warning_on_its_line_and_a_fix_clears_it(tmp_path) -> None:
    note = _vault(tmp_path)
    code, messages = _session(_open(note, LONG), _change(note, 2, SHORT))
    assert code == 0
    opened, fixed = _published(messages)
    assert opened["uri"] == note.as_uri() and opened["version"] == 1
    [diagnostic] = opened["diagnostics"]
    assert diagnostic["severity"] == lsp.WARNING and diagnostic["source"] == "obs"
    assert diagnostic["range"]["start"] == {"line": 5, "character": 0}  # chapter.md:6, from the parse.
    assert diagnostic["message"].startswith("long paragraph") and "see input-model#Long paragraphs" in diagnostic["message"]
    assert diagnostic["code"] == "long-paragraph"  # The rule the parse's finding names.
    assert fixed == {"uri": note.as_uri(), "version": 2, "diagnostics": []}


def test_the_unsaved_text_is_parsed_and_the_file_is_never_written(tmp_path) -> None:
    note = _vault(tmp_path, LONG)
    before = sorted(path.name for path in tmp_path.iterdir())
    _, messages = _session(_open(note, SHORT))
    assert _published(messages)[0]["diagnostics"] == []
    assert note.read_text(encoding="utf-8") == LONG
    assert sorted(path.name for path in tmp_path.iterdir()) == before


def test_each_change_is_published_before_the_next_message_is_read(tmp_path) -> None:
    """The promise in time (a changed note's diagnostics within a second), proved by order: with
    every message already waiting, each change still gets its own diagnostics, in turn, before the
    shutdown answer (quality.md, Testing boundaries)."""
    note = _vault(tmp_path)
    texts = [LONG, SHORT, LONG, SHORT]
    _, messages = _session(_open(note, texts[0]), *(_change(note, version, text)
                                                    for version, text in enumerate(texts[1:], 2)))
    order = [message.get("method") or message["id"] for message in messages]
    assert order == [1] + ["textDocument/publishDiagnostics"] * len(texts) + [2]
    assert [(params["version"], len(params["diagnostics"])) for params in _published(messages)] == [
        (1, 1), (2, 0), (3, 1), (4, 0)]


def test_a_refused_parse_is_an_error_on_the_note_it_names_until_it_is_fixed(tmp_path) -> None:
    note = _vault(tmp_path)
    broken = PREFIX + "```base\n: [\n```\n"
    _, messages = _session(_open(note, broken), _change(note, 2, SHORT))
    refused, fixed = _published(messages)
    [diagnostic] = refused["diagnostics"]
    assert diagnostic["severity"] == lsp.ERROR and "base fence 1" in diagnostic["message"]
    assert fixed["diagnostics"] == []


def test_the_server_runs_no_command_fence(tmp_path) -> None:
    note = _vault(tmp_path)
    ran = tmp_path.parent / f"{tmp_path.name}-ran.txt"
    _, messages = _session(_open(note, PREFIX + f"```cmd\necho ran > {ran.as_posix()}\n```\n"))
    assert _published(messages)[0]["diagnostics"] == []
    assert not ran.exists()


def test_a_note_outside_every_vault_gets_no_diagnostics(tmp_path) -> None:
    note = tmp_path / "loose.md"
    note.write_text(LONG, encoding="utf-8")
    _, messages = _session(_open(note, LONG))
    assert _published(messages) == [{"uri": note.as_uri(), "version": 1, "diagnostics": []}]


def test_a_bare_external_url_is_one_external_link_warning_with_its_remedy_until_it_is_fixed(tmp_path) -> None:
    note = _vault(tmp_path)
    linked = PREFIX + "See https://example.test/x here.\n"
    _, messages = _session(_open(note, linked), _change(note, 2, SHORT))
    opened, fixed = _published(messages)
    [diagnostic] = opened["diagnostics"]
    assert diagnostic["code"] == "external-link" and diagnostic["severity"] == lsp.WARNING
    assert diagnostic["range"]["start"] == {"line": 5, "character": 0}  # chapter.md:6, from the parse.
    assert diagnostic["message"].endswith("see input-model#Reference notes and link text.")
    assert "Create a reference note with url: https://example.test/x" in diagnostic["message"]
    assert fixed["diagnostics"] == []


def test_a_finding_that_names_its_rule_carries_it_as_the_code() -> None:
    """The finding form the parse's named rules write, `<problem> (<rule>). <remedy>`
    (input-model, Reference notes and link text)."""
    message = ("external link https://example.test/a outside a reference note (external-link). "
               "Create a reference note with url: https://example.test/a and link it instead; see "
               "input-model#Reference notes and link text.")
    diagnostic = lsp.diagnostic(message, 3, "text\n" * 5, lsp.WARNING)
    assert diagnostic["code"] == "external-link" and diagnostic["message"] == message
    assert diagnostic["range"] == {"start": {"line": 2, "character": 0}, "end": {"line": 2, "character": 4}}


def test_closing_a_note_clears_its_diagnostics_and_an_unknown_request_is_refused(tmp_path) -> None:
    note = _vault(tmp_path)
    close = {"jsonrpc": "2.0", "method": "textDocument/didClose", "params": {"textDocument": {"uri": note.as_uri()}}}
    unknown = {"jsonrpc": "2.0", "id": 9, "method": "textDocument/hover", "params": {}}
    _, messages = _session(_open(note, LONG), close, unknown)
    assert _published(messages)[-1] == {"uri": note.as_uri(), "diagnostics": []}
    [refusal] = [message for message in messages if message.get("id") == 9]
    assert refusal["error"]["code"] == lsp.METHOD_NOT_FOUND


def test_initialize_announces_full_text_sync() -> None:
    _, messages = _session()
    [answer] = [message for message in messages if message.get("id") == 1]
    assert answer["result"]["capabilities"]["textDocumentSync"] == {"openClose": True, "change": lsp.FULL}
