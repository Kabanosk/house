"""A contest's names: the registry name and the alias shown in messages (`<alias> Q-007: B`)."""
from pathlib import Path

from . import registry
from . import spec as specmod


def _notify_spec(contest: Path) -> dict:
    """Return the `notify` mapping of the contest's .house spec, or {} if absent or not a mapping."""
    value = specmod.get(specmod.load_spec(contest / ".house"), "notify")
    return value if isinstance(value, dict) else {}


def contest_name(contest: Path) -> str:
    """Return the contest's registry name (also for resolved paths of adopted repos), else its folder name.

    Args:
        contest: Path to the contest repository (the directory that holds `.house`).

    Returns:
        Registry name, stored as `meta.contest` of sent messages and used to route quote-replies.
    """
    return registry.name_for(contest)


def alias(contest: Path) -> str:
    """Return the short name shown in messages and typed answers (`<alias> Q-007: B`).

    Args:
        contest: Path to the contest repository.

    Returns:
        Spec value `notify.alias` if set, else the contest's registry name.
    """
    return str(_notify_spec(contest).get("alias") or contest_name(contest))
