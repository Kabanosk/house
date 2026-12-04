"""Layer 6: what every command module shares: the contest directory and the list of registered contests.

This is the only place in the CLI that reads `HOUSE_ROOT`. Command modules call `base.contest_dir(...)` and read
`base.HOUSE_ROOT` (never `from .base import HOUSE_ROOT`), so a test can patch it in one place.
"""
from pathlib import Path

from .. import HOUSE_ROOT
from ..contest import registry
from ..toolchain import scaffold


def contest_dir(name: str) -> Path:
    """Resolve a contest name to its directory.

    Args:
        name: Contest name, lowercase words/numbers separated by single hyphens.

    Returns:
        `<house root>/contests/<name>`.

    Raises:
        ValueError: The name is not valid (e.g. contains "..", "/" or uppercase letters).
    """
    scaffold.validate_name(name)  # raises ValueError: never resolve "..", "/x", etc.
    return HOUSE_ROOT / "contests" / name


def _all_contests() -> list[Path]:
    """List contests registered in contests.yaml that exist locally and have a `.house/` directory."""
    names = registry.load(HOUSE_ROOT / "contests.yaml")
    return [HOUSE_ROOT / "contests" / n for n in names if (HOUSE_ROOT / "contests" / n / ".house").is_dir()]
