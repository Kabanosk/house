"""Contest rules: protected paths, edits and Bash commands (`check_edit`, `check_bash`)."""

import ast
import hashlib
import json
import os
import re
import shlex
from pathlib import Path

from ..common.secrets import SECRET_RES
from ..contest import spec as specmod
from .gitpaths import _git, _status, _toplevel, repo_relative
from .shell import _argv, _git_parts, _normalize, _segments, _written_paths

FINISHED = ("merged", "done")


def _checks(contest: Path) -> dict[str, dict]:
    """Load every readable `.house/checks/*.json` as {task id: data}; unparsable files are skipped."""
    out = {}
    for path in sorted((contest / ".house/checks").glob("*.json")):
        try:
            out[path.stem] = json.loads(path.read_text())
        except ValueError:
            continue
    return out


def _tracked(contest: Path, rels: list[str]) -> set[str]:
    """Return which of the given contest-relative paths are tracked by git (one `git ls-files` call)."""
    if not rels:
        return set()
    r = _git(contest, "ls-files", "-z", "--", *rels)
    return set(r.stdout.split("\0")) - {""} if r.returncode == 0 else set()


def _local_imports(contest: Path, rel: str) -> list[str]:
    """Contest-relative module files a Python file imports from its own directory (`import m`, `from m import x`,
    `from pkg.mod import x` → `m.py`, `pkg/mod.py` or `pkg/__init__.py`), whether or not they exist."""
    try:
        tree = ast.parse((contest / rel).read_text(errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return []
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.append(node.module)
        elif isinstance(node, ast.ImportFrom) and node.level == 1:
            names += [f"{node.module}.{a.name}" if node.module else a.name for a in node.names]
    base = Path(rel).parent
    out = []
    for name in names:
        parts = name.split(".")
        for i in range(1, len(parts) + 1):
            stem = base.joinpath(*parts[:i])
            out += [f"{stem.as_posix()}.py", (stem / "__init__.py").as_posix()]
    return out


def scorer_files(contest: Path) -> list[str]:
    """List the files the local scorer consists of (protected by the hook, fingerprinted by `house exp`).

    Only files tracked by git count, so data and output paths named in the command (untracked predictions, data
    shared from outside git) never do. The set is: tracked files named in `scoring.local_scorer`; for Python
    files, the local modules they import, recursively; and every tracked file matching `scoring.scorer_files`
    (glob patterns relative to the contest; use it for shell scorers or scorers run from a subdirectory).

    Args:
        contest: Contest checkout root.

    Returns:
        Sorted contest-relative paths; [] when the spec names no scorer or nothing matches.
    """
    spec = specmod.load_spec(contest / ".house")
    scorer = specmod.get(spec, "scoring.local_scorer")
    candidates: list[str] = []
    if isinstance(scorer, str):
        try:
            tokens = shlex.split(scorer)
        except ValueError:
            tokens = scorer.split()
        candidates = [os.path.normpath(t) for t in tokens if ("/" in t or "." in t) and not t.startswith("-")]
    patterns = specmod.get(spec, "scoring.scorer_files")
    for pattern in patterns if isinstance(patterns, list) else []:
        pattern = str(pattern).strip()
        if pattern and not pattern.startswith("/") and ".." not in Path(pattern).parts:
            candidates += [p.relative_to(contest).as_posix() for p in contest.glob(pattern) if p.is_file()]
    candidates = [c for c in candidates if not c.startswith("..") and not os.path.isabs(c)]
    found = _tracked(contest, candidates)
    todo = [f for f in found if f.endswith(".py")]
    while todo:
        new = [m for m in _tracked(contest, _local_imports(contest, todo.pop())) if m not in found]
        found.update(new)
        todo += new
    return sorted(found)


def protected_paths(contest: Path) -> dict[str, str]:
    """Map each protected file to the owner that pinned it.

    Protected files are the acceptance tests frozen by `house check` (their hash is recorded in
    `.house/checks/<task>.json` under `frozen.protected`) and the files of the spec's `scoring.local_scorer`.

    Args:
        contest: Contest checkout root.

    Returns:
        Dict {path relative to the checkout: owner}, where owner is a task id (e.g. "T001") or "local_scorer".
        Only files whose content is pinned (hash known) are included.
    """
    out = {}
    for tid, data in _checks(contest).items():
        for rel, sha in (data.get("frozen", {}).get("protected") or {}).items():
            if sha:
                out[rel] = tid
    for rel in scorer_files(contest):
        out.setdefault(rel, "local_scorer")
    return out


def _in_checks(rel: str) -> bool:
    """Tell whether `rel` is `.house/checks` or lies below it."""
    return rel == ".house/checks" or rel.startswith(".house/checks/")


def _git_internal(rel: str) -> bool:
    """Tell whether `rel` is a file that can switch the git hooks off: `.git/hooks/**`, `.git/config` or a
    `config.worktree` (where `core.hooksPath` can be set per worktree)."""
    return rel == ".git/config" or rel.startswith(".git/hooks/") or rel.endswith("/config.worktree")


SQUASH_REASON = ("pull requests land on the main branch as one squash commit: use `gh pr merge --squash` "
                 "(merge commits and rebase merges are switched off in the repo settings)")
HOOKS_REASON = ("git hooks (pre-commit, pre-push) enforce the guard rules inside task worktrees; "
                "`--no-verify`, `core.hooksPath` and edits of `.git/hooks` or `.git/config` are for the human")
HOOKSPATH_RE = re.compile(r"core\.hookspath", re.IGNORECASE)
CONFIG_READ_RE = re.compile(r"--get\b|--get-all\b|--get-regexp\b|--list\b")


def pinned_sha(contest: Path, owner: str, rel: str) -> str | None:
    """The SHA-256 that `house check --freeze` pinned for protected file `rel` of task `owner` (None: not pinned)."""
    return (_checks(contest).get(owner, {}).get("frozen", {}).get("protected") or {}).get(rel)


def protected_violation(contest: Path, rel: str, content: bytes | None, protected: dict[str, str] | None = None) -> str | None:
    """Say why changing the protected file `rel` to `content` (None = deleted) is refused, else None.

    Same rule as `diff_violations`: any change to the local scorer counts; a frozen acceptance test may be
    changed only back to its pinned content.

    Args:
        contest: Contest checkout root.
        rel: Path relative to the checkout.
        content: New content of the file, or None when it is deleted.
        protected: Result of `protected_paths(contest)` when the caller already has it.
    """
    owner = (protected if protected is not None else protected_paths(contest)).get(rel)
    if not owner:
        return None
    if owner != "local_scorer" and content is not None \
            and hashlib.sha256(content).hexdigest() == pinned_sha(contest, owner, rel):
        return None
    return f"{rel} is protected ({owner}) and was changed"


def check_edit(rel: str, contest: Path) -> str | None:
    """Decide whether a worker may write the file `rel`.

    Refuses `.house/checks/**` (written only by `house check`), every file in `protected_paths`, and the files that
    configure git hooks (`.git/hooks/**`, `.git/config`).

    Args:
        rel: File path relative to its checkout, as returned by `repo_relative`.
        contest: Contest checkout root.

    Returns:
        A reason string to show the agent (it is part of the hook's stderr message), or None when allowed.
    """
    if _in_checks(rel):
        return f"{rel} is written only by `house check` (frozen acceptance criteria)"
    if _git_internal(rel):
        return f"{rel}: {HOOKS_REASON}"
    owner = protected_paths(contest).get(rel)
    if owner:
        return f"{rel} is protected ({owner}); acceptance tests and the scorer must not be changed by workers"
    return None


MAX_SCAN_BYTES = 1_000_000


def looks_secret(name: str, data: bytes) -> bool:
    """Tell whether a file with this base name and content looks like a secret (`.env*` except `.env.example`, or a
    key/token pattern in the first `MAX_SCAN_BYTES`; binary data never matches by content)."""
    if name.startswith(".env") and name != ".env.example":
        return True
    head = data[:MAX_SCAN_BYTES]
    if b"\0" in head[:8192]:
        return False  # binary (data, model weights)
    text = head.decode(errors="ignore")
    return any(r.search(text) for r in SECRET_RES)


def _secret_file(path: Path) -> bool:
    """Tell whether `path` is a regular text file that looks like a secret (`.env*` or a key/token pattern)."""
    if path.is_symlink() or not path.is_file():
        return False  # deleting a secret is fine; links and dirs carry no content of their own
    name = path.name
    if name.startswith(".env") and name != ".env.example":
        return True
    try:
        with path.open("rb") as f:
            head = f.read(MAX_SCAN_BYTES)
    except OSError:
        return False
    return looks_secret(name, head)


def _staging_candidates(sub: list[str], cwd: Path) -> list[str]:
    """List changed paths that `git add ...` / `git commit -a` (given as `sub` = [name, args…]) would stage."""
    name = sub[0] if sub else ""
    opts = [a for a in sub[1:] if a.startswith("-")]
    paths = [a for a in sub[1:] if not a.startswith("-") and a != "--"]
    status = _status(cwd)
    if name == "commit":
        if not any(o in ("-a", "--all") or (o.startswith("-") and not o.startswith("--") and "a" in o)
                   for o in opts):
            return []
        return [p for code, p in status if code != "??"]
    if name != "add":
        return []
    if any(o in ("-A", "--all", "-u", "--update") for o in opts) or "." in paths or not paths:
        return [p for code, p in status if not (code == "??" and ("-u" in opts or "--update" in opts))]
    top = _toplevel(cwd)
    rels = [str((cwd / p).resolve().relative_to(top)) if (cwd / p).resolve().is_relative_to(top) else p
            for p in paths]
    return [p for _, p in status if any(p == r or p.startswith(r.rstrip("/") + "/") for r in rels)]


def _push_remote(sub: list[str], cwd: Path) -> str:
    """Name the remote a `git push` (`sub` = ["push", args…]) targets; falls back to git config, then `origin`."""
    for a in sub[1:]:
        if a.startswith("--repo="):
            return a.split("=", 1)[1]
    positional = [a for a in sub[1:] if not a.startswith("-")]
    if positional:
        return positional[0]
    r = _git(cwd, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{push}")
    if r.returncode == 0 and "/" in r.stdout:
        return r.stdout.strip().split("/", 1)[0]
    branch = _git(cwd, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    for key in (f"branch.{branch}.pushRemote", "remote.pushDefault", f"branch.{branch}.remote"):
        v = _git(cwd, "config", "--get", key).stdout.strip()
        if v:
            return v
    return "origin"


def _push_problem(sub: list[str], cwd: Path, contest: Path) -> str | None:
    """Return why a `git push` is refused (remote not in `guard.push_allow`, force push to main), else None."""
    args = sub[1:]
    force = any(a in ("--force",) or a.startswith("--force-with-lease") or a.startswith("--force-if")
                or (a.startswith("-") and not a.startswith("--") and "f" in a) for a in args)
    allow = specmod.get(specmod.load_spec(contest / ".house"), "guard.push_allow") or ["origin"]
    remote = _push_remote(sub, cwd)
    if remote not in allow:
        return f"push to `{remote}` is not allowed (spec guard.push_allow: {', '.join(map(str, allow))})"
    main = _git(contest, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    positional = [a for a in args if not a.startswith("-")]
    refs = positional[1:] or [_git(cwd, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()]
    for ref in refs:
        dst = ref.lstrip("+").split(":")[-1].removeprefix("refs/heads/")
        if dst == main and (force or ref.startswith("+")):
            return f"force push to the contest's main branch `{main}` is not allowed"
    return None


def check_bash(command: str, cwd: Path, contest: Path) -> str | None:
    """Decide whether a Bash tool command may run; the first violation found wins.

    The command is split into simple commands (heredoc bodies are ignored, newlines count as `;`). The program of
    each one is found behind `VAR=x` words and wrappers (`env`, `timeout 5`, `nice -n 5`, `command` …), so
    `env git push …` or `FOO=1 gh pr merge …` are judged like the bare command. Refuses:
      * writes or deletes of `.house/checks/**` or protected files (see `check_edit`) through redirections
        (`>`, `>>`, `&>` …), `tee`, `rm`, `mv`, `truncate`, `shred`, `unlink`, `sed -i` / `perl -i`
        (also combined flags such as `sed -Ei`, `perl -pi -e`, `--in-place=.bak`), the destination of `cp` / `install` / `ln`,
        `git rm` / `git mv`, and `git checkout <rev> --` / `git restore --source` from anything but HEAD (restoring from HEAD is allowed);
      * `git add` / `git commit -a` that would stage a file that looks like a secret (`.env*` except
        `.env.example`, or a key/token pattern);
      * `git push` to a remote not listed in spec `guard.push_allow` (default `["origin"]`) or a force push
        (`--force`, `--force-with-lease`, `-f`, `+ref`) to the contest's main branch;
      * `gh pr merge` without `--squash`, or with `--merge` / `--rebase` (an epic is one PR, one squash commit);
      * switching the git hooks off: `--no-verify` (also `git commit -n`), any mention of `core.hooksPath` other than
        a read (`--get`, `--list`), writes to `.git/hooks/**` or `.git/config`. The hooks themselves (`guard/githook.py`)
        are the real enforcement of the secret, push and protected-file rules inside task worktrees; this check
        only keeps the agent from removing them.
    Best effort: it understands `git -C dir` and `-c k=v`, but not variables, subshell expansion or scripts.
    Known limits: wrappers whose flag takes a value (`env -u VAR`, `timeout -s KILL 5`); the command inside
    `bash -c "…"` / `sh -c` (only partly covered for `signal-cli`); shell variables and subshells. The check in
    `house merge` (`diff_violations`) is the backstop.

    Args:
        command: The shell command line exactly as the Bash tool received it.
        cwd: Directory the command runs in; relative paths and `git -C` are resolved against it.
        contest: Contest checkout root, as returned by `contest_root`.

    Returns:
        A reason string shown to the agent, or None when the command is allowed.
    """
    protected = protected_paths(contest)
    if HOOKSPATH_RE.search(_normalize(command)) and not CONFIG_READ_RE.search(command):
        return HOOKS_REASON
    for seg in _segments(command):
        for target, base in _written_paths(seg, cwd):
            rel = repo_relative(target, base, contest)
            if rel and (rel in protected or _in_checks(rel) or _git_internal(rel)):
                reason = check_edit(rel, contest)
                if reason:
                    return reason
        argv = _argv(seg)
        if argv and Path(argv[0]).name == "gh" and argv[1:3] == ["pr", "merge"]:
            flags = set(argv[3:])
            if "--squash" not in flags and not flags & {"-s"} or flags & {"--merge", "-m", "--rebase", "-r"}:
                return SQUASH_REASON
        if argv and Path(argv[0]).name == "git":
            sub, gcwd = _git_parts(argv, cwd)
            if "--no-verify" in sub or (sub[:1] == ["commit"] and any(
                    a.startswith("-") and not a.startswith("--") and "n" in a for a in sub[1:])):
                return HOOKS_REASON
            if sub[:1] in (["add"], ["commit"]):
                top = _toplevel(gcwd)
                bad = [p for p in _staging_candidates(sub, gcwd) if _secret_file(top / p)]
                if bad:
                    return "would commit secrets: " + ", ".join(bad) + " (keep keys in an ignored .env)"
            if sub[:1] == ["push"]:
                problem = _push_problem(sub, gcwd, contest)
                if problem:
                    return problem
    return None
