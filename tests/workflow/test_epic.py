"""Epics: tasks merge into the epic branch, `house epic ship` opens one PR."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from houselib.common.fm import parse_frontmatter
from houselib.toolchain import scaffold
from houselib.workflow import checks, epic, merge
from tests.helpers import FAKE_TOOLS, git, make_root
from tests.workflow.test_merge import CALC_OK, TEST_CALC


def task_file(tid: str, epic_key: str | None, status: str = "review") -> str:
    ep = f"epic: {epic_key}\n" if epic_key else ""
    return (f"---\nid: {tid}\ntitle: x\nstatus: {status}\nowner: coder\nbranch: task/{tid}-calc\n{ep}"
            f"depends_on: []\nacceptance:\n  - id: AC-1\n    run: \"python3 -m unittest -q test_calc\"\n"
            f"protected:\n  - test_calc.py\n---\nx\n")


class EpicTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = make_root(Path(self._tmp.name))
        self.c = scaffold.new_contest("c1", None, root=self.root, detect=lambda: FAKE_TOOLS)
        self.house = self.c / ".house"

    def tearDown(self):
        self._tmp.cleanup()

    def plan(self, tid: str, key: str | None):
        (self.house / "tasks" / f"{tid}-calc.md").write_text(task_file(tid, key))
        checks.freeze(self.house, tid)
        git(self.c, "add", ".house")
        git(self.c, "commit", "-q", "-m", f"plan {tid}")

    def test_start_validates_and_creates_worktree(self):
        wt, branch = epic.start(self.c, "KAB-12", "upload-flow")
        self.assertEqual(branch, "kab-12-upload-flow")
        self.assertEqual(wt, self.c / ".worktrees" / "epic-kab-12")
        self.assertTrue((wt / ".house").is_dir())
        for key, slug in (("kab-12", "x"), ("KAB12", "x"), ("KAB-12", "Up Load")):
            with self.assertRaises(ValueError):
                epic.start(self.c, key, slug)
        with self.assertRaises(ValueError):
            epic.start(self.c, "KAB-12", "again")

    def test_task_without_epic_targets_the_contest(self):
        self.plan("T001", None)
        self.assertEqual(epic.target_for(self.c, "T001"), self.c)

    def test_task_with_unstarted_epic_is_refused(self):
        self.plan("T001", "KAB-1")
        with self.assertRaises(ValueError):
            epic.target_for(self.c, "T001")

    def test_task_merges_into_epic_branch_not_main(self):
        self.plan("T001", "KAB-1")
        wt_epic, branch = epic.start(self.c, "KAB-1", "calc")
        main_head = git(self.c, "rev-parse", "main").strip()
        task_wt = self.c / ".worktrees" / "T001-calc"
        git(self.c, "worktree", "add", "-q", str(task_wt), "-b", "task/T001-calc", branch)
        (task_wt / "calc.py").write_text(CALC_OK)
        (task_wt / "test_calc.py").write_text(TEST_CALC)
        git(task_wt, "add", "-A")
        git(task_wt, "commit", "-q", "-m", "T001 work")
        target = epic.target_for(self.c, "T001")
        self.assertEqual(target, wt_epic)
        out = merge.merge_task(target, "T001", task_wt)
        self.assertTrue(out.ok, out.message)
        self.assertEqual(git(self.c, "rev-parse", "main").strip(), main_head)  # main untouched
        self.assertTrue((wt_epic / "calc.py").is_file())
        self.assertFalse((self.c / "calc.py").exists())
        self.assertFalse(task_wt.exists(), "task worktree removed after the merge")
        self.assertEqual(epic.status(self.c, "KAB-1"), [("T001", "done")])
        task = parse_frontmatter(next((wt_epic / ".house/tasks").glob("T001-*.md")).read_text())[0]
        self.assertEqual(task["epic"], "KAB-1")


class ShipTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = make_root(Path(self._tmp.name))
        self.c = scaffold.new_contest("c1", None, root=self.root, detect=lambda: FAKE_TOOLS)
        self.calls = []

    def tearDown(self):
        self._tmp.cleanup()

    def run_stub(self, cmd, **kw):
        self.calls.append(cmd)
        if cmd[0] == "git" and cmd[1] == "push":
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[0] == "gh":
            return subprocess.CompletedProcess(cmd, 0, "https://github.com/o/r/pull/7\n", "")
        return subprocess.run(cmd, **kw)

    def write_task(self, tid: str, status: str):
        wt = epic.worktree_path(self.c, "KAB-1")
        (wt / ".house/tasks" / f"{tid}-calc.md").write_text(task_file(tid, "KAB-1", status))
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", f"{tid} {status}")

    def test_ship_refuses_open_tasks_and_missing_tasks(self):
        epic.start(self.c, "KAB-1", "calc")
        with self.assertRaises(ValueError):
            epic.ship(self.c, "KAB-1", "KAB-1 calc", run=self.run_stub)
        self.write_task("T001", "doing")
        with self.assertRaises(ValueError) as cm:
            epic.ship(self.c, "KAB-1", "KAB-1 calc", run=self.run_stub)
        self.assertIn("T001 (doing)", str(cm.exception))
        self.assertFalse([c for c in self.calls if c[0] == "gh"])

    def test_ship_pushes_and_opens_one_pr(self):
        epic.start(self.c, "KAB-1", "calc")
        self.write_task("T001", "done")
        url = epic.ship(self.c, "KAB-1", "KAB-1 calc", run=self.run_stub)
        self.assertEqual(url, "https://github.com/o/r/pull/7")
        push = next(c for c in self.calls if c[:2] == ["git", "push"])
        self.assertEqual(push[-1], "kab-1-calc")
        pr = next(c for c in self.calls if c[0] == "gh")
        self.assertIn("--title", pr)
        self.assertEqual(pr[pr.index("--base") + 1], "main")
        self.assertIn("T001 (done)", pr[pr.index("--body") + 1])


if __name__ == "__main__":
    unittest.main()


class LinearHintsTest(unittest.TestCase):
    def test_hints_only_when_team_is_set(self):
        from houselib.toolchain import adapters
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp))
            c = scaffold.new_contest("c1", None, root=root, detect=lambda: FAKE_TOOLS)
            self.assertEqual(adapters.linear_hints(c), [])
            spec = c / ".house/spec.yaml"
            spec.write_text(spec.read_text().replace("  team: null", "  team: KAB"))
            hints = "\n".join(adapters.linear_hints(c))
            self.assertIn("claude mcp add --transport http linear-server https://mcp.linear.app/mcp", hints)
            self.assertIn("codex mcp add linear --url https://mcp.linear.app/mcp", hints)
