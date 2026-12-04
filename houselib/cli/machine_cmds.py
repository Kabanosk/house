"""Layer 6: commands about this machine (doctor, setup)."""
import sys
from pathlib import Path

from ..contest import manifest
from ..guard import githook
from ..toolchain import adapters, context, doctor, setup
from . import base


def cmd_doctor(args) -> int:
    """Implement `house doctor [name] [--context]`: detect tools; with a contest name also write `.house/tools.json`.

    Args:
        args: Parsed arguments: `name` (contest name or None) and `context` (bool, needs `name`).

    Returns:
        0 on success; 1 for `--context` without a name, or when `name` is not a house contest. Also prints Signal
        status, alias collisions among running contests, and drift of generated files.
    """
    if args.context and not args.name:
        print("error: --context needs a contest name (house doctor --context <name>)", file=sys.stderr)
        return 1
    tools = doctor.detect()
    print(doctor.summary(tools))
    for line in doctor.signal_status():
        print(line)
    for alias, names in doctor.alias_collisions(base._all_contests()).items():
        print(f"! alias `{alias}` used by several running contests: {', '.join(names)} (spec notify.alias)")
    if args.name:
        target = base.contest_dir(args.name)
        if not (target / ".house").is_dir():
            print(f"error: {target} is not a house contest", file=sys.stderr)
            return 1
        print(f"wrote {doctor.write(target, tools)}")
        changed = manifest.drift(target)
        for rel, state in changed:
            print(f"drift: {rel} ({state}); `house adapt {args.name}` keeps your edit as {rel}.orig")
        if not changed and manifest.load(target) is not None:
            print("generated files: in sync")
        problems = githook.install(target, write=False).problems
        for problem in problems:
            print(f"! {problem}")
        if not problems:
            print("git hooks: pre-commit, pre-push installed")
        if args.context:
            print("\n" + context.format_report(context.measure(target.resolve(), Path.home())))
    return 0


def cmd_setup(args) -> int:
    """Implement `house setup`: install user-level skills, fetch the Remotion skill, check tools, print next steps.

    Args:
        args: Parsed arguments: `signal_hook` (only write the house repo's Signal session hook, then stop).

    Returns:
        0 always; missing tools and offline skips are reported as hints.
    """
    if getattr(args, "signal_timer", False):
        service, timer = setup.install_signal_timer(base.HOUSE_ROOT)
        print(f"✓ timer Signala: {timer.name} co 5 min (house signal pull + codzienny compact); {service}")
        return 0
    if getattr(args, "lb_timer", False):
        service, timer = setup.install_lb_timer(base.HOUSE_ROOT)
        print(f"✓ timer rankingów: {timer.name} co 5 min (house lb poll); {service}")
        return 0
    if getattr(args, "signal_hook", False):
        path = adapters.write_house_settings(base.HOUSE_ROOT)
        print(f"✓ hook Signala w repo house: {path} (podsumowanie nowych wiadomości na starcie sesji, "
              "blokada gołego signal-cli)")
        return 0
    for name in setup.install_user_skills():
        print(f"✓ skill {name} → ~/.claude/skills/{name}")
    remotion = setup.fetch_remotion_skill()
    if remotion:
        print(f"✓ skill {remotion} → ~/.claude/skills/{remotion} (fetched from {setup.REMOTION_REPO})")
        print(f"  note: {setup.REMOTION_LICENSE_NOTE}")
    else:
        print(f"! skill {setup.REMOTION_SKILL} skipped (offline and no cache); re-run `house setup` when online")
    taste = setup.fetch_taste_skill()
    if taste:
        print(f"✓ skill {taste} → ~/.claude/skills/{taste} (fetched from {setup.TASTE_REPO})")
        print(f"  note: {setup.TASTE_LICENSE_NOTE}")
    else:
        print(f"! skill {setup.TASTE_SKILL} skipped (offline and no cache); re-run `house setup` when online")
    tools = doctor.detect()
    print(doctor.summary(tools))
    try:
        from ..common.gitutil import git
        git(base.HOUSE_ROOT, "config", "--local", "user.email")
    except RuntimeError:
        print("! set your git identity in this repo: git config user.name \"…\"; git config user.email \"…\"")
    todo = setup.hints(tools)
    if todo:
        print("\nnext steps:")
        for line in todo:
            print(f"  - {line}")
    from ..signal.client import read_config
    if read_config():
        print("Signal: `house setup --signal-hook` pokaże nowe wiadomości na starcie sesji w repo house")
    print("\nthen: bin/house sync && bin/house adapt <contest>")
    return 0


def add_doctor(sub) -> None:
    """Register `house doctor`."""
    d = sub.add_parser("doctor", help="detect available tools (claude, codex, ollama, gpu, ...)")
    d.add_argument("name", nargs="?", help="contest name: also write .house/tools.json")
    d.add_argument("--context", action="store_true",
                   help="estimate the always-loaded context of the contest (AGENTS.md, skills, agents)")
    d.set_defaults(func=cmd_doctor)


def add_setup(sub) -> None:
    """Register `house setup`."""
    st = sub.add_parser("setup", help="prepare this machine: user skills, tool check, next steps")
    st.add_argument("--signal-hook", action="store_true",
                    help="only: add the Signal session hook to this repo's .claude/settings.local.json")
    st.add_argument("--signal-timer", action="store_true",
                    help="only: install the systemd user timer that pulls Signal every 5 minutes")
    st.add_argument("--lb-timer", action="store_true",
                    help="only: install the systemd user timer that runs `house lb poll` every 5 minutes")
    st.set_defaults(func=cmd_setup)
