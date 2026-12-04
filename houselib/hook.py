"""Claude Code hooks: `house-hook pre-tool` (block what guard forbids) and `house-hook session-start` (state).

Hooks must never break a session: anything unexpected → exit 0 with a one-line warning (fail open). Only a
guard rule blocks (exit 2, reason on stderr, which Claude Code shows to the model).

Callers and contract:
  * `bin/house-hook` reads the JSON event Claude Code sends on stdin and calls `pre_tool` (PreToolUse, matcher
    for Edit/Write/MultiEdit/NotebookEdit/Bash) or `session_start` (SessionStart); `house adapt` registers both in
    the contest's `settings.local.json`.
  * Outside a house contest both hooks do nothing (exit 0, no output), except `session_start` in the house repo
    itself, which prints the Signal summary (registered there by `house setup --signal-hook`).
  * Exit code 2 from `pre_tool` blocks the tool call; the message goes to stderr and the model reads it. Any
    other outcome allows the call. `HOUSE_GUARD=off` in the environment disables blocking (the first use per
    session is logged to `.house/PROGRESS.md`).
  * `session_start` prints a short state summary (at most 25 lines) that Claude Code adds to the session context.
"""
import json
import os
import re
from datetime import datetime
from pathlib import Path

from . import guard
from .common.fm import parse_frontmatter
from .contest import spec as specmod
from .workflow import exp

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def pre_tool(event: dict, env: dict) -> tuple[int, str]:
    """Decide whether a tool call may run (PreToolUse hook), applying the guard rules.

    Signal rules (`guard.check_signal`) apply wherever the hook is installed, also in the house repo. Edit-type
    tools (`EDIT_TOOLS`) are checked with `guard.check_edit` on their `file_path` / `notebook_path`;
    `Bash` with `guard.check_bash` on its `command`. Other tools are always allowed.

    Args:
        event: Decoded hook event from Claude Code. Keys used: `cwd` (default: process cwd), `session_id`,
            `tool_name`, `tool_input` (dict with `file_path`, `notebook_path` or `command`).
        env: Environment variables (a plain dict, normally `dict(os.environ)`). `HOUSE_GUARD=off` disables
            blocking and notes the session in `.house/PROGRESS.md`.

    Returns:
        (exit code, stderr message). `(0, "")` allows the call. `(2, "house guard: <reason>. ...")` blocks it;
        Claude Code shows the message to the model, so agents depend on its wording (it points to asking the
        coordinator or `house check --refreeze --reason`).
    """
    cwd = Path(event.get("cwd") or os.getcwd())
    if env.get("HOUSE_AGENT_JOB"):  # a job started from Signal: stricter rules, fail closed, no HOUSE_GUARD=off
        try:
            reason = guard.check_job(str(event.get("tool_name") or ""), event.get("tool_input") or {}, cwd,
                                     Path(env.get("HOUSE_AGENT_WORKTREE") or cwd))
        except Exception as e:  # noqa: BLE001
            return 2, f"house guard (job mode): refused, the check failed ({type(e).__name__})."
        return (2, f"house guard: {reason}.") if reason else (0, "")
    if env.get("HOUSE_GUARD") != "off":
        reason = guard.check_signal(str(event.get("tool_name") or ""), event.get("tool_input") or {}, cwd)
        if reason:
            return 2, f"house guard: {reason}."
    contest = guard.contest_root(cwd)
    if contest is None:
        return 0, ""
    if env.get("HOUSE_GUARD") == "off":
        _note_guard_off(contest, str(event.get("session_id") or "?"))
        return 0, ""
    tool, args = event.get("tool_name"), event.get("tool_input") or {}
    reason = None
    if tool in EDIT_TOOLS:
        path = args.get("file_path") or args.get("notebook_path")
        rel = guard.repo_relative(path, cwd, contest) if path else None
        reason = guard.check_edit(rel, contest) if rel else None
    elif tool == "Bash" and args.get("command"):
        reason = guard.check_bash(args["command"], cwd, contest)
    if reason:
        return 2, (f"house guard: {reason}. If this change is really needed, ask the coordinator / human "
                   "(criteria change via `house check --refreeze --reason`).")
    return 0, ""


def post_tool(event: dict) -> str:
    """After an edit of QUESTIONS.md (or a shell command touching it): send new open questions to Signal."""
    cwd = Path(event.get("cwd") or os.getcwd())
    contest = guard.contest_root(cwd)
    if contest is None:
        return ""
    args = event.get("tool_input") or {}
    path = args.get("file_path") or args.get("notebook_path") or ""
    touched = (Path(path).name == "QUESTIONS.md") if path else "QUESTIONS.md" in str(args.get("command", ""))
    if not touched:
        return ""
    from .bridge import notify
    sent = notify.ask_new(contest)
    return f"house: sent {', '.join(sent)} to Signal" if sent else ""


def house_root(cwd: Path) -> Path | None:
    """The main checkout of the house repo when `cwd` is inside it or one of its worktrees, else None."""
    import subprocess
    try:
        r = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd,
                           capture_output=True, text=True, check=False, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    main = Path(r.stdout.strip()).parent
    return main if (main / "bin/house-hook").is_file() and (main / "core").is_dir() else None


SIGNAL_WIDTH = 100


def _fit(line: str) -> str:
    return line if len(line) <= SIGNAL_WIDTH else line[:SIGNAL_WIDTH - 1] + "…"


def signal_summary(reader: str, now: datetime | None = None) -> list[str]:
    """1–4 lines about unread Signal messages for `reader`, each at most 100 characters; the cursor is not moved.

    Line 1: how many are new per chat and the command to read them (or "brak nowych"), with the last receive
    time. Then at most the 3 newest, one line each.
    """
    from .signal import read as signalread
    from .signal import store as signalstore
    now = now or datetime.now().astimezone()
    last = signalread.fmt_time(signalread.parse_iso(signalstore.read_state().get("last_pull_ok")), now)
    msgs, _ = signalread.unread(reader, peek=True, now=now)
    if not msgs:
        return [f"signal: brak nowych · ostatni odbiór {last}"]
    from .signal import chats as signalchats
    aliases = {c.id: c.alias for c in signalchats.allowed(None).values()}

    def alias_of(m) -> str:
        return aliases.get(m.chat) or str(m.ev.get("chat_alias") or f"{m.chat[:8]}…")
    counts: dict[str, int] = {}
    for m in msgs:
        counts[alias_of(m)] = counts.get(alias_of(m), 0) + 1
    per_chat = ", ".join(f"{a} {n}" for a, n in sorted(counts.items(), key=lambda kv: -kv[1]))
    lines = [_fit(f"signal: {signalread.nowe(len(msgs))} ({per_chat}) · `house signal unread` · "
                  f"ostatni odbiór {last}")]
    view = signalread.View(signalstore.iter_events(raw=False), now)
    for m in sorted(msgs, key=lambda m: m.ts or 0, reverse=True)[:3]:
        quoted = ""
        if m.ev.get("quote"):
            quoted = " ↩ " + view.quote_ref(m, with_time=False).split(" ↩ ", 1)[1].split(" „", 1)[0].replace("🤖 ", "")
        text = " ".join(m.text.split()) or view._files_inline(m)
        lines.append(_fit(f"signal:   {alias_of(m)} [{signalread.fmt_time(m.time, now)}] "
                          f"{signalread.display_name(m.ev)}{quoted}: {text}"))
    return lines


def _signal_lines(contest: Path | None, cwd: Path) -> list[str]:
    """Receive, apply answers (and deadlines in a contest), then summarise unread messages; fail open."""
    try:
        from .bridge import inbox
        from .bridge.reader import reader_name
        from .contest import registry
        from .signal.client import from_config
        sig = from_config()
        if sig is None:
            return []
        sig.timeout = 10  # a session start must stay quick even if signal-cli waits on its lock
        everyone = registry.all_running()
        if contest is not None and contest.resolve() not in {c.resolve() for c in everyone}:
            everyone.append(contest)
        log = inbox.process(everyone, sig, scope=[contest] if contest is not None else [], timeout=1,
                            max_messages=200)
        if contest is not None:
            log += inbox.deadlines(contest, sig)
        return [_fit(f"signal: {line}") for line in log[:2]] + signal_summary(reader_name(cwd))
    except Exception as e:  # noqa: BLE001
        return [f"signal: pominięto ({type(e).__name__})"]


def _note_guard_off(contest: Path, session: str) -> None:
    """Append a one-time-per-session line to `.house/PROGRESS.md` saying the guard is off (marker in `.house/tmp`)."""
    marker = contest / ".house/tmp" / f"guard-off-{re.sub(r'[^A-Za-z0-9_-]', '_', session)}"
    if marker.exists():
        return
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("")
    with (contest / ".house/PROGRESS.md").open("a") as f:
        f.write(f"- {datetime.now():%Y-%m-%d %H:%M} · house · sesja {session} działa z HOUSE_GUARD=off "
                "(ochrona plików wyłączona)\n")


def _tasks(house: Path) -> dict[str, dict]:
    """Load front matter of `.house/tasks/T*-*.md` as {task id: meta}, skipping templates and unreadable files."""
    out = {}
    for path in sorted((house / "tasks").glob("T*-*.md")):
        try:
            meta = parse_frontmatter(path.read_text())[0]
        except ValueError:
            continue
        if meta.get("status") != "template":
            out[path.name.split("-", 1)[0]] = meta
    return out


def _hours_since(last, now: datetime) -> float | None:
    """Hours between the ISO 8601 string `last` and `now`; a time without zone is local time; None if unparsable."""
    try:
        dt = datetime.fromisoformat(last)
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return (now - dt).total_seconds() / 3600
    except (ValueError, TypeError):
        return None


def session_start(event: dict) -> str:
    """Build the state summary Claude Code adds to a new session (SessionStart hook).

    Lines: contest name, kind and mode; the goal (cut to 120 characters); open questions from
    `.house/QUESTIONS.md` (first 6 ids); task counts per status and which `todo` tasks are ready (all
    `depends_on` merged or done); red checks (first 8); the experiments line (`exp.summary_line`: best and
    stagnation, optimize contests); hours since the last briefing; a reminder to start with
    `protocols/briefing.md` when the human is returning; Signal lines (answers applied, unread messages, see
    `signal_summary`). In the house repo itself (not a contest) only the Signal lines are printed. Missing or
    malformed files are skipped.

    Args:
        event: Decoded hook event from Claude Code. Key used: `cwd` (default: process cwd).

    Returns:
        Text of at most 25 lines ending in a newline, to be printed to stdout as is; "" when `cwd` is neither in a
        house contest nor in the house repo (or, in the house repo, when Signal is not configured).
    """
    cwd = Path(event.get("cwd") or os.getcwd())
    contest = guard.contest_root(cwd)
    if contest is None:
        if house_root(cwd) is None:
            return ""
        signal_lines = _signal_lines(None, cwd)
        return "\n".join(signal_lines) + "\n" if signal_lines else ""
    signal_lines = _signal_lines(contest, cwd)  # first, so the summary below already shows recorded answers
    house = contest / ".house"
    spec = specmod.load_spec(house)
    lines = [f"house: contest {contest.name} · kind {spec.get('kind')} · mode {spec.get('mode')}"]
    goal = spec.get("goal")
    if goal:
        lines.append(f"goal: {str(goal)[:120]}")
    qtext = (house / "QUESTIONS.md").read_text() if (house / "QUESTIONS.md").exists() else ""
    open_q = re.findall(r"^## (Q-\d+) \[open\] (.*)$", qtext, re.MULTILINE)
    lines.append(f"open questions: {len(open_q)}" + (" (" + ", ".join(q for q, _ in open_q[:6]) + ")" if open_q else ""))
    tasks = _tasks(house)
    counts: dict[str, int] = {}
    for meta in tasks.values():
        counts[str(meta.get("status"))] = counts.get(str(meta.get("status")), 0) + 1
    finished = {t for t, m in tasks.items() if m.get("status") in ("merged", "done")}
    ready = [t for t, m in tasks.items()
             if m.get("status") == "todo" and set(m.get("depends_on") or []) <= finished]
    if tasks:
        lines.append("tasks: " + ", ".join(f"{s} {n}" for s, n in sorted(counts.items()))
                     + (f"; ready: {', '.join(ready)}" if ready else "; ready: none"))
    red = []
    for path in sorted((house / "checks").glob("*.json")):
        try:
            results = json.loads(path.read_text()).get("results", {})
        except ValueError:
            continue
        bad = [cid for cid, r in results.items() if r.get("passes") is False]
        if bad:
            red.append(f"{path.stem} ({', '.join(bad)})")
    if red:
        lines.append("red checks: " + "; ".join(red[:8]))
    try:
        exp_line = exp.summary_line(contest)
    except Exception:  # noqa: BLE001 — the summary must never break a session
        exp_line = None
    if exp_line:
        lines.append(exp_line)
    try:
        last = json.loads((house / "state.json").read_text()).get("last_briefing")
    except (OSError, ValueError):
        last = None
    if last:
        hours = _hours_since(last, datetime.now().astimezone())
        lines.append(f"last briefing: {hours:.0f} h ago" if hours is not None else "last briefing: unknown")
    else:
        lines.append("last briefing: never")
    lines += signal_lines[:6]
    lines.append("If the human is just returning, start with protocols/briefing.md; answers: QUESTIONS.md.")
    return "\n".join(lines[:25]) + "\n"
