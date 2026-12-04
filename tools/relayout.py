#!/usr/bin/env python3
"""Throwaway script for the package-layout refactor (docs/plans/2026-11-17-package-layout.md, T1).

Rewrites imports, `mock.patch` strings and module paths in comments after files were moved with `git mv`.
Set `MOVES` (old module -> new dotted module) and `FUNCS` ((old module, function) -> new dotted module) for the
phase, then run:

    tools/relayout.py            # print a unified diff and the reports, change nothing
    tools/relayout.py --apply    # rewrite files in place
    tools/relayout.py --check    # exit 1 if a rewrite is pending or a moved function is still used through its old module

Rules (spec §6.1): the local name of a module never changes (`from . import signalstore` becomes
`from .signal import store as signalstore`); relative and absolute imports are both handled; strings and comments
that name `houselib.<old>` or `houselib/<old>.py` are rewritten on a segment boundary; a name used both before and
after (`signal` -> `signal.client`) is rewritten only when the next segment is not already a submodule of the new
package, so a second run changes nothing.

A file that appears as a value of `MOVES` is a file moved in this phase: its level-1 relative imports are read the
way they were written in the flat `houselib/` (relative to the root), then written relative to the new location.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --- phase tables (edit per phase) -------------------------------------------------------------------------------
MOVES: dict[str, str] = {"fm": "common.fm", "gitutil": "common.gitutil"}
FUNCS: dict[tuple[str, str], str] = {}
# ------------------------------------------------------------------------------------------------------------------

DEFAULT_PATHS = ("houselib", "bin", "tests")
SKIP_FILES = {"tests/test_relayout.py"}
MAX_LINE = 120


@dataclass
class Config:
    moves: dict[str, str] = field(default_factory=dict)
    funcs: dict[tuple[str, str], str] = field(default_factory=dict)

    @property
    def new_modules(self) -> set[str]:
        return set(self.moves.values()) | set(self.funcs.values())


class Unsupported(Exception):
    """A statement the script will not rewrite by itself (needs a hand fix)."""


def _offset_table(src: str) -> list[int]:
    starts, pos = [], 0
    for line in src.splitlines(keepends=True):
        starts.append(pos)
        pos += len(line)
    starts.append(pos)
    return starts


def _abs_offset(src_lines: list[str], starts: list[int], lineno: int, col: int) -> int:
    line = src_lines[lineno - 1]
    return starts[lineno - 1] + len(line.encode("utf-8")[:col].decode("utf-8"))


def file_package(rel: Path) -> tuple[list[str], list[str]] | None:
    """(module parts, package parts) of a file under houselib/, else None."""
    if not rel.parts or rel.parts[0] != "houselib":
        return None
    parts = list(rel.with_suffix("").parts[1:])
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
        return parts, parts
    return parts, parts[:-1]


def _ref(target_pkg: list[str], file_pkg: list[str] | None) -> str:
    """Module reference to a package from a file: relative inside houselib/, absolute elsewhere."""
    if file_pkg is None:
        return ".".join(["houselib", *target_pkg])
    common = 0
    for a, b in zip(file_pkg, target_pkg):
        if a != b:
            break
        common += 1
    level = len(file_pkg) - common + 1
    return "." * level + ".".join(target_pkg[common:])


def _render(module: str, items: list[tuple[str, str | None]]) -> str:
    names = ", ".join(n if not a or a == n else f"{n} as {a}" for n, a in items)
    line = f"from {module} import {names}"
    if len(line) <= MAX_LINE:
        return line
    body = "".join(f"    {n if not a or a == n else f'{n} as {a}'},\n" for n, a in items)
    return f"from {module} import (\n{body})"


def _resolve(node: ast.ImportFrom, rel: Path, moved: bool) -> str | None:
    """Dotted module (relative to houselib/, '' for the root) an ImportFrom points at, or None if not houselib."""
    fp = file_package(rel)
    module = node.module or ""
    if node.level == 0:
        if module == "houselib":
            return ""
        if module.startswith("houselib."):
            return module[len("houselib."):]
        return None
    if fp is None:
        return None
    _, pkg = fp
    if node.level == 1 and moved:
        base: list[str] = []  # written in the flat houselib/
    else:
        base = pkg[: len(pkg) - (node.level - 1)] if node.level - 1 <= len(pkg) else []
    return ".".join([*base, *([module] if module else [])])


def _rewrite_importfrom(node: ast.ImportFrom, rel: Path, cfg: Config, moved: bool) -> list[str] | None:
    absmod = _resolve(node, rel, moved)
    if absmod is None:
        return None
    fp = file_package(rel)
    file_pkg = fp[1] if fp else None
    keep: list[tuple[str, str | None]] = []
    groups: dict[str, list[tuple[str, str | None]]] = {}
    changed = False

    def add(mod: str, name: str, alias: str | None) -> None:
        groups.setdefault(mod, []).append((name, alias))

    for a in node.names:
        name, asname = a.name, a.asname
        if absmod == "":
            new = cfg.moves.get(name)
            if new is None:
                keep.append((name, asname))
                continue
            pkg, _, last = new.rpartition(".")
            add(_ref(pkg.split(".") if pkg else [], file_pkg), last, asname or (name if last != name else None))
            changed = True
            continue
        if (absmod, name) in cfg.funcs:
            target = cfg.funcs[(absmod, name)]
            add(_ref_module(target, file_pkg), name, asname)
            changed = True
            continue
        if absmod in cfg.moves:
            new = cfg.moves[absmod]
            if new.startswith(absmod + ".") and f"{absmod}.{name}" in cfg.new_modules:
                keep.append((name, asname))  # already a submodule of the new package
                continue
            add(_ref_module(new, file_pkg), name, asname)
            changed = True
            continue
        keep.append((name, asname))
    if not changed:
        return None
    out: list[str] = []
    if keep:
        mod_text = "." * node.level + (node.module or "")
        out.append(_render(mod_text, keep))
    for mod, items in groups.items():
        out.append(_render(mod, items))
    return out


def _ref_module(dotted: str, file_pkg: list[str] | None) -> str:
    """Reference to a module (not a package): relative or absolute path text."""
    parts = dotted.split(".")
    if file_pkg is None:
        return ".".join(["houselib", *parts])
    common = 0
    for a, b in zip(file_pkg, parts):
        if a != b:
            break
        common += 1
    level = len(file_pkg) - common + 1
    rest = parts[common:]
    return "." * level + ".".join(rest)


def _text_rules(text: str, cfg: Config) -> str:
    """Rules 5-7: strings, comments and docstrings that name `houselib.<old>` or `houselib/<old>.py`."""
    if not cfg.moves and not cfg.funcs:
        return text
    olds = sorted({o for o in cfg.moves} | {o for o, _ in cfg.funcs}, key=len, reverse=True)
    alt = "|".join(re.escape(o) for o in olds)
    dotted = re.compile(rf"houselib\.({alt})(?![A-Za-z0-9_])(?:\.([A-Za-z_][A-Za-z0-9_]*))?")
    pathre = re.compile(rf"houselib/({alt})\.py(?![A-Za-z0-9_])")

    def dotted_sub(m: re.Match) -> str:
        old, rest = m.group(1), m.group(2)
        if rest and (old, rest) in cfg.funcs:
            return f"houselib.{cfg.funcs[(old, rest)]}.{rest}"
        new = cfg.moves.get(old)
        if new is None:
            return m.group(0)
        if rest and new.startswith(old + ".") and f"{old}.{rest}" in cfg.new_modules:
            return m.group(0)
        return f"houselib.{new}" + (f".{rest}" if rest else "")

    def path_sub(m: re.Match) -> str:
        new = cfg.moves.get(m.group(1))
        return m.group(0) if new is None else "houselib/" + new.replace(".", "/") + ".py"

    return pathre.sub(path_sub, dotted.sub(dotted_sub, text))


def moved_uses(tree: ast.AST, rel: Path, cfg: Config, moved: bool) -> list[str]:
    """Rule 4: `<old module>.<moved function>` through a local name bound to the old module (report only)."""
    if not cfg.funcs:
        return []
    ident: dict[str, set[str]] = {}
    for old in {o for o, _ in cfg.funcs}:
        ident[old] = {old, cfg.moves.get(old, old)}
    bound: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            absmod = _resolve(node, rel, moved)
            if absmod is None:
                continue
            for a in node.names:
                full = f"{absmod}.{a.name}" if absmod else a.name
                for old, names in ident.items():
                    if full in names:
                        bound[a.asname or a.name] = old
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in bound:
            key = (bound[node.value.id], node.attr)
            if key in cfg.funcs:
                found.append(f"{rel}:{node.lineno}: {node.value.id}.{node.attr} moved to houselib.{cfg.funcs[key]}")
    return found


def rewrite_source(src: str, rel: Path, cfg: Config) -> tuple[str, list[str]]:
    """Return (new source, reports). Raises Unsupported when a statement needs a hand fix."""
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        raise Unsupported(f"{rel}: {exc}") from exc
    fp = file_package(rel)
    moved = bool(fp) and ".".join(fp[0]) in set(cfg.moves.values())
    lines = src.splitlines(keepends=True)
    starts = _offset_table(src)
    edits: list[tuple[int, int, str]] = []
    spans: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        start = _abs_offset(lines, starts, node.lineno, node.col_offset)
        end = _abs_offset(lines, starts, node.end_lineno, node.end_col_offset)
        spans.append((start, end))
        new = _rewrite_importfrom(node, rel, cfg, moved)
        if new is None:
            continue
        old_text = src[start:end]
        if "#" in old_text:
            raise Unsupported(f"{rel}:{node.lineno}: import with a comment inside, rewrite by hand")
        line_start = src.rfind("\n", 0, start) + 1
        prefix = src[line_start:start]
        if prefix.strip():
            text = "; ".join(s.replace("\n", " ") for s in new)
        else:
            text = ("\n" + prefix).join(new)
        edits.append((start, end, text))
    # text rules on everything outside import statements
    spans.sort()
    pos = 0
    for s, e in [*spans, (len(src), len(src))]:
        chunk = src[pos:s]
        new_chunk = _text_rules(chunk, cfg)
        if new_chunk != chunk:
            edits.append((pos, s, new_chunk))
        pos = e
    out = src
    for s, e, t in sorted(edits, reverse=True):
        out = out[:s] + t + out[e:]
    return out, moved_uses(tree, rel, cfg, moved)


def _ruff(args: list[str], text: str, name: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ruff", "check", "--quiet", "--stdin-filename", name, *args, "-"], input=text,
                          capture_output=True, text=True, check=False)


def sort_imports(old: str, new: str, name: str) -> str:
    """Re-sort import blocks of a file that had none unsorted before the rewrite (keeps the ruff count)."""
    if "I001" in _ruff(["--select", "I001", "--output-format", "concise"], old, name).stdout:
        return new
    fixed = _ruff(["--select", "I001", "--fix"], new, name)
    return fixed.stdout if fixed.stdout else new


def iter_files(root: Path, paths: tuple[str, ...]):
    for p in paths:
        base = root / p
        files = [base] if base.is_file() else sorted(f for f in base.rglob("*") if f.is_file())
        for f in files:
            if "__pycache__" in f.parts or f.relative_to(root).as_posix() in SKIP_FILES:
                continue
            if f.suffix == ".py" or (f.parent.name == "bin" and not f.suffix and _is_python(f)):
                yield f


def _is_python(f: Path) -> bool:
    try:
        return f.read_text().startswith("#!/usr/bin/env python")
    except (UnicodeDecodeError, OSError):
        return False


def run(root: Path, cfg: Config, paths: tuple[str, ...] = DEFAULT_PATHS, apply: bool = False, isort: bool = True):
    """Process files; return (diff text, reports, number of changed files)."""
    diffs, reports, changed = [], [], 0
    for f in iter_files(root, paths):
        rel = f.relative_to(root)
        src = f.read_text()
        new, rep = rewrite_source(src, rel, cfg)
        reports += rep
        if new == src:
            continue
        if isort:
            new = sort_imports(src, new, str(rel))
        changed += 1
        diffs.append("".join(difflib.unified_diff(src.splitlines(keepends=True), new.splitlines(keepends=True),
                                                  f"a/{rel}", f"b/{rel}")))
        if apply:
            f.write_text(new)
    return "".join(diffs), reports, changed


def main(argv: list[str], root: Path | None = None, cfg: Config | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("paths", nargs="*", default=list(DEFAULT_PATHS))
    args = ap.parse_args(argv)
    root = root or Path(__file__).resolve().parents[1]
    try:
        diff, reports, changed = run(root, cfg or Config(MOVES, FUNCS), tuple(args.paths),
                                     apply=args.apply and not args.check)
    except Unsupported as exc:
        print(f"relayout: {exc}", file=sys.stderr)
        return 1
    if not args.apply and not args.check and diff:
        sys.stdout.write(diff)
    for r in reports:
        print(f"relayout: {r}", file=sys.stderr)
    if args.check:
        if changed:
            print(f"relayout: {changed} file(s) would change", file=sys.stderr)
        return 1 if (changed or reports) else 0
    if args.apply:
        print(f"relayout: {changed} file(s) rewritten", file=sys.stderr)
    return 1 if reports else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
