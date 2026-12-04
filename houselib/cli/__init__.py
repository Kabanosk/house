"""`house` command line.

Used by: the owner and every agent role through `bin/house <command>`. Commands: doctor, check, merge, guard,
notify, ask, inbox, signal, deadlines, night, review, exp, new, adapt, export, sync, setup, adopt, yc. `<contest>` is
the contest name (lowercase words with single hyphens), resolved to `contests/<name>` under the house root.

Rules an agent should know:
- Task status flow: todo → doing → review → merged → done, or blocked. Coders set `review`; only `house merge`
  sets `merged`/`done`. Acceptance criteria are frozen (`house check --freeze`) and only changed through
  `--refreeze --reason`.
- Exit codes: 0 success, 1 failure or refusal (RED check, refused merge, guard violations, preflight problems,
  not a house contest, any ValueError/RuntimeError/OSError reported as `error: ...` on stderr), 2 usage error
  (also argparse's own). `cmd_*` docstrings give the exact codes per command.
"""
import argparse
import sys

from . import chat_cmds, contest_cmds, machine_cmds, signal_cmds, work_cmds


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with one subcommand per `cmd_*` function.

    Each command module adds its own commands (`add_<command>(sub)`); the order below is the order of `--help`.

    Returns:
        The `argparse.ArgumentParser` for `house`; each subparser sets `func` to its handler.
    """
    p = argparse.ArgumentParser(prog="house", description="AI Software House toolkit")
    sub = p.add_subparsers(dest="command", required=True)
    machine_cmds.add_doctor(sub)
    work_cmds.add_check(sub)
    work_cmds.add_merge(sub)
    work_cmds.add_guard(sub)
    chat_cmds.add_notify(sub)
    chat_cmds.add_ask(sub)
    chat_cmds.add_inbox(sub)
    signal_cmds.register(sub)
    chat_cmds.add_deadlines(sub)
    work_cmds.add_night(sub)
    work_cmds.add_review(sub)
    work_cmds.add_exp(sub)
    contest_cmds.add_new(sub)
    contest_cmds.add_adapt(sub)
    contest_cmds.add_export(sub)
    contest_cmds.add_sync(sub)
    machine_cmds.add_setup(sub)
    work_cmds.add_lb(sub)
    contest_cmds.add_adopt(sub)
    work_cmds.add_epic(sub)
    contest_cmds.add_repo_settings(sub)
    contest_cmds.add_yc(sub)
    return p


def main(argv: list[str]) -> int:
    """Run the `house` command line.

    Args:
        argv: Arguments without the program name, e.g. `["check", "my-contest", "T001"]`.

    Returns:
        The exit code of the command. ValueError, RuntimeError and OSError from a command are printed as
        `error: ...` on stderr and give 1; invalid arguments exit with 2 via argparse.
    """
    command = None
    if argv[:1] == ["exp"] and "--" in argv:  # everything after `--` is the experiment's command, verbatim
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    args = build_parser().parse_args(argv)
    if command is not None:
        args.exp_command = command
    try:
        return args.func(args)
    except (ValueError, RuntimeError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
