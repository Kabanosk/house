"""Chat commands answered by house without a model: `/lb` and `/status`, in any allowed Signal chat.

Reads only the message store (after `signal.store.pull`), never `receive`. The systemd unit
`house-signal-pull.service` runs `house signal tick` after every pull; one `tick` reads the events newer than its
cursor and answers the commands among them. Rules a reader of this module must keep:

* A command is the first word of the message as sent (`raw`), `/lb` or `/status`, optionally `/cmd@<host>`;
  house's own messages (text starting with 🤖), edits, reactions and events without an envelope never count.
* One Signal account may be linked to several computers, each running house. Each event is answered by exactly
  one host (see `signal.host`): the one named (`/lb@work`), the host of a quoted house message, else the shared
  default `agent_host` from `signal.toml`. A broken host config pauses answering (the cursor stays) with one alarm
  in Note to Self.
* `/lb` never fetches: it compares the newest stored snapshot with the one this chat saw at its previous `/lb`
  (`workflow.leaderboard.summary`).

State: `<data dir>/signal/commands/state.json` (dir 0700): `cursor` (store seq read so far), `lb_seen`
(`chat|contest` → what that chat saw), `status_at` (chat → last `/status`, rate limit), `host_alarm`. The first
tick takes `cursor`, `lb_seen`, `status_at` and `host_alarm` over from the retired `signal/agent/state.json`.
"""
import fcntl
import os
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

COMMANDS = {"/status": "status", "/lb": "lb"}
SELF = "self"
STATUS_EVERY = timedelta(seconds=30)
KNOWN_HOSTS_DAYS = 30
INHERITED = ("cursor", "lb_seen", "status_at", "host_alarm")  # keys taken over from signal/agent/state.json


@dataclass
class Command:
    """A chat command: `name` (status, lb), store `key` (`chat:author:ts`), `chat`, `author` (ACI, else number),
    `own` (sent by the owner's account), `quote_ts`, and `host` named with `/cmd@<host>` (else None)."""

    name: str
    key: str
    chat: str
    author: str
    own: bool
    quote_ts: int | None
    host: str | None = None

    @property
    def ts(self) -> int:
        return int(self.key.rsplit(":", 1)[1])


def _sent_text(event: dict) -> str:
    """The text exactly as sent (mentions still U+FFFC), from `raw`; the stored text when there is no envelope."""
    env = (event.get("raw") or {}).get("envelope") or {}
    msg = ((env.get("syncMessage") or {}).get("sentMessage") or env.get("dataMessage") or {})
    text = msg.get("message") if isinstance(msg, dict) else None
    return unicodedata.normalize("NFKC", str(text if text is not None else event.get("text") or ""))


def parse(event: dict) -> Command | None:
    """A `Command` for `/lb` or `/status` (any chat, optionally `@host`); None for everything else."""
    if event.get("kind") != "message" or event.get("dir") not in ("in", "own"):
        return None
    if not event.get("raw") or (event.get("meta") or {}).get("migrated"):
        return None  # migrated or reconstructed events: no envelope, never a command
    sent = _sent_text(event)
    if sent.lstrip().startswith("🤖"):
        return None
    words = sent.strip().lower().split()
    head, _, host = (words[0] if words else "").partition("@")
    if head not in COMMANDS:
        return None
    sender = event.get("sender") or {}
    return Command(COMMANDS[head], str(event["key"]), str(event.get("chat")),
                   str(sender.get("uuid") or sender.get("number") or "?"), event.get("dir") == "own",
                   (event.get("quote") or {}).get("ts"), host or None)


# --- state ------------------------------------------------------------------------------------------------------

class State:
    """`<data dir>/signal/commands/state.json` with a non-blocking lock (`tick` never waits for another one)."""

    def __init__(self):
        from ..signal import store as signalstore
        self.dir = signalstore.store_dir() / "commands"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.dir.chmod(0o700)
        self._inherit(signalstore.store_dir() / "agent" / "state.json")

    def _inherit(self, old: Path) -> None:
        from ..signal import store as signalstore
        if (self.dir / "state.json").exists() or not old.exists():
            return
        prev = signalstore.read_json(old, {})
        if isinstance(prev, dict):
            self.set(**{k: prev[k] for k in INHERITED if k in prev})

    @contextmanager
    def lock(self):
        """Exclusive lock `commands.lock`; yields whether it is held."""
        fd = os.open(self.dir / "commands.lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
            except BlockingIOError:
                held = False
            yield held
            if held:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def get(self) -> dict:
        from ..signal import store as signalstore
        value = signalstore.read_json(self.dir / "state.json", {})
        return value if isinstance(value, dict) else {}

    def set(self, **changes) -> dict:
        from ..signal import store as signalstore
        state = {**self.get(), **changes}
        signalstore.write_json(self.dir / "state.json", state)
        return state


# --- replies ----------------------------------------------------------------------------------------------------

def _say(sig, chat: str, text: str, *, contest: str | None = None, quote=None) -> int | None:
    """Send one message from house to a chat (prefix with this host, logged by `Signal.send`)."""
    from ..bridge import notify
    name = None
    if contest:
        from ..contest import identity
        name = identity.contest_name(Path(contest))
    return sig.send(f"{notify.house_prefix(contest)} {text}", group_id=None if chat == SELF else chat,
                    quote=quote, meta={"origin": "command", "contest": name})


def _leaderboard(cmd: Command, sig, state: State, chats: dict, now: datetime, quote) -> None:
    """`/lb`: per contest of the chat, changes since this chat's previous `/lb` (state `lb_seen`), never a fetch."""
    from ..signal.read import parse_iso
    from . import leaderboard
    chat = chats.get(cmd.chat)
    contests = list(chat.contests) if chat is not None else []
    if not contests:
        _say(sig, cmd.chat, "brak konkursu dla tej rozmowy", quote=quote)
        return
    for c in contests:
        key = f"{cmd.chat}|{c}"
        try:
            if leaderboard.config(c) is None:
                _say(sig, cmd.chat, "brak konfiguracji rankingu (spec.yaml: leaderboard.cmd)", contest=str(c),
                     quote=quote)
                continue
            prev = (state.get().get("lb_seen") or {}).get(key) or {}
            answer = leaderboard.summary(c, prev.get("at"), parse_iso(prev.get("asked")), now)
        except Exception as e:  # noqa: BLE001 — a broken leaderboard file must not stop the other commands
            _say(sig, cmd.chat, f"błąd odczytu rankingu: {e}"[:300], contest=str(c), quote=quote)
            continue
        own = (prev["ts"], sig.account) if answer.sentences and prev.get("ts") else quote
        ts = _say(sig, cmd.chat, answer.text, contest=str(c), quote=own)
        if ts is not None and answer.at:
            seen = dict(state.get().get("lb_seen") or {})
            seen[key] = {"at": answer.at, "ts": ts, "asked": now.isoformat()}
            state.set(lb_seen=seen)


def _status(cmd: Command, sig, state: State, chats: dict, now: datetime, quote) -> None:
    """`/status`: this host (and whether it is the default), the last Signal receive, the chat's contests.
    At most once per 30 s per chat."""
    from ..signal import host as signalhost
    from ..signal import store as signalstore
    from ..signal.read import fmt_time, parse_iso
    last = (state.get().get("status_at") or {}).get(cmd.chat)
    if last and parse_iso(last) and now - parse_iso(last) < STATUS_EVERY:
        return
    state.set(status_at={**(state.get().get("status_at") or {}), cmd.chat: now.isoformat()})
    host = signalhost.this_host()
    default = " (domyślny)" if signalhost.agent_host() in (None, host) else ""
    pulled = parse_iso((signalstore.read_state() or {}).get("last_pull_ok"))
    chat = chats.get(cmd.chat)
    contests = [Path(c).name for c in (chat.contests if chat is not None else ())]
    lines = [f"host: {host}{default}", f"ostatni odbiór: {fmt_time(pulled, now) if pulled else '—'}",
             f"konkursy: {', '.join(contests) or 'brak'}"]
    _say(sig, cmd.chat, "\n".join(lines), contest=str(chat.contests[0]) if contests else None, quote=quote)


def handle(cmd: Command, sig, state: State, chats: dict, now: datetime) -> None:
    """Answer one command, quoting it."""
    quote = (cmd.ts, cmd.author)
    if cmd.name == "lb":
        _leaderboard(cmd, sig, state, chats, now, quote)
    elif cmd.name == "status":
        _status(cmd, sig, state, chats, now, quote)


# --- hosts ------------------------------------------------------------------------------------------------------

def _quoted(event: dict, events: list[dict]) -> tuple[str | None, dict | None]:
    """(text, stored event) of the message `event` quotes: the stored text, else the quote's (a sender's client
    fills the quote, so the stored copy is the one to trust)."""
    quote = event.get("quote") or {}
    if quote.get("ts") is None:
        return None, None
    stored = next((e for e in events if e.get("ts") == quote["ts"] and e.get("chat") == event.get("chat")
                   and e.get("kind") == "message"), None)
    return (stored or {}).get("text") or quote.get("text"), stored


def target_host(cmd: Command, event: dict, events: list[dict] = ()) -> str | None:
    """Host a command is addressed to; None means the default `agent_host`.

    The host named (`/cmd@X`), else the host of the quoted house message (None for one from before hosts were
    named)."""
    from ..signal import host as signalhost
    if cmd.host:
        return cmd.host
    house = signalhost.parse_prefix(_quoted(event, events)[0])
    return house[1] if house else None


def seen_hosts(events: list[dict], now: datetime) -> set[str]:
    """Hosts named in the prefix of a house message (sent here or synced from another device) in the last 30 days."""
    from ..signal import host as signalhost
    cutoff = (now - timedelta(days=KNOWN_HOSTS_DAYS)).timestamp() * 1000
    parsed = (signalhost.parse_prefix(e.get("text")) for e in events
              if e.get("dir") in ("out", "own") and int(e.get("ts") or 0) >= cutoff)
    return {p[1] for p in parsed if p and p[1]}


def known_hosts(events: list[dict], now: datetime) -> list[str]:
    """This host, `agent_host` and every host seen in the last 30 days, sorted."""
    from ..signal import host as signalhost
    return sorted((seen_hosts(events, now) | {signalhost.this_host(), signalhost.agent_host()}) - {None})


def _host_config_broken(sig, state: State) -> bool:
    """True when `host` / `agent_host` in signal.toml are broken, so a command could be answered twice or never.

    The owner gets one alarm in Note to Self per distinct problem; events wait (the cursor stays) until the fix.
    """
    from ..signal import host as signalhost
    problems = signalhost.problems()
    text = "; ".join(problems)
    if state.get().get("host_alarm") != text:
        if problems:
            _say(sig, SELF, f"komendy Signala wstrzymane na {signalhost.this_host()}: {text}. Czekają na poprawkę "
                            "(`house doctor`).")
        state.set(host_alarm=text)
    return bool(problems)


def _elsewhere(cmd: Command, event: dict, sig, chats: dict, events: list[dict], now: datetime) -> bool:
    """True when another host answers this command (this one only moves the cursor).

    A host name nobody knows is answered by the default host, so a typo is never swallowed silently.
    """
    from ..signal import host as signalhost
    if signalhost.addressed_to_me(target_host(cmd, event, events)):
        return False
    if cmd.host and cmd.chat in chats and signalhost.addressed_to_me(None):
        hosts = known_hosts(events, now)
        if cmd.host not in hosts:
            _say(sig, cmd.chat, f"host {cmd.host[:20]} nie pisał od {KNOWN_HOSTS_DAYS} dni (znane: "
                 f"{', '.join(hosts)}); jeśli to literówka, napisz jeszcze raz z dobrą nazwą",
                 quote=(cmd.ts, cmd.author))
    return True


# --- tick -------------------------------------------------------------------------------------------------------

def tick(sig, now: datetime | None = None) -> list[str]:
    """One round after a pull: answer the commands newer than the cursor.

    The first round with no state only sets the cursor (old commands are never answered). A busy lock returns at
    once.

    Args:
        sig: A `Signal` client (needed to reply); None → nothing happens.
        now: Reference time. Defaults to now.

    Returns:
        Log lines.
    """
    from ..signal import chats as signalchats
    from ..signal import store as signalstore
    if sig is None:
        return ["komendy: Signal wyłączony"]
    now = now or datetime.now().astimezone()
    state = State()
    log: list[str] = []
    with state.lock() as held:
        if not held:
            return ["komendy: inny tick trwa"]
        cursor = state.get().get("cursor")
        if cursor is None:
            state.set(cursor=signalstore.last_seq())
            return ["komendy: kursor ustawiony, historia pominięta"]
        if _host_config_broken(sig, state):
            return ["komendy: wstrzymane (signal.toml)"]
        latest = signalstore.latest(list(signalstore.iter_events()))
        chats = signalchats.allowed(None)
        top = int(cursor)
        for e in sorted((e for e in latest if int(e.get("first_seq") or 0) > int(cursor)),
                        key=lambda e: e["first_seq"]):
            top = max(top, int(e["first_seq"]))
            cmd = parse(e)
            if cmd is None or cmd.chat not in chats or _elsewhere(cmd, e, sig, chats, latest, now):
                continue
            handle(cmd, sig, state, chats, now)
            log.append(f"komendy: {cmd.name} w {chats[cmd.chat].alias}")
        state.set(cursor=top)
    return log


def doctor_lines() -> list[str]:
    """`house doctor` lines about which computer answers chat commands, or why routing may misfire."""
    from ..signal import host as signalhost
    from ..signal import store as signalstore
    lines = [f"! komendy: {p}" for p in signalhost.problems()]
    default, me = signalhost.agent_host(), signalhost.this_host()
    seen = seen_hosts(signalstore.latest(list(signalstore.iter_events())), datetime.now().astimezone())
    if default:
        if default != me and default not in seen:
            lines.append(f"! komendy: agent_host {default} nie pisał od {KNOWN_HOSTS_DAYS} dni: literówka? Komendy "
                         "bez wskazanego hosta czekają na niego, a ten komputer je pomija")
        return [f"✓ komendy: host: {me} · domyślny: {default}", *lines]
    others = sorted(seen - {me})
    if not others:
        return [f"✓ komendy: host: {me}", *lines]
    warning = (f"! komendy: brak agent_host w signal.toml, a na tym koncie Signal piszą też: {', '.join(others)}; "
               "każdy komputer odpowie na /lb i /status bez wskazanego hosta, wpisz ten sam `agent_host` na każdym")
    return [warning, *lines]
