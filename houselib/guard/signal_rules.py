"""Signal and job rules: `check_signal` (the house checkout) and `check_job` (Signal jobs)."""

import re
from pathlib import Path

from .shell import WRAPPERS, _git_parts, _segments, _unwrap, _written_paths

SIGNAL_CLI_DIR = ".local/share/signal-cli"
HOUSE_CONFIG_DIR = ".config/house"
SIGNAL_CLI_REASON = ("running `signal-cli` directly bypasses the Signal store (received messages would be lost, sent "
                     "ones missing from the history, private chats exposed); use `house signal send|pull|read|groups`")
HUMAN_REASON = ("adding or removing a Signal group is the human's decision: ask Wojtek to run "
                "`house signal allow|deny …` in his own terminal")
ENV_REASON = ("HOUSE_* path overrides (HOUSE_SIGNAL_CONFIG, HOUSE_NOTIFY_CONFIG, HOUSE_DATA_DIR, "
              "HOUSE_SIGNAL_ATTACHMENTS) are for tests only")
DATA_REASON = "house data (~/.local/share/house: the Signal store, caches, cursors) is written only by house commands"
HOUSE_DATA_DIR = ".local/share/house"
HOUSE_ENV_RE = re.compile(r"\bHOUSE_(SIGNAL_CONFIG|NOTIFY_CONFIG|DATA_DIR|SIGNAL_ATTACHMENTS)=")
ALLOW_RE = re.compile(r"house\S*\s+signal\s+(allow|deny|agent\s+(on|members|token))\b")
HUMAN_WORDS = {"allow", "deny"}
HUMAN_AGENT_WORDS = {"on", "members", "token"}
INNER_SIGNAL_CLI_RE = re.compile(r"(^|[;&|(`]|\$\()\s*(\S*/)?signal-cli(\s|$)")


SIGNAL_FILES_REASON = ("signal-cli's files mix private chats with groups; agents read only the copies from allowed "
                       "chats in ~/.local/share/house/signal/files/ (`house signal read` shows their paths)")
CONFIG_REASON = ("house configuration (~/.config/house) is changed only by the human; groups: `house signal "
                 "allow/deny` in a terminal")
READ_TOOLS = {"Read", "Grep", "Glob"}


def _expand(path: str, base: Path, home: Path) -> Path:
    """Resolve a tool or shell path: `~`, `$HOME` and `${HOME}` become `home`; relative paths join `base`."""
    for prefix in ("~", "$HOME", "${HOME}"):
        if path == prefix or path.startswith(prefix + "/"):
            path = str(home) + path[len(prefix):]
            break
    p = Path(path)
    return (p if p.is_absolute() else base / p).resolve()


def _under(path: Path, root: Path) -> bool:
    return path == root or path.is_relative_to(root)


def check_signal(tool: str, args: dict, cwd: Path, home: Path | None = None) -> str | None:
    """Signal rules for agents, applied wherever the hook runs (contests and the house repo).

    Refuses: running `signal-cli` at all (use `house signal …`, which logs, stores and filters private chats);
    `house signal allow|deny` (only the human widens the allowed set, in their own terminal); `HOUSE_*` path
    overrides (test-only); any tool touching signal-cli's data dir (`~/.local/share/signal-cli`, where files from
    private chats land); writes to `~/.config/house/` and `~/.local/share/house/` (Edit-type tools, or shell
    writes as `check_bash` understands them). Best effort, like `check_bash`.

    Args:
        tool: Claude Code tool name (Bash, Read, Grep, Glob, Edit, Write, MultiEdit, NotebookEdit).
        args: The tool input (`command`, `file_path`, `notebook_path` or `path`).
        cwd: Directory relative paths are resolved against.
        home: Home directory. Defaults to `Path.home()`.

    Returns:
        A reason to refuse, or None.
    """
    home = (home or Path.home()).resolve()
    cli_dir, config_dir, data_dir = home / SIGNAL_CLI_DIR, home / HOUSE_CONFIG_DIR, home / HOUSE_DATA_DIR
    if tool == "Bash":
        command = str(args.get("command") or "")
        if SIGNAL_CLI_DIR in command:
            return SIGNAL_FILES_REASON
        if ALLOW_RE.search(command) or _human_only_command(command):
            return HUMAN_REASON
        if HOUSE_ENV_RE.search(command):
            return ENV_REASON
        for seg in _segments(command):
            if _runs_signal_cli(seg):
                return SIGNAL_CLI_REASON
            for target, base in _written_paths(seg, cwd):
                full = _expand(target, base, home)
                if _under(full, config_dir):
                    return CONFIG_REASON
                if _under(full, data_dir):
                    return DATA_REASON
        return None
    path = args.get("file_path") or args.get("notebook_path") or args.get("path")
    if not path:
        return None
    full = _expand(str(path), cwd, home)
    if _under(full, cli_dir):
        return SIGNAL_FILES_REASON
    if tool not in READ_TOOLS and _under(full, config_dir):
        return CONFIG_REASON
    if tool not in READ_TOOLS and _under(full, data_dir):
        return DATA_REASON
    return None


def _human_only_command(command: str) -> bool:
    """`… signal allow|deny …` or `… signal agent … on|members …` in any form the tokenizer sees (quoted words,
    flags before the action, the program name in a variable), also inside quoted command strings."""
    texts = [command]
    for seg in _segments(command):
        texts += [t for t in seg if " " in t]
    for text in texts:
        for seg in _segments(text):
            words = [t.strip("'\"").lower() for t in seg]
            if "signal" not in words:
                continue
            rest = [w for w in words[words.index("signal") + 1:] if not w.startswith("-")]
            if rest[:1] and rest[0] in HUMAN_WORDS:
                return True
            if rest[:1] == ["agent"] and HUMAN_AGENT_WORDS & set(rest[1:]):
                return True
    return False


def _runs_signal_cli(seg: list[str]) -> bool:
    """Tell whether a simple command runs signal-cli: as the command (after `VAR=x` and wrappers such as
    `timeout 5`, `env`, `script -qc`), or inside a quoted command string (`bash -c "signal-cli …"`)."""
    i = _unwrap(seg)
    if i < len(seg) and Path(seg[i]).name == "signal-cli":
        return True
    return any(" " in t and INNER_SIGNAL_CLI_RE.search(t) for t in seg)


JOB_BLOCKED_COMMANDS = {"gh", "curl", "wget", "ssh", "scp", "sftp", "nc", "ncat", "netcat", "socat", "rsync",
                        "house", "signal-cli", "sudo", "su", "doas", "systemctl", "systemd-run", "crontab", "at"}
JOB_BLOCKED_GIT = {"push", "remote", "config", "fetch", "pull", "clone", "submodule", "commit", "worktree", "gc",
                   "filter-branch", "update-ref", "symbolic-ref", "hooks"}
JOB_SYSTEM_READ = ("/usr", "/etc/ssl", "/etc/ca-certificates", "/etc/alternatives", "/lib", "/lib64", "/opt")
JOB_REASON = ("Signal job: {what}. The job works only inside its worktree, without network, git history changes "
              "or house commands; house commits and replies when the job ends")


def _command_name(seg: list[str]) -> tuple[str, list[str]]:
    """The program a simple command runs (after `VAR=x` and wrappers such as `timeout 5`) and its arguments."""
    i = _unwrap(seg, WRAPPERS - {"sudo"})
    return (Path(seg[i]).name, seg[i + 1:]) if i < len(seg) else ("", [])


def check_job(tool: str, args: dict, cwd: Path, worktree: Path, home: Path | None = None) -> str | None:
    """Extra rules for an agent started from Signal (`HOUSE_AGENT_JOB` set), on top of `check_signal`.

    Refuses network tools, `git` subcommands that change history, remotes or config, house and systemd commands,
    writes outside the job's worktree, and reads of the home directory outside it. The sandbox enforces the same
    boundaries; this is the second layer, and the hook fails closed in job mode.

    Returns:
        A reason to refuse, or None.
    """
    home = (home or Path.home()).resolve()
    wt = Path(worktree).resolve()
    reason = check_signal(tool, args, cwd, home=home)
    if reason:
        return reason
    if tool == "Bash":
        for seg in _segments(str(args.get("command") or "")):
            name, _ = _command_name(seg)
            if name in JOB_BLOCKED_COMMANDS:
                return JOB_REASON.format(what=f"`{name}` is not available")
            if name == "git":
                sub, _ = _git_parts(seg, cwd)
                if sub[:1] and sub[0] in JOB_BLOCKED_GIT:
                    return JOB_REASON.format(what=f"`git {sub[0]}` is not available")
            if name == "ln" or any("symlink" in t for t in seg):
                return JOB_REASON.format(what="links are not available (house sends only real files)")
            for target, base in _written_paths(seg, cwd):
                full = _expand(target, base, home)
                if not _under(full, wt):
                    return JOB_REASON.format(what=f"writing {target} outside the worktree")
                if _protected_in_worktree(full, wt):
                    return JOB_REASON.format(what=f"{target} is managed by house")
            for tok in seg:
                if tok.startswith(("~", "$HOME", "${HOME}", "/")) and _under(_expand(tok, cwd, home), home) \
                        and not _under(_expand(tok, cwd, home), wt):
                    return JOB_REASON.format(what=f"{tok} is outside the worktree")
        return None
    path = args.get("file_path") or args.get("notebook_path") or args.get("path")
    pattern = str(args.get("pattern") or "")
    if tool == "Glob" and pattern.startswith(("/", "~")):
        path = pattern.split("*", 1)[0] or "/"
    if not path:
        return None
    full = _expand(str(path), cwd, home)
    if tool in READ_TOOLS:
        if not _under(full, wt) and not any(_under(full, Path(p)) for p in JOB_SYSTEM_READ):
            return JOB_REASON.format(what=f"reading {path} outside the worktree")
        return None
    if not _under(full, wt):
        return JOB_REASON.format(what=f"writing {path} outside the worktree")
    if _protected_in_worktree(full, wt):
        return JOB_REASON.format(what=f"{path} is managed by house (git metadata, Claude settings)")
    return None


def _protected_in_worktree(full: Path, wt: Path) -> bool:
    """`.git` (file or dir, at any depth), `.gitattributes`, `.gitmodules` and `.claude/` inside the worktree."""
    parts = full.relative_to(wt).parts if _under(full, wt) else ()
    return any(p in (".git", ".claude") for p in parts) or (parts[-1:] and parts[-1] in (".gitattributes",
                                                                                         ".gitmodules"))
