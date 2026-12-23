"""The spawn guard (test/spawns.py) fails a test that starts a process outside a contract or an entry test."""
import pytest

import spawns

PLANTED = '''
import os, subprocess, sys
import pytest

@pytest.fixture(scope="session")
def shared():
    subprocess.run([sys.executable, "-c", ""])

def test_unmarked(): subprocess.run([sys.executable, "-c", ""])
def test_through_the_shell(): os.system("exit 0")
@pytest.mark.spawns("entry: a script")
def test_entry(): subprocess.run([sys.executable, "-c", ""])
@pytest.mark.spawns("because")
def test_no_reason(): subprocess.run([sys.executable, "-c", ""])
def test_a_shared_build(shared): pass
'''


@pytest.mark.spawns("contract: the spawn guard")
def test_only_a_contract_or_an_entry_test_starts_a_process(pytester) -> None:
    pytester.makeini("[pytest]\nmarkers = spawns(reason): a test that may start a process\n")
    pytester.makepyfile(PLANTED)
    result = pytester.inline_run("-p", "no:cacheprovider", "-p", "no:xdist", plugins=[spawns])

    failed = {report.nodeid.split("::")[1]: str(report.longrepr) for report in result.getreports("pytest_runtest_logreport")
              if report.failed}
    assert set(failed) == {"test_unmarked", "test_through_the_shell", "test_no_reason"}
    assert "exit 0" in failed["test_through_the_shell"] and "quality.md" in failed["test_unmarked"]


@pytest.mark.parametrize(("reason", "refused"), [
    (None, True), ("slow", True), ("contract: git", False), ("entry: RUNME.cmd", False)])
def test_the_mark_says_which_test_may_start_one(reason, refused) -> None:
    assert (spawns.refusal(reason, ["git status"]) is not None) is refused
    assert spawns.refusal(reason, []) is None
