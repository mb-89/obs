"""The complete suite runs in parallel workers without losing its tier summary or module sharing."""
import os
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

import bounds
import suite
import tiers
from conftest import group_by_module


def _config(**attributes):
    return SimpleNamespace(stash=pytest.Stash(), **attributes)


def test_the_controller_summarises_the_tiers_and_skips_its_workers_saw() -> None:
    controller = _config()
    for skips in ([("test/a.py::one", "no browser")], [("test/b.py::two", "no browser")]):
        worker = _config(workeroutput={})
        worker.stash[tiers._TIER_KEY] = {"test/a.py::one": "unit", "test/b.py::two": "browser"}
        worker.stash[tiers._DESELECTED_KEY] = Counter({"browser": 1})
        worker.stash[tiers._SKIPS_KEY] = skips
        tiers.worker_finish(worker)
        tiers.node_down(controller, SimpleNamespace(workeroutput=worker.workeroutput))

    assert controller.stash[tiers._TIER_KEY] == {"test/a.py::one": "unit", "test/b.py::two": "browser"}
    assert controller.stash[tiers._DESELECTED_KEY] == Counter({"browser": 1})
    assert controller.stash[tiers._SKIPS_KEY] == [("test/a.py::one", "no browser"),
                                                 ("test/b.py::two", "no browser")]


def test_a_module_runs_on_one_worker_unless_a_test_names_its_own_group() -> None:
    class Item:
        def __init__(self, nodeid, group=None):
            self.nodeid = nodeid
            self.marks = [pytest.mark.xdist_group(group).mark] if group else []

        def get_closest_marker(self, name):
            return next((mark for mark in self.marks if mark.name == name), None)

        def add_marker(self, marker):
            self.marks.append(marker.mark)

    items = [Item("test/test_a.py::one"), Item("test/test_a.py::two[x]"), Item("test/test_b.py::three", "own")]
    group_by_module(items)

    assert [item.get_closest_marker("xdist_group").args[0] for item in items] == [
        "test/test_a.py", "test/test_a.py", "own"]


def test_each_part_writes_its_junit_report_into_the_directory_se_names(tmp_path) -> None:
    import suite

    run = tmp_path / "run"
    reports = {part: suite.part_command(part, ["--durations=10"], {"SE_TEST_REPORTS": str(tmp_path)}, run)
               for part in suite.PARTS}
    unnamed = suite.part_command(suite.ROOT, [], {}, run)

    assert [argument for argument in reports[suite.ROOT] if argument.startswith("--junitxml=")] == [
        f"--junitxml={tmp_path / 'core.xml'}"]
    assert {argument for command in reports.values() for argument in command
            if argument.startswith("--junitxml=")} == {
        f"--junitxml={tmp_path / (suite.part_name(part).replace('/', '-') + '.xml')}" for part in suite.PARTS}
    assert [argument for argument in unnamed if argument.startswith("--junitxml")] == [
        f"--junitxml={run / 'core.xml'}"], "without se's directory, the report goes into the run's folder"


@pytest.mark.usefixtures("stand_in_part")
def test_a_part_with_browser_tests_runs_more_workers_than_cpus_and_every_other_part_one_per_cpu(tmp_path) -> None:
    """A part with a Node test package (its browser tests) waits on its pages' frames much of its
    time, so it runs BROWSER_WORKERS_PER_CPU workers per CPU, rounded up; every other part runs one per CPU."""
    import math
    import os

    def workers(part) -> str:
        command = suite.part_command(part, [], {}, tmp_path)
        assert command.count("-n") == 1, command
        return command[command.index("-n") + 1]

    browsers = {package.parents[1] for package in suite.NODE_PACKAGES}
    assert browsers and suite.ROOT not in browsers
    assert 1 < suite.BROWSER_WORKERS_PER_CPU <= 2
    for part in suite.PARTS:
        expected = str(math.ceil(suite.BROWSER_WORKERS_PER_CPU * suite.cpus())) if part in browsers else "auto"
        assert workers(part) == expected


@pytest.mark.usefixtures("stand_in_part")
def test_a_part_with_browser_tests_counts_the_cpus_the_process_may_use(tmp_path, monkeypatch) -> None:
    """Pinned to two of a host's four CPUs (taskset, a shared runner), the browser part deals its
    workers for the two it may use, as a 2-CPU runner would, not for the host's four."""
    import os

    browser = next(package.parents[1] for package in suite.NODE_PACKAGES)
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {0, 1}, raising=False)

    command = suite.part_command(browser, [], {}, tmp_path)
    assert command[command.index("-n") + 1] == "3"


def _junit(path, cases) -> None:
    path.write_text("<testsuites><testsuite>" + "".join(
        f'<testcase classname="test.x" name="{name}" time="{seconds}"/>' for name, seconds in cases)
        + "</testsuite></testsuites>", encoding="utf-8")


def test_the_suite_records_each_groups_test_time_from_a_parts_report(tmp_path, monkeypatch) -> None:
    """A group's weight is its tests' time in the part's last report; a group the report does not
    name keeps its earlier weight."""
    monkeypatch.setattr(suite, "WEIGHTS", tmp_path / "weights")
    report = tmp_path / "core.xml"
    _junit(report, [("one@test/test_a.py", 1.0), ("two[x@y]@test/test_a.py", 2.5), ("three@own", 4.0)])
    assert suite.record_weights(report) == {"test/test_a.py": 3.5, "own": 4.0}

    _junit(report, [("one@test/test_a.py", 0.5), ("four", 9.0)])

    assert suite.record_weights(report) == {"test/test_a.py": 0.5, "own": 4.0}
    assert suite.record_weights(tmp_path / "missing.xml") == {}


def _tiered_junit(path, cases) -> None:
    """A part's JUnit report whose cases name their tier, as test/bounds.py's ``mark`` has them do;
    a case is (name, tier, seconds, outcome), outcome an element such as "failure" or None."""
    path.write_text("<testsuites><testsuite>" + "".join(
        f'<testcase classname="test.x" name="{name}" time="{seconds}">'
        + (f'<properties><property name="tier" value="{tier}"/></properties>' if tier else "")
        + (f"<{outcome}/>" if outcome else "") + "</testcase>"
        for name, tier, seconds, outcome in cases) + "</testsuite></testsuites>", encoding="utf-8")


def test_the_suite_records_each_passed_tests_tier_and_time_per_run(tmp_path, monkeypatch) -> None:
    """Each run appends its passed tests' tier and time to the part's record, keeping the last
    runs; a failed or skipped test, or one without a tier, is not a measurement."""
    monkeypatch.setattr(suite, "WEIGHTS", tmp_path / "weights")
    report = tmp_path / "core.xml"
    _tiered_junit(report, [("one@g", "unit", 1.5, None), ("two", "browser", 6.25, None),
                           ("hung", "unit", 30.0, "failure"), ("skip", "dom", 0.0, "skipped"),
                           ("untiered", None, 2.0, None)])

    assert suite.record_durations(report, keep=2) == {"test.x::one@g": ["unit", 1.5], "test.x::two": ["browser", 6.25]}
    _tiered_junit(report, [("one@g", "unit", 2.0, None)])
    suite.record_durations(report, keep=2)
    _tiered_junit(report, [("one@g", "unit", 3.0, None)])

    assert suite.record_durations(report, keep=2) == {"test.x::one@g": ["unit", 3.0]}
    assert suite.recorded_runs() == [[{"test.x::one@g": ["unit", 2.0]}, {"test.x::one@g": ["unit", 3.0]}]]
    assert suite.record_durations(tmp_path / "missing.xml", keep=2) == {}
    assert suite.recorded_runs() == [[{"test.x::one@g": ["unit", 2.0]}, {"test.x::one@g": ["unit", 3.0]}]]


def test_a_part_whose_test_ran_over_its_tiers_cap_fails_naming_it(tmp_path, monkeypatch) -> None:
    """A record-derived bound may not grow past its cap (test/bounds.py, CAP_FACTOR): the part fails."""
    import bounds

    monkeypatch.setattr(suite, "WEIGHTS", tmp_path / "weights")
    report = tmp_path / "core.xml"
    cap = round(bounds.CAP_FACTOR * bounds.COMMITTED["unit"], 3)
    _tiered_junit(report, [("slow", "unit", round(cap + 1, 3), None), ("fine", "unit", round(cap - 1, 3), None)])
    monkeypatch.setattr(suite, "part_report", lambda *_: report)

    code, output = suite.run_part(suite.ROOT, [], tmp_path)

    assert code == 1
    assert f"test/bounds.py: test.x::slow took {round(cap + 1, 3)} s, over the unit tier's cap of {cap} s" in output
    assert "test.x::fine" not in output


_COLLECTION_ERROR = ('<testcase classname="" name="test.test_broken" time="0.0">'
                     '<error message="collection failure">ImportError</error></testcase>')


@pytest.mark.parametrize(("exit_code", "cases", "reason"), [
    (1, _COLLECTION_ERROR, "a test module failed to collect"),
    (2, '<testcase classname="test.x" name="one" time="1.0"/>', "pytest exited with code 2"),
    (3, '<testcase classname="test.x" name="one" time="1.0"/>', "pytest exited with code 3"),
    (5, "", "it ran no tests"),
    (0, None, "it wrote no JUnit report"),
], ids=["collection-error", "interrupted", "internal-error", "no-tests", "no-report"])
def test_a_part_whose_run_did_not_complete_records_no_run_and_says_so(tmp_path, monkeypatch, fakes, exit_code, cases,
                                                                        reason) -> None:
    """A crashed, interrupted or empty run is no measurement: recorded, it would shift the derived bounds."""
    monkeypatch.setattr(suite, "WEIGHTS", tmp_path / "weights")
    report = tmp_path / "core.xml"
    _tiered_junit(report, [("one@g", "unit", 1.5, None)])
    suite.record_durations(report, keep=2)
    before = suite.recorded_runs()
    report.unlink()
    if cases is not None:
        report.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>", encoding="utf-8")
    fakes.part.returncode = exit_code
    monkeypatch.setattr(suite, "part_report", lambda *_: report)

    _, output = suite.run_part(suite.ROOT, [], tmp_path)

    assert suite.recorded_runs() == before
    assert f"test/suite.py: core: this run is not recorded: {reason}" in output


def test_without_records_no_runs_are_recorded(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(suite, "WEIGHTS", tmp_path / "missing")
    assert suite.recorded_runs() == []


class _Grouped:
    def __init__(self, nodeid, group):
        self.nodeid = nodeid
        self.mark = pytest.mark.xdist_group(group).mark

    def get_closest_marker(self, name):
        return self.mark if name == "xdist_group" else None


def test_groups_are_dealt_heaviest_first_by_their_recorded_weights(tmp_path, monkeypatch) -> None:
    """xdist deals the groups in the order the tests come; an unrecorded group comes first, and a
    part without a record, as on a fresh CI runner, is ordered by the committed weights, a group
    they do not name by its tests' tier weights, keeping its order among equals."""
    monkeypatch.setattr(suite, "WEIGHTS", tmp_path)
    monkeypatch.setattr(suite, "SHARD_WEIGHTS", {"core": {"test/c.py": 9.0, "test/new.py": 0.5}})
    monkeypatch.setattr(suite, "TIER_WEIGHTS", {"unit": 1.0, "dom": 2.0, "browser": 3.0, "external": 4.0})
    items = [_Grouped("test/a.py::one", "test/a.py"), _Grouped("test/b.py::two", "test/b.py"),
             _Grouped("test/a.py::three", "test/a.py"), _Grouped("test/new.py::four", "test/new.py"),
             _Grouped("test/c.py::five", "test/c.py")]
    suite.heaviest_first(suite.ROOT, items, bounds)
    assert [item.nodeid for item in items] == ["test/c.py::five", "test/a.py::one", "test/a.py::three",
                                               "test/b.py::two", "test/new.py::four"], "committed, then tiers"

    (tmp_path / "core.json").write_text('{"test/a.py": 1.0, "test/b.py": 7.5, "test/c.py": 3.0}',
                                        encoding="utf-8")
    suite.heaviest_first(suite.ROOT, items, bounds)

    assert [item.nodeid for item in items] == ["test/new.py::four", "test/b.py::two", "test/c.py::five",
                                               "test/a.py::one", "test/a.py::three"]


def test_the_parts_run_side_by_side_and_any_failed_part_fails_the_suite(monkeypatch, capsys) -> None:
    import threading

    import suite

    together = threading.Barrier(len(suite.PARTS), timeout=10)

    def run_part(part, arguments, run_folder):
        together.wait()
        return (1 if part == suite.ROOT else 0), f"== {suite.part_name(part)} {arguments}\n"

    monkeypatch.setattr(suite, "run_part", run_part)
    monkeypatch.setattr(suite, "is_installed", lambda package: True)

    assert suite.main(["-x"]) == 1
    output = capsys.readouterr()
    assert all(f"== {suite.part_name(part)} ['-x']" in output.out for part in suite.PARTS)
    assert "failed parts: core." in output.err


def running_record(test: str = "test/test_hangs.py::test_waits"):
    """What a part's pytest does as it starts a test, as test/bounds.py's ``running`` does: name ``test``
    in the run's folder (OBS_SPEC_BUILD), one file per process, for the fake Part's ``started``."""
    import itertools

    numbers = itertools.count()

    def started(command, cwd) -> None:
        record = Path(os.environ["OBS_SPEC_BUILD"], "running", f"part-{next(numbers)}.txt")
        record.parent.mkdir(exist_ok=True)
        record.write_text(f"{cwd}\n{test}", encoding="utf-8")

    return started


def test_a_part_past_the_suite_cap_is_stopped_naming_the_test_it_was_running(monkeypatch, capsys, fakes) -> None:
    import suite

    # Each part names a test in the run's folder, as test/bounds.py does, and runs past the cap.
    fakes.part.hangs, fakes.part.started = True, running_record()
    monkeypatch.setattr(suite, "is_installed", lambda package: True)
    monkeypatch.setattr(suite, "CAP_SECONDS", 1)

    assert suite.main([]) == 1
    output = capsys.readouterr()
    for part in suite.PARTS:
        assert (f"test/suite.py: {suite.part_name(part)} reached the suite's cap of 1 s (CAP_SECONDS) "
                "and was stopped while running test/test_hangs.py::test_waits") in output.out
    assert f"failed parts: {', '.join(map(suite.part_name, suite.PARTS))}." in output.err
    assert all(process.stopped for process in fakes.part.processes)


# A part's pytest, interrupted, as its junitxml plugin writes its report: what it finished, and a
# case without a name for the test it was interrupted in.
INTERRUPTED_REPORT = ('<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests">'
                      '<testsuite name="pytest" errors="0" failures="1" skipped="0" tests="2" time="1.0">'
                      '<testcase classname="test.test_x" name="test_passes" time="0.001" />'
                      '<testcase classname="test.test_x" name="test_fails" time="0.002">'
                      '<failure message="AssertionError: no">test/test_x.py:3: AssertionError</failure></testcase>'
                      '<testcase time="0.000" /></testsuite></testsuites>')


@pytest.mark.parametrize("answers", [
    pytest.param(True, marks=pytest.mark.skipif(os.name == "nt", reason="no interrupt reaches one process on Windows")),
    False])
def test_a_part_stopped_at_the_cap_reports_the_tests_it_finished_and_those_it_was_running(
        monkeypatch, capsys, tmp_path, fakes, answers) -> None:
    import time
    import xml.etree.ElementTree as ElementTree

    # Each part names a test in the run's folder, as test/bounds.py does, and runs past the cap; on the
    # interrupt it writes its report as pytest does, or it ignores it.
    def answer(command, cwd) -> None:
        [report] = [Path(argument.split("=", 1)[1]) for argument in command if argument.startswith("--junitxml=")]
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(INTERRUPTED_REPORT, encoding="utf-8")

    fakes.part.hangs, fakes.part.started = True, running_record()
    fakes.part.answer = answer if answers else None
    monkeypatch.setattr(suite, "is_installed", lambda package: True)
    monkeypatch.setattr(suite, "CAP_SECONDS", 1)
    monkeypatch.setenv(suite.REPORTS_VARIABLE, str(tmp_path))
    if not answers:
        earlier = time.time() - 3600
        for part in suite.PARTS:
            path = suite.part_report(part, os.environ, tmp_path)
            path.write_text(INTERRUPTED_REPORT, encoding="utf-8")
            os.utime(path, (earlier, earlier))

    assert suite.main([]) == 1
    output = capsys.readouterr().out
    for part in suite.PARTS:
        cases = list(ElementTree.parse(suite.part_report(part, os.environ, tmp_path)).iter("testcase"))
        named = {case.get("name"): case for case in cases}
        assert all(case.get("name") for case in cases), "the case without a name is dropped"
        waits = named["test_waits"]
        assert waits.get("classname") == "test.test_hangs"
        assert waits.find("error").get("message") == "stopped at the suite's cap of 1 s (CAP_SECONDS)"
        if answers:
            assert set(named) == {"test_passes", "test_fails", "test_waits"}
            assert named["test_fails"].find("failure").get("message") == "AssertionError: no"
        else:
            assert set(named) == {"test_waits"}
    if answers:
        assert ("holds the 2 tests it finished and the 1 it was running; 1 of the finished failed:\n"
                "  test.test_x::test_fails\n") in output
    else:
        assert "It wrote no report of the tests it finished;" in output


@pytest.mark.parametrize(("nodeid", "address"), [
    ("test/test_pdf.py::test_x@test/test_pdf.py", ("test.test_pdf", "test_x@test/test_pdf.py")),
    ("test_capped.py::TestCapped::test_sleeps", ("test_capped.TestCapped", "test_sleeps")),
    ("test/test_a.py::test_b[x/y.py::z]@test/test_a.py", ("test.test_a", "test_b[x/y.py::z]@test/test_a.py")),
])
def test_a_running_test_is_named_in_the_report_as_pytests_junitxml_names_it(nodeid, address) -> None:
    assert suite.case_address(nodeid) == address


def test_a_capped_report_keeps_what_pytest_finished_and_adds_the_running_tests_as_errors() -> None:
    import xml.etree.ElementTree as ElementTree

    capped = suite.capped_report(INTERRUPTED_REPORT, ["test/test_hangs.py::test_waits"], 300)
    assert (capped.finished, capped.failed) == (2, ["test.test_x::test_fails"])
    testsuite = ElementTree.fromstring(capped.xml).find("testsuite")
    assert (testsuite.get("tests"), testsuite.get("errors"), testsuite.get("failures")) == ("3", "1", "1")
    cases = testsuite.findall("testcase")
    assert [(case.get("classname"), case.get("name")) for case in cases] == [
        ("test.test_x", "test_passes"), ("test.test_x", "test_fails"), ("test.test_hangs", "test_waits")]
    assert cases[1].find("failure").text == "test/test_x.py:3: AssertionError"
    assert cases[2].find("error").get("message") == "stopped at the suite's cap of 300 s (CAP_SECONDS)"


def test_a_capped_part_without_a_report_gets_one_of_the_tests_it_was_running() -> None:
    import xml.etree.ElementTree as ElementTree

    capped = suite.capped_report(None, ["a.py::test_a", "b.py::C::test_b"], 300)
    assert (capped.finished, capped.failed) == (None, [])
    [testsuite] = ElementTree.fromstring(capped.xml).iter("testsuite")
    assert (testsuite.get("tests"), testsuite.get("errors")) == ("2", "2")
    assert [(case.get("classname"), case.get("name")) for case in testsuite.iter("testcase")] == [
        ("a", "test_a"), ("b.C", "test_b")]


@pytest.mark.parametrize(("finished", "failed", "says"), [
    (2, ["test.test_x::test_fails", "test.test_y::test_errs"],
     "Its report r.xml holds the 2 tests it finished and the 1 it was running; 2 of the finished failed:\n"
     "  test.test_x::test_fails\n  test.test_y::test_errs\n"),
    (4, [],
     "Its report r.xml holds the 4 tests it finished and the 1 it was running; none of the finished failed.\n"),
    (None, [],
     "It wrote no report of the tests it finished; its report r.xml holds the 1 it was running.\n"),
])
def test_the_cap_line_names_the_running_tests_and_the_finished_that_failed(finished, failed, says) -> None:
    from pathlib import Path

    capped = suite.CappedReport("", finished, failed)
    line = suite.cap_line("core", Path("part"), ["t.py::test_t"], Path("r.xml"), capped, 300)
    assert line == ("test/suite.py: core reached the suite's cap of 300 s (CAP_SECONDS) and was stopped while "
                    f"running t.py::test_t. {says}Remedy: run that test alone in part with `uv run pytest <test>` "
                    "and find what it waits for.\n")


class _Report:
    """A part's JUnit report as pytest's junitxml plugin holds it: its testsuite properties."""
    def __init__(self):
        self.properties = []

    def add_global_property(self, name, value):
        self.properties.append((name, value))


def _xdist_config(options, report=None, **attributes):
    from _pytest.junitxml import xml_key

    config = _config(getoption=lambda name, default=None: options.get(name, default), **attributes)
    if report is not None:
        config.stash[xml_key] = report
    return config


@pytest.mark.parametrize(("options", "workers"), [
    ({"dist": "loadgroup", "tx": ["popen"] * 4}, 4),
    ({"dist": "no", "tx": []}, 1),
    ({}, 1),
])
def test_a_part_writes_its_worker_count_as_its_reports_workers_property(options, workers) -> None:
    """se's work_tickets.py suite divides a part's test time by its report's `workers` property."""
    report = _Report()
    assert suite.record_workers(_xdist_config(options, report)) == workers
    assert report.properties == [(suite.WORKERS_PROPERTY, workers)]


def test_a_worker_or_a_run_without_a_report_writes_no_workers_property() -> None:
    report = _Report()
    assert suite.record_workers(_xdist_config({"dist": "load", "tx": ["popen"] * 2}, report, workerinput={})) is None
    assert suite.record_workers(_xdist_config({"dist": "load", "tx": ["popen"] * 2})) is None
    assert report.properties == []


# A sharded budget as se.toml's [tests] declares it: each shard's target and limit, and the shards.
SHARDED = {"target_seconds": 100, "limit_seconds": 120, "shards": 2}
# A budget of one shard: a whole run is judged against it as it stands.
UNSHARDED = {"target_seconds": 100, "limit_seconds": 120}


@pytest.mark.parametrize("on_actions", [False, True])
def test_the_suite_names_its_host_and_says_when_its_parts_took_longer_than_the_limit(monkeypatch, capsys,
                                                                                    on_actions) -> None:
    import os

    monkeypatch.setattr(suite, "run_part", lambda part, arguments, run_folder: (0, ""))
    monkeypatch.setattr(suite, "is_installed", lambda package: True)
    monkeypatch.setenv("GITHUB_ACTIONS", "true") if on_actions else monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(suite, "tests_settings", lambda: UNSHARDED)
    limit = UNSHARDED["limit_seconds"]
    times = iter([0.0, limit + 5.0])

    assert suite.main([], clock=lambda: next(times)) == 0
    out = capsys.readouterr().out
    assert f"test/suite.py: host: {os.cpu_count()} CPUs" in out
    over = (f"test/suite.py: the parts took {limit + 5.0:.1f} s, over the suite's {limit:g} s limit "
            "([tests] limit_seconds in se.toml)")
    assert over in out
    assert (f"::warning title=Suite over its time limit::{over}" in out) == on_actions


def test_the_suite_says_nothing_of_the_limit_or_the_target_within_them(monkeypatch, capsys) -> None:
    monkeypatch.setattr(suite, "run_part", lambda part, arguments, run_folder: (0, ""))
    monkeypatch.setattr(suite, "is_installed", lambda package: True)
    monkeypatch.setattr(suite, "tests_settings", lambda: UNSHARDED)
    times = iter([0.0, UNSHARDED["target_seconds"] - 1.0])

    assert suite.main([], clock=lambda: next(times)) == 0
    out = capsys.readouterr().out
    assert "limit" not in out and "target" not in out and "slowest" not in out


@pytest.mark.parametrize(("tests", "sharded", "expected"), [
    (SHARDED, False, suite.Budget(200, 240, "target 200 s, limit 240 s, 2 shards of 120 s")),
    (SHARDED, True, suite.Budget(100, 120, None)),
    ({"target_seconds": 100, "limit_seconds": 120}, False, suite.Budget(100, 120, None)),
    ({**SHARDED, "shards": 1}, False, suite.Budget(100, 120, None)),
])
def test_a_whole_run_is_judged_against_shards_times_the_budget_and_a_shard_against_one(tests, sharded,
                                                                                      expected) -> None:
    """As se's gate judges a whole run ([tests] shards in se's README, Test budget)."""
    assert suite.budget(tests, sharded) == expected


def _timed_run(monkeypatch, took: float) -> None:
    monkeypatch.setattr(suite, "run_part", lambda part, arguments, run_folder: (0, ""))
    monkeypatch.setattr(suite, "is_installed", lambda package: True)
    monkeypatch.setattr(suite, "tests_settings", lambda: SHARDED)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    times = iter([0.0, took])
    return lambda: next(times)


def test_a_whole_run_within_shards_times_the_target_says_nothing_of_it(monkeypatch, capsys) -> None:
    assert suite.main([], clock=_timed_run(monkeypatch, 150.0)) == 0
    out = capsys.readouterr().out
    assert "target" not in out and "limit" not in out and "slowest" not in out


@pytest.mark.parametrize(("took", "over", "bound"), [(210.0, "target", 200), (250.0, "limit", 240)])
def test_a_whole_run_past_shards_times_the_budget_names_the_scaled_numbers(monkeypatch, capsys, took, over,
                                                                          bound) -> None:
    assert suite.main([], clock=_timed_run(monkeypatch, took)) == 0
    assert (f"test/suite.py: the parts took {took:.1f} s, over the suite's {bound} s {over} "
            f"([tests] {over}_seconds times shards in se.toml: target 200 s, limit 240 s, "
            "2 shards of 120 s)") in capsys.readouterr().out


def test_a_shards_run_past_one_shards_target_says_so(monkeypatch, capsys) -> None:
    assert suite.main(["--shard", "1/2"], clock=_timed_run(monkeypatch, 110.0)) == 0
    assert ("test/suite.py: the parts took 110.0 s, over the suite's 100 s target "
            "([tests] target_seconds in se.toml)") in capsys.readouterr().out


def _write_report(path, cases) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<testsuites><testsuite>" + "".join(
        f'<testcase classname="{classname}" name="{name}" time="{seconds}"/>' for classname, name, seconds in cases)
        + "</testsuite></testsuites>", encoding="utf-8")


@pytest.mark.parametrize(("over", "on_actions"), [("target", False), ("target", True), ("limit", True)])
@pytest.mark.usefixtures("stand_in_part")
def test_a_suite_past_its_target_or_limit_names_its_slowest_tests(monkeypatch, capsys, tmp_path, over,
                                                                   on_actions) -> None:
    def run_part(part, arguments, run_folder):
        cases = [("test.test_slow", "test_slowest", 9.5), ("test.test_slow", "test_quick", 0.1)]
        if part != suite.ROOT:
            cases = [(f"test.test_{index}", "test_middle", 1.0 + index / 2) for index in range(suite.SLOWEST_NAMED)]
        _write_report(suite.part_report(part, os.environ, run_folder), cases)
        return 0, ""

    import os

    monkeypatch.setattr(suite, "run_part", run_part)
    monkeypatch.setattr(suite, "is_installed", lambda package: True)
    monkeypatch.setenv(suite.REPORTS_VARIABLE, str(tmp_path))
    monkeypatch.setenv("GITHUB_ACTIONS", "true") if on_actions else monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(suite, "tests_settings", lambda: UNSHARDED)
    target, limit = UNSHARDED["target_seconds"], UNSHARDED["limit_seconds"]
    bound = target if over == "target" else limit
    took = (target + limit) / 2 if over == "target" else limit + 1.0
    times = iter([0.0, took])

    assert suite.main([], clock=lambda: next(times)) == 0
    out = capsys.readouterr().out
    line = (f"test/suite.py: the parts took {took:.1f} s, over the suite's {bound:g} s {over} "
            f"([tests] {over}_seconds in se.toml); its {suite.SLOWEST_NAMED} slowest tests:")
    assert line in out
    listed = out.split(line, 1)[1].splitlines()[1:suite.SLOWEST_NAMED + 1]
    assert listed[0] == "  9.50 s core test.test_slow::test_slowest"
    assert all(entry.startswith("  ") and " s " in entry for entry in listed)
    assert "test_quick" not in out, "only the slowest tests are named"
    seconds = [float(entry.split(" s ", 1)[0]) for entry in listed]
    assert seconds == sorted(seconds, reverse=True)
    title = "Suite over its time target" if over == "target" else "Suite over its time limit"
    assert (f"::warning title={title}::{line[:-1]}: 9.50 s core test.test_slow::test_slowest; " in out) == on_actions


@pytest.mark.parametrize("on_actions", [False, True])
@pytest.mark.usefixtures("stand_in_part")
def test_the_suite_names_a_test_far_slower_than_its_tiers_typical_time(monkeypatch, capsys, tmp_path,
                                                                       on_actions) -> None:
    """The tiers are taken over every part, and the run does not fail on it."""
    def run_part(part, arguments, run_folder):
        cases = [(f"usual_{index}", "unit", 2.0) for index in range(20)] if part == suite.ROOT else [
            ("builds_the_spec", "unit", 29.2), ("fast", "unit", 0.01)]
        _report(suite.part_report(part, os.environ, run_folder), cases)
        return 0, ""

    import os

    monkeypatch.setattr(suite, "run_part", run_part)
    monkeypatch.setattr(suite, "is_installed", lambda package: True)
    monkeypatch.setenv(suite.REPORTS_VARIABLE, str(tmp_path))
    monkeypatch.setenv("GITHUB_ACTIONS", "true") if on_actions else monkeypatch.delenv("GITHUB_ACTIONS", raising=False)

    assert suite.main([]) == 0
    out = capsys.readouterr().out
    [line] = [line for line in out.splitlines() if line.startswith("test/bounds.py: ")]
    part = suite.part_name(next(part for part in suite.PARTS if part != suite.ROOT)).replace("/", "-")
    assert line.startswith(f"test/bounds.py: {part} test.x::builds_the_spec took 29.2 s, over")
    assert "not a warning" in line and "Test far slower than its tier" not in out, "a slow test is recorded, never a warning"


class _Tiered(_Grouped):
    def __init__(self, nodeid, group, tier="unit"):
        super().__init__(nodeid, group)
        self.tier_mark = getattr(pytest.mark, tier).mark

    def get_closest_marker(self, name):
        return self.mark if name == "xdist_group" else self.tier_mark if name == self.tier_mark.name else None


class _Deselecting:
    def __init__(self, rootpath=suite.ROOT):
        self.rootpath = rootpath
        self.deselected = []
        self.hook = SimpleNamespace(pytest_deselected=lambda items: self.deselected.extend(items))


def _shard_items():
    return [_Tiered("a.py::one", "a", "browser"), _Tiered("c.py::one", "c"), _Tiered("a.py::two", "a", "browser"),
            _Tiered("d.py::one", "d"), _Tiered("c.py::two", "c"), _Tiered("b.py::one", "b", "browser"),
            _Tiered("e.py::one", "e"), _Tiered("c.py::three", "c")]


def test_the_deal_puts_the_heaviest_group_on_the_lightest_shard_and_is_the_same_for_the_same_input() -> None:
    """Greedy largest-first: each group, heaviest first, goes to the shard with the least weight so
    far, ties to the lower-numbered shard and, among equal weights, by name; the order the groups
    come in changes nothing."""
    weights = {"a": 5.0, "b": 4.0, "c": 3.0, "d": 3.0, "e": 1.0, "f": 1.0}
    shards = suite.deal(weights, 2)
    assert shards == [{"a", "d", "f"}, {"b", "c", "e"}]
    assert suite.deal(dict(reversed(weights.items())), 2) == shards
    assert sorted(name for shard in suite.deal(weights, 3) for name in shard) == sorted(weights)


def test_each_test_lands_in_exactly_one_shard_dealt_by_committed_weights_else_tier_weights(monkeypatch) -> None:
    """A group with a committed weight is dealt by it (SHARD_WEIGHTS); one without, by its tests'
    tier weights (TIER_WEIGHTS). Every shard's job computes the same deal, so each test runs once."""
    monkeypatch.setattr(suite, "SHARD_WEIGHTS", {"core": {"c": 10.0, "e": 4.0}})
    monkeypatch.setattr(suite, "TIER_WEIGHTS", {"unit": 1.0, "dom": 2.0, "browser": 3.0, "external": 4.0})
    kept = {}
    for shard in (1, 2):
        monkeypatch.setenv(suite.SHARD_VARIABLE, f"{shard}/2")
        items, config = _shard_items(), _Deselecting()
        with pytest.warns(UserWarning, match="lacks the groups a, b, d;"):
            suite.keep_shard(config, items, bounds)
        kept[shard] = [item.nodeid for item in items]
        assert sorted(kept[shard] + [item.nodeid for item in config.deselected]) == sorted(
            item.nodeid for item in _shard_items())
    # c 10 (committed) -> 1; a 6 (two browser tests) -> 2; e 4 (committed) -> 2, now 10 each;
    # b 3 (one browser test) -> 1, the lower-numbered of equals; d 1 (one unit test) -> 2.
    assert kept == {1: ["c.py::one", "c.py::two", "b.py::one", "c.py::three"],
                    2: ["a.py::one", "a.py::two", "d.py::one", "e.py::one"]}
    assert not set(kept[1]) & set(kept[2])


def test_without_a_shard_every_test_is_kept(monkeypatch) -> None:
    items, config = _shard_items(), _Deselecting()
    suite.keep_shard(config, items, bounds)
    assert len(items) == len(_shard_items()) and config.deselected == []


def test_the_suite_runs_each_part_on_the_shard_it_names(monkeypatch, capsys) -> None:
    import os

    seen = []
    monkeypatch.setattr(suite, "run_part", lambda part, arguments, run_folder:
                        seen.append((os.environ.get(suite.SHARD_VARIABLE), arguments)) or (0, ""))
    monkeypatch.setattr(suite, "is_installed", lambda package: True)

    assert suite.main(["--shard", "2/3", "-x"]) == 0
    assert seen == [("2/3", ["-x"])] * len(suite.PARTS)
    assert "test/suite.py: shard 2 of 3" in capsys.readouterr().out
    assert suite.SHARD_VARIABLE not in os.environ


@pytest.mark.parametrize("shard", ["3/2", "0/2", "two", "1/0"])
def test_a_shard_outside_its_count_is_refused(monkeypatch, capsys, shard) -> None:
    monkeypatch.setattr(suite, "is_installed", lambda package: True)
    assert suite.main(["--shard", shard]) == 2
    assert f"test/suite.py: --shard {shard}" in capsys.readouterr().err


def test_a_shards_run_is_checked_against_the_cap_but_not_recorded(tmp_path, monkeypatch, fakes) -> None:
    """A shard's run holds part of the part's tests: recorded, it would lower its tiers' bounds."""
    import bounds

    monkeypatch.setattr(suite, "WEIGHTS", tmp_path / "weights")
    monkeypatch.setenv(suite.SHARD_VARIABLE, "1/2")
    report = tmp_path / "core.xml"
    cap = bounds.CAP_FACTOR * bounds.COMMITTED["unit"]
    _tiered_junit(report, [("slow@g", "unit", cap + 1, None)])
    fakes.part.returncode = 5
    monkeypatch.setattr(suite, "part_report", lambda *_: report)

    code, output = suite.run_part(suite.ROOT, [], tmp_path)

    assert code == 1 and "test.x::slow@g" in output
    assert not (tmp_path / "weights").exists()


def test_a_pytest_a_test_starts_is_not_sharded(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv(suite.SHARD_VARIABLE, "2/2")
    items, config = _shard_items(), _Deselecting(rootpath=tmp_path)
    suite.keep_shard(config, items, bounds)
    assert len(items) == len(_shard_items()) and config.deselected == []


def test_the_suites_tests_pass_in_a_run_that_was_dealt_a_shard(pytester, monkeypatch) -> None:
    """CI runs the suite with --shard, whose variable every test process inherits; the tests of the
    suite and its bounds do not see it (test/conftest.py, suite_environment). Rooted outside the
    parts, the inner pytest itself is not sharded (keep_shard) and runs every test named. It runs
    in-process; the part door's contract, which starts real parts, is left to its own run."""
    from pathlib import Path

    import spec_build

    monkeypatch.setenv(suite.SHARD_VARIABLE, "1/2")
    monkeypatch.delenv(spec_build.RUN_FOLDER, raising=False)
    tests = [str(Path(__file__).with_name(name)) for name in ("test_parallel_suite.py", "test_bounds.py")]
    result = pytester.runpytest_inprocess("-q", "-p", "no:xdist", "-p", "no:cacheprovider",
                                          f"--rootdir={pytester.path}", "-k", "not dealt_a_shard and not real_part",
                                          *tests)
    output = result.stdout.str()

    # Only this test and the door's contract are deselected (-k): no shard took the others away. Windows
    # skips the tests of what it lacks.
    assert result.ret == 0 and re.search(r" passed(, \d+ skipped)?, 3 deselected", output), output[-3000:]


def test_each_committed_group_that_names_a_module_names_one_of_its_parts() -> None:
    """A renamed or removed test module would leave its committed weight unused (SHARD_WEIGHTS)."""
    parts = {suite.part_name(part): part for part in suite.PARTS}
    missing = [f"{part}: {group}" for part, groups in suite.SHARD_WEIGHTS.items() for group in groups
               if group.endswith(".py") and not (parts[part] / group).is_file()]
    assert missing == []


def _report(path, cases) -> None:
    """A JUnit report of (name, tier, seconds) cases, as a part's pytest writes it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<testsuites><testsuite>" + "".join(
        f'<testcase classname="test.x" name="{name}" time="{seconds}"><properties>'
        f'<property name="{bounds.TIER_PROPERTY}" value="{tier}"/></properties></testcase>'
        for name, tier, seconds in cases) + "</testsuite></testsuites>", encoding="utf-8")


@pytest.mark.usefixtures("stand_in_part")
def test_the_weights_are_measured_from_ci_runs_reports_and_print_as_their_constants(tmp_path, capsys) -> None:
    """Each group's time summed per run and averaged over the runs; each tier's mean time per test,
    an unmeasured tier at the costliest measured one; printed as the source pasted over them."""
    first, second = tmp_path / "run-1", tmp_path / "run-2"
    _report(first / "junit-shard-1" / "core.xml", [("a@test/a.py", "unit", 1.0), ("b@test/a.py", "unit", 2.0)])
    _report(first / "junit-shard-2" / "core.xml", [("c@own", "browser", 4.0)])
    _report(first / "junit-shard-2" / "adapters-stand-in.xml", [("d@test/d.py", "dom", 0.5)])
    _report(second / "core.xml", [("a@test/a.py", "unit", 2.0), ("b@test/a.py", "unit", 1.0), ("c@own", "browser", 2.0)])

    assert suite.main([suite.MEASURE, str(first), str(second)]) == 0
    constants = {}
    exec(capsys.readouterr().out, constants)  # The output is the source pasted into test/suite.py.

    assert constants["SHARD_WEIGHTS"] == {"core": {"test/a.py": 3.0, "own": 3.0},
                                          "adapters/stand-in": {"test/d.py": 0.5}}
    assert constants["TIER_WEIGHTS"] == {"unit": 1.5, "dom": 0.5, "browser": 3.0, "build": 3.0, "external": 3.0}


def test_measuring_without_a_run_folder_is_refused(tmp_path, capsys) -> None:
    assert suite.main([suite.MEASURE]) == 2
    assert suite.main([suite.MEASURE, str(tmp_path / "missing")]) == 2
    assert f"test/suite.py: {suite.MEASURE}" in capsys.readouterr().err


def test_a_group_the_committed_weights_lack_is_dealt_by_tier_weights_with_a_warning(monkeypatch) -> None:
    monkeypatch.setattr(suite, "SHARD_WEIGHTS", {"core": {"a": 1.0, "b": 1.0, "c": 1.0, "d": 1.0}})
    monkeypatch.setenv(suite.SHARD_VARIABLE, "1/2")
    items, config = _shard_items(), _Deselecting()
    with pytest.warns(UserWarning, match=r"core: SHARD_WEIGHTS lacks the groups e;"):
        suite.keep_shard(config, items, bounds)
    assert len(items) + len(config.deselected) == len(_shard_items())


def test_ci_runs_obs_own_suite_in_the_shards_se_toml_names_and_no_se() -> None:
    import re
    import tomllib

    shards = tomllib.loads((suite.ROOT / "se.toml").read_text(encoding="utf-8"))["tests"]["shards"]
    workflow = (suite.ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    steps = [line for line in workflow.splitlines() if not line.lstrip().startswith("#")]

    assert re.search(r"(?m)^ +shard: \[(.*)\]$", workflow).group(1).split(", ") == [str(n) for n in range(1, shards + 1)]
    assert f"uv run python test/suite.py --shard ${{{{ matrix.shard }}}}/{shards}" in workflow
    assert [line for line in steps if re.search(r"\bse\b|SE\.git|\.se/|uses: \./", line)] == []


# A part that starts a child holding its output, says so and waits; with "answers" it ends on an
# interrupt, its child first, with code 2.
WAITING_PART = ("import os, signal, subprocess, sys, threading; "
                "child = subprocess.Popen([sys.executable, '-c', 'import threading; threading.Event().wait()']); "
                "answer = lambda *_: (child.kill(), child.wait(), os.write(1, b'interrupted\\n'), os._exit(2)); "
                "sys.argv[1:] == ['answers'] and signal.signal(signal.SIGINT, answer); "
                "print('started', flush=True); threading.Event().wait()")


@pytest.mark.door("part")
@pytest.mark.parametrize("answers", [
    pytest.param(True, marks=pytest.mark.skipif(os.name == "nt", reason="no interrupt reaches one process on Windows")),
    False])
def test_a_real_part_ends_on_an_interrupt_it_answers_and_a_stop_ends_every_process_it_started(answers) -> None:
    """The contract of test/suite.py's PartProcess, which the fake Part follows: an answered interrupt
    ends the part with its own code; a stop ends it and its child, whose end closes the output that
    communicate reads to its end (no wait is timed)."""
    import sys

    process = suite.PartProcess([sys.executable, "-c", WAITING_PART, *(["answers"] if answers else [])], suite.ROOT)
    assert process.process.stdout.readline() == "started\n"

    if answers:
        process.interrupt()
        assert process.communicate() == ("interrupted\n", None) and process.returncode == 2
    else:
        process.stop()
        assert process.communicate() == ("", None) and process.returncode != 0
