"""The release proof of the core: its public surface against the last release, before the tag.

Reader: whoever changes the core's release, or its public names, commands or options.

architecture "Release proof" owns the rules; this module reads them from the code without running
it. The surface is each public name of a public module of `src/obs`, with a function's or a
class's parameters, and each `obs-*` command of `pyproject.toml` with the subcommands and options
of the module its entry names. A name whose docstring, or a command or option whose help, starts
with "Deprecated" is marked deprecated.

`python -m obs.release_proof kind --base <rev>` prints the kind the release states, `obs.version`
of `se.yaml` against the release `<rev>` names, a tag `v<version>`, or the version its `se.yaml` states: major, minor, patch, or none where it is the same.
`python -m obs.release_proof check --base <rev> [--kind K]` diffs the surface of the working tree
against that of `<rev>` and refuses each break the kind does not allow. Exit code 0 passed, 1
refused, 2 the base cannot be read.
"""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

PACKAGE = "src/obs/"
KINDS = ("major", "minor", "patch")
ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Parameter:
    name: str
    positional: bool
    defaulted: bool


@dataclass(frozen=True)
class Entry:
    """One entry of the surface: its parameters (None for a constant, a command or an option) and
    whether it is marked deprecated."""
    parameters: tuple[Parameter, ...] | None
    deprecated: bool


def _deprecated(text: str | None) -> bool:
    return bool(text) and text.lstrip().lower().startswith("deprecated")


def _parameters(arguments: ast.arguments, skip_first: bool = False) -> tuple[Parameter, ...]:
    positional = [*arguments.posonlyargs, *arguments.args][1 if skip_first else 0:]
    first_default = len([*arguments.posonlyargs, *arguments.args]) - len(arguments.defaults)
    offset = 1 if skip_first else 0
    found = [Parameter(item.arg, True, index + offset >= first_default) for index, item in enumerate(positional)]
    found += [Parameter(item.arg, False, default is not None)
              for item, default in zip(arguments.kwonlyargs, arguments.kw_defaults)]
    return tuple(found)


def _class_parameters(node: ast.ClassDef) -> tuple[Parameter, ...]:
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "__init__":
            return _parameters(item.args, skip_first=True)
    decorated = any((d.id if isinstance(d, ast.Name) else getattr(d, "attr", getattr(getattr(d, "func", None), "id", "")))
                    == "dataclass" for d in node.decorator_list)
    if decorated:
        return tuple(Parameter(item.target.id, True, item.value is not None) for item in node.body
                     if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name))
    return ()


def _module_names(tree: ast.Module) -> dict[str, Entry]:
    exported = None
    found: dict[str, Entry] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found[node.name] = Entry(_parameters(node.args), _deprecated(ast.get_docstring(node)))
        elif isinstance(node, ast.ClassDef):
            found[node.name] = Entry(_class_parameters(node), _deprecated(ast.get_docstring(node)))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    if target.id == "__all__" and isinstance(node.value, (ast.List, ast.Tuple)):
                        exported = {item.value for item in node.value.elts if isinstance(item, ast.Constant)}
                    found.setdefault(target.id, Entry(None, False))
    if exported is not None:
        return {name: entry for name, entry in found.items() if name in exported}
    return {name: entry for name, entry in found.items() if not name.startswith("_")}


def _help(call: ast.Call) -> str | None:
    for keyword in call.keywords:
        if keyword.arg == "help":
            return "".join(node.value for node in ast.walk(keyword.value)
                           if isinstance(node, ast.Constant) and isinstance(node.value, str))
    return None


def _command_entries(command: str, tree: ast.Module) -> dict[str, Entry]:
    found = {command: Entry(None, False)}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args):
            continue
        first = node.args[0]
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            continue
        if node.func.attr == "add_parser" or (node.func.attr == "add_argument" and first.value.startswith("--")):
            key = f"{command} {first.value}"
            found[key] = Entry(None, found.get(key, Entry(None, False)).deprecated or _deprecated(_help(node)))
    return found


def _module(path: str) -> str | None:
    """The module name of a path under src/obs, or None where it or a package above it is private."""
    if not (path.startswith(PACKAGE) and path.endswith(".py")):
        return None
    parts = ["obs", *path[len(PACKAGE):-3].split("/")]
    if parts[-1] == "__init__":
        parts.pop()
    return None if any(part.startswith("_") for part in parts) else ".".join(parts)


def surface(files: Mapping[str, str]) -> dict[str, Entry]:
    """The surface of a tree, given as its paths (relative, with `/`) and their text."""
    entries: dict[str, Entry] = {}
    trees = {}
    for path in sorted(files):
        module = _module(path)
        if module is not None:
            trees[module] = ast.parse(files[path])
            entries.update({f"{module}.{name}": entry for name, entry in _module_names(trees[module]).items()})
    scripts = tomllib.loads(files.get("pyproject.toml", "")).get("project", {}).get("scripts", {})
    for command, target in sorted(scripts.items()):
        module = target.split(":", 1)[0]
        if module in trees:
            entries.update(_command_entries(command, trees[module]))
        else:
            entries[command] = Entry(None, False)
    return entries


def _broken(old: tuple[Parameter, ...], new: tuple[Parameter, ...]) -> bool:
    """Whether a call the old parameters allow may fail with the new ones."""
    by_name = {item.name: item for item in new}
    if any(item.name not in by_name or (item.defaulted and not by_name[item.name].defaulted) for item in old):
        return True
    old_positional = [item.name for item in old if item.positional]
    if [item.name for item in new if item.positional][:len(old_positional)] != old_positional:
        return True
    known = {item.name for item in old}
    return any(item.name not in known and not item.defaulted for item in new)


def refusals(base: Mapping[str, Entry], head: Mapping[str, Entry], kind: str | None) -> list[str]:
    """Each break of `head` against `base` that a release of `kind` may not make, one line each."""
    lines = []
    for name, entry in sorted(base.items()):
        if name not in head:
            if kind != "major":
                lines.append(f"{name}: removed, and the release kind {kind} is not major")
            if not entry.deprecated:
                lines.append(f"{name}: removed, but the last release did not mark it deprecated; "
                             "deprecate it in one release, remove it in a later major one")
        elif (kind != "major" and entry.parameters is not None and head[name].parameters is not None
              and _broken(entry.parameters, head[name].parameters)):
            lines.append(f"{name}: its signature changed, and the release kind {kind} is not major")
    return lines


def _version(settings: str) -> str:
    """`obs.version` of the text of a `se.yaml`, read as one line: the release workflow runs this module
    on a bare Python, which has no YAML reader."""
    section = re.search(r"^obs:\n((?:[ #].*\n|\n)*)", settings, re.MULTILINE)
    value = re.search(r"^  version: (\d+\.\d+\.\d+)$", section[1], re.MULTILINE) if section else None
    if value is None:
        raise ValueError("se.yaml: obs.version is no <major>.<minor>.<patch>")
    return value[1]


def _base_version(root: Path, base: str) -> str:
    """The version of the release ``base``: the one its tag names, else its commit's `se.yaml` states."""
    tag = re.fullmatch(r"v(\d+\.\d+\.\d+)", base)
    return tag[1] if tag else _version(_git(root, "show", f"{base}:se.yaml"))


def release_kind(base: str, version: str) -> str | None:
    """The kind a release of `version` after `base` states, as architecture "Release proof" says."""
    old, new = (tuple(int(part) for part in value.split(".")) for value in (base, version))
    if new == old:
        return None
    if new[0] > old[0] or (old[0] == 0 and new[1] > old[1]):
        return "major"
    return "minor" if new[:2] != old[:2] else "patch"


def worktree_files(root: Path) -> dict[str, str]:
    """The files the surface reads, from a checkout's working tree."""
    files = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
             for path in (root / "src" / "obs").rglob("*.py")}
    files["pyproject.toml"] = (root / "pyproject.toml").read_text(encoding="utf-8")
    return files


def _git(root: Path, *arguments: str) -> str:
    return subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, text=True, check=True,
                          encoding="utf-8").stdout


def revision_files(root: Path, revision: str) -> dict[str, str]:
    """The files the surface reads, from a commit of the checkout."""
    paths = _git(root, "ls-tree", "-r", "--name-only", revision, "--", "src/obs", "pyproject.toml").split()
    return {path: _git(root, "show", f"{revision}:{path}") for path in paths
            if path.endswith(".py") or path == "pyproject.toml"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m obs.release_proof", description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="the checkout; default: this one")
    commands = parser.add_subparsers(dest="command", required=True)
    kind = commands.add_parser("kind", help="print the kind the release states against --base")
    kind.add_argument("--base", required=True, help="the last release's tag or commit")
    check = commands.add_parser("check", help="refuse each break of the surface the kind does not allow")
    check.add_argument("--base", required=True, help="the last release's tag or commit")
    check.add_argument("--kind", choices=KINDS, help="the release kind; default: the one se.yaml states")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.root
    try:
        stated = release_kind(_base_version(root, args.base),
                              _version((root / "se.yaml").read_text(encoding="utf-8")))
        base = None if args.command == "kind" else surface(revision_files(root, args.base))
    except (subprocess.CalledProcessError, ValueError) as error:
        print(f"release-proof: the base {args.base} cannot be read: {getattr(error, 'stderr', None) or error}",
              file=sys.stderr)
        return 2
    if args.command == "kind":
        print(stated or "none")
        return 0
    kind = args.kind or stated
    lines = refusals(base, surface(worktree_files(root)), kind)
    for line in lines:
        print(f"release-proof: refused: {line}")
    print(f"release-proof: {'refused' if lines else 'passed'}, the surface against {args.base} for a {kind or "none"} release")
    return 1 if lines else 0


if __name__ == "__main__":
    raise SystemExit(main())
