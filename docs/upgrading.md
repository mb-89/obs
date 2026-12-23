# obs: Upgrading

One section per breaking release, headed `## obs <major>`, each change with its steps and its
check. A minor whose consumers must act may add its own section (`obs 10.2`). The landing that makes a
breaking change adds it, as [AGENTS.md "Releases"](../AGENTS.md#releases) says.

Placeholders, used throughout:

- `<se>`: SE's root.
- `<obs>`: obs's placed clone, `uv run --no-project python <se>/scripts/se_modules.py path obs`.
- `<machine>`: obs's machine folder: `$OBS_LOCAL_FOLDER` where set, else `obs` in the user's
  configuration folder (`~/.config/obs` on Linux, `~/Library/Application Support/obs` on macOS,
  `%APPDATA%\obs` on Windows); installed components live in `<machine>/components/<name>/`.
- `<vault>`: the project's vault.

## obs 6

A project moves obs once:
`[components.obs] version = "^10.3"`, `uv run --no-project python <se>/scripts/se_modules.py update obs`, then
these sections in order. Check: `uv run --no-project python <se>/scripts/se_modules.py status obs` ends
`at pin`.

### Every Document records its components

- **Change:** a Document carries a required top-level `components` list, each entry's name, kind,
  version and commit.
- **Steps:** regenerate each Document the project commits as a recorded output, masking each
  entry's `version` and `commit`.
- **Check:** for each committed Document `<f>`, `python3 -c "import json,sys;sys.exit('components' not in json.load(open('<f>')))"`
  exits 0.

## obs 7

### `obs.style` names an installed style component

- **Change:** `obs.style: <name>` names a style component installed on the machine; the address
  form, a mapping `{url, ref, path}`, fails the build, and obs-html no longer fetches styles.
- **Steps:** for each style the project's notes address: make it a component repository with
  `style.css` at its root, release it, install it with
  `uv run --project <obs> obs-components install <name>`, and write `style: <name>` under the
  note's `obs:` front matter.
- **Check:** each `obs-document` build the project runs exits 0, and
  `test -f <machine>/components/<name>/style.css` for each `<name>` the notes declare.

## obs 8

### `key:: value` lines are block fields

- **Change:** a whole paragraph line `key:: value` is a block field, no longer text; one that
  attaches to no block fails the build (`attaches to no block`).
- **Steps:** list the lines with
  `grep -rnE '^[A-Za-z_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)*::( |$)' --include='*.md' <vault>`; put
  each that is prose in a code span, and move each that is a field right after its block.
- **Check:** each `obs-document` build exits 0 and prints no `attaches to no block`.

## obs 9

### Components are found by the topic `component` and `v` tags

- **Change:** `obs-components` finds component repositories by the topic `component` (was
  `obs-component`), names each by its repository's name, and reads releases from `v<x.y.z>` tags
  (was `obs-component/<kind>/<name>/v<version>`). The HTML adapter is `obs-html`.
- **Steps:** for each adapter or style the project publishes: name the repository as the
  component, set the topic `component`, tag each release `v<x.y.z>`, and reinstall it with
  `uv run --project <obs> obs-components install <name>`.
- **Check:** `uv run --project <obs> obs-components 2>&1 | grep -c 'not a component of obs'`
  prints `0`.

## obs 10

### The HTML adapter is the component `obs-html`

- **Change:** obs keeps no adapter in its tree: `--adapter html` and `obs-components install html`
  fail. The adapter is the component `obs-html`, and its specification moved with it.
- **Steps:** replace `--adapter html` by `--adapter obs-html` and `obs-components install html` by
  `obs-components install obs-html` in scripts, workflows and docs; rewrite `adapters/html/spec/`
  references to obs-html's `spec/`; install it on every machine and runner before its first build.
- **Check:** `git grep -nE -- '--adapter[ =]html\b|obs-components install html\b|adapters/html'`
  prints nothing, and `test -f <machine>/components/obs-html/adapter.json`.

## obs 10.2

### Installing a component installs what it requires

- **Change:** `obs-components install <name>` also installs the components `<name>` requires;
  `update` on a newest component installs none. obs-html 0.5 needs it.
- **Steps:** install with `install`, never `update`:
  `uv run --project <obs> obs-components install obs-html`.
- **Check:** `uv run --project <obs> python -c "from obs.components import requirements"` exits 0.

## obs 10.3

### The listing reads each remote's host

- **Change:** the component listing searches each remote's host the same way; a host other than
  the public one takes its own login.
- **Steps:** on a machine whose obs clone has a remote on such a host, sign that host's login in
  (`gh auth login --hostname <host>`).
- **Check:** `uv run --project <obs> obs-components 2>&1 | grep -c 'cannot list owner'` prints `0`.

## obs 10.7

### A Mermaid drawing no longer depends on the build machine's fonts

- **Change:** the core measures a Mermaid diagram in Arimo, a font it ships, and its SVG names that
  font: the same text gives the same SVG on every host. Its size differs from an earlier obs's.
- **Steps:** regenerate each Document or page with a Mermaid diagram the project commits as a
  recorded output, once, on any host.
- **Check:** `git grep -lE 'trebuchet ms.{0,3},verdana' -- '*.json' '*.html'` prints nothing.

### RUNME is one file, `RUNME.cmd`

- **Change:** `RUNME.sh`, `RUNME.ps1`, `RUNME.conf` and `se.toml` are gone. `RUNME.cmd` starts obs on
  every platform, and `se.yaml` is obs's one settings file.
- **Steps:** replace `RUNME.sh` and `powershell -ExecutionPolicy Bypass -File RUNME.ps1` of obs by
  `RUNME.cmd` in scripts, workflows and docs; a program starts it as `sh RUNME.cmd`.
- **Check:** `git grep -nE 'obs/RUNME\.(sh|ps1)'` prints nothing.

### A host below `ghe.com` takes the login gh uses there

- **Change:** for a remote on a host below `ghe.com` the component listing reads `GH_TOKEN` or
  `GITHUB_TOKEN`, as gh does, no longer `GH_ENTERPRISE_TOKEN`; a GitHub Enterprise Server is listed
  now, with `GH_ENTERPRISE_TOKEN`.
- **Steps:** where a runner sets `GH_ENTERPRISE_TOKEN` for such a host, set `GH_TOKEN`; a login by
  `gh auth login` needs no change.
- **Check:** `uv run --project <obs> obs-components 2>&1 | grep -c 'cannot list owner'` prints `0`.
