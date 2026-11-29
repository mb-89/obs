import importlib.util
import itertools
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import bounds
import doors
import network_guard
import spec_build
import suite
import tiers


network_guard.install()

# pytester runs a planted suite in-process (quality.md, Testing boundaries).
pytest_plugins = ["pytester"]


def pytest_addoption(parser, pluginmanager):
    """se's spawn guard judges every test of a run that has se's scripts on its Python path: it fails a
    test that starts a process outside a door's contract or a script's one entry-point test
    (quality.md, Testing boundaries)."""
    if importlib.util.find_spec("spawn_guard") is not None:
        import spawn_guard

        spawn_guard.register(pluginmanager)


_MACHINE_FOLDERS = itertools.count()


@pytest.fixture(autouse=True)
def machine_component_folder(monkeypatch, tmp_path_factory):
    """Each test's own machine folder (OBS_LOCAL_FOLDER, spec/design_input/components.md), created only
    where a test installs a component, so no test reads or changes the build machine's components."""
    monkeypatch.setenv("OBS_LOCAL_FOLDER", str(tmp_path_factory.getbasetemp() / "obs-local" / str(next(_MACHINE_FOLDERS))))


def pytest_sessionstart(session):
    """In a run of the complete suite the controller starts the run's shared build of obs's spec
    before its workers collect (test/spec_build.py, start). A focused run installs the suite's Node
    test packages where they are missing or stale; the JUnit report, where the run writes one,
    names the part's worker count."""
    spec_build.start(session.config)
    suite.set_up_focused_run(session.config)
    suite.record_workers(session.config)


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    tiers.modify_items(config, items)
    bounds.mark(items)
    group_by_module(items)
    door_contracts(items)
    suite.keep_shard(config, items, bounds)
    suite.heaviest_first(suite.ROOT, items, bounds)


def group_by_module(items) -> None:
    """Keep a module's tests on one xdist worker (`--dist loadgroup`), so its module fixtures are
    built once per run; a test with its own ``xdist_group`` mark runs where that group runs."""
    for item in items:
        if not item.get_closest_marker("xdist_group"):
            item.add_marker(pytest.mark.xdist_group(item.nodeid.split("::")[0]))


def door_contracts(items) -> None:
    """A door's contract test, marked ``pytest.mark.door("<name>")``, is the spawn guard's contract of
    that door (``spawns("contract: <name>")``): the one mark names the door for both."""
    for item in items:
        for name in {name for mark in item.iter_markers("door") for name in mark.args}:
            item.add_marker(pytest.mark.spawns(f"contract: {name}"))


@pytest.fixture(scope="session")
def diagram_session() -> None:
    """The worker's diagram session (src/obs/diagram.py), started once for the run by one drawing:
    a session fixture's setup is no test's, as the spawn guard counts it."""
    from obs import diagram

    diagram.render("mermaid", "graph LR\n  drawn --> once\n")


@pytest.fixture(autouse=True)
def draw_in_one_session(request) -> None:
    """Every test of DIAGRAM_GROUP starts from the worker's one diagram session (diagram_session), so
    no test of it starts the browser itself."""
    if suite.xdist_group(request.node) == DIAGRAM_GROUP:
        request.getfixturevalue("diagram_session")


@pytest.fixture(scope="session")
def tracked_files() -> list[str]:
    """The files git tracks in obs's checkout, each relative to its root: read once for the run."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=suite.ROOT, capture_output=True, text=True, check=True)
    return [path for path in listed.stdout.split("\0") if path]


# The xdist group of every core test that draws a diagram (test/test_diagram_figures.py says why).
DIAGRAM_GROUP = "test/test_diagram_figures.py"
# Whether the test process's diagram session ran before the test started.
_DIAGRAMS_BEFORE = pytest.StashKey[bool]()


def diagram_session_running() -> bool:
    """Whether this process's diagram session runs: src/obs/diagram.py's thread "obs-diagrams"."""
    return any(thread.name == "obs-diagrams" for thread in threading.enumerate())


def diagram_guard(item, report, before: bool, after: bool) -> None:
    """Fail, at its teardown, a test outside DIAGRAM_GROUP that started the diagram session
    (``before`` it ran, none; ``after``, one), naming the test, its group and the remedy."""
    if report.when != "teardown" or not report.passed or before or not after:
        return
    group = suite.xdist_group(item)
    if group == DIAGRAM_GROUP:
        return
    report.outcome = "failed"
    report.longrepr = (
        f"test/conftest.py: {item.nodeid} drew a diagram in its xdist group {group}, which started a "
        "browser session for diagrams in its worker. Remedy: mark it, or its module, "
        f'pytest.mark.xdist_group("{DIAGRAM_GROUP}") (DIAGRAM_GROUP), so one worker draws every diagram '
        "(test/test_diagram_figures.py).")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    item.stash[_DIAGRAMS_BEFORE] = diagram_session_running()
    with network_guard.running(item.nodeid), bounds.running(item, os.environ.get(spec_build.RUN_FOLDER)):
        return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    network_guard.fail(report)
    if report.when == "teardown":
        diagram_guard(item, report, item.stash.get(_DIAGRAMS_BEFORE, True), diagram_session_running())
    bounds.explain(item, report)
    tiers.make_report(item, report)
    return report


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    tiers.terminal_summary(terminalreporter, config)


def pytest_sessionfinish(session, exitstatus):
    tiers.worker_finish(session.config)
    spec_build.finish()


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error):
    tiers.node_down(node.config, node)


@pytest.fixture(autouse=True)
def fakes(request, monkeypatch) -> SimpleNamespace:
    """Each door that starts a process replaced by its fake of test/doors.py (quality.md, Testing
    boundaries); a test marked ``pytest.mark.door("<name>")``, the door's contract test, keeps that real one."""
    from obs import components

    real = {name for mark in request.node.iter_markers("door") for name in mark.args}
    unknown = real - set(doors.NAMES)
    assert not unknown, f"pytest.mark.door names no door of test/doors.py: {sorted(unknown)}; doors: {doors.NAMES}"
    from obs import commands, document, sources

    fake = SimpleNamespace(component_git=doors.ComponentGit(), source_git=doors.SourceGit(),
                           adapter=doors.AdapterProcess(), shell=doors.Shell(), part=doors.Part())
    if "component-git" not in real:
        monkeypatch.setattr(components, "GIT", fake.component_git)
        monkeypatch.setattr(components, "LISTINGS", {"example.test": fake.component_git.listing})
    for name, module, attribute, door in (("source-git", sources, "run_git", fake.source_git),
                                          ("adapter", document, "run_adapter", fake.adapter),
                                          ("shell", commands, "run_shell", fake.shell),
                                          ("part", suite, "start_part", fake.part)):
        if name not in real:
            monkeypatch.setattr(module, attribute, door)
    return fake


@pytest.fixture(autouse=True)
def pauses(monkeypatch) -> list[float]:
    """The output writer's pause between two attempts (obs.output.pause) replaced by one that only
    yields the thread and counts itself, so no test waits for time to pass (quality.md, Testing
    boundaries); a test reads how often it paused."""
    import time

    from obs import output

    taken: list[float] = []

    def yield_thread() -> None:
        taken.append(output.PAUSE_SECONDS)
        time.sleep(0)  # A yield to the holder's thread, not a timed wait.

    monkeypatch.setattr(output, "pause", yield_thread)
    return taken


class UnreachableNetwork(OSError):
    """The default fake's refusal: no test reaches the network."""


@pytest.fixture(autouse=True)
def remote_images(monkeypatch):
    """Replace the core's one network read; a test maps a URL to (bytes, media type) to fetch it.

    An unmapped URL fails as an unreachable host does, so no test reaches the network.
    """
    from obs import vault

    served: dict[str, tuple[bytes, str | None]] = {}
    fetched: list[str] = []

    def fetch(url: str) -> tuple[bytes, str | None]:
        fetched.append(url)
        if url not in served:
            raise UnreachableNetwork(f"no network in tests for {url}")
        return served[url]

    monkeypatch.setattr(vault, "fetch_remote", fetch)
    return served, fetched


@pytest.fixture(autouse=True)
def suite_environment(monkeypatch):
    """No test inherits a variable of the suite's own (test/suite.py, VARIABLE_PREFIX), such as the
    shard its run was dealt: a test of the suite would take that path, and suite.main's end would
    remove it from the worker's environment. Nor does it inherit the run's reports' folder
    (suite.REPORTS_VARIABLE): the cap tests' fake parts are named as the real ones, and a capped
    part writes its report, so one would replace the run's own `core.xml`.
    A test that needs one sets it."""
    for name in [name for name in os.environ if name.startswith(suite.VARIABLE_PREFIX)]:
        monkeypatch.delenv(name)
    monkeypatch.delenv(suite.REPORTS_VARIABLE, raising=False)


@pytest.fixture
def stand_in_part(monkeypatch) -> Path:
    """A second part of test/suite.py beside the core, with a Node test package: the suite's
    mechanics for several parts, now that the core is its one part; its folder, which need not exist."""
    part = suite.ROOT / "adapters" / "stand-in"
    monkeypatch.setattr(suite, "PARTS", [suite.ROOT, part])
    monkeypatch.setattr(suite, "NODE_PACKAGES", [part / "test" / "browser"])
    return part


SPEC_MANIFEST = Path(__file__).parents[1] / "spec" / "manifest.md"


@pytest.fixture
def spec_vault(tmp_path) -> Path:
    """A copy of the spec vault, without its generated design_output; its manifest is
    `<copy>/manifest.md`. A test that reads the spec reads this copy, so it never depends on an
    earlier build."""
    vault = tmp_path / "spec"
    shutil.copytree(SPEC_MANIFEST.parent, vault, ignore=shutil.ignore_patterns("design_output"))
    return vault


@pytest.fixture(scope="session")
def spec_document_file(tmp_path_factory) -> Path:
    """obs's spec as the core's Document JSON: the run's one shared build (test/spec_build.py)."""
    return spec_build.built(spec_build.base(tmp_path_factory), "document") / spec_build.DOCUMENT


@pytest.fixture
def spec_document(spec_document_file: Path) -> dict:
    """obs's spec as the core's Document, built once per run; each test gets its own copy."""
    return json.loads(spec_document_file.read_text(encoding="utf-8"))
