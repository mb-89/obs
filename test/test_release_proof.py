"""The release proof: architecture "Release proof" owns the rules, src/obs/release_proof.py the code.

Each case is a pair of trees, the last release and the candidate, as mappings of path to text; the
proof reads them without running them.
"""
from pathlib import Path

import pytest

from obs import release_proof

ROOT = Path(__file__).parents[1]

PYPROJECT = '[project]\nname = "obs"\n[project.scripts]\nobs-tool = "obs.tool:main"\n'
TOOL = '''import argparse


def build_parser():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", help="Kept.")
    parser.add_argument("--old", help="Deprecated: use --keep.")
    commands = parser.add_subparsers()
    commands.add_parser("run", help="Run.")
    return parser
'''
API = '''def build(path, *, strict=False):
    """Build."""


def old(path):
    """Deprecated: use build."""


LIMIT = 3


def _private(x):
    pass
'''


def _tree(api: str = API, tool: str = TOOL) -> dict[str, str]:
    return {"pyproject.toml": PYPROJECT, "src/obs/__init__.py": "", "src/obs/api.py": api,
            "src/obs/tool.py": tool, "src/obs/_hidden.py": "def secret():\n    pass\n"}


def _refused(head: dict[str, str], kind: str) -> list[str]:
    return release_proof.refusals(release_proof.surface(_tree()), release_proof.surface(head), kind)


def test_the_surface_holds_public_names_commands_and_options_and_their_deprecation() -> None:
    entries = release_proof.surface(_tree())

    assert set(entries) == {"obs.api.build", "obs.api.old", "obs.api.LIMIT", "obs.tool.build_parser",
                            "obs-tool", "obs-tool --keep", "obs-tool --old", "obs-tool run"}
    assert {name for name, entry in entries.items() if entry.deprecated} == {"obs.api.old", "obs-tool --old"}


def test_removing_a_public_name_without_a_major_kind_is_refused() -> None:
    head = _tree(api=API.replace("LIMIT = 3\n", ""))

    refused = _refused(head, "minor")

    assert len(refused) == 2 and all("obs.api.LIMIT" in line for line in refused), refused
    assert any("not major" in line for line in refused)
    assert any("did not mark it deprecated" in line for line in refused)


def test_removing_a_deprecated_name_with_a_major_kind_passes() -> None:
    head = _tree(api=API.replace('def old(path):\n    """Deprecated: use build."""\n', ""),
                 tool=TOOL.replace('    parser.add_argument("--old", help="Deprecated: use --keep.")\n', ""))

    assert _refused(head, "major") == []
    assert len(_refused(head, "minor")) == 2


def test_removing_an_undeprecated_name_is_refused_even_in_a_major_release() -> None:
    head = _tree(tool=TOOL.replace('    commands.add_parser("run", help="Run.")\n', ""))

    refused = _refused(head, "major")

    assert len(refused) == 1 and "obs-tool run" in refused[0] and "did not mark it deprecated" in refused[0]


@pytest.mark.parametrize("signature", ["def build(source, *, strict=False):", "def build(path, *, strict):",
                                       "def build(path, extra, *, strict=False):", "def build(*, strict=False):"])
def test_a_changed_signature_is_refused_unless_major(signature: str) -> None:
    head = _tree(api=API.replace("def build(path, *, strict=False):", signature))

    refused = _refused(head, "patch")

    assert len(refused) == 1 and "obs.api.build" in refused[0] and "signature" in refused[0], refused
    assert _refused(head, "major") == []


def test_a_new_name_or_a_new_parameter_with_a_default_is_no_break() -> None:
    head = _tree(api=API.replace("def build(path, *, strict=False):", "def build(path, mode=None, *, strict=False, x=1):")
                 + "\n\ndef added():\n    pass\n")

    assert _refused(head, "patch") == []


def test_the_stated_version_is_the_one_yaml_reads_and_a_tag_names_its_own(tmp_path) -> None:
    """The release workflow's bare Python has no YAML reader, so the version is read as a line of its section."""
    import yaml

    settings = (release_proof.ROOT / "se.yaml").read_text(encoding="utf-8")
    assert release_proof._version(settings) == yaml.safe_load(settings)["obs"]["version"]
    with pytest.raises(ValueError, match=r"se\.yaml: obs\.version"):
        release_proof._version("runme:\n  version: 1.2.3\nobs:\n  identity: a\n")
    assert release_proof._base_version(tmp_path, "v10.6.3") == "10.6.3"


@pytest.mark.parametrize(("base", "version", "kind"), [
    ("10.4.0", "11.0.0", "major"), ("10.4.0", "10.5.0", "minor"), ("10.4.0", "10.4.1", "patch"),
    ("0.5.2", "0.6.0", "major"), ("0.5.2", "0.5.3", "patch"), ("10.4.0", "10.4.0", None),
])
def test_the_kind_is_the_version_the_release_states_against_the_last_tag(base, version, kind) -> None:
    assert release_proof.release_kind(base, version) == kind


def test_the_core_s_own_surface_is_read_from_its_tree() -> None:
    entries = release_proof.surface(release_proof.worktree_files(ROOT))

    assert "obs-document --adapter" in entries and "obs-components install" in entries
    assert "obs.document.build_document" in entries
    assert not any("._" in name for name in entries)


def test_the_release_workflow_runs_the_proof_before_the_tag() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release-tag.yml").read_text(encoding="utf-8")
    jobs = workflow.split("\njobs:\n", 1)[1]

    assert "  proof:" in jobs and "release_proof" in jobs and "se_modules.py candidate obs" in jobs
    release = jobs.split("\n  release:\n", 1)[1]
    assert "needs: proof" in release


def test_the_consumer_suite_reads_github_with_the_workflow_token() -> None:
    """SE's suite installs components from GitHub; unauthenticated, a shared runner's address meets
    GitHub's rate limit and the proof fails for no change of obs (release-tag run 46272987058)."""
    workflow = (ROOT / ".github" / "workflows" / "release-tag.yml").read_text(encoding="utf-8")
    step = workflow.split("- name: SE's suite with the candidate", 1)[1].split("\n      - ", 1)[0]

    assert "GH_TOKEN: ${{ github.token }}" in step
