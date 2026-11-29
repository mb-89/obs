# Quality

The system favors local reasoning and local changes. A feature owner should be able to
change one cohesive module while generic infrastructure discovers and integrates the
result.

## Glossary

This glossary owns the project's vocabulary; other notes link here instead of redefining a
term (user, 5 Nov 2026).

- **Document**: the core's versioned JSON intermediate representation of one manifest. Its
  shape is owned by [[architecture#Document-adapter contract|the Document-adapter contract]].
- **artifact**: what an adapter puts out from a Document, such as a web page and
  the PDF printed from it.
- **note**: one Markdown file in a vault, with optional frontmatter, addressed by wikilinks.
- **file**: any file on disk, whatever its role: a note, an attachment, a configuration or
  schema file, or generated output.
- **vault**: the folder of notes and attachments that a build reads. Links and assets
  resolve within it, and nothing is written back into it.

## Knowledge ownership

SPOT, single point of truth, everywhere: code, configuration, design, process and agent
definitions alike. Keeping the same fact in two places is an anti-pattern (user, 4 Nov 2026).

- State a fact or contract only in the file that owns and controls it.
- Specs and documentation refer to the owning design or test, never to issue numbers.
- When another document or agent needs that fact, refer to its owner with a link, embed,
  schema reference, generated output, or other derived view instead of paraphrasing it.
- Do not narrate implementation behavior in prose that cannot enforce that behavior.
- User-facing reference material should be generated from the implementation owner when
  practical; CLI documentation, for example, embeds live `--help` output.
- Agent responses identify the owner when discussing facts outside the current task's
  ownership boundary.
- Generated and collected views are disposable. Owners remain the single source of truth.
- A note with only frontmatter is valid. Never repeat frontmatter fields as body prose merely
  to make links or table details readable; render the owning metadata correctly instead.
  Bodies contain only additional discussion, not a second transcription of the row.
- Generated-artifact data ownership is defined by [[architecture]]; views must consume that
  owner rather than serializing parallel copies.
- Each runtime has one selection resolver, and every count, distinct value and drill-down
  reads a note's property through it, never through a lookup of its own, so all of them follow
  [[capabilities/bases#Comparisons]].

  The core's is `obs.selection.note_value` (with the
  note's marks for a query condition, `obs.selection.conditions_select`); the browser's is
  `obsQuery.propertyTexts`, which the adapter's specification that ships it owns.

## Change locality

- Every behavior or extension has one clear owning file or narrowly scoped package.
- Generic consumers discover implementations through conventions and small contracts;
  they do not maintain parallel lists, switch statements, or duplicated metadata.
- A local extension carries the information required by its generic contract. Shared
  infrastructure infers integration from it.
- Shared styling uses semantic primitives in the central stylesheet. Extensions compose
  those primitives instead of adding local color or layout values.
- Reuse existing UI primitives for equivalent content, including untitled information cards;
  do not introduce a parallel implementation merely because a heading is absent.
- Tests verify public contracts and discovery behavior so extensions inherit coverage
  from generic tests.
- Find the owning local module before editing, and change the owner rather than synchronizing
  several derived representations.
- Treat a reported instance as evidence of an error class. Fix its shared cause at the owning
  mechanism, with regression coverage for representative variants; do not special-case the
  shown artifact, record, heading or screenshot.
- When a change appears to require edits across many files, first improve the ownership
  boundary or derive repeated data from one source of truth.
- Keep generated output derived; never hand-edit it.

## Testing boundaries

- Treat filesystem access, subprocesses, clocks, browser printing/storage, and network assets as
  explicit adapters ("doors"). Exercise each adapter's real functionality once at its boundary;
  test callers against controlled fakes rather than repeating external work in every test.
- A test starts no process. Each door that starts one is a named function or object its module
  owns, and `test/doors.py` holds its fake, which `test/conftest.py` puts in its place for every
  test.

  The doors are Git for the component command (`components.GIT`) and for the source archive
  (`sources.run_git`), an adapter's process (`document.run_adapter`), a command fence's shell
  (`commands.run_shell`) and a part of the complete suite (`test/suite.py`'s `start_part`).

  The real door runs only in its contract tests, marked `pytest.mark.door("<name>")`, which also
  show that the fake answers as the real door does. A fake asked for what it does not know fails
  the test naming that mark. An adapter in another language than the test's Python runs only
  there.

  An entry point is called in-process through its `main(argv)`, with one test per entry point
  that starts it as a real process, marked `pytest.mark.spawns("entry: <script>")`.

  An import that must not load a module is imported afresh in the test's own process
  (`test/fresh_imports.py`). A pytest run with its own options, or a timeout that stops its
  test, runs in-process through pytester. The repository's tracked files are listed through Git
  once per run (`tracked_files`).

  The run's shared doors, the spec built once per run (`test/spec_build.py`) and the diagram
  door's browser session, start their processes once per run or worker, not per test: the
  browser session from a session fixture (`diagram_session`) that every test of the diagram
  group uses.

  se's spawn guard holds this rule in a run that has se's scripts on its Python path:
  `test/conftest.py` registers it, and it fails a test that starts a process outside a door's
  contract or an entry point's test.

  A `door` mark is the guard's `contract: <name>`, so one mark names the door for both. The guard
  runs at its level `error`, with no baseline. obs keeps no copy of it, and CI, which runs no se,
  runs the suite without it.

  No test waits for time to pass: a fake reaches a cap or a timeout at once, and a real
  process is waited on for what it says or for its end. The one exception is the test whose
  subject is a test's timeout (`test/test_bounds.py`), which waits a tenth of a second for it.

  The output writer's pause between two attempts where Windows refuses a file another handle
  holds ([[architecture#Safety boundaries]]) is `obs.output.pause`, a clock door:
  `test/conftest.py` replaces it for every test by one that only yields the thread.
- Keep transformations and query evaluation pure where practical. Inject inputs/results at
  the boundary, not arbitrary internal implementation details.
- Reuse small, intention-revealing fixtures. Keep one end-to-end smoke path alongside focused
  tests of failure, cancellation, timeout, and retry behavior.
- Assert observable results and explicit expected outcomes, not source-code substrings or
  agreement between two implementations that might share the same bug.
- An expected value that a fixture, note or configuration owns (a register's row count, a
  palette colour) is read from that owner, not copied into the test as a literal.
- DOM tests use a controlled browser adapter for deterministic interactions. Native browser
  printing and layout remain separate integration checks; a mocked print call does not verify
  a PDF's visual output.
- A test of a promise in time ("within a second") proves it by the order of what happens
  wherever the machine's speed is not its own: in the complete suite and on CI, it checks
  that what is promised first comes first, never a wall-clock budget scaled by a load it
  estimates.

  It judges the clock only where it runs alone on the machine the promise names. An
  adapter's specification that promises a startup time owns how its test proves that order.

  On CI, such a promise's clock is judged in a job of its own outside the suite's shards, by
  the median of five runs alone, warn-only until five main runs in a row hold it; the
  adapter's specification that makes the promise names that job.
- Write a focused regression test before implementing a feature. Select tests by owning module
  or feature with pytest paths and `-k`; do not run unrelated integration scenarios on each edit.
  Reserve the full test suite for a requested commit.
- Give browser features independently selectable tests and small fixtures. Share expensive
  adapter startup within a selected module; do not require the end-to-end scenario to test a
  local interaction. Prefer extracting pure transformations only when they have a cohesive owner.
- The complete suite (`test/suite.py`) runs its parts side by side and each part's tests in
  parallel worker processes, one per CPU it may use (its CPU affinity; pytest-xdist). A part
  with browser tests runs more workers than those CPUs, as its tests wait on their pages' frames
  much of their time, which the further workers fill.

  Each part's worker groups start heaviest first, weighed by their test time in the part's last
  run the suite recorded; without a record they keep their order.

  The core's tests that draw a diagram share one group, so one worker starts the diagram door's
  browser session for all of them; a test outside it that starts that session fails, naming the
  group to join.

  A module's tests share a worker, so its module fixtures are built
  once per run; each worker starts one browser and leases every test a page from its pool, made
  blank between tests as a fresh context shows it. The adapter's browsers keep their frame rate
  capped: uncapped, every frame wait draws as fast as the CPU allows, which the parallel suite
  pays for in every other test.
- The adapter's browser tests run on Playwright's `chromium-headless-shell`, which costs about half
  the CPU of full Chromium per page. The checks whose behaviour can differ in the shell run on
  full Chromium, the browser the PDF path finds, as a small named set: print and PDF export, the
  viewer fixture's sandboxed frame and the startup marks.

  A test states its engine by the fixture
  it takes; the adapter's `test/structure/test_quality.py` names the set and refuses a
  full-Chromium test outside it, and its `test/conftest.py` fails, with the remedy, where the shell
  is not installed.

  The suite's setup (`test/suite.py`) names the shell and installs it with Playwright where
  Playwright's browsers folder holds none; CI runs that setup and installs nothing itself.
- A browser test opens what shared fixtures give it: a leased page, and an artifact built once (by
  a fixture through `built_once`, or by the adapter's `test/artifacts.py`); several read-only
  checks of one artifact share one page load. It neither builds an artifact nor starts
  Playwright or a browser itself.

  It adds no init script, since in the preview's srcdoc frames
  one can run after the artifact's own scripts, and reads the artifact's timings from the
  artifact's own performance marks. The adapter's `test/structure/test_quality.py` refuses a
  test that does otherwise.
- A browser library an adapter embeds is a door, which the adapter's specification names
  with its fake. The adapter's tests build every artifact with each door's fake, which a page
  evaluates at almost no cost.

  The real libraries run only in the doors' contract suite and in the named tests whose subject
  is a library's rendered output or the real artifact's own cost. The adapter's
  `test/structure/test_quality.py` names that set and refuses a real-library build outside it.
- An input many tests read, such as a fixture artifact or the spec artifact, is built once per
  run by `built_once` in the part's `conftest.py` and shared by every worker; the tests only read
  it.
- obs's spec is built once per run of the complete suite and shared by the core and every
  adapter: `test/spec_build.py` builds its Document in a folder `test/suite.py` makes for the
  run, named by a hash of the build's inputs, and counts each build there; the suite fails where
  one was built twice.

  A process started in the run counts there too a build it makes in another folder, so a test
  that removed the run's folder from its process cannot hide a second build; a test that runs
  `test/suite.py`'s main leaves its process the run's folder it found.

  The core's controller starts that build as its session starts, before its workers collect.

  So is an adapter's specification that a producer fence of
  the spec builds: every build of the spec in the run, a test's copy of the vault too, is served
  that one build.

  A test that needs another build
  of the spec copies the vault and builds only that variant; the core's
  `test/structure/test_spec_builds.py` and the adapter's `test/structure/test_quality.py` refuse
  a test that builds the spec otherwise, except the named few, such as the adapter's archive
  rebuild, which rebuilds the spec from its own source archive.
- A committed fixture Document (an adapter's `test/fixtures/documents`) is rebuilt from its vault
  by the current core in every run of the complete suite; a refused vault or a stale Document
  fails, naming the vault and the core's message or the first differing JSON path.
- The adapter's browser tier tests every reader feature once, on its feature fixture: a small
  vault with a few chapters in which every feature of the feature registry appears, so the tier
  does not grow with the spec. A test fails where a registered feature is missing from it.

  The spec artifact serves only the checks that need the real spec: its startup budget, its
  content model, a printed spec chapter and its archive rebuild.
- No test can hang the suite. Each test of the core and of every adapter has its tier's timeout
  (pytest-timeout), a measured multiple of the tier's slowest test, which `test/bounds.py` owns
  with its measurement; a test past it fails, naming itself and its timeout.

  Bounds are measured, never typed: each complete-suite run records every passed test's time on
  its host, and a tier's slowest test is the slowest over that host's recent runs, or the
  committed measurement while the host has too few, which also caps it: a test past a multiple
  of the committed measurement fails the suite.

  A run that did not complete (a module failed to collect, pytest stopped with an error, or no
  test ran) records nothing, and the suite names it; a recorded run without a timed test counts
  for nothing.

  `test/bounds.py` (COMMITTED) names how and where the committed measurement is taken.

  The adapter's page pools launch their browsers with an explicit timeout, before the timeout
  of the first test that needs one starts, and draw a first page: a cold launch is no test's time.

  Where a pool's
  browser dies while a test holds one of its pages, that test fails, "browser crashed", naming
  the engine; where a test past its timeout held one, the pool ends that browser. Either way, the
  next test gets a fresh browser.

  A page that does not answer while it is released, a locked page among them, is not waited on:
  past a timeout the pool ends its browser, and the next lease gets a fresh one.

  `test/suite.py` caps the whole run: at its cap it interrupts each part still running, so the
  part ends its session and writes its JUnit report of the tests it finished, then stops what is
  left of it. It adds the tests the part was running to that report, as errors, and names the
  part, those tests and the tests that failed before them.

  CI runs the complete suite on runners whose speed differs: one commit's parts took 104.6 s on
  one run and 150.1 s on its re-run. So CI spreads the suite over shards, one job each
  (`test/suite.py --shard`).

  Each shard's job deals the tests to the shards itself, so every job reads the same input: a
  committed measurement of each group's time, and committed tier weights for a group it does not
  name, never what a host recorded. `test/suite.py` (SHARD_WEIGHTS) names how and where it is
  measured.

  The heaviest group goes first, onto the lightest shard, so the shards take about the same time
  and each test runs in exactly one. A host without a record starts its heaviest groups first by
  the same weights.

  CI does not fail a run past the suite's time limit. The hosts vary too much for that: the
  same commit's time differs by tens of seconds from one runner to the next, as above, so a
  slow runner would block a landing the suite itself does not deserve.

  obs declares this as `[tests] over_limit = "warn"` in `se.toml`, which se's
  Test budget section in its README owns: an overrun
  warns instead of failing. `test/suite.py` names the runner's CPUs and says in each job's log,
  as a warning annotation, when its run is past the limit.

  se's gate judges a local run past the limit by CI's suite time, which it reads from the
  `check` job's `se suite time` notice. The suite runs in the shard jobs, each through se's
  `suite-shard` action, which records the shard's time.

  `check` reports the slowest shard's time as that notice through se's `suite-time` action
  (se's Test budget, above): the complete suite's wall time on CI, whose shards run side by
  side.

  obs declares the shards `check` waits for as `[tests] shards` in `se.toml`, the number its
  `suite-time` step names. The target and the limit are then each shard's, and se's gate judges a
  run of the whole suite, such as a local one, against that many times each.

  `test/suite.py` judges its own run the same way: a whole run against that many times each,
  naming the scaled numbers as se's gate prints them, and a shard's run (`--shard`) against one
  shard's.

  Each package adds tests, so the suite creeps towards its limit. Its target, `[tests]
  target_seconds` in `se.toml`, stands 20 s under the limit: past it, se's gate warns, and
  `test/suite.py` says so too, locally and as a warning annotation in CI, naming the run's slowest
  tests, so the margin is won back before a slow host meets the limit.
- The adapter's chapter sweep (`test/chapter_sweep.py`) is the one browser check that does not
  lease the pool's pages. It opens every chapter of an artifact and scrolls it, a step where a
  page that locks its main thread is expected.

  So the sweeps run in a child process with its
  own headless shell, one per test process, kept from one sweep to the next, and each sweep has
  a hard timeout under the test's own: a locked page ends the child's process tree, the test names
  the chapter it was on, the next sweep starts a fresh child, and no other test's browser is
  touched.

  A sweep can also measure the page against itself: the child times how long each page took to
  open, and a step after it that takes a set multiple of that time ends the sweep the same way,
  naming the chapter.

  A busy host slows the opening and the steps alike, so the bound follows the host's load where a
  fixed number of seconds would not; the test that proves a locked page fails its sweep uses it,
  within its own timeout.

  Its test sweeps every committed fixture Document, at a desktop and a phone viewport, without
  and with reduced motion, in the complete suite.

  Each artifact at each viewport is a test of its
  own, so one test's time is one viewport's, within its tier's measured bound. The
  phone draws at device scale 1: the sweep looks for a page that stops answering and for console
  errors, not at what a person reads.
- No test reaches the network. Each part's `test/network_guard.py` fails a test that opens a
  connection to anything but loopback, naming the test, the host and the remedy; a subprocess a
  test starts reads remote data from a fake too, as the parity gate's `obs-document` does.
- Browser checks are batched: a sweep evaluates a whole layout in one page evaluation, a test
  reaches into a frame through its `Frame`, and a step waits for an event the artifact gives,
  never for a fixed time.
- The suite passes on Windows and Linux alike. Tests build paths with the platform's path
  API, run real producer commands through the test interpreter rather than shell builtins,
  and compare exact bytes the test itself wrote. A test that genuinely needs one platform
  (PowerShell, native pickers) is skipped elsewhere with a reason, never failed.
- Each test of the core and of every adapter has one tier, by the most expensive thing it does
  itself, in its own source and the fixtures it takes, the most expensive first:

  - external: it reads inputs from outside the repository (see below);
  - build: it builds a whole Document, artifact or package from inputs it does not make itself:
    obs's spec, the spec again from its source archive, every committed fixture vault, or a
    wheel it builds, installs and runs;
  - browser: it opens a page in Chromium;
  - dom: it runs the artifact's runtime in Node;
  - unit: anything else, in the test's own process or a child process it starts, on inputs it
    makes or a small fixture holds.

  The build tier holds the tests whose subject is such a build; a test that only reads a build many
  tests share (obs's spec built once per run, `test/spec_build.py`, or an artifact `built_once`
  gives) is in the tier of what it does with it.

  A tier's timeout is a multiple of its slowest test (`test/bounds.py`), so one test far slower
  than its tier's others loosens every one of them. The complete suite warns, naming each test
  whose time is past a multiple of its tier's typical time (`test/bounds.py`, outliers), the
  sign of a test in the wrong tier.

  Each part's pytest markers in `pyproject.toml` name the tiers and point here;
  `test/tiers.py` assigns the core's tests theirs from dependency evidence, and an explicit
  `@pytest.mark.<tier>` assigns any test its tier.
- Structure tests, which check what a spec note owns and where it points, live in
  `test/structure/test_<note>.py`, one file per note, so changes to different notes touch
  different test files.
- A bare `uv run pytest`, and so the complete suite, runs every tier except external, which
  needs inputs from outside the repository and runs only when selected with `-m external`.
- The browser tier needs `OBS_HTML_TEST_NATIVE_BROWSER`
  set to the absolute path of a Chromium or Chrome executable (for example `/usr/bin/chromium`
  or `C:\Program Files\Google\Chrome\Application\chrome.exe`). Playwright's own browser
  downloads are not used. Unset, its tests skip; set to a browser that cannot start, they
  fail with a message from `test/test_authored_artifact_browser.py` naming it.
- Unit, dom and browser tiers run without a paired checkout: representative data comes from
  small vendored fixtures under `test/fixtures`.
- Tests that call a paired application, or read hand-supplied data such as a snapshot named by
  an environment variable, are external.

### Test feedback time

Table detail expansion must not re-render the whole artifact or recompute all review items.
Profile a large real artifact in a native browser and measure expansion latency before and
after changes. Keep embedded assets and large payloads single-owned; measure artifact byte
composition before optimizing size, without dropping source material or weakening portability.

#mark/open_point/test_feedback_time

Measure test durations and separate fast module checks from expensive integration checks.
What feedback-time budgets should we enforce for each, and which setup or scenario costs
should be reduced first? Use measured timings rather than treating a passing test as waste.

## Diagnostics and review hygiene

- Review a coherent change before declaring it complete. Trace each changed public behavior
  through its owner, callers and focused tests; inspect real layout for visual requirements.
- Audit knowledge ownership during review: CLI usage belongs to executable help, configuration
  defaults and limits to configuration/schema, reference values to their manifest, source syntax
  to the input contract, and presentation requirements to the UI/table design owners.
  Consumers link to or derive from those owners, rather than maintaining copied explanations.
- Audit duplicated processing across languages. For each input, list every place that
  parses, validates, filters or flattens it, in Python, JavaScript, PowerShell or any other
  language; more than one place needs a stated reason. Then ask which code should not exist
  in the user's picture of the system, and check whether it does.

  Code reviews and retros answer both questions in a section of their own. Known cases to
  check against are the two Bases filter evaluators (`filter-evaluator-conformance`) and
  metadata flattened twice (`metadata-flatten-once`) in `spec/backlog/`.
- Distinguish normative design decisions from current implementation descriptions. Keep review
  findings in generated design output with evidence, impact, disposition and remaining questions;
  do not turn an implementation snapshot into a second authoritative specification.
- Put repeatable source checks in the existing CLI's `--check` path and regression tests,
  not disposable inspection scripts. Check mode never executes authored commands or writes
  generated output; unsupported syntax and broken references are errors, not silent omissions.
- A clean valid input must not produce system-generated warnings. Fix mechanical causes in
  code or trivial formatting, but never change content intent merely to silence a diagnostic.
  Surface genuine runtime failures explicitly; do not hide warnings or return success-shaped
  empty data after invalid input.
- Review the review itself: separate fixed defects, verified limitations, and judgment-dependent
  content decisions. Do not claim native browser/PDF verification from mocks or invent a
  migration when its source is unavailable.

This quality requirement applies across parsing, configuration, rendering, controls,
documentation, and future frontmatter behavior.

See [[architecture]] for current ownership boundaries; an adapter's specification owns its UI
intent.
