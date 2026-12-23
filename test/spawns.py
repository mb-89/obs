"""The spawn guard: it fails a test that starts a process outside a door's contract or an entry point's test.

Reader: whoever writes a test, or changes which tests may start a process. quality.md, Testing boundaries,
owns the rule.

It counts what Python itself reports (its audit events) from any thread of the test process: a start through
`subprocess` or through `os`. A test may start one where it carries `spawns("entry: <script>")` or
`door("<name>")`, which test/conftest.py turns into `spawns("contract: <name>")`. The setup of a fixture wider than one test
does not count: one shared build per run is the remedy, not the defect. A run's summary names the count.
"""
import sys
from collections import Counter

import pytest

MARK = "spawns"
PROPERTY = "spawned"
REASONS = ("contract: ", "entry: ")
# Python's audit events of a process start; subprocess raises its own and may raise one of os's inside it.
EVENTS = {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile"}


class Starts:
    """The commands started while a test runs; ``shared`` counts the wider fixtures being set up."""

    def __init__(self) -> None:
        self.commands: list[str] | None = None
        self.shared = 0

    def hear(self, event: str, arguments: tuple) -> None:
        if event in EVENTS and self.commands is not None and not self.shared:
            command = arguments[1] if event == "subprocess.Popen" else arguments[0]
            self.commands.append(command if isinstance(command, str) else " ".join(map(str, command))
                                 if isinstance(command, (list, tuple)) else str(command))


STARTS = Starts()
sys.addaudithook(lambda event, arguments: STARTS.hear(event, arguments))


def refusal(reason: str | None, commands: list[str]) -> str | None:
    """Why a test marked with ``reason`` (None: unmarked) may not start ``commands``; None where it may."""
    if not commands or (reason or "").startswith(REASONS):
        return None
    return (f"the test started {len(commands)} process(es): {'; '.join(command[:120] for command in commands[:5])}. "
            f"Remedy: call the code in-process or use the door's fake (test/doors.py); a door's contract test is "
            f"marked door(\"<name>\"), a script's one entry-point test {MARK}(\"entry: <script>\"); see "
            "spec/design_input/quality.md, Testing boundaries")


def _reason(item) -> str | None:
    mark = item.get_closest_marker(MARK)
    return str(mark.args[0]) if mark and mark.args else None


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef, request):
    wide = fixturedef.scope != "function"
    STARTS.shared += wide
    try:
        return (yield)
    finally:
        STARTS.shared -= wide


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    before, STARTS.commands = STARTS.commands, []
    try:
        return (yield)
    finally:
        STARTS.commands = before


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.when == "teardown" and STARTS.commands:
        commands, STARTS.commands = STARTS.commands, []
        report.user_properties.append((PROPERTY, len(commands)))
        why = refusal(_reason(item), commands)
        if why is not None and report.passed:
            report.outcome, report.longrepr = "failed", why
    return report


def pytest_terminal_summary(terminalreporter) -> None:
    counts = Counter({report.nodeid: number for reports in terminalreporter.stats.values() for report in reports
                      for name, number in getattr(report, "user_properties", []) if name == PROPERTY
                      and getattr(report, "when", None) == "teardown"})
    terminalreporter.write_line(f"processes started by tests: {sum(counts.values())}, in {len(counts)} tests")
