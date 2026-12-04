import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from houselib.toolchain import repo_settings, scaffold
from tests.helpers import FAKE_TOOLS, make_root


def fake_run(view_rc=0, patch_rc=0, missing=False, calls=None):
    def run(cmd, **kw):
        if calls is not None:
            calls.append(cmd)
        if missing:
            raise FileNotFoundError("gh")
        if cmd[1:3] == ["repo", "view"]:
            return subprocess.CompletedProcess(cmd, view_rc, json.dumps({"nameWithOwner": "o/r"}), "no remote")
        return subprocess.CompletedProcess(cmd, patch_rc, "", "403 admin rights required")
    return run


class ApplyTest(unittest.TestCase):
    def test_patches_squash_only(self):
        calls = []
        done, msg = repo_settings.apply(Path("/x/c"), run=fake_run(calls=calls))
        self.assertTrue(done)
        patch = " ".join(calls[1])
        self.assertIn("repos/o/r", patch)
        for want in ("allow_squash_merge=true", "allow_merge_commit=false", "allow_rebase_merge=false",
                     "delete_branch_on_merge=true", "squash_merge_commit_title=PR_TITLE"):
            self.assertIn(want, patch)

    def test_missing_gh_gives_hint_not_exception(self):
        done, msg = repo_settings.apply(Path("/x/c"), run=fake_run(missing=True))
        self.assertFalse(done)
        self.assertIn("bin/house repo-settings c", msg)

    def test_no_github_repo(self):
        done, msg = repo_settings.apply(Path("/x/c"), run=fake_run(view_rc=1))
        self.assertFalse(done)
        self.assertIn("no GitHub repo", msg)

    def test_refused_patch(self):
        done, msg = repo_settings.apply(Path("/x/c"), run=fake_run(patch_rc=1))
        self.assertFalse(done)
        self.assertIn("admin rights", msg)


class ScaffoldHookTest(unittest.TestCase):
    def test_new_contest_calls_settings_and_survives_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp))
            seen = []
            c = scaffold.new_contest("x1", None, root=root, detect=lambda: FAKE_TOOLS,
                                     repo_settings=lambda p: (seen.append(p) or (False, "no gh")))
            self.assertEqual(seen, [c])
            self.assertTrue((c / ".house/spec.yaml").is_file())

    def test_default_does_not_touch_github(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp))
            scaffold.new_contest("x2", None, root=root, detect=lambda: FAKE_TOOLS)


if __name__ == "__main__":
    unittest.main()
