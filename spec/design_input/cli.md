# CLI

The executable help is the CLI reference. Option semantics, examples, prerequisites,
diagnostics and operation restrictions belong to its parser, not this note.

````cmd
uv run obs-document --help
````

This command fence derives the reference from the running CLI. See [[input-model]] for source
semantics and the core's configuration schema, `src/obs/config.schema.json`, for its defaults. An
adapter's own command line is part of that adapter's specification.

## One-call build

One `obs-document` call builds an artifact from a vault:

```sh
uv run obs-document --source spec/manifest.md --adapter obs-html --destination <scratch>/spec.html --execute-commands
```

`--source` names the manifest note or the vault folder that holds it. A folder resolves to its
note named by `input.manifestFilename` of the vault's project configuration
([[architecture#Project configuration]]), else of the core's configuration (`--config`), or by that
key's default in `src/obs/config.schema.json` without either, the interim adapter's `manifest.md`.

The filename is a setting rather than a fixed name because a vault keeps its manifest under the name
its author chose, and `--config` already checks a given note against it.

A folder without that
note fails the call before the build, naming the folder, the filename, the setting and the remedy.

A `--destination` inside the vault, the folder of the manifest note, fails the call before the
build, naming `--destination`, the vault and the remedy, and writes nothing, as the interim adapter
refused its output there: an artifact written into its vault becomes a file of the vault it is
built from, which the next build's `--embed-source` would archive.

Both paths are compared resolved, so a symlink that leads into the vault counts as inside it, and the vault folder itself
counts as inside. With [[cli#Several documents per call|several documents]], each `--destination`
is checked against the vault of its own `--source`.

The core tells the adapter where the vault lies from the destination's folder, as `--vault-link`,
by the rule of the [[architecture#Adapter call|adapter call]].

The call has no default source or destination: a build names its `--source` and its `--destination`.

The interim adapter built this repository's spec into a fixed file below `data/data_output` when
given neither; a default in the core would hard-code one repository's layout and one adapter's output
type into a core that serves any vault and any adapter. A project that wants a fixed build keeps
it as a command, as the [[cli#One-call build|example above]] does.

The capability reference is the core's own fact, so the core ships it as package data: every
build of the package, editable ones included, writes `src/obs/capability-reference.json` from
`spec/capabilities` (`hatch_build.py`), and `--capability-reference` names another reference only
where one is wanted.

The build writes the reference as the core writes every output, atomically and only where it
changed, because builds run while tests read it: a reader never finds a partial reference, and a
build whose reference is current leaves it untouched.

The file is generated beside the package that ships it rather than in
`data/data_output`, because an editable install reads package data from the package folder; it is
ignored like every generated file. uv builds the package again when a capability note changes, and
a test fails when the shipped reference is stale against the notes.

The Document is an intermediate file most builds never keep: with `--source` and `--adapter` it
goes to a temporary file the call removes, and `--document` names a file that keeps it. The call
validates the Document once, as it builds it, and a call that reads `--document` validates it
once, as it reads it; nothing validates it again before it is written or handed to the adapter.

`--adapter NAME` names an installed component of kind adapter ([[components#Naming a component]]), which
the build finds in the machine's component folder; nothing in the current folder names it, so the
call runs from any folder, through RUNME or `uv run --project`. A fresh clone builds with
`obs-html` once `obs-components install obs-html` installed it.

A build through the core authorizes command fences once, on the core: `--execute-commands` makes
the core run the vault's command fences from the vault root and put
their captured output into the Document; without it, a command fence fails the build naming its
note and the flag ([[capabilities/command-fences#Authorization]]).

The adapter's warnings reach the person, whichever command they ran: on success, `obs-document`
writes each line the adapter wrote to stderr ([[architecture#Adapter call|adapter call]]) to its
own stderr, prefixed with the adapter's registered name, so a line reads
`<adapter>: Warning: spec/chapter.md: <field path>: <what is wrong>. <remedy>.`.

The name says
which program speaks, and the note path below the vault root says where.

The name leads, rather
than following the adapter's own `Warning:`, so the line stays the adapter's line unchanged. On a
failure the adapter's stderr is the detail of the one failure message, as before, and is not
written twice. The adapter's stdout is not shown.

`--serve` serves the artifact after the build, without the core naming any adapter: it runs the
`serve` command the adapter declares in its `adapter.json` with the artifact's path, then `--wait`
and `--timeout S` where the call has them, and exits with that command's exit code.

The server's output reaches the person as it comes, since it says where to open the artifact and,
with `--wait`, returns the reader's answers.

An adapter that declares no `serve` command fails the call before the build, naming its manifest;
so do `--wait` without `--serve`, `--timeout` without `--wait` and `--serve` with several
`--source`. The adapter's own documentation owns what its server does.

### Setup

The section `runme:` of `se.yaml` at the repository root declares, once, what obs needs on a machine
with only its package manager, Git, uv and npm, and obs's command line. The head of `RUNME.cmd` owns
its format.

npm is there because the core's first build fetches its diagram renderers with it. No browser is
declared: a diagram or a PDF uses an installed Chrome, Edge or Chromium, and a build without one
names the command that installs Playwright's.

`RUNME.cmd` is the generic start file, the same in every tool; a new version of it is a new copy, and
the file names its source. It installs what the section declares and the machine lacks, then hands
every argument to `uv run obs-document` in the caller's folder: `--help` prints obs-document's help.

Only after the first word `--runme` the next word is RUNME's own: `setup` installs without a start,
obs's Python packages too, so the start after it needs no network; `update` takes the newest obs.

### Getting it running

Install Git with the package manager:

- Windows: `winget install --id Git.Git -e --source winget`
- Debian and Ubuntu: `sudo apt-get install -y git`
- Fedora: `sudo dnf install -y git`
- macOS: `brew install git`

Clone `https://github.com/<owner>/<repository>`, then run RUNME in the clone. It installs what
`se.yaml` declares and the machine lacks, then hands every argument to
`obs-document`, so this prints obs-document's help:

```sh
./RUNME.cmd --help
```

On Windows:

```powershell
.\RUNME.cmd --help
```

The README's one command runs these steps on one line, from the clone through RUNME to the
specification built as [[cli#One-call build]] says; CI runs it on a fresh runner.

## Authoring skill

One command writes an authoring skill: a folder in the Agent Skills format that teaches an agent
the Markdown this core reads, so an agent can be handed obs's dialect in one place instead of
fetching the spec. Nothing loads it: no package ships it, no other command reads it, and wiring it
to an agent host is a later step.

```sh
uv run python -m obs.authoring_skill
```

It writes `data/data_output/skills/obs-authoring/`, an ignored output like every generated file;
`--destination` names another folder, whose name the skill's `name` must equal. `--notes` names
other capability notes than `spec/capabilities`.

The folder is a second view of the capability notes, generated from the same data as the capability
reference ([[cli#One-call build]]):

- `SKILL.md` carries the skill's `name`, `obs-authoring`, and a `description` that says when to use
  it, then lists each capability of the reference with its summary and authoring line, linked to
  its section of the reference file.
- `references/capabilities.md` has one section per capability: its summary, its authoring line,
  the capabilities it builds on, and its tested examples, each `markdown` fence of its note and each
  companion file a fence names, the examples `test/test_capability_examples.py` builds as input.

The generator, `src/obs/authoring_skill.py`, is pure in its core: `skill_files` takes the
capability reference and each capability's examples and returns the folder's files as texts, so
the layout and wording can change in one place. `build_skill` reads the notes and `main` writes
the files, as the core writes every output.

The folder is never kept by hand, so it always holds what the notes say. `test/test_capabilities.py`
writes it into a temporary folder and checks that every capability has its section with its
authoring line and tested examples.

The same test holds the folder to the format's rules: the name, a description under 1,024
characters, a body under 500 lines, reference files one level deep and links only into the folder.

## Answers

`--answers <file>` builds the Document with a reader's answers in it, the answers file a served
artifact's reader sent (`--serve --wait` prints it, and the adapter's server writes it beside the
artifact). [[input-model#Answers]] owns its fields and what each answer does to its chapter:

```sh
uv run obs-document --source deck/manifest.md --adapter obs-html --destination deck.html --serve --wait
uv run obs-document --source deck/manifest.md --adapter obs-html --destination record.html --answers answers.json
```

The second artifact is the decision record. `--answers` is used only with `--source`, and an
answers file the core refuses fails the build before the adapter runs, naming the file and the
field path.

## Several documents per call

One `obs-document` call builds several artifacts: each `--source` pairs, in argument order, with
the `--destination` that follows it, and `--adapter` builds each of them:

```sh
uv run obs-document --adapter obs-html --source a/manifest.md --destination a.html --source b/manifest.md --destination b.html
```

The call builds the documents one after the other, in argument order. Every other option
(`--execute-commands`, `--embed-source`, `--config`, `--adapter-option`) applies to each of them,
and each Document goes to a temporary file, so `--document` names none. A failure stops the call
and names the source it failed on; artifacts built before it stay written.

Each adapter warning names its document the same way, `--source <manifest>: <adapter>: Warning: …`, since two manifests
in one folder share a vault root.

Repeated pairs were chosen over a job file, as the interim CLI chose them: callers already
assemble argument arrays, and a job file would be a second input format with its own schema and
path rules.

The call pays the core's start once, and the adapter once per document: the
[[architecture#Adapter call|adapter call]] hands an adapter one Document and one destination, and
a call that hands it several would change that contract for every adapter.

## Adapter options

`--adapter-option NAME=VALUE`, repeatable, passes an option to the adapter without the core naming
any adapter: the adapter declares each option it takes in the `options` of its `adapter.json`
(`src/obs/adapter.schema.json`), and the core hands it over as declared.

An option the adapter does
not declare fails the call before the build, naming the adapter's manifest, the option and the
declared ones.

A boolean option is `--NAME` on the adapter's command line
when its value is `true` and left out when it is `false`.

An option is given once unless its declaration sets `repeats` to `true`. A second value for a
single-valued option fails the call before the build, naming the option and both values as given,
so a call never keeps one value silently.

What the core's own options put into
the Document, such as the vault's sources with `--embed-source`, reaches every adapter through the
Document and is no adapter option.

A vault-file option names one file of the vault the call builds: `NAME=ID=PATH`, ID in lowercase
letters, digits and hyphens, PATH relative to the manifest's folder. The core passes
`--NAME ID=FILE`, FILE the resolved file. A PATH that names no regular file inside the vault (a
link, a folder, a missing file, one outside the vault) fails before the build, naming the option.

Each `--source` resolves PATH inside its own vault. A call without `--source` has no vault, so a
vault-file option fails there. The build record names the file by its vault-relative path, and the
source archive holds it even in a hidden folder, so a rebuild from the archive names the same file
([[architecture#Vault files an option names]]).

## Language server

`obs-lsp` serves the Language Server Protocol over stdio, so an editor shows obs's findings while
the writer types, not only when a build prints them (obs#922, 29 Nov 2026: a style rule warns, and
its finding is cleaned up later):

```sh
uv run obs-lsp
```

On a note's open and on each change, it parses the note's vault with obs's own parse, the open
notes' unsaved texts standing in for their files, and publishes each warning that names an open
note as a warning diagnostic on that note's line. obs's parse is the one place a rule lives: the
server copies none, so a new lint reaches the editor with no change to the server.

- **Vault**: it parses the nearest folder above the note that holds its manifest note, as
  `--source` resolves a folder ([[#One-call build]]). A note outside every vault, or one the
  document does not include, gets no diagnostics.
- **Diagnostic**: its message is the finding without its note and line, so it ends with the remedy;
  a finding whose problem names its rule, `(<rule>).`, carries that rule as the diagnostic's code.
- **Refusal**: where the parse refuses the vault, its one input error is an error diagnostic on the
  note it names, else on the changed note, and the warnings wait for a vault the parse accepts.
- **Commands**: the server never runs a cmd fence or a producer; each rendering cmd fence's output
  reads as empty.

The server never writes a file. A changed note's diagnostics arrive within a second: the server
answers each change with one parse and publishes its diagnostics before it reads the next message,
and obs's own spec, the largest vault obs builds, parses in under a second. Its test proves that
order, as [[quality#Testing boundaries]] says of a promise in time.

The editor side, which command an editor starts for a Markdown note, is the host's: SE's multi-host
build wires it for each host it supports.
