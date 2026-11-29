"""obs's language server, ``obs-lsp`` (spec/design_input/cli.md, Language server): the Language
Server Protocol over stdio, which publishes obs's parse warnings on an open note as diagnostics.

The rules live in obs's parse alone: the server parses the note's vault with the open notes'
unsaved texts and turns each warning that names an open note into a diagnostic. It never writes a
file and never runs a command.
"""
from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from obs.document import PACKAGED_CAPABILITY_REFERENCE, read_capability_reference
from obs.note import VaultError, unsaved
from obs.sources import SourceError
from obs.vault import build_document, manifest_note

ERROR, WARNING = 1, 2
"""The protocol's DiagnosticSeverity values the server publishes."""
FULL = 1
"""TextDocumentSyncKind.Full: each change carries the note's whole text."""
METHOD_NOT_FOUND = -32601
RULE = re.compile(r" \((?P<rule>[a-z0-9]+(?:-[a-z0-9]+)+)\)\.(?: |$)")
"""A finding's rule, as the parse names it after the problem: ``<problem> (<rule>). <remedy>``."""
LINE = re.compile(r":(?P<line>\d+)")


def read_message(stream: BinaryIO) -> dict[str, object] | None:
    """The next message of the stream, None at its end."""
    length = None
    while True:
        header = stream.readline()
        if not header:
            return None
        header = header.strip()
        if not header:
            break
        name, _, value = header.decode("ascii").partition(":")
        if name.strip().lower() == "content-length":
            length = int(value)
    if length is None:
        raise ValueError("obs-lsp: a message without Content-Length")
    return json.loads(stream.read(length).decode("utf-8"))


def write_message(stream: BinaryIO, message: dict[str, object]) -> None:
    body = json.dumps(message, ensure_ascii=False).encode("utf-8")
    stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    stream.flush()


def diagnostic(message: str, line: int | None, text: str, severity: int) -> dict[str, object]:
    """The diagnostic of one finding: on its 1-based note ``line`` of ``text`` (the first without),
    the finding as its message, and the rule it names, if any, as its code."""
    lines = text.splitlines()
    number = 0 if line is None else max(line - 1, 0)
    end = len(lines[number]) if number < len(lines) else 0
    result: dict[str, object] = {
        "range": {"start": {"line": number, "character": 0}, "end": {"line": number, "character": end}},
        "severity": severity, "source": "obs", "message": message}
    if (rule := RULE.search(message)) is not None:
        result["code"] = rule["rule"]
    return result


def _path(uri: str) -> Path:
    return Path(url2pathname(unquote(urlparse(uri).path))).resolve()


def _vault(note: Path) -> Path | None:
    """The manifest note of the nearest folder above ``note`` that holds one (cli.md, One-call build)."""
    for folder in note.parents:
        try:
            return manifest_note(folder).resolve()
        except VaultError:
            continue
    return None


def _located(message: str, spellings: Iterable[str]) -> tuple[int | None, str] | None:
    """The line and the rest of a parse message that starts with one of a note's spellings."""
    for spelling in spellings:
        if message.startswith(spelling):
            rest = message[len(spelling):]
            line = LINE.match(rest)
            if line is not None:
                rest = rest[line.end():]
            if rest.startswith(": "):
                return (None if line is None else int(line["line"])), rest[2:]
    return None


class Server:
    """One editor's session: its open notes, by URI, and what each parse found in them."""

    def __init__(self, write: Callable[[dict[str, object]], None]) -> None:
        self.write = write
        self.texts: dict[str, str] = {}
        self.versions: dict[str, int] = {}
        self.known = {item["id"] for item in read_capability_reference(PACKAGED_CAPABILITY_REFERENCE)["capabilities"]}
        self.shut_down = False

    def handle(self, message: dict[str, object]) -> int | None:
        """Answer one message; the exit code once it is ``exit``."""
        method, params = message.get("method"), message.get("params") or {}
        if method == "exit":
            return 0 if self.shut_down else 1
        if method == "initialize":
            self._answer(message, {"capabilities": {"textDocumentSync": {"openClose": True, "change": FULL}},
                                   "serverInfo": {"name": "obs-lsp"}})
        elif method == "shutdown":
            self.shut_down = True
            self._answer(message, None)
        elif method in {"textDocument/didOpen", "textDocument/didChange"}:
            document = params["textDocument"]
            uri = document["uri"]
            self.texts[uri] = document["text"] if method.endswith("didOpen") else params["contentChanges"][-1]["text"]
            self.versions[uri] = document.get("version")
            self._publish(uri)
        elif method == "textDocument/didClose":
            uri = params["textDocument"]["uri"]
            self.texts.pop(uri, None)
            self.versions.pop(uri, None)
            self.write({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics",
                        "params": {"uri": uri, "diagnostics": []}})
        elif "id" in message:
            self.write({"jsonrpc": "2.0", "id": message["id"],
                        "error": {"code": METHOD_NOT_FOUND, "message": f"obs-lsp does not answer {method}"}})
        return None

    def _answer(self, message: dict[str, object], result: object) -> None:
        self.write({"jsonrpc": "2.0", "id": message["id"], "result": result})

    def _publish(self, changed: str) -> None:
        """Parse the changed note's vault once and publish the diagnostics of each of its open notes."""
        paths = {uri: _path(uri) for uri in self.texts}
        manifest = _vault(paths[changed])
        root = None if manifest is None else manifest.parent
        notes = [changed] if root is None else [uri for uri, path in paths.items() if path.is_relative_to(root)]
        found: dict[str, list[dict[str, object]]] = {uri: [] for uri in notes}
        if manifest is not None:
            spellings = {uri: (paths[uri].relative_to(root).as_posix(), str(paths[uri])) for uri in notes}
            try:
                with unsaved({paths[uri]: self.texts[uri] for uri in notes}):
                    document = build_document(manifest, self.known, command_output=lambda command: "")
            except (VaultError, SourceError) as error:
                message = str(error)
                for uri in notes:
                    if (located := _located(message, spellings[uri])) is not None:
                        found[uri].append(diagnostic(located[1], located[0], self.texts[uri], ERROR))
                        break
                else:
                    found[changed].append(diagnostic(message, None, self.texts[changed], ERROR))
            else:
                for item in document["diagnostics"]:
                    if item["level"] != "warning":
                        continue
                    for uri in notes:
                        if (located := _located(item["message"], spellings[uri])) is not None:
                            found[uri].append(diagnostic(located[1], located[0], self.texts[uri], WARNING))
                            break
        for uri in notes:
            params: dict[str, object] = {"uri": uri, "version": self.versions[uri], "diagnostics": found[uri]}
            if params["version"] is None:
                del params["version"]
            self.write({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics", "params": params})


def serve(reader: BinaryIO, writer: BinaryIO) -> int:
    """Serve one session from ``reader`` to ``writer``; the exit code its ``exit`` asks for, 1 at
    the input's end without one."""
    server = Server(lambda message: write_message(writer, message))
    while (message := read_message(reader)) is not None:
        if (code := server.handle(message)) is not None:
            return code
    return 1


def main() -> int:
    return serve(sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    raise SystemExit(main())
