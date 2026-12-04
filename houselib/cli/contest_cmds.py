"""Layer 6: commands that create and maintain contest repos (new, adopt, sync, adapt, export, yc, repo-settings)."""
import sys
from pathlib import Path

from .. import yc
from ..contest import registry
from ..toolchain import adapters, repo_settings, scaffold
from ..workflow import export
from . import base


def cmd_new(args) -> int:
    """Implement `house new <name> [--repo URL]`: scaffold a contest repo in `contests/<name>`.

    Args:
        args: Parsed arguments: `name` and `repo` (git URL to clone instead of `git init`, or None).

    Returns:
        0 when created; 1 on an invalid name, an existing contest or a git failure.
    """
    try:
        path = scaffold.new_contest(args.name, args.repo, repo_settings=repo_settings.apply)
    except (ValueError, FileExistsError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"created {path}")
    print(f"next: bin/house adapt {args.name}")
    return 0


def cmd_adopt(args) -> int:
    """Implement `house adopt <name> <path>`: attach an existing repo as a contest (symlink, adds `.house/`).

    Args:
        args: Parsed arguments: `name` and `path` (root of an existing git repository). Nothing is committed.

    Returns:
        0 when adopted; invalid names, non-repos and existing links raise and `main` reports them with exit code 1.
    """
    link = scaffold.adopt(args.name, Path(args.path), repo_settings=repo_settings.apply)
    print(f"adopted {link.resolve()} as {link}")
    print("added .house/ (nothing committed). Choose the branch, then:")
    print(f"  bin/house adapt {args.name}   # generates AGENTS.md, CLAUDE.md, .claude/ and commits them on the CURRENT branch")
    print("  note: teammates' tools read AGENTS.md/CLAUDE.md automatically if these land on a shared branch")
    return 0


def cmd_sync(args) -> int:
    """Implement `house sync`: clone contests listed in contests.yaml that are missing locally.

    Args:
        args: Parsed arguments (none used).

    Returns:
        0 always; contests without a URL are reported as local only.
    """
    entries = registry.load(base.HOUSE_ROOT / "contests.yaml")
    for name in registry.sync(base.HOUSE_ROOT):
        print(f"cloned {name}")
    for name, url in entries.items():
        if not url:
            print(f"local only (no URL in contests.yaml): {name}")
    return 0


def cmd_adapt(args) -> int:
    """Implement `house adapt <name>`: generate the Claude Code and Codex files for a contest.

    Args:
        args: Parsed arguments: `name`.

    Returns:
        0 on success; 1 when the contest has no `.house/` (run `house new`/`house adopt` first).
    """
    target = base.contest_dir(args.name)
    if not (target / ".house").is_dir():
        print(f"error: {target} is not a house contest (run: bin/house new {args.name})", file=sys.stderr)
        return 1
    res = adapters.adapt(target)
    for path in res.written:
        print(f"wrote {path.relative_to(target)}")
    for warning in res.warnings:
        print(f"! {warning}")
    return 0


def cmd_export(args) -> int:
    """Implement `house export <name> <dest> [--force]`: write a clean public copy of a contest.

    Args:
        args: Parsed arguments: `name`, `dest` (empty or missing directory) and `force` (export even when the
            secret scan has hits).

    Returns:
        0 when exported; 1 when the contest is not a repo, `dest` is not empty, or the secret scan blocked it.
    """
    target = base.contest_dir(args.name)
    if not (target / ".git").exists():
        print(f"error: {target} is not a contest repo", file=sys.stderr)
        return 1
    _, excluded = export.plan(target)
    try:
        files = export.export(target, Path(args.dest).resolve(), force=args.force)
    except export.ExportBlocked as e:
        print(f"blocked: {e}\nfix the files or re-run with --force if these are false positives", file=sys.stderr)
        return 1
    except FileExistsError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"exported {len(files)} files to {args.dest}")
    if excluded:
        print("excluded: " + ", ".join(excluded))
    return 0


def cmd_yc(args) -> int:
    """Implement `house yc <query...> [--limit N]`: search the Y Combinator company directory.

    Args:
        args: Parsed arguments: `query` (list of words) and `limit` (default 15).

    Returns:
        0 always; prints matching companies, or "no YC companies match". Network failures with no cache are
        reported by `main` with exit code 1.
    """
    hits = yc.search(yc.load(), " ".join(args.query), limit=args.limit)
    if not hits:
        print("no YC companies match")
    for c in hits:
        print(yc.format_hit(c))
    return 0


def cmd_repo_settings(args) -> int:
    """Implement `house repo-settings <name>`: squash-only merging on the contest's GitHub repo.

    Args:
        args: Parsed arguments: `name`.

    Returns:
        0 when the settings were applied; 1 when not (the message says why and what to do by hand).
    """
    done, message = repo_settings.apply(base.contest_dir(args.name))
    print(message, file=sys.stdout if done else sys.stderr)
    return 0 if done else 1


def add_new(sub) -> None:
    """Register `house new`."""
    n = sub.add_parser("new", help="scaffold a contest repo in contests/<name>")
    n.add_argument("name")
    n.add_argument("--repo", help="clone this git URL instead of git init")
    n.set_defaults(func=cmd_new)


def add_adopt(sub) -> None:
    """Register `house adopt`."""
    ad = sub.add_parser("adopt", help="attach an existing contest repo in place (symlink in contests/, adds .house/)")
    ad.add_argument("name")
    ad.add_argument("path")
    ad.set_defaults(func=cmd_adopt)


def add_sync(sub) -> None:
    """Register `house sync`."""
    s = sub.add_parser("sync", help="clone contests listed in contests.yaml that are missing locally")
    s.set_defaults(func=cmd_sync)


def add_adapt(sub) -> None:
    """Register `house adapt`."""
    a = sub.add_parser("adapt", help="generate Claude Code / Codex files for a contest")
    a.add_argument("name")
    a.set_defaults(func=cmd_adapt)


def add_export(sub) -> None:
    """Register `house export`."""
    e = sub.add_parser("export", help="clean public copy of a contest (no .house, agent configs, secrets)")
    e.add_argument("name")
    e.add_argument("dest")
    e.add_argument("--force", action="store_true", help="export even if secret scan finds hits")
    e.set_defaults(func=cmd_export)


def add_yc(sub) -> None:
    """Register `house yc`."""
    y = sub.add_parser("yc", help="search the Y Combinator company directory (prior art / market check)")
    y.add_argument("query", nargs="+", help="what the idea does, in plain words")
    y.add_argument("--limit", type=int, default=15)
    y.set_defaults(func=cmd_yc)


def add_repo_settings(sub) -> None:
    """Register `house repo-settings`."""
    rs = sub.add_parser("repo-settings", help="GitHub repo: squash merge only, branches deleted after merge")
    rs.add_argument("name")
    rs.set_defaults(func=cmd_repo_settings)
