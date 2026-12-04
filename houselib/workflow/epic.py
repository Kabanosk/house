"""Epics: one Linear issue = one branch = one pull request.

Tasks (`.house/tasks/T###-*.md`) carry `epic: KAB-12`, the key of a Linear parent issue. Their branches are merged by
`house merge` into the epic's branch, not into `main`; when every task of the epic is merged, `house epic ship`
pushes the epic branch and opens ONE pull request (squash-merged on GitHub, see `repo_settings`). Tasks without
`epic` keep the old behaviour (merged straight into the contest's current branch).

Used by: `house epic start|status|ship <contest> KEY` (coordinator) and `house merge` (to find the target checkout).
Layout: the epic branch is `<key lowercase>-<slug>` (the key at the front links the PR to the Linear issue) and lives
in `<contest>/.worktrees/epic-<key lowercase>`.
"""
import re
import subprocess
from pathlib import Path

from ..common.fm import parse_frontmatter

KEY_RE = re.compile(r"^[A-Z][A-Z0-9]*-[0-9]+$")
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
FINISHED = ("merged", "done")


def _run(cmd: list[str], cwd: Path, run) -> subprocess.CompletedProcess:
    return run(cmd, cwd=cwd, capture_output=True, text=True, check=False)


def worktree_path(contest: Path, key: str) -> Path:
    """Where the checkout of epic `key` lives (it may not exist yet)."""
    return contest / ".worktrees" / f"epic-{key.lower()}"


def task_epic(task_file: Path) -> str | None:
    """The `epic` key of a task file, or None (no field, or not a valid key)."""
    try:
        meta, _ = parse_frontmatter(task_file.read_text())
    except (OSError, ValueError):
        return None
    key = meta.get("epic")
    return key if isinstance(key, str) and KEY_RE.fullmatch(key) else None


def tasks_of(checkout: Path, key: str) -> list[tuple[str, str]]:
    """`(task id, status)` of every task with `epic: key`, read from the checkout's `.house/tasks`."""
    found = []
    for path in sorted((checkout / ".house" / "tasks").glob("T*-*.md")):
        if task_epic(path) == key:
            meta, _ = parse_frontmatter(path.read_text())
            found.append((path.name.split("-", 1)[0], str(meta.get("status"))))
    return found


def target_for(contest: Path, task_id: str) -> Path:
    """Checkout that a task's merge goes into: its epic's worktree, or `contest` when it has no epic.

    Raises:
        ValueError: The task has an epic but the epic was not started (`house epic start`).
    """
    files = sorted((contest / ".house" / "tasks").glob(f"{task_id}-*.md"))
    key = task_epic(files[0]) if files else None
    if key is None:
        return contest
    wt = worktree_path(contest, key)
    if not wt.is_dir():
        raise ValueError(f"{task_id} belongs to epic {key}, which has no worktree; run: house epic start <contest> {key} <slug>")
    return wt


def start(contest: Path, key: str, slug: str, run=subprocess.run) -> tuple[Path, str]:
    """Create the epic branch and worktree from the contest's current branch.

    Returns:
        `(worktree path, branch name)`.

    Raises:
        ValueError: Bad key or slug, or the epic already has a worktree.
        RuntimeError: git refused.
    """
    if not KEY_RE.fullmatch(key):
        raise ValueError(f"invalid epic key {key!r}: use the Linear issue key, e.g. KAB-12")
    if not SLUG_RE.fullmatch(slug):
        raise ValueError(f"invalid slug {slug!r}: lowercase words separated by single hyphens")
    wt = worktree_path(contest, key)
    if wt.exists():
        raise ValueError(f"epic {key} already has a worktree at {wt}")
    branch = f"{key.lower()}-{slug}"
    r = _run(["git", "worktree", "add", "-b", branch, str(wt)], contest, run)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return wt, branch


def status(contest: Path, key: str) -> list[tuple[str, str]]:
    """Tasks of the epic and their statuses, as seen in the epic's checkout (the contest when it has none)."""
    wt = worktree_path(contest, key)
    return tasks_of(wt if wt.is_dir() else contest, key)


def ship(contest: Path, key: str, title: str, run=subprocess.run) -> str:
    """Push the epic branch and open its pull request against the contest's main branch.

    Args:
        contest: Contest checkout (on the main branch).
        key: Epic key.
        title: PR title, usually `KAB-12 <epic name>`; it becomes the squash commit title.

    Returns:
        The PR URL printed by `gh`.

    Raises:
        ValueError: The epic is not started, has no tasks, or has tasks that are not `merged`/`done`, or its
            checkout has uncommitted changes.
        RuntimeError: `git push` or `gh pr create` failed.
    """
    wt = worktree_path(contest, key)
    if not wt.is_dir():
        raise ValueError(f"epic {key} has no worktree; run: house epic start <contest> {key} <slug>")
    tasks = tasks_of(wt, key)
    if not tasks:
        raise ValueError(f"epic {key} has no tasks (set `epic: {key}` in the task files)")
    open_ = [f"{t} ({s})" for t, s in tasks if s not in FINISHED]
    if open_:
        raise ValueError("epic not finished, tasks still open: " + ", ".join(open_))
    if _run(["git", "status", "--porcelain"], wt, run).stdout.strip():
        raise ValueError(f"uncommitted changes in {wt}; commit them first")
    branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], wt, run).stdout.strip()
    base = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], contest, run).stdout.strip()
    r = _run(["git", "push", "-u", "origin", branch], wt, run)
    if r.returncode != 0:
        raise RuntimeError("git push failed: " + r.stderr.strip())
    body = f"Linear: {key}\n\nTasks:\n" + "".join(f"- {t} ({s})\n" for t, s in tasks)
    pr = _run(["gh", "pr", "create", "--base", base, "--head", branch, "--title", title, "--body", body], wt, run)
    if pr.returncode != 0:
        raise RuntimeError("gh pr create failed: " + pr.stderr.strip())
    return pr.stdout.strip().splitlines()[-1]
