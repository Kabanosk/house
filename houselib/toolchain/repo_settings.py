"""GitHub repo settings for contest repos: squash merge only.

Used by: `house new` and `house adopt` (after the repo exists) and `house repo-settings <contest>` (to apply or
repeat it by hand). Why: one epic is one PR and lands on `main` as one squash commit; merge commits and rebase merges
are switched off in the repo so nobody (and no agent) can pick them in the GitHub UI or with `gh pr merge`.
Never raises: when `gh` is missing, the repo has no GitHub remote or the token cannot admin it, the caller gets a
message with the command to run by hand. Existing repos are only changed when the owner runs the command.
"""
import json
import subprocess
from pathlib import Path

SETTINGS = {
    "allow_squash_merge": True,
    "allow_merge_commit": False,
    "allow_rebase_merge": False,
    "delete_branch_on_merge": True,
    "squash_merge_commit_title": "PR_TITLE",
    "squash_merge_commit_message": "PR_BODY",
}


def _gh(args: list[str], cwd: Path, run) -> subprocess.CompletedProcess:
    return run(["gh", *args], cwd=cwd, capture_output=True, text=True, check=False)


def command_hint(contest_name: str) -> str:
    """The command that applies the settings by hand."""
    return f"bin/house repo-settings {contest_name}"


def apply(contest: Path, run=subprocess.run) -> tuple[bool, str]:
    """Set squash-only merging on the contest's GitHub repo.

    Args:
        contest: Contest checkout; its `origin` decides which repo is changed.
        run: `subprocess.run` replacement for tests.

    Returns:
        `(done, message)`. `done` is False (nothing changed) when `gh` is missing or not logged in, `origin` is not
        on GitHub or the API call is refused; the message then says why.
    """
    try:
        view = _gh(["repo", "view", "--json", "nameWithOwner"], contest, run)
    except FileNotFoundError:
        return False, "gh is not installed; install it and run: " + command_hint(contest.name)
    if view.returncode != 0:
        return False, ("no GitHub repo found for this contest (no origin on GitHub, or gh is not logged in): "
                       + (view.stderr.strip().splitlines() or ["?"])[-1] + "; run " + command_hint(contest.name)
                       + " once the repo exists")
    try:
        name = json.loads(view.stdout)["nameWithOwner"]
    except (ValueError, KeyError):
        return False, "unexpected output of `gh repo view`; run " + command_hint(contest.name) + " later"
    args = ["api", "-X", "PATCH", f"repos/{name}"]
    for key, value in SETTINGS.items():
        args += ["-F" if isinstance(value, bool) else "-f", f"{key}={str(value).lower() if isinstance(value, bool) else value}"]
    res = _gh(args, contest, run)
    if res.returncode != 0:
        return False, (f"could not change settings of {name}: " + (res.stderr.strip().splitlines() or ["?"])[-1]
                       + "; you need admin rights on the repo")
    return True, f"{name}: squash merge only, branches deleted after merge"
