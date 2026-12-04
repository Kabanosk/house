"""After-the-fact checks on a task branch: frozen criteria and diff violations."""

import hashlib
import json
import subprocess
from pathlib import Path

from ..common.fm import parse_frontmatter
from .gitpaths import _git, _status
from .rules import FINISHED, _checks, _secret_file, looks_secret, protected_paths


def _sha(path: Path) -> str | None:
    """Return the SHA-256 hex digest of the file at `path`, or None when it is not a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _at_head(repo: Path, rel: str) -> str | None:
    """Return the content of `rel` at HEAD in `repo`, or None when HEAD does not have it."""
    r = _git(repo, "show", f"HEAD:{rel}")
    return r.stdout if r.returncode == 0 else None


def frozen_tampering(contest: Path) -> list[str]:
    """Find uncommitted changes in the contest checkout that only house itself may make.

    Compares the working tree with HEAD (house commits its own `.house/` changes at once, so any difference is
    a hand edit). Reports: an unreadable `.house/checks/*.json`; a changed `frozen` section there (legitimate only
    through `house check --freeze/--refreeze`); a task file `.house/tasks/T*-*.md` whose `status` was set to
    `merged` / `done` by hand (only `house merge` sets it). Used by `house merge` as a gate and by
    `diff_violations`.

    Args:
        contest: Contest checkout root.

    Returns:
        Human-readable messages, one per problem; an empty list means no tampering.
    """
    house = contest / ".house"
    found = []
    for path in sorted((house / "checks").glob("*.json")):
        rel = str(path.relative_to(contest))
        head = _at_head(contest, rel)
        try:
            now = json.loads(path.read_text())["frozen"]
            before = json.loads(head)["frozen"] if head else None
        except (ValueError, KeyError, TypeError):
            found.append(f"{rel} is unreadable")
            continue
        if before != now:
            found.append(f"frozen criteria in {rel} changed outside `house check --freeze/--refreeze`")
    for path in sorted((house / "tasks").glob("T*-*.md")):
        rel = str(path.relative_to(contest))
        try:
            now = parse_frontmatter(path.read_text())[0].get("status")
            head = _at_head(contest, rel)
            before = parse_frontmatter(head)[0].get("status") if head else None
        except ValueError:
            continue
        if now in FINISHED and before != now:
            found.append(f"{path.name.split('-', 1)[0]} set to `{now}` by hand (only house merge sets it)")
    return found


def _secrets_in_history(repo: Path, base: str) -> list[str]:
    """Paths that looked like secrets in ANY commit of base..HEAD (a later deletion does not remove them)."""
    found: set[str] = set()
    for commit in _git(repo, "rev-list", f"{base}..HEAD").stdout.split():
        names = _git(repo, "-c", "core.quotePath=false", "show", "--name-only", "--diff-filter=AM", "--format=", "-z",
                     commit).stdout.split("\0")
        for rel in filter(None, names):
            name = Path(rel).name
            if name.startswith(".env") and name != ".env.example":
                found.add(rel)
                continue
            blob = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=repo, capture_output=True, check=False)
            if blob.returncode == 0 and looks_secret(name, blob.stdout):
                found.add(rel)
    return sorted(found)


def diff_violations(contest: Path, task_id: str, worktree: Path) -> list[str]:
    """Report what a task branch changed that it must not, plus tampering in the contest checkout.

    Looks at everything the branch changed since its merge-base with the contest HEAD (commits and uncommitted
    or untracked files in the worktree). Reports: a protected file (see `protected_paths`) that changed (for the
    local scorer any change counts; for frozen tests a content different from the pinned hash counts); any file
    under `.house/` (workers write via `$HOUSE_DIR`); any changed file that looks like a secret; and everything
    `frozen_tampering` finds. Backs `house guard diff` (prints `VIOLATION <message>` per item) and the
    `house merge` gate (`refused by guard: ...`), so message texts are user-visible.

    Args:
        contest: Contest checkout root.
        task_id: Task id (e.g. "T001"); currently unused, kept for the caller's signature.
        worktree: The task's git worktree directory.

    Returns:
        Violation messages; an empty list means clean (exit 0 for the CLI).
    """
    main_head = _git(contest, "rev-parse", "HEAD").stdout.strip()
    base = _git(worktree, "merge-base", main_head, "HEAD").stdout.strip() or main_head
    changed = set(filter(None, _git(worktree, "-c", "core.quotePath=false", "diff", "--name-only", "-z", base,
                                    "HEAD").stdout.split("\0")))
    changed |= {p for _, p in _status(worktree)}
    found = []
    for rel, owner in protected_paths(contest).items():
        if rel in changed:
            pinned = (_checks(contest).get(owner, {}).get("frozen", {}).get("protected") or {}).get(rel)
            if owner == "local_scorer" or _sha(worktree / rel) != pinned:
                found.append(f"{rel} is protected ({owner}) and was changed on the branch")
    for rel in _secrets_in_history(worktree, base):
        found.append(f"{rel} held a secret in a commit on the branch (rewrite the branch history to drop it)")
    for rel in sorted(changed):
        if rel == ".house" or rel.startswith(".house/"):
            found.append(f"{rel}: task branches must not carry .house/ files (write via $HOUSE_DIR)")
        elif _secret_file(worktree / rel):
            found.append(f"{rel} looks like a secret")
    return found + frozen_tampering(contest)
