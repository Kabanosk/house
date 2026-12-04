"""Layer 6: commands that work on a contest (check, merge, review, exp, guard, night, lb, epic)."""
import sys
from pathlib import Path

from .. import guard
from ..bridge import notify
from ..workflow import checks, epic, exp, merge, night
from . import base


def _print_report(rep: checks.CheckReport) -> None:
    """Print one line per criterion (PASS, FAIL with the last output lines, MANUAL) and init/freeze problems."""
    for r in rep.results:
        if rep.kinds[r.id] == "manual":
            print(f"MANUAL {r.id} {'ok' if r.passes else 'pending'}")
        elif r.passes:
            print(f"PASS {r.id}")
        else:
            detail = "timeout" if r.exit is None else f"exit {r.exit}"
            print(f"FAIL {r.id} ({detail})")
            for line in r.output_tail.splitlines()[-5:]:
                print(f"    {line}")
    if not rep.init_ok:
        print("FAIL init.sh")
    if rep.mismatch:
        print("criteria changed since freeze (house check --refreeze --reason ...)")


def cmd_check(args) -> int:
    """Implement `house check <name> [T###] [--worktree DIR] [--all] [--freeze | --refreeze --reason R |
    --manual AC-n --evidence E]`.

    Args:
        args: Parsed arguments: `name`, `task`, `worktree`, `all`, `freeze`, `refreeze`, `manual`, `reason`,
            `evidence`. Plain form runs the frozen criteria (in `--worktree`, default the contest checkout).
            `--all` re-checks every merged/done task in the contest checkout.

    Returns:
        0 GREEN, or the freeze/refreeze/manual action succeeded; 1 RED (any criterion, init.sh or changed
        criteria) or the directory is not a house contest; 2 usage error (no task id and no `--all`;
        `--refreeze` without `--reason`; `--manual` without `--evidence`). Errors such as a missing or already
        frozen task are raised and reported by `main` with exit code 1.
    """
    target = base.contest_dir(args.name)
    house = target / ".house"
    if not house.is_dir():
        print(f"error: {target} is not a house contest", file=sys.stderr)
        return 1
    if args.all:
        ok = True
        for path in sorted((house / "tasks").glob("T*-*.md")):
            tid = path.name.split("-", 1)[0]
            if checks.load_task(house, tid).meta.get("status") not in ("merged", "done"):
                continue
            rep = checks.run_checks(house, tid, target)
            print(f"{tid} {'GREEN' if rep.green else 'RED'}")
            if not rep.green:
                _print_report(rep)
            ok = ok and rep.green
        return 0 if ok else 1
    if not args.task:
        print("error: give a task id (T###) or --all", file=sys.stderr)
        return 2
    if (args.refreeze and not args.reason) or (args.manual and not args.evidence):
        print("error: --refreeze needs --reason, --manual needs --evidence", file=sys.stderr)
        return 2
    if args.freeze:
        print(f"froze {checks.freeze(house, args.task)}")
        return 0
    if args.refreeze:
        print(f"refroze {args.task}, logged {checks.refreeze(house, args.task, args.reason)}")
        return 0
    if args.manual:
        checks.record_manual(house, args.task, args.manual, args.evidence)
        print(f"recorded {args.task} {args.manual}: {args.evidence}")
        return 0
    rep = checks.run_checks(house, args.task, Path(args.worktree).resolve() if args.worktree else target)
    _print_report(rep)
    print("GREEN" if rep.green else "RED")
    return 0 if rep.green else 1


def cmd_merge(args) -> int:
    """Implement `house merge <name> T### [--worktree DIR]`: run the merge gate for a task in `review`.

    Args:
        args: Parsed arguments: `name`, `task` and `worktree` (default `.worktrees/<branch without task/>`).

    Returns:
        0 when merged (the message names the final status, `merged` or `done`); 1 when refused or reverted; the
        message explains why.
    """
    contest = base.contest_dir(args.name)
    worktree = Path(args.worktree).resolve() if args.worktree else None
    try:
        target = epic.target_for(contest, args.task)
    except ValueError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    if target != contest and worktree is None:  # epic task: its own worktree stays in the contest's .worktrees
        try:
            branch = checks.load_task(contest / ".house", args.task).meta.get("branch")
        except (ValueError, FileNotFoundError) as e:
            print(f"refused: {e}", file=sys.stderr)
            return 1
        if branch:
            worktree = contest / ".worktrees" / str(branch).removeprefix("task/")
    out = merge.merge_task(target, args.task, worktree, accept_review=args.accept_review)
    print(out.message)
    return 0 if out.ok else 1


def cmd_review(args) -> int:
    """Implement `house review <name> T###` / `house review <name> --since REF|last`.

    Args:
        args: Parsed arguments: `name`, optional `task`, optional `since`.

    Returns:
        0 when a review came back (findings are in the report, BLOCKERs included); 1 when the review failed
        (timeout, empty answer, no VERDICT line); 2 on bad arguments.
    """
    from ..workflow import review
    target = base.contest_dir(args.name)
    if bool(args.task) == bool(args.since):
        print("error: give a task id or --since REF|last", file=sys.stderr)
        return 2
    res = review.review_task(target, args.task) if args.task else review.review_since(target, args.since)
    f = res.findings
    print(f"reviewer: {res.reviewer} ({res.note})")
    if not res.ok:
        print(f"review failed: {res.why}")
        return 1
    print(f"BLOCKER {f.blockers} · MAJOR {f.majors} · MINOR {f.minors} · NIT {f.nits} · verdict: {f.verdict}")
    print(f"report: {res.report}")
    return 0


def cmd_exp(args) -> int:
    """Implement `house exp new|run|status|prune <name> ...` (experiment loop for optimize contests).

    `new [--from REF] [--idea I] [--note T]` prints `E-### <worktree>`. `run [ID | --from REF] [--budget B]
    [--idea I] [--note T] -- CMD...` runs a created experiment (ID) or creates and runs one (`--from`); it prints
    `E-### <status> <score>`, then the parent score, the note and the log path. `status [-n N]` prints the
    tree summary. `prune [--keep N]` removes worktrees of keeps outside the top N and prints their ids.

    Args:
        args: Parsed arguments: `action`, `name`, `id`, `from_`, `idea`, `note`, `budget`, `n`, `keep`, and
            `exp_command` (everything after `--`, split off in `main`).

    Returns:
        `run`: 0 keep, 1 revert/crash/timeout. Others: 0. Any action: 2 on bad arguments (missing or doubled
        ID/--from, no command after `--`, invalid budget).
    """
    target = base.contest_dir(args.name)
    if args.action == "new":
        eid, wt = exp.new(target, args.from_ or "best", idea=args.idea or "", note=args.note or "")
        print(f"{eid} {wt}")
        return 0
    if args.action == "status":
        print(exp.status(target, last=args.n), end="")
        return 0
    if args.action == "prune":
        removed = exp.prune(target, keep=args.keep)
        print("removed: " + (", ".join(removed) if removed else "nothing"))
        return 0
    command = getattr(args, "exp_command", None) or []
    if bool(args.id) == bool(args.from_) or not command:
        print("error: give an experiment id or --from REF, and the command after `--`", file=sys.stderr)
        return 2
    try:
        budget = exp.parse_budget(args.budget) if args.budget else None
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.id:
        res = exp.run(target, args.id, command, budget)
    else:
        res = exp.run_new(target, args.from_, command, budget, idea=args.idea or "", note=args.note or "")
    print(f"{res.id} {res.status} {'-' if res.score is None else res.score}")
    print(f"parent score: {'-' if res.parent_score is None else res.parent_score}"
          + (f" · {res.note}" if res.note else ""))
    print(f"log: {res.log}")
    return 0 if res.status == "keep" else 1


def cmd_guard(args) -> int:
    """Implement `house guard diff <name> T### [--worktree DIR]`: check a task branch against the guard rules.

    Args:
        args: Parsed arguments: `action` (only "diff"), `name`, `task`, `worktree` (default
            `.worktrees/<branch without task/>`).

    Returns:
        0 when CLEAN; 1 when violations were printed as `VIOLATION ...`; 2 when the worktree does not exist.
    """
    target = base.contest_dir(args.name)
    house = target / ".house"
    task = checks.load_task(house, args.task)
    branch = str(task.meta.get("branch") or "")
    wt = Path(args.worktree).resolve() if args.worktree else target / ".worktrees" / branch.removeprefix("task/")
    if not wt.is_dir():
        print(f"error: no worktree at {wt} (pass --worktree)", file=sys.stderr)
        return 2
    found = guard.diff_violations(target, args.task, wt)
    for v in found:
        print(f"VIOLATION {v}")
    print("CLEAN" if not found else f"{len(found)} violation(s)")
    return 1 if found else 0


def cmd_night(args) -> int:
    """Implement `house night <name> [--hours H] [--max-tasks N] [--dry-run]`: unattended run over ready tasks.

    Args:
        args: Parsed arguments: `name`, `hours` (float, default 8), `max_tasks` (int or None), `dry_run`
            (preflight and list ready tasks only).

    Returns:
        0 when the night ran (or the dry run passed); 1 when preflight found problems (nothing started, the
        owner is notified on Signal).
    """
    target = base.contest_dir(args.name)
    problems, warnings = night.preflight(target, args.hours)
    for w in warnings:
        print(f"! {w}")
    for p in problems:
        print(f"✗ {p}")
    if problems:
        print("night not started")
        notify.send(target, "🌙 noc nie wystartowała: " + "; ".join(problems)[:600], origin="night")
        return 1
    if args.dry_run:
        ready = night.pick_ready(target / ".house", set(), 99)
        print("preflight OK; ready now: " + (", ".join(ready) if ready else "none"))
        return 0
    rep = night.run_night(target, hours=args.hours, max_tasks=args.max_tasks)
    merged = sum(a.outcome == "merged" for a in rep.attempts)
    print(f"night over ({rep.stopped_because}): {merged} merged, {len(rep.attempts) - merged} failed attempts")
    print(f"report: {rep.report_path}")
    return 0


def cmd_lb(args) -> int:
    """Implement `house lb poll [--force] [name]`, `house lb show <name>`, `house lb agorize <url> [--sort]`.

    `poll` fetches every due contest with `leaderboard.cmd` (or just `name`) and prints one line per fetch;
    `show` prints the latest stored board as a table; `agorize` prints an Agorize board as contract JSON.

    Returns:
        0; `poll` gives 1 when any fetch failed, `agorize` raises ValueError (→ 1) on a page without the API.
    """
    import json
    from datetime import datetime

    from ..workflow import leaderboard
    if not args.target and args.action != "poll":
        raise ValueError(f"podaj {'URL strony' if args.action == 'agorize' else 'konkurs'}: house lb {args.action} …")
    if args.action == "agorize":
        print(json.dumps(leaderboard.agorize_board(args.target, sort=args.sort), ensure_ascii=False))
        return 0
    if args.action == "show":
        print(leaderboard.summary(base.contest_dir(args.target), None, None, datetime.now().astimezone()).text)
        return 0
    contests = [base.contest_dir(args.target)] if args.target else base._all_contests()
    now, failed = datetime.now().astimezone(), False
    for c in contests:
        try:
            line = leaderboard.poll(c, now, force=args.force)
        except Exception as e:  # noqa: BLE001 — one broken contest must not stop the others
            line = f"lb {c.name}: błąd: {e}"
        if line:
            print(line)
            failed = failed or ": błąd:" in line
    return 1 if failed else 0


def cmd_epic(args) -> int:
    """Implement `house epic start|status|ship <name> KEY ...`.

    Args:
        args: Parsed arguments: `action`, `name`, `key`, and `slug` (start) or `title` (ship).

    Returns:
        0 on success; 1 when refused or git/gh failed (the message says why).
    """
    contest = base.contest_dir(args.name)
    try:
        if args.action == "start":
            wt, branch = epic.start(contest, args.key, args.arg)
            print(f"epic {args.key}: branch {branch}, worktree {wt}")
        elif args.action == "status":
            for task_id, state in epic.status(contest, args.key) or [("-", "no tasks with this epic")]:
                print(f"{task_id}  {state}")
        else:
            print(epic.ship(contest, args.key, args.arg or args.key))
    except (ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def add_check(sub) -> None:
    """Register `house check`."""
    ck = sub.add_parser("check", help="run a task's frozen acceptance checks (or freeze / refreeze / record manual)")
    ck.add_argument("name")
    ck.add_argument("task", nargs="?", help="task id, e.g. T001")
    ck.add_argument("--worktree", help="run in this checkout (default: the contest checkout)")
    ck.add_argument("--all", action="store_true", help="every merged/done task, in the contest checkout")
    mode = ck.add_mutually_exclusive_group()
    mode.add_argument("--freeze", action="store_true", help="freeze the task's acceptance criteria")
    mode.add_argument("--refreeze", action="store_true", help="re-freeze changed criteria (needs --reason)")
    mode.add_argument("--manual", metavar="AC-n", help="record a manual criterion as passed (needs --evidence)")
    ck.add_argument("--reason")
    ck.add_argument("--evidence")
    ck.set_defaults(func=cmd_check)


def add_merge(sub) -> None:
    """Register `house merge`."""
    mg = sub.add_parser("merge", help="gate: check a task branch, merge it, re-check main, revert on regression")
    mg.add_argument("name")
    mg.add_argument("task", help="task id, e.g. T001")
    mg.add_argument("--worktree", help="the task's worktree (default: .worktrees/<branch without task/>)")
    mg.add_argument("--accept-review", metavar="REASON",
                    help="merge a review: always task despite BLOCKER findings (reason logged as D-###)")
    mg.set_defaults(func=cmd_merge)


def add_review(sub) -> None:
    """Register `house review`."""
    rv = sub.add_parser("review", help="independent review by another model family (Codex ↔ Claude)")
    rv.add_argument("name")
    rv.add_argument("task", nargs="?", help="task id: review its branch")
    rv.add_argument("--since", metavar="REF", help="milestone review of main since REF (`last` = previous review)")
    rv.set_defaults(func=cmd_review)


def add_exp(sub) -> None:
    """Register `house exp`."""
    ex = sub.add_parser("exp", help="optimize: budgeted experiments, scored and kept/reverted (`exp run ... -- CMD`)")
    ex.add_argument("action", choices=["new", "run", "status", "prune"])
    ex.add_argument("name")
    ex.add_argument("id", nargs="?", help="run: experiment id from `exp new` (E-###)")
    ex.add_argument("--from", dest="from_", metavar="REF", help="parent: best (default for new), E-### or a commit")
    ex.add_argument("--budget", help="run: time limit of the command, e.g. 90s, 5m, 1h (default: spec exp.budget)")
    ex.add_argument("--idea", help="idea id from ideas.md")
    ex.add_argument("--note", help="one-line description of the change")
    ex.add_argument("-n", type=int, default=10, help="status: how many latest rows to list")
    ex.add_argument("--keep", type=int, default=3, help="prune: how many best keep worktrees to leave")
    ex.set_defaults(func=cmd_exp)


def add_guard(sub) -> None:
    """Register `house guard`."""
    gd = sub.add_parser("guard", help="guard rules after the fact: `guard diff <contest> T###` checks a task branch")
    gd.add_argument("action", choices=["diff"])
    gd.add_argument("name")
    gd.add_argument("task", help="task id, e.g. T001")
    gd.add_argument("--worktree", help="the task's worktree (default: .worktrees/<branch without task/>)")
    gd.set_defaults(func=cmd_guard)


def add_night(sub) -> None:
    """Register `house night`."""
    nn = sub.add_parser("night", help="work through ready tasks unattended (fresh worker session per task)")
    nn.add_argument("name")
    nn.add_argument("--hours", type=float, default=8)
    nn.add_argument("--max-tasks", type=int)
    nn.add_argument("--dry-run", action="store_true", help="preflight and list ready tasks only")
    nn.set_defaults(func=cmd_night)


def add_lb(sub) -> None:
    """Register `house lb`."""
    lbp = sub.add_parser("lb", help="official leaderboards: poll (background timer), show, agorize fetcher")
    lbp.add_argument("action", choices=["poll", "show", "agorize"])
    lbp.add_argument("target", nargs="?", help="contest name (poll/show) or the leaderboard page URL (agorize)")
    lbp.add_argument("--force", action="store_true", help="poll: ignore leaderboard.every")
    lbp.add_argument("--sort", choices=["max", "min"], help="agorize: sort by score (default: API order)")
    lbp.set_defaults(func=cmd_lb)


def add_epic(sub) -> None:
    """Register `house epic`."""
    ep = sub.add_parser("epic", help="epics: one Linear issue = one branch = one PR (`start` slug, `status`, `ship` title)")
    ep.add_argument("action", choices=["start", "status", "ship"])
    ep.add_argument("name")
    ep.add_argument("key", help="Linear issue key, e.g. KAB-12")
    ep.add_argument("arg", nargs="?", help="start: branch slug; ship: PR title (default: the key)")
    ep.set_defaults(func=cmd_epic)
