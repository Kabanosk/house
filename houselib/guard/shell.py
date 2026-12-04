"""Shell tokenizer and command segmentation for the guard rules (no policy here)."""

import re
import shlex
from pathlib import Path

CONTROL = {"&&", "||", ";", "|", "&", ";;"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>", "1>", "2>"}


_HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?\n\s*\2[ \t]*(?=\n|$)", re.DOTALL)


def _quote_step(ch: str, quote: str | None, escaped: bool) -> tuple[str | None, bool]:
    """Advance the shell quote state by one character: returns the new (open quote or None, escaped)."""
    if escaped:
        return quote, False
    if ch == "\\" and quote != "'":
        return quote, True
    if quote:
        return (None if ch == quote else quote), False
    return (ch if ch in "\"'" else None), False


def _in_quotes(text: str, pos: int) -> bool:
    """Tell whether position `pos` of `text` is inside a quoted string (or right after a backslash)."""
    quote, escaped = None, False
    for ch in text[:pos]:
        quote, escaped = _quote_step(ch, quote, escaped)
    return quote is not None or escaped


def _strip_heredocs(command: str) -> str:
    """Remove heredoc bodies; a `<<WORD` inside quotes or part of a here-string (`<<<`) opens no heredoc."""
    out, pos = [], 0
    while True:
        m = _HEREDOC_RE.search(command, pos)
        if not m:
            break
        if _in_quotes(command, m.start()) or command[max(m.start() - 1, 0):m.start()] == "<":
            out.append(command[pos:m.start() + 2])
            pos = m.start() + 2
            continue
        out.append(command[pos:m.start()] + m.group(0).split("\n", 1)[0])
        pos = m.end()
    return "".join(out) + command[pos:]


def _normalize(command: str) -> str:
    """Drop heredoc bodies (data, not commands) and turn unquoted newlines into `;`."""
    command = _strip_heredocs(command)
    out, quote, escaped = [], None, False
    for ch in command:
        if ch == "\n" and not escaped and quote is None:
            out.append(" ; ")
            continue
        out.append(ch)
        quote, escaped = _quote_step(ch, quote, escaped)
    return "".join(out)


def _tokens(command: str) -> list[str]:
    """Split a shell command into tokens (operators such as `&&` and `;` are separate tokens); naive split on error."""
    lex = shlex.shlex(_normalize(command), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        return list(lex)
    except ValueError:
        return command.split()


def _segments(command: str) -> list[list[str]]:
    """Split a shell command into simple commands at `&&`, `||`, `;`, `|`, `&`, dropping grouping tokens."""
    segs, cur = [], []
    for tok in _tokens(command):
        if tok in CONTROL:
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        segs.append(cur)
    return [s for s in ([t for t in seg if t not in ("(", ")", "{", "}", "!")] for seg in segs) if s]


def _git_parts(seg: list[str], cwd: Path) -> tuple[list[str], Path]:
    """`git [-C dir] [-c k=v] [--no-pager] sub args…` → ([sub, args…], effective cwd)."""
    args, i = seg[1:], 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args):
            cwd = (cwd / args[i + 1]).resolve()
            i += 2
        elif args[i] == "-c" and i + 1 < len(args):
            i += 2
        else:
            i += 1
    return args[i:], cwd


SED_INPLACE_RE = re.compile(r"-[nsErzub]*i")
PERL_INPLACE_RE = re.compile(r"-[lanpsuUcwWtTSdDE0-9]*i")


def _inplace(cmd: str, args: list[str]) -> bool:
    """Tell whether `sed` / `perl` arguments ask for in-place editing (`-i`, `-i.bak`, `-Ei`, `-pi`, `--in-place[=x]`)."""
    rx = SED_INPLACE_RE if cmd == "sed" else PERL_INPLACE_RE
    return any(a == "--in-place" or (cmd == "sed" and a.startswith("--in-place=")) or rx.match(a) for a in args)


def _written_paths(seg: list[str], cwd: Path) -> list[tuple[str, Path]]:
    """(path, cwd it is relative to) for paths a shell segment writes or deletes (best effort)."""
    out = [(seg[i + 1], cwd) for i, t in enumerate(seg[:-1]) if t in REDIRECTS]
    args = _argv(seg)
    if not args:
        return out
    cmd = Path(args[0]).name
    files = [a for a in args[1:] if not a.startswith("-")]
    if cmd in ("tee", "rm", "mv", "truncate", "shred", "unlink"):
        out += [(f, cwd) for f in files]
    elif cmd in ("sed", "perl") and _inplace(cmd, args[1:]):
        scripted = any(a in ("-e", "-f") or a.startswith(("--expression", "--file")) for a in args[1:])
        writes = files[1:] if cmd == "sed" and not scripted else files
        out += [(f, cwd) for f in writes]
    elif cmd in ("cp", "install", "ln") and files:
        out.append((files[-1], cwd))
    elif cmd == "git":
        sub, gcwd = _git_parts(args, cwd)
        rest = sub[1:]
        if sub[:1] in (["rm"], ["mv"]):
            out += [(a, gcwd) for a in rest if not a.startswith("-") and a != "--"]
        elif sub[:1] == ["checkout"] and "--" in rest:
            source = [a for a in rest[:rest.index("--")] if not a.startswith("-")]
            if source and source[0] != "HEAD":  # restoring from HEAD is how a worker undoes its own change
                out += [(a, gcwd) for a in rest[rest.index("--") + 1:]]
        elif sub[:1] == ["restore"]:
            src = next((a.split("=", 1)[1] for a in rest if a.startswith("--source=")), None)
            if src is None and "-s" in rest and rest.index("-s") + 1 < len(rest):
                src = rest[rest.index("-s") + 1]
            if src and src != "HEAD":
                out += [(a, gcwd) for a in rest if not a.startswith("-") and a != src]
    return out


WRAPPERS = {"timeout", "env", "nice", "nohup", "sudo", "stdbuf", "exec", "command", "unbuffer", "script", "xargs",
            "time", "setsid"}


def _unwrap(seg: list[str], wrappers=WRAPPERS) -> int:
    """Index of the program a simple command runs: skips `VAR=x` words and wrappers (`env`, `timeout 5`,
    `nice -n 5`, …) together with their flags and a numeric duration argument. May return `len(seg)`."""
    i = 0
    while i < len(seg):
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", seg[i]):
            i += 1
        elif Path(seg[i]).name in wrappers:
            i += 1
            while i < len(seg) and (seg[i].startswith("-") or re.fullmatch(r"[\d.]+[smhd]?", seg[i])):
                i += 1
        else:
            break
    return i


def _argv(seg: list[str]) -> list[str]:
    """The simple command without redirections (operator and target) and without the `VAR=x` / wrapper prefix."""
    argv = [t for i, t in enumerate(seg) if t not in REDIRECTS and (i == 0 or seg[i - 1] not in REDIRECTS)]
    return argv[_unwrap(argv):]
