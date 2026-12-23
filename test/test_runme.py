"""obs's entry through the generic start file RUNME.cmd: the section `runme:` of se.yaml declares what
obs needs and its command line, and RUNME.cmd hands every argument to obs-document in the caller's folder.

The file is the one of the repository runme, copied unchanged, which tests it; these tests hold
obs's declaration and what a call through it does. spec/design_input/cli.md, "Setup", owns the
behaviour; the head of RUNME.cmd owns the section's format.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from installed_components import install_adapter
from obs import document

ROOT = Path(__file__).parents[1]
RUNME = ROOT / "RUNME.cmd"
# As a program starts it: Windows runs a .cmd file itself, and elsewhere the file, which has no #! line, is sh's.
START = [str(RUNME)] if sys.platform == "win32" else ["sh", str(RUNME)]
# What the suite's process sets and a person's shell does not: the suite's environment, which uv
# would otherwise warn about, as test/spec_build.py drops it; and uv's TLS choice.
DROPPED = ("VIRTUAL_ENV", "UV_NATIVE_TLS")
COLUMNS = "100"
"""The terminal width both helps are formatted for."""


def _environment() -> dict[str, str]:
    return {**{key: value for key, value in os.environ.items() if key not in DROPPED}, "COLUMNS": COLUMNS}


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, env=_environment(), text=True, encoding="utf-8",
                          capture_output=True, timeout=600)


@pytest.mark.spawns("entry: RUNME.cmd")
def test_runme_help_is_obs_documents_help(capsys, monkeypatch) -> None:
    """The one test that starts RUNME as a real process: it hands every argument to obs-document,
    whose help it prints as obs-document's main does in-process."""
    through = _run([*START, "--help"], ROOT)
    monkeypatch.setenv("COLUMNS", COLUMNS)
    with pytest.raises(SystemExit) as ended:
        document.main(["--help"])
    assert ended.value.code == 0
    assert (through.returncode, through.stderr) == (0, ""), through.stderr
    assert through.stdout == capsys.readouterr().out


def test_a_relative_path_resolves_from_the_callers_folder(tmp_path: Path, monkeypatch) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text("- [[note]]\n", encoding="utf-8")
    (vault / "note.md").write_text("# Note\n\nOne note.\n", encoding="utf-8")
    install_adapter({"name": "fixture", "contractVersion": 1, "capabilities": ["chapter-inclusion", "manifest", "markdown",
                                                                          "markdown-frontmatter", "queries", "wikilinks"],
                     "command": [sys.executable, "-c",
                                 "import sys, pathlib; pathlib.Path(sys.argv[2]).write_text('ok')"]})
    monkeypatch.chdir(tmp_path)
    assert document.main(["--source", "vault/manifest.md", "--adapter", "fixture", "--destination", "out.html"]) == 0
    assert (tmp_path / "out.html").is_file()


def test_se_yaml_is_the_one_settings_file_and_declares_what_obs_needs_and_its_command_line(tracked_files) -> None:
    settings = yaml.safe_load((ROOT / "se.yaml").read_text(encoding="utf-8"))

    assert settings["runme"] == {"need": "git uv npm", "prepare": 'test -z "$RUNME_WORD" || uv sync --project $here',
                                 "run": "uv run --project $here obs-document"}
    # SE reads its own keys in this file; obs keeps its settings below its name, so no key is taken for one.
    assert set(settings) == {"runme", "obs"}
    assert not {"se.toml", "RUNME.conf", "RUNME.sh", "RUNME.ps1"} & set(tracked_files)
