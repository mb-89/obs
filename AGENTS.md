# Agent guide

## Working order

A piece of work has one issue, one branch and one pull request. It follows this order:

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

This repository must remain publishable. No file, file name, commit message or commit identity
names an employer, a work project, a person, a machine, an account or an internal host; use generic
names (`<name>`, `alice`, `example.com`). A commit message holds no issue number, attribution
trailer or e-mail address.

Run the public check on the commits before each push. It is `scripts/public_check.py` of SE's
release `v24.0.0`, the last one that holds it: `python3 <se>/scripts/public_check.py --repo .
--range "HEAD --not --remotes"`. `.public-check-allow` holds its exceptions, each with its reason;
terms that may not be written down live in `.public-check.local`, untracked and ignored.

obs lands on `main` through pull requests. Landing waits for the job `check` of
[test.yml](.github/workflows/test.yml): obs's complete suite on every pull request and push, on
Linux and on Windows, and the job `readme`, which runs the README's one command on a fresh runner.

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
  `data/data_input`, as [Comparisons](spec/capabilities/bases.md#comparisons) says; `.gitattributes`
  marks it with its generator, and a test holds it to a fresh run.
- One owner owns each fact; other locations link to it.
- Keep prose a person wrote: change only what the work needs, and leave its other wording alone.
- Do not add compatibility aliases, shims, or fallbacks unless explicitly requested.
- A test matches an input error by its field path and owner reference, not by its wording; this
  holds for the core and every adapter alike.
- Commits carry the project identity, `obs.identity` of `se.yaml`: set it as the clone's `user.name`
  and `user.email`.

## Releases

obs keeps its own upgrade guide, [docs/upgrading.md](docs/upgrading.md), one section per breaking
release. The landing that makes a breaking change, the kind
[Release proof](spec/design_input/architecture.md#release-proof) calls major, adds its change with
its steps and its check to the section of the next major, `## obs <major>`.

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
docstring is its reference); its time budget is `obs.tests` of `se.yaml`, obs's one settings file.

A build with `--adapter obs-html` needs the component installed first: `uv run obs-components
install obs-html` ([Choosing](spec/design_input/components.md#choosing)).
