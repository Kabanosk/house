"""Git plumbing for the guard rules: contest root, repo-relative paths, status."""

import subprocess
from pathlib import Path


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    """Run `git *args` in `cwd`, capturing text output; never raises on a non-zero exit."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)


def contest_root(cwd: Path) -> Path | None:
    """Find the main checkout (the one holding `.house/`) that `cwd` belongs to, also from a task worktree anywhere.

    Args:
        cwd: Any directory (or file path) inside the contest checkout or inside one of its git worktrees,
            including worktrees that live outside the contest directory. Relative paths are resolved.

    Returns:
        Absolute path of the contest checkout, or None when `cwd` is not part of a house contest.
    """
    cwd = Path(cwd).resolve()
    for d in (cwd, *cwd.parents):
        if (d / ".house").is_dir() and (d / ".git").is_dir():  # a worktree has a .git *file* and its own
            return d                                             # tracked copy of .house/: keep looking
        if (d / ".git").is_file():
            break
    r = _git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir") if cwd.is_dir() else None
    if r and r.returncode == 0:
        main = Path(r.stdout.strip()).parent
        if (main / ".house").is_dir():
            return main.resolve()
    return None


def repo_relative(path: str, cwd: Path, contest: Path) -> str | None:
    """Express `path` relative to the checkout it lives in (the contest checkout or one of its worktrees).

    Args:
        path: File path as a tool received it: absolute, or relative to `cwd`. It need not exist.
        cwd: Directory that a relative `path` is resolved against.
        contest: Contest checkout root, as returned by `contest_root`.

    Returns:
        Path relative to the contest checkout, or to the task worktree under `<contest>/.worktrees/<name>/` (or an
        external worktree of the same repo) that contains it. None when the path is outside the contest or is a
        worktree directory itself.
    """
    p = Path(path)
    p = (p if p.is_absolute() else Path(cwd) / p).resolve()
    contest = contest.resolve()
    worktrees = contest / ".worktrees"
    if p.is_relative_to(worktrees):
        parts = p.relative_to(worktrees).parts
        return str(Path(*parts[1:])) if len(parts) > 1 else None
    if p.is_relative_to(contest):
        return str(p.relative_to(contest))
    top = _git(p.parent if p.parent.is_dir() else Path(cwd), "rev-parse", "--show-toplevel")
    if top.returncode == 0 and contest_root(Path(top.stdout.strip())) == contest:
        return str(p.relative_to(Path(top.stdout.strip()).resolve()))
    return None


def _status(cwd: Path) -> list[tuple[str, str]]:
    """Parse `git status --porcelain -z` in `cwd` into [(two-letter XY code, path)]; renames give the new path."""
    out = _git(cwd, "-c", "core.quotePath=false", "status", "--porcelain", "-z", "--untracked-files=all").stdout
    entries, result, skip = out.split("\0"), [], False
    for e in entries:
        if skip:  # the source path of a rename/copy entry
            skip = False
            continue
        if len(e) > 3:
            result.append((e[:2], e[3:]))
            skip = e[0] in "RC"
    return result


def _toplevel(cwd: Path) -> Path:
    """Root of the git checkout `cwd` is in (the base of the paths `git status` prints); `cwd` when not a repo."""
    return Path(_git(cwd, "rev-parse", "--show-toplevel").stdout.strip() or cwd).resolve()
