"""Secret-looking text: the patterns shared by `export` (public copy), `guard` (staged files) and Signal jobs."""
import re
from pathlib import Path

# Prefix patterns must not start inside an identifier: `task_dependencies_…` or `attention_mask_…` contain
# `sk_` + 20 characters and are code, not keys.
SECRET_RES = [re.compile(p) for p in (
    r"(?<![A-Za-z0-9_])sk[-_][A-Za-z0-9_-]{20,}",
    r"(?<![A-Za-z0-9_])AIza[0-9A-Za-z_-]{35}",
    r"(?<![A-Za-z0-9_])hf_[A-Za-z0-9]{30,}",
    r"(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{30,}",
    r"(?<![A-Za-z0-9_])gh[opsu]_[A-Za-z0-9]{30,}",
    r"(?<![A-Za-z0-9_])xox[abprs]-[A-Za-z0-9-]{10,}",
    r"(?i)(api[_-]?key|secret|token|password)\w*[\"']?\s*[:=]\s*[\"'][^\"'\s<>]{16,}[\"']",
    r"(?<![A-Za-z0-9_])xai-[A-Za-z0-9]{20,}",
    r"(?<![A-Za-z0-9_])ghp_[A-Za-z0-9]{30,}",
    r"(?<![A-Za-z0-9_])AKIA[0-9A-Z]{16}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
)]


def has_secret(path: Path) -> bool:
    """Scan one file for secret-looking text (API keys, tokens, private keys).

    Args:
        path: File to scan. Symlinks, directories (submodules) and unreadable files are never reported.

    Returns:
        True when any SECRET_RES pattern matches.
    """
    if path.is_symlink() or not path.is_file():
        return False  # links are exported as links (target content never copied); dirs = submodules
    try:
        text = path.read_text(errors="ignore")
    except OSError:
        return False
    return any(r.search(text) for r in SECRET_RES)
