"""obs's upgrade guide, docs/upgrading.md, in the shape of SE's guides.

Reader: whoever adds a breaking release's section, or moves the guide.

AGENTS.md "Releases" owns the rule that the landing making a breaking change adds its section;
SE's `scripts/upgrade_guide.py` owns the heading's shape, which `HEADING` here mirrors.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
GUIDE = ROOT / "docs" / "upgrading.md"
# SE's `HEADING` in scripts/upgrade_guide.py.
HEADING = re.compile(r"^## (?P<name>\S+) (?P<version>\d+(?:\.\d+)?)[ \t]*$", re.M)
# The `## obs <version>` sections SE's docs/upgrading.md held when obs took them over (issue 946).
FROM_SE = ["6", "7", "8", "9", "10", "10.2", "10.3"]


def sections(text: str) -> dict[str, str]:
    """Each `## <name> <version>` section's body, by `<name> <version>`."""
    headings = list(HEADING.finditer(text))
    ends = [h.start() for h in headings[1:]] + [len(text)]
    return {f"{h['name']} {h['version']}": text[h.end():end] for h, end in zip(headings, ends)}


def test_the_guide_holds_every_obs_section_se_held() -> None:
    found = sections(GUIDE.read_text(encoding="utf-8"))

    assert list(found)[:len(FROM_SE)] == [f"obs {version}" for version in FROM_SE]


def test_each_section_is_obs_s_and_each_change_has_its_steps_and_check() -> None:
    found = sections(GUIDE.read_text(encoding="utf-8"))

    assert {name.split()[0] for name in found} == {"obs"}
    for name, body in found.items():
        changes = body.split("\n### ")[1:]
        assert changes, f"{name}: no `### ` change"
        for change in changes:
            assert all(f"- **{part}:**" in change for part in ("Change", "Steps", "Check")), (
                f"{name}: {change.splitlines()[0]} lacks a Change, Steps or Check item")


def test_the_header_names_the_shape_and_the_rule_s_owner() -> None:
    header = GUIDE.read_text(encoding="utf-8").split("\n## ", 1)[0]
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

    assert header.startswith("# obs: Upgrading\n")
    assert "`## obs <major>`" in header and "(../AGENTS.md#releases)" in header
    assert "\n## Releases\n" in agents and "(docs/upgrading.md)" in agents
