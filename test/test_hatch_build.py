"""The core's build hook packages the diagram renderers from their lockfile, or names the lockfile
and the remedy where it cannot (hatch_build.py; input-model, Figure input direction).

Reader: whoever changes how the core is built or what it ships. The installed wheel's drawing is
tested in the adapter html's test/test_installed_wheel.py, in its own repository.
"""
import importlib.util
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
LOCKFILE = ROOT / "src" / "obs" / "diagrams" / "package-lock.json"


@pytest.fixture
def hook(monkeypatch):
    """hatch_build.py, imported without hatchling, which only the package's build environment holds."""
    interface = types.ModuleType("hatchling.builders.hooks.plugin.interface")
    interface.BuildHookInterface = object
    monkeypatch.setitem(sys.modules, "hatchling.builders.hooks.plugin.interface", interface)
    spec = importlib.util.spec_from_file_location("obs_build_hook", ROOT / "hatch_build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_build_packages_every_served_renderer_file_and_each_npm_package_licence(hook) -> None:
    from obs.diagram import RENDERERS

    files = hook.diagram_files(ROOT)

    assert {file for renderer in RENDERERS.values() for file in renderer.files.values()} < set(files)
    assert {"mermaid/LICENSE", "@plantuml/core/LICENSE", "@fontsource/arimo/LICENSE"} < set(files)


def test_a_build_without_npm_names_the_lockfile_and_the_remedy(hook, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(hook.shutil, "which", lambda name: None)

    with pytest.raises(hook.BuildError) as failure:
        hook.build_diagrams(ROOT)

    assert (failure.value.source, failure.value.field) == (LOCKFILE, "npm pack")
    assert "Node.js" in failure.value.remedy


def test_a_failed_npm_pack_names_the_lockfile_and_what_npm_said(hook, monkeypatch) -> None:
    monkeypatch.setattr(hook.shutil, "which", lambda name: "/fake/bin/npm")

    def npm(command, cwd, **_):
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="npm said why\n")

    with pytest.raises(hook.BuildError) as failure:
        hook.build_diagrams(ROOT, run=npm)

    assert (failure.value.source, failure.value.field) == (LOCKFILE, "npm pack")
    assert "npm said why" in str(failure.value)


def test_the_build_fetches_only_the_pinned_tarballs_of_the_served_packages(hook, monkeypatch) -> None:
    """npm ci installed the renderers' whole dependency tree (about 160 MB) to ship a few files; the
    build fetches only the tarballs of the packages it serves files from, at their pinned versions."""
    monkeypatch.setattr(hook.shutil, "which", lambda name: "/fake/bin/npm")
    lock = json.loads(LOCKFILE.read_text(encoding="utf-8"))["packages"]
    commands = []

    def npm(command, cwd, **_):
        commands.append(command)
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="stop here")

    with pytest.raises(hook.BuildError):
        hook.build_diagrams(ROOT, run=npm)

    assert len(commands) == 1
    assert commands[0][:2] == ["/fake/bin/npm", "pack"]
    assert sorted(argument for argument in commands[0] if "@" in argument[1:]) == sorted(
        f"{name}@{lock[f'node_modules/{name}']['version']}" for name in ("@fontsource/arimo", "@plantuml/core", "mermaid"))


def test_a_tarball_that_is_not_the_pinned_one_names_its_integrity(hook, monkeypatch) -> None:
    monkeypatch.setattr(hook.shutil, "which", lambda name: "/fake/bin/npm")

    def npm(command, cwd, **_):
        destination = Path(command[command.index("--pack-destination") + 1])
        packed = []
        for spec in command[command.index("--pack-destination") + 2:]:
            filename = f"{spec.lstrip('@').replace('/', '-')}.tgz"
            (destination / filename).write_bytes(b"not the pinned tarball")
            packed.append({"filename": filename})
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(packed), stderr="")

    with pytest.raises(hook.BuildError) as failure:
        hook.build_diagrams(ROOT, run=npm)

    assert failure.value.source == LOCKFILE
    assert failure.value.field in {"packages.node_modules/@fontsource/arimo.integrity",
                                   "packages.node_modules/@plantuml/core.integrity",
                                   "packages.node_modules/mermaid.integrity"}


def test_a_tarball_without_a_served_file_names_the_lockfile_and_the_file(hook, monkeypatch) -> None:
    import base64
    import hashlib
    import io
    import tarfile

    monkeypatch.setattr(hook.shutil, "which", lambda name: "/fake/bin/npm")
    lock = json.loads(LOCKFILE.read_text(encoding="utf-8"))["packages"]
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        tar.addfile(tarfile.TarInfo("package/package.json"), io.BytesIO(b""))
    empty = buffer.getvalue()
    integrity = "sha512-" + base64.b64encode(hashlib.sha512(empty).digest()).decode()
    monkeypatch.setattr(hook, "_lockfile_packages",
                        lambda lockfile: {key: {**entry, "integrity": integrity} for key, entry in lock.items()})

    def npm(command, cwd, **_):
        destination = Path(command[command.index("--pack-destination") + 1])
        packed = []
        for spec in command[command.index("--pack-destination") + 2:]:
            filename = f"{spec.lstrip('@').replace('/', '-')}.tgz"
            (destination / filename).write_bytes(empty)
            packed.append({"filename": filename})
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(packed), stderr="")

    with pytest.raises(hook.BuildError) as failure:
        hook.build_diagrams(ROOT, run=npm)

    assert failure.value.source == LOCKFILE
    assert failure.value.field == hook.diagram_files(ROOT)[0]


def test_the_build_streams_only_the_listed_files_and_stops_reading_once_it_has_them(hook, monkeypatch,
                                                                                    tmp_path) -> None:
    """The build reads a pinned tarball as a stream and extracts only the files it lists, so it
    neither indexes nor reads the members it does not ship: a tarball whose bytes break off after
    the listed files still builds, from its integrity-checked bytes."""
    import base64
    import hashlib
    import io
    import os
    import tarfile

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in (("package/LICENSE", b"licence"), ("package/dist/served.js", b"served"),
                           ("package/rest.bin", os.urandom(1 << 20))):
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    broken_off = buffer.getvalue()[:len(buffer.getvalue()) // 2]
    package = tmp_path / "package"
    package.mkdir()
    integrity = "sha512-" + base64.b64encode(hashlib.sha512(broken_off).digest()).decode()
    (package / "package-lock.json").write_text(json.dumps(
        {"packages": {"node_modules/renderer": {"version": "1.0.0", "integrity": integrity}}}), encoding="utf-8")
    monkeypatch.setattr(hook.shutil, "which", lambda name: "/fake/bin/npm")

    def npm(command, cwd, **_):
        destination = Path(command[command.index("--pack-destination") + 1])
        (destination / "renderer-1.0.0.tgz").write_bytes(broken_off)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps([{"filename": "renderer-1.0.0.tgz"}]),
                                           stderr="")

    work = tmp_path / "work"
    work.mkdir()
    installed = hook.pinned_files(package, ["renderer/LICENSE", "renderer/dist/served.js"], work, run=npm)

    assert sorted(path.relative_to(installed).as_posix() for path in installed.rglob("*") if path.is_file()) == [
        "renderer/LICENSE", "renderer/dist/served.js"]
    assert (installed / "renderer" / "dist" / "served.js").read_bytes() == b"served"


def test_the_build_replaces_the_capability_reference_atomically_and_leaves_a_current_one_untouched(
        hook, monkeypatch, tmp_path) -> None:
    """A build of the package runs while the suite's parts read the shipped reference (the html
    part's `uv build`, an editable rebuild); obs-document's reader, polling it, never finds a
    partial file, and a build whose reference is current does not write it at all."""
    import shutil
    import threading

    from obs.document import DocumentError, read_capability_reference
    from obs.output import replace_file

    monkeypatch.setattr(hook, "build_diagrams", lambda root: [])
    shutil.copytree(ROOT / "spec" / "capabilities", tmp_path / "spec" / "capabilities")
    reference = tmp_path / hook.CAPABILITY_REFERENCE
    reference.parent.mkdir(parents=True)
    build = hook.PackageDataHook.__new__(hook.PackageDataHook)
    build.root = str(tmp_path)
    build.initialize("standard", {"artifacts": []})
    current = reference.read_bytes()
    stale = json.dumps({**json.loads(current), "capabilities": []}, indent=2).encode()

    partial_reads, done = [], threading.Event()

    def read() -> None:
        while not done.is_set():
            try:
                read_capability_reference(reference)
            except DocumentError as error:
                partial_reads.append(str(error))

    reader = threading.Thread(target=read)
    reader.start()
    try:
        for _ in range(50):
            staged = reference.with_name("stale")
            staged.write_bytes(stale)
            replace_file(staged, reference)
            stale_file = reference.stat()
            build.initialize("standard", {"artifacts": []})
            assert reference.stat().st_ino != stale_file.st_ino, "the build rewrote the reference in place"
    finally:
        done.set()
        reader.join()

    assert partial_reads == []
    unchanged = reference.stat()
    build.initialize("standard", {"artifacts": []})
    assert reference.read_bytes() == current
    assert (reference.stat().st_ino, reference.stat().st_mtime_ns) == (unchanged.st_ino, unchanged.st_mtime_ns)
    assert sorted(path.name for path in reference.parent.iterdir()) == [reference.name]
