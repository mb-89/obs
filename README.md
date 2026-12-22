# obs

```sh
git clone https://github.com/<owner>/<repository> obs && cd obs && ./RUNME.cmd components install obs-html && ./RUNME.cmd --source spec/manifest.md --adapter obs-html --destination out.html --execute-commands
```

That line gets obs, installs what the machine lacks and builds obs's own specification into
`out.html`; it exits non-zero when anything is broken. The [full documentation](spec/manifest.md)
starts at its [Overview](spec/overview.md); `<owner>/<repository>` is where you got obs from.

## What it is

obs makes Obsidian-compatible Markdown the single point of truth for a document: you write and
link notes in Obsidian, and obs renders the vault to HTML and other formats. It is for people who
keep a specification, a manual or a report as a vault and want a published, portable artifact from
it without copying text into another tool. The core resolves the vault into one checked JSON
Document, so every output format is a small adapter installed beside it, never a fork of the core.

## Links

- [Getting it running](spec/design_input/cli.md#getting-it-running): installing, RUNME and the
  one-call build.
- [CLI](spec/design_input/cli.md): live executable help.
- [Input model](spec/design_input/input-model.md): authored source contracts.
- [Components](spec/design_input/components.md): finding and installing adapters and styles.
- [Repository layout](spec/design_input/architecture.md#repository-layout): the core and its
  adapters' repositories.
- [Agent guide](AGENTS.md) and the [testing policy](spec/design_input/quality.md): developing obs.
- [License](LICENSE): MIT.
