"""R6: one `HOUSE_ROOT`; no path depends on how deep a module sits in `houselib/`."""
import re
import unittest

from houselib import HOUSE_ROOT
from tests import helpers  # noqa: F401  (sets the test environment before houselib is imported)


class PathsTest(unittest.TestCase):
    def test_house_root_points_at_the_checkout(self):
        self.assertTrue((HOUSE_ROOT / "core/docker/agent").is_dir())
        self.assertTrue((HOUSE_ROOT / "bin/house-hook").is_file())

    def test_no_parents_index_outside_the_package_root(self):
        offenders = [str(p.relative_to(HOUSE_ROOT)) for p in (HOUSE_ROOT / "houselib").rglob("*.py")
                     if p.name != "__init__.py" or p.parent.name != "houselib"
                     if re.search(r"parents\[", p.read_text())]
        self.assertEqual(offenders, [])

    def test_no_second_root_constant(self):
        self.assertEqual([str(p.name) for p in (HOUSE_ROOT / "houselib").rglob("*.py")
                          if "CODE_ROOT" in p.read_text()], [])

    def test_secrets_moved_not_copied(self):
        from houselib.agent import jobs as signalagent
        from houselib.common import secrets
        from houselib.guard import rules
        from houselib.workflow import export
        self.assertTrue(any(r.search("sk_live_" + "a" * 24) for r in secrets.SECRET_RES))
        self.assertIs(export.has_secret, secrets.has_secret)
        self.assertIs(rules.SECRET_RES, secrets.SECRET_RES)
        self.assertFalse(hasattr(export, "SECRET_RES"))  # moved, not copied
        self.assertTrue(hasattr(signalagent, "HOUSE_ROOT"))

    def test_data_dir_honours_env(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock

        from houselib.common.paths import data_dir
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"HOUSE_DATA_DIR": f"{d}/x/y"}):
            self.assertEqual(data_dir(), Path(d) / "x" / "y")
            self.assertTrue((Path(d) / "x" / "y").is_dir())


if __name__ == "__main__":
    unittest.main()
