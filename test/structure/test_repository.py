"""se's repository size rule on obs's tree, with obs's allow list.

Reader: whoever tracks a large file or changes the allow list.

architecture.md, Repository layout, owns the rule as obs applies it. se's `tests/test_repository.py`
owns the rule itself and its bound, `MAX_BYTES`, and checks only se's own tree; obs applies it
here. Only a vendored library its part's vendor manifest pins may be on the allow list, and that
part's tests check the file against the pin.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]
# se's bound, `MAX_BYTES` in se's tests/test_repository.py: the most bytes a tracked file holds
# outside LARGE_ALLOWED.
MAX_BYTES = 200_000
VENDOR_MANIFEST = "vendor.json"

# Tracked files over MAX_BYTES, each with the reason it is tracked.
LARGE_ALLOWED: dict[str, str] = {}


def tracked_sizes(repo: Path, tracked: list[str]) -> dict[str, int]:
    """The size of each of `repo`'s tracked files that exists in its working tree."""
    return {p: (repo / p).stat().st_size for p in tracked if (repo / p).is_file()}


def large_findings(sizes: dict[str, int], allowed: dict[str, str], limit: int = MAX_BYTES) -> list[str]:
    """Files over `limit` bytes outside `allowed`, and entries of `allowed` naming none."""
    large = {p for p, size in sizes.items() if size > limit}
    return [
        f"{p}: {sizes[p]} bytes, over {limit}; git rm --cached it and ignore it, split it, "
        "or allow it with a reason"
        for p in sorted(large - set(allowed))
    ] + [
        f"{p}: allowed as large but no tracked file over {limit} bytes; remove the entry"
        for p in sorted(set(allowed) - large)
    ]


def unpinned_findings(root: Path, allowed: dict[str, str]) -> list[str]:
    """Entries of `allowed` that no vendor manifest of their part pins.

    A part is the core and each adapter folder, which holds its adapter.json (architecture.md, Repository layout).
    """
    parts = [manifest.parent.relative_to(root).as_posix() for manifest in sorted(root.glob("adapters/*/adapter.json"))]
    found = []
    for entry in sorted(allowed):
        part = next((p for p in parts if entry.startswith(f"{p}/")), "")
        manifest = root / part / VENDOR_MANIFEST
        pinned = json.loads(manifest.read_text(encoding="utf-8"))["libraries"] if manifest.is_file() else {}
        if entry.removeprefix(f"{part}/") not in pinned:
            found.append(f"{entry}: allowed as large but {(Path(part) / VENDOR_MANIFEST).as_posix()} "
                         "pins no such library; pin it there or remove the entry")
    return found


def test_obs_tracks_no_file_over_the_bound_outside_its_allow_list(tracked_files) -> None:
    assert large_findings(tracked_sizes(ROOT, tracked_files), LARGE_ALLOWED) == []
    assert all(reason.strip() for reason in LARGE_ALLOWED.values())


def test_a_file_over_the_bound_fails_and_a_stale_entry_too() -> None:
    sizes = {"dump.json": 201, "kept.json": 201, "small.py": 200}

    assert large_findings(sizes, {"kept.json": "needed", "small.py": "shrank"}, limit=200) == [
        "dump.json: 201 bytes, over 200; git rm --cached it and ignore it, split it, "
        "or allow it with a reason",
        "small.py: allowed as large but no tracked file over 200 bytes; remove the entry",
    ]


def test_each_allowed_file_is_a_vendored_library_its_part_pins() -> None:
    assert unpinned_findings(ROOT, LARGE_ALLOWED) == []


def test_an_allowed_file_no_vendor_manifest_pins_fails() -> None:
    allowed = {"adapters/html/src/obs_html/artifact.js": "big", "src/obs/big.json": "big"}

    assert [finding.split(":", 1)[0] for finding in unpinned_findings(ROOT, allowed)] == sorted(allowed)


def test_obs_commits_no_lock_file_of_uv_or_se_and_resolves_within_each_major(tracked_files) -> None:
    """uv.lock and se.lock are local caches: Git ignores them, and pyproject.toml bounds what a fresh
    resolution takes, a release 7 days old at the newest and never the next major."""
    assert [path for path in tracked_files if Path(path).name in ("uv.lock", "se.lock")] == []
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {"uv.lock", "se.lock"} <= set(ignored)
    projects = [path for path in tracked_files if Path(path).name == "pyproject.toml"]
    assert projects
    for path in projects:
        project = tomllib.loads((ROOT / path).read_text(encoding="utf-8"))
        assert project["tool"]["uv"]["exclude-newer"] == "7 days", path
        required = [*project["project"]["dependencies"],
                    *(entry for group in project.get("dependency-groups", {}).values() for entry in group)]
        for requirement in required:
            bounds = re.fullmatch(r"[\w-]+>=(\d+)[\d.]*,<(\d+)", requirement)
            assert bounds and int(bounds[2]) == int(bounds[1]) + 1, f"{path}: {requirement}"


def test_text_files_check_out_with_lf_on_every_platform_and_cmd_scripts_with_crlf() -> None:
    """A Windows checkout holds the bytes a Linux one holds; the later line wins, so the order counts."""
    lines = [line for line in (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")]

    assert lines[:3] == ["* text=auto eol=lf", "*.cmd text eol=crlf", "*.bat text eol=crlf"]


def test_obs_workflows_are_its_own_files_that_no_program_writes() -> None:
    """The workflows were copied once from se and are obs's own since: none says a program writes it."""
    marked = [path.name for path in sorted((ROOT / ".github" / "workflows").glob("*.yml"))
              if re.search(r"se-workflows:|Generated by SE|Code generated by", path.read_text(encoding="utf-8"))]

    assert marked == []
