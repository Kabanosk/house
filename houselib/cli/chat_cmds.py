"""Layer 6: commands that talk to the owner through Signal (notify, ask, inbox, deadlines)."""
import sys
from pathlib import Path

from ..bridge import inbox, notify
from ..contest import questions, registry
from . import base


def cmd_notify(args) -> int:
    """Implement `house notify <name> <text...>`: send a message to the owner and the contest's Signal group.

    Args:
        args: Parsed arguments: `name` and `text` (list of words, joined with spaces).

    Returns:
        0 always, also when Signal is not configured (then "nothing sent" is printed).
    """
    target = base.contest_dir(args.name)
    sent, warnings = notify.send(target, " ".join(args.text))
    for w in warnings:
        print(f"! {w}")
    print(f"sent {len(sent)} message(s)" if sent else "nothing sent (Signal not configured or unreachable)")
    return 0


def cmd_ask(args) -> int:
    """Implement `house ask <name> [Q-###]`: send open questions from `.house/QUESTIONS.md` to Signal.

    Args:
        args: Parsed arguments: `name` and `question`. With an id that question is (re)sent; without one all new
            open questions are sent.

    Returns:
        0 on success (including nothing to send); 1 when the given question id is not in QUESTIONS.md.
    """
    target = base.contest_dir(args.name)
    if args.question:
        text = (target / ".house/QUESTIONS.md").read_text()
        q = next((q for q in questions.parse(text) if q.id == args.question), None)
        if q is None:
            print(f"error: no {args.question} in QUESTIONS.md", file=sys.stderr)
            return 1
        print(f"sent {args.question}" if notify.ask(target, q) else "nothing sent")
        return 0
    asked = notify.ask_new(target)
    print("sent " + ", ".join(asked) if asked else "no new open questions")
    return 0


def cmd_inbox(args) -> int:
    """Implement `house inbox [name]`: read Signal quote-replies into QUESTIONS.md / DECISIONS.md.

    Args:
        args: Parsed arguments: `name`, a single contest to process; None means every running contest.

    Returns:
        0 always; prints what was applied, or "no new answers".
    """
    from ..signal.client import from_config
    everyone = base._all_contests()
    scope = [base.contest_dir(args.name)] if args.name else None
    if scope and scope[0].resolve() not in {c.resolve() for c in everyone}:
        everyone.append(scope[0])
    from ..bridge.reader import reader_name
    for line in inbox.process(everyone, from_config(), scope=scope, reader=reader_name(Path.cwd())) or \
            ["no new answers"]:
        print(line)
    return 0


def cmd_deadlines(args) -> int:
    """Implement `house deadlines [name]`: remind about, or apply defaults of, critical questions past their deadline.

    Args:
        args: Parsed arguments: `name`, one contest; None means every running contest.

    Returns:
        0 always; prints what was done, or "nothing due".
    """
    from ..signal.client import from_config
    sig = from_config()
    contests = [base.contest_dir(args.name)] if args.name else registry.running(base._all_contests())
    lines = [line for c in contests for line in inbox.deadlines(c, sig)]
    for line in lines or ["nothing due"]:
        print(line)
    return 0


def add_notify(sub) -> None:
    """Register `house notify`."""
    nt = sub.add_parser("notify", help="send a message to the owner (Signal Note to Self) and the contest group")
    nt.add_argument("name")
    nt.add_argument("text", nargs="+")
    nt.set_defaults(func=cmd_notify)


def add_ask(sub) -> None:
    """Register `house ask`."""
    ak = sub.add_parser("ask", help="send open questions from QUESTIONS.md (new ones, or one by id) to Signal")
    ak.add_argument("name")
    ak.add_argument("question", nargs="?", help="Q-### to (re)send")
    ak.set_defaults(func=cmd_ask)


def add_inbox(sub) -> None:
    """Register `house inbox`."""
    ib = sub.add_parser("inbox", help="read answers from Signal (quote-replies) into QUESTIONS.md / DECISIONS.md")
    ib.add_argument("name", nargs="?", help="one contest (default: every running contest)")
    ib.set_defaults(func=cmd_inbox)


def add_deadlines(sub) -> None:
    """Register `house deadlines`."""
    dl = sub.add_parser("deadlines", help="remind about / apply defaults of critical questions past their deadline")
    dl.add_argument("name", nargs="?")
    dl.set_defaults(func=cmd_deadlines)
