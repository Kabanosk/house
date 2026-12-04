"""Where house keeps its per-user state."""
import os
from pathlib import Path


def data_dir() -> Path:
    """Return the per-user state directory for house (inbox, sent log, caches), creating it if missing.

    Returns:
        $HOUSE_DATA_DIR if set, else ~/.local/share/house.
    """
    d = Path(os.environ.get("HOUSE_DATA_DIR") or Path.home() / ".local/share/house")
    d.mkdir(parents=True, exist_ok=True)
    return d
