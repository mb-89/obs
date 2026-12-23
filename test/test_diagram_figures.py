"""Diagram figures: a Mermaid or PlantUML fence becomes a figure whose body is the SVG drawn at
build time, in a local browser, with no network.

Reader: whoever changes the diagram kinds or their renderers (input-model, Figure input
direction; capabilities/mermaid, capabilities/plantuml; src/obs/diagram.py).

The vault is built once for the module, so its diagrams are drawn in one browser session; the
error cases reuse that session. Every other core test that draws a diagram runs in this module's
xdist group too (``xdist_group("test/test_diagram_figures.py")``), so the complete suite starts
that session on one worker: a test process's first diagram starts Playwright, a browser and the
renderers, about 3 CPU seconds, which four workers paid four times. The network guard (test/conftest.py) fails a test whose process
reaches the network; the renderers' page refuses every request it does not serve from the
installed packages.
"""
from pathlib import Path
from xml.etree import ElementTree

import pytest

from obs import diagram
from obs.document import DocumentError, build_document

from test_vault import capability_reference


FLOW = "graph TD\n  Draft --> Review\n  Review -->|approved| Done\n"
SEQUENCE = "@startuml\nAuthor -> Reviewer : request review\nReviewer --> Author : approve\n@enduml\n"
CHAPTER = f"""---
title: Diagrams
---
# Diagrams

```mermaid
{FLOW}```

```plantuml
{SEQUENCE}```

```figure
version: 1
kind: mermaid
caption: The review flow, from its file.
source: diagrams/flow.mmd
```
^flow-file

```figure
version: 1
kind: mermaid
caption: The review flow, inline.
content: |
{"".join("  " + line + chr(10) for line in FLOW.splitlines())}```
^flow-inline

```figure
version: 1
kind: plantuml
source: diagrams/sequence.puml
```

```figure
version: 1
kind: plantuml
content: |
{"".join("  " + line + chr(10) for line in SEQUENCE.splitlines())}```
"""


def _vault(root: Path, chapter: str, files: dict[str, str] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "manifest.md").write_text("- [[chapter]]\n", encoding="utf-8")
    (root / "chapter.md").write_text(chapter, encoding="utf-8")
    for name, text in (files or {}).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(text.encode("utf-8"))  # The bytes as given, on every platform.
    return root / "manifest.md"


@pytest.fixture(scope="module")
def figures(tmp_path_factory) -> list[dict]:
    manifest = _vault(tmp_path_factory.mktemp("diagrams"), CHAPTER,
                      # The flow's file as Windows saves it: the same diagram as its LF text.
                      {"diagrams/flow.mmd": FLOW.replace("\n", "\r\n"), "diagrams/sequence.puml": SEQUENCE})
    document = build_document(manifest, capability_reference())
    assert {"figures", "mermaid", "plantuml"} <= set(document["capabilities"])
    return [node for node in document["chapters"][0]["content"] if node["type"] == "figures"]


def _svg(body: dict) -> ElementTree.Element:
    return ElementTree.fromstring(body["attrs"]["svg"])


def test_plain_mermaid_and_plantuml_fences_are_figures_whose_bodies_are_svg_drawn_at_build_time(figures) -> None:
    mermaid, plantuml = figures[:2]

    assert [mermaid["attrs"], plantuml["attrs"]] == [{"kind": "mermaid"}, {"kind": "plantuml"}]
    [mermaid_body], [plantuml_body] = mermaid["children"], plantuml["children"]
    assert [mermaid_body["type"], plantuml_body["type"]] == ["mermaid", "plantuml"]
    assert [mermaid_body["attrs"]["source"], plantuml_body["attrs"]["source"]] == [FLOW, SEQUENCE]
    assert {_svg(mermaid_body).tag, _svg(plantuml_body).tag} == {"{http://www.w3.org/2000/svg}svg"}
    assert "Review" in "".join(_svg(mermaid_body).itertext())
    assert "Reviewer" in "".join(_svg(plantuml_body).itertext())


def test_a_figure_fence_of_a_diagram_kind_adds_a_caption_and_a_block_id(figures) -> None:
    from_file = figures[2]

    assert from_file["attrs"]["kind"] == "mermaid"
    assert from_file["attrs"]["block"] == "flow-file"
    assert from_file["attrs"]["caption"][0]["type"] == "paragraph"


def test_the_same_diagram_inline_and_from_a_file_gives_identical_svg(figures) -> None:
    plain_flow, plain_sequence, flow_file, flow_inline, sequence_file, sequence_inline = figures

    assert flow_file["children"] == flow_inline["children"] == plain_flow["children"]
    assert sequence_file["children"] == sequence_inline["children"] == plain_sequence["children"]
    # Drawn again, not from the process's cache: the drawing depends on the text alone.
    assert diagram.render.__wrapped__("mermaid", FLOW) == flow_file["children"][0]["attrs"]["svg"]
    assert diagram.render.__wrapped__("plantuml", SEQUENCE) == sequence_file["children"][0]["attrs"]["svg"]


# One diagram for each way Mermaid takes a host's font or a random number: the configured font, fonts of
# its own (sequence, gantt, C4), hand-drawn lines (class), commit ids (gitGraph) and icon ids (architecture).
HOST_DEPENDENT = {
    "flowchart": FLOW,
    "sequence": "sequenceDiagram\n  participant A as Alice\n  A->>Bob: Hello, a long message\n  Note over A,Bob: a note\n",
    "gantt": "gantt\n  title A plan\n  dateFormat YYYY-MM-DD\n  section One\n  First :a1, 2024-01-01, 30d\n",
    "c4": 'C4Context\n  Person(a, "Customer", "A customer")\n  System_Ext(b, "Mail", "The mail system")\n  Rel(a, b, "Uses")\n',
    "class": "classDiagram\n  class Animal {\n    +String name\n  }\n  Animal <|-- Dog : inherits\n",
    "gitGraph": "gitGraph\n  commit\n  branch develop\n  commit\n  checkout main\n  merge develop\n",
    "architecture": "architecture-beta\n  group api(cloud)[API]\n  service db(database)[Database] in api\n",
}


# Their drawings' sizes (viewBox), measured on Linux: the suite holds every host it runs on to them. A new
# Mermaid or font version may change them; then they are measured again.
SIZES = {
    "flowchart": "0 0 128.90625 282",
    "sequence": "-50 -10 478 265",
    "gantt": "0 0 1264 124",
    "c4": "0 -10 832 449.9464111328125",
    "class": "0 0 162.3828125 274",
    "gitGraph": "-117.1484375 -21 275.1484375 174.98402404785156",
    "architecture": "-82.5 -65.5 245 262",
}


def test_a_mermaid_diagram_has_the_same_size_on_every_host(figures) -> None:
    assert {kind: _svg({"attrs": {"svg": diagram.render("mermaid", text)}}).get("viewBox")
            for kind, text in HOST_DEPENDENT.items()} == SIZES


def _drawn_in_a_fresh_session(monkeypatch) -> dict[str, str]:
    session = diagram._Session()
    with monkeypatch.context() as patched:
        patched.setattr(diagram, "_SESSION", session)
        try:
            return {kind: diagram.render.__wrapped__("mermaid", text) for kind, text in HOST_DEPENDENT.items()}
        finally:
            session.close()


@pytest.mark.spawns("contract: the diagram browser")
def test_a_mermaid_diagram_is_the_same_svg_where_the_hosts_fonts_are_gone(figures, tmp_path, monkeypatch) -> None:
    """Two fresh sessions, as two builds of one vault, the second in a browser that finds only the host's
    monospace font whatever it asks for: Mermaid measures the font the core ships. (Chromium on Linux takes
    its fonts from fontconfig's file; on another platform both browsers have the host's fonts, and the test
    holds only the repetition.)"""
    here = _drawn_in_a_fresh_session(monkeypatch)
    configuration = tmp_path / "fonts.conf"
    configuration.write_text('<fontconfig><include>/etc/fonts/fonts.conf</include><match target="pattern">'
                             '<edit name="family" mode="assign" binding="strong"><string>monospace</string></edit>'
                             "</match></fontconfig>", encoding="utf-8")
    monkeypatch.setenv("FONTCONFIG_FILE", str(configuration))
    there = _drawn_in_a_fresh_session(monkeypatch)

    assert [kind for kind in here if here[kind] != there[kind]] == []


def test_a_mermaid_svg_names_the_shipped_font_first_and_keeps_a_font_the_diagram_names(figures) -> None:
    drawn = diagram.render("mermaid", FLOW)
    named = diagram.render("mermaid", FLOW + "  style Done font-family:Courier New\n")

    assert "font-family:" + diagram.FONT_FAMILY.replace(", ", ",") in drawn
    assert "trebuchet" not in drawn
    assert "Courier New" in named


def _error(tmp_path: Path, chapter: str, files: dict[str, str] | None = None) -> str:
    with pytest.raises(DocumentError) as raised:
        build_document(_vault(tmp_path, chapter, files), capability_reference())
    return str(raised.value)


def test_a_mermaid_syntax_error_names_the_note_and_its_line(figures, tmp_path) -> None:
    message = _error(tmp_path, "---\ntitle: Broken\n---\n# Broken\n\n```mermaid\ngraph TD\n  A -->\n  B --> --> C\n```\n")

    assert message.startswith(f"{tmp_path / 'chapter.md'}: line 9, mermaid fence 1: ")
    assert message.endswith("; see capabilities/mermaid.")


def test_a_plantuml_syntax_error_in_inline_content_names_the_note_and_its_line(figures, tmp_path) -> None:
    message = _error(tmp_path, "# Broken\n\n```figure\nversion: 1\nkind: plantuml\ncontent: |\n"
                               "  @startuml\n  class A {\n  @enduml\n```\n")

    assert message.startswith(f"{tmp_path / 'chapter.md'}: line 8, figure fence 1, content: ")
    assert message.endswith("; see capabilities/plantuml.")


def test_a_syntax_error_in_a_source_file_names_the_note_the_fence_and_the_files_line(figures, tmp_path) -> None:
    message = _error(tmp_path, "# Broken\n\n```figure\nversion: 1\nkind: mermaid\nsource: broken.mmd\n```\n",
                     {"broken.mmd": "graph TD\n  A -->\n  B --> --> C\n"})

    assert message.startswith(f"{tmp_path / 'chapter.md'}: line 3, figure fence 1, source, line 3: ")
    assert message.endswith("; see capabilities/mermaid.")


class _Item:
    """A collected test as the diagram guard reads it: its node id, its xdist group and its stash."""

    def __init__(self, nodeid: str, group: str):
        self.nodeid, self.stash = nodeid, pytest.Stash()
        self._mark = pytest.mark.xdist_group(group).mark

    def get_closest_marker(self, name):
        return self._mark if name == "xdist_group" else None


def _teardown():
    from types import SimpleNamespace

    return SimpleNamespace(when="teardown", outcome="passed", longrepr=None,
                           passed=True, failed=False)


def test_a_test_outside_the_diagram_group_that_starts_the_diagram_session_fails_naming_its_group() -> None:
    import conftest

    item = _Item("test/test_other.py::test_draws", "test/test_other.py")
    report = _teardown()
    conftest.diagram_guard(item, report, before=False, after=True)

    assert report.outcome == "failed"
    assert "test/test_other.py::test_draws" in report.longrepr and "test/test_other.py" in report.longrepr
    assert f'xdist_group("{conftest.DIAGRAM_GROUP}")' in report.longrepr
    assert "test/test_diagram_figures.py" in report.longrepr


@pytest.mark.parametrize(("group", "before", "after"), [
    ("test/test_diagram_figures.py", False, True),  # in the group
    ("test/test_other.py", True, True),  # the session ran already
    ("test/test_other.py", False, False),  # it drew nothing
])
def test_a_test_in_the_diagram_group_or_that_starts_no_session_passes(group, before, after) -> None:
    import conftest

    report = _teardown()
    conftest.diagram_guard(_Item("test/test_x.py::test_x", group), report, before=before, after=after)
    assert report.outcome == "passed"


def test_the_guard_sees_the_session_a_drawing_starts(figures) -> None:
    """The guard names the diagram door's session by its thread, which drawing starts."""
    import conftest

    assert conftest.DIAGRAM_GROUP == "test/test_diagram_figures.py"
    assert conftest.diagram_session_running()
