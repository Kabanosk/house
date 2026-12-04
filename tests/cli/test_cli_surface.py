"""R2: `house --help` and the --help of every (sub)command stay byte-identical across the layout refactor.

Help is compared with runs of whitespace collapsed: argparse wraps the usage line differently across Python
versions (3.12 vs 3.13+), and that is not a change of the surface.

Regenerate the snapshot deliberately with `UPDATE_SNAPSHOT=1 python3 -m unittest tests.cli.test_cli_surface`
(or `... discover -s tests -t . -p test_cli_surface.py`)."""
import argparse
import json
import os
import unittest
from unittest import mock

from houselib import cli
from tests import helpers  # noqa: F401  (sets the test environment before houselib is imported)

SNAPSHOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "cli_surface.json")


def _walk(parser: argparse.ArgumentParser, path: str, out: dict[str, str]) -> None:
    out[path] = parser.format_help()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                _walk(sub, f"{path} {name}", out)


def _norm(text: str) -> str:
    return " ".join(text.split())


def collect() -> dict[str, str]:
    with mock.patch.dict(os.environ, {"COLUMNS": "100"}):
        parser = cli.build_parser()
        parser.prog = "house"
        out: dict[str, str] = {}
        _walk(parser, "house", out)
    return out


class CliSurfaceTest(unittest.TestCase):
    def test_help_unchanged(self):
        current = collect()
        if os.environ.get("UPDATE_SNAPSHOT"):
            with open(SNAPSHOT, "w") as f:
                json.dump(current, f, indent=1, sort_keys=True, ensure_ascii=False)
                f.write("\n")
        with open(SNAPSHOT) as f:
            stored = json.load(f)
        self.assertEqual(sorted(stored), sorted(current))
        for key in stored:
            self.assertEqual(_norm(stored[key]), _norm(current[key]), key)

    def test_snapshot_covers_main_commands(self):
        for key in ("house", "house signal", "house signal agent", "house exp", "house guard", "house night"):
            self.assertIn(key, collect())


if __name__ == "__main__":
    unittest.main()
