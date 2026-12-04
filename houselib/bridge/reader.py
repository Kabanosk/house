"""Whose read cursor a session uses (`house signal read`, the session-start hook, `house inbox`)."""
import subprocess
from pathlib import Path


def reader_name(cwd: Path) -> str:
    """Whose cursor a session uses: the contest name in a contest repo (or its worktrees), else the name of the git
    main checkout (so every worktree of `house` reads as "house"), else the directory name."""
    from .. import guard
    from ..contest import identity
    contest = guard.contest_root(Path(cwd))
    if contest is not None:
        return identity.contest_name(contest)
    try:
        r = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd,
                           capture_output=True, text=True, check=False, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        r = None
    if r is not None and r.returncode == 0 and r.stdout.strip():
        return Path(r.stdout.strip()).parent.name
    return Path(cwd).resolve().name
