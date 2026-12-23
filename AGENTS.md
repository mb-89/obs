# Agent guide

## Working order

se's [work model](../se/.github/skills/work-model/SKILL.md#roles-and-flow) owns the flow of a piece
of work: its one work issue, its branch, and the pull request whose description carries the field
report in the form of se's
[pull request template](../se/.github/pull_request_template.md). obs restates none of it. Within
that flow, obs work follows this order:

1. Read `spec/design_input` and update the relevant design note before behavior changes.
2. Keep cross-cutting values in the configuration that owns them, the core's
   `src/obs/config.schema.json`, with matching schema constraints.
3. Implement the smallest behavior consistent with the approved design.
4. Add a regression test first, run the affected tests, and exercise the affected CLI path.
   After editing a design note, run
   `uv run pytest -q test/test_note_inclusion.py test/structure/test_manifest.py` before the
   complete suite.
5. Follow the knowledge-ownership and change-locality rules in
   [`quality.md`](spec/design_input/quality.md).

## Public safety

This repository must remain publishable. The shared
[Public safety](../se/AGENTS.md#public-safety) policy from `se` applies. Install its local Git
hooks with `setup.ps1 -Repo <repository>`. Push only with se's `work_tickets.py push`, which runs
the public check first, as `public_check` in `se.toml` sets; se's
[Project settings](../se/README.md#project-settings) own that setting.
obs's local terms live in `.public-check.local` at the repository root, untracked and ignored;
se's [README](../se/README.md) leads to the rules for its entries.
Do not copy the shared process guidance into this repository. obs lands on `main` through pull
requests, as se's [Landing on main](../se/README.md#landing-on-main) says. The check `check` that
landing waits for is the job `check` of [test.yml](.github/workflows/test.yml): obs's complete
suite on every pull request and push, on Linux and on Windows. obs's CI runs no se; se's own checks of a piece of work run
in se. `check` also waits for the job `readme`, which runs the README's one command
on a fresh runner.

## Invariants

- No `uv.lock` or `se.lock` is committed: each is a local cache Git ignores. `pyproject.toml` bounds
  each requirement by its major and takes a release once it is 7 days old; the suite's setup
  resolves the newest ones.
- Generated content belongs in `data/data_output` or `spec/design_output` and is ignored; the
  exceptions, package data a package's build writes beside the package that ships it, are the
  core's capability reference, owned by [One-call build](spec/design_input/cli.md#one-call-build),
  and the core's diagram renderers, owned by
  [Figure input direction](spec/design_input/input-model.md#figure-input-direction).
  The core's case-folding table is generated and committed, from a source committed in
  `data/data_input`, as [Comparisons](spec/capabilities/bases.md#comparisons) says.
  `generated.yaml` declares each committed generated file obs's own programs write, as se's guidance
  note `generated-files-are-marked` says.
- One owner owns each fact; other locations link to it.
- Follow se's [authored-prose preservation rule](../se/.github/skills/work-model/SKILL.md#rules-for-all-roles).
- Do not add compatibility aliases, shims, or fallbacks unless explicitly requested.
- A test matches an input error by its field path and owner reference, not by its wording; this
  holds for the core and every adapter alike.
- Commits carry the project identity from `se.toml`; se sets it as its
  [Project settings](../se/README.md#project-settings) say. Do not set it by hand.

## Releases

obs keeps its own upgrade guide, [docs/upgrading.md](docs/upgrading.md), one section per breaking
release in the shape of SE's guides. The landing that makes a breaking change, the kind
[Release proof](spec/design_input/architecture.md#release-proof) calls major, adds its change with
its steps and its check to the section of the next major, `## obs <major>`; SE's guide links obs's
and holds none of its sections.

## Repository

This repository holds the core (`src/obs`) and no adapter: every adapter, the HTML adapter
included, is a component in a repository of its own, which follows this file and adds its own
`AGENTS.md`; the [Repository layout](spec/design_input/architecture.md#repository-layout) owns
the structure.

## Commands

A focused test run installs the suite's Node test packages itself where they are missing or stale;
the complete suite needs its setup first:

```powershell
uv run --upgrade python test/suite.py --setup
uv run obs-document --help
uv run obs-components
uv run pytest
```

`uv run pytest` runs the core's suite; the complete suite is `uv run python test/suite.py` (its
docstring is its reference); its time budget is `[tests]` in `se.toml`, which se's
`work_tickets.py suite` measures.

A build with `--adapter obs-html` needs the component installed first: `uv run obs-components
install obs-html` ([Choosing](spec/design_input/components.md#choosing)).
