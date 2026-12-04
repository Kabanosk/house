"""Rules enforced by code rather than prompts (spec §6).

Used by the Claude Code hook (`bin/house-hook`, before a tool runs), by `house guard diff` and by `house merge`
(after the fact, on a task branch — this also covers Codex, which has no hooks).

What an agent should know:
  * Frozen acceptance criteria (`.house/checks/*.json`) are written only by `house check`; the acceptance tests
    and the local scorer pinned in them (`protected_paths`) must not be edited by workers.
  * Task branches must not carry `.house/` files (write through `$HOUSE_DIR` instead) or anything that looks like
    a secret; `git add` / `git commit -a` of a secret and pushes to a remote outside `guard.push_allow` (default
    `origin`) or forced pushes to the contest's main branch are refused.
  * Pre-tool checks (`check_edit`, `check_bash`) return a human-readable reason to refuse, or None to allow. They
    never raise on odd input and are best effort: shell parsing is heuristic, so the after-the-fact check
    (`diff_violations`, `frozen_tampering`) is the backstop that `house merge` relies on.
  * Paths in this module are strings relative to a checkout root (the contest checkout or one of its task
    worktrees) unless a parameter says otherwise.
"""

from .diff import diff_violations, frozen_tampering
from .gitpaths import contest_root, repo_relative
from .rules import (
    check_bash,
    check_edit,
    looks_secret,
    protected_paths,
    protected_violation,
    scorer_files,
)
from .signal_rules import check_job, check_signal

__all__ = [
    "check_bash",
    "check_edit",
    "check_job",
    "check_signal",
    "contest_root",
    "diff_violations",
    "frozen_tampering",
    "looks_secret",
    "protected_paths",
    "protected_violation",
    "repo_relative",
    "scorer_files",
]
