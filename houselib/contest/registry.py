"""contests.yaml: one `name: url` per line (url may be empty = local only).

Used by: `house new`, `house adopt` (register a contest), `house sync` (clone missing contests), and
`house inbox`/`deadlines`/`doctor` (list contests). The file lives in the house repo root and is read with the
`fm` YAML subset.
"""
import re
from datetime import datetime, timedelta
from pathlib import Path

from .. import HOUSE_ROOT
from ..common.fm import parse_mapping
from . import spec as specmod

DEFAULT_ROOT = HOUSE_ROOT

def load(path: Path) -> dict[str, str]:
    """Read the registry.

    Args:
        path: Path of `contests.yaml`; a missing file means an empty registry.

    Returns:
        Contest name to URL; "" for local-only contests.
    """
    if not path.exists():
        return {}
    return {k: ("" if v is None else str(v)) for k, v in parse_mapping(path.read_text()).items()}


def contests(root: Path | None = None) -> list[Path]:
    """List registered contests that exist on this machine.

    Args:
        root: House repo root; defaults to `DEFAULT_ROOT`.

    Returns:
        `root/contests/<name>` for each registered name that has a `.house/` directory (symlinks not resolved).
    """
    root = root or DEFAULT_ROOT
    return [root / "contests" / n for n in load(root / "contests.yaml") if (root / "contests" / n / ".house").is_dir()]


def name_for(path: Path, root: Path | None = None) -> str:
    """Find a contest's registry name.

    Args:
        path: A contest path; a resolved path of an adopted (symlinked) repo is matched too.
        root: House repo root; defaults to `DEFAULT_ROOT`.

    Returns:
        The registered name, else the last path component.
    """
    root = root or DEFAULT_ROOT
    target = Path(path).resolve()
    for n in load(root / "contests.yaml"):
        if (root / "contests" / n).resolve() == target:
            return n
    return Path(path).name


def add(path: Path, name: str, url: str) -> None:
    """Add or update a contest in the registry file (entries are written sorted).

    Args:
        path: Path of `contests.yaml`; created when missing.
        name: Contest name.
        url: Git URL, or "" for a local-only contest.
    """
    entries = load(path)
    entries[name] = url
    body = "".join(f"{k}: {v}\n" if v else f"{k}:\n" for k, v in sorted(entries.items()))
    path.write_text(body)


def sync(root: Path) -> list[str]:
    """Clone registered contests that are missing locally. Empty URL = local only, skipped.

    Args:
        root: House repo root; clones go to `root/contests/<name>` with the local git identity of `root`.

    Returns:
        Names of the contests cloned.

    Raises:
        RuntimeError: A git clone failed.
    """
    from ..common.gitutil import git, identity, set_identity

    user, email = identity(root)
    cloned = []
    for name, url in load(root / "contests.yaml").items():
        target = root / "contests" / name
        if not url or target.exists():
            continue
        target.parent.mkdir(exist_ok=True)
        git(target.parent, "clone", "-q", url, name)
        set_identity(target, user, email)
        cloned.append(name)
    return cloned


def _end_of(value) -> datetime | None:
    """Convert a spec timeline.end value to a local naive datetime (bare date = end of day); None if unusable."""
    if value is None or str(value).strip() in ("", "null"):
        return None
    text = str(value).strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        dt += timedelta(days=1)
    return dt


def running(contests: list[Path], now: datetime | None = None) -> list[Path]:
    """Filter contests down to those still running.

    Args:
        contests: Contest repository paths; each is read through its `.house` spec.
        now: Reference time (local, naive). Defaults to the current time.

    Returns:
        The contests whose spec `timeline.end` is empty, unparsable or not yet passed, in input order.
    """
    now = now or datetime.now()
    out = []
    for c in contests:
        end = _end_of(specmod.get(specmod.load_spec(c / ".house"), "timeline.end"))
        if end is None or end > now:
            out.append(c)
    return out


def all_running() -> list[Path]:
    """Return every running contest from the registry (`contests()`)."""
    return running(contests())
