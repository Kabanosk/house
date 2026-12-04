"""Tests for tools/relayout.py (throwaway; removed together with the script after the layout refactor)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import relayout

CFG = relayout.Config(
    moves={"signalstore": "signal.store", "signal": "signal.client", "signalchats": "signal.chats",
           "notify": "bridge.notify", "fm": "common.fm", "guardx": "guardx.rules"},
    funcs={("notify", "data_dir"): "common.paths"},
)


def rewrite(src: str, rel: str, cfg: relayout.Config = CFG) -> tuple[str, list[str]]:
    return relayout.rewrite_source(src, Path(rel), cfg)


class RewriteTest(unittest.TestCase):
    def test_multi_name_import_splits_over_packages(self):
        out, _ = rewrite("from . import fm, signalstore, other\n", "houselib/x.py")
        self.assertEqual(out.splitlines(), ["from . import other", "from .common import fm",
                                            "from .signal import store as signalstore"])

    def test_lazy_import_inside_function_keeps_indent(self):
        src = "def f():\n    from . import signalstore\n    return signalstore.pull()\n"
        out, _ = rewrite(src, "houselib/x.py")
        self.assertEqual(out, "def f():\n    from .signal import store as signalstore\n    return signalstore.pull()\n")

    def test_absolute_import_in_test_file(self):
        out, _ = rewrite("from houselib import signalstore\n", "tests/test_x.py")
        self.assertEqual(out, "from houselib.signal import store as signalstore\n")
        out, _ = rewrite("from houselib.signalchats import Chat\n", "tests/test_x.py")
        self.assertEqual(out, "from houselib.signal.chats import Chat\n")

    def test_aliased_names_get_own_statements_with_indent(self):
        src = "def f():\n    from . import signalstore, signalchats, fm\n"
        out, _ = rewrite(src, "houselib/x.py")
        self.assertEqual(out, "def f():\n    from .signal import chats as signalchats\n    from .signal import store as signalstore\n"
                              "    from .common import fm\n")

    def test_name_that_does_not_change_has_no_alias(self):
        out, _ = rewrite("from . import notify\n", "houselib/x.py")
        self.assertEqual(out, "from .bridge import notify\n")

    def test_existing_alias_is_kept(self):
        out, _ = rewrite("from . import signalstore as st\n", "houselib/x.py")
        self.assertEqual(out, "from .signal import store as st\n")

    def test_patch_strings(self):
        src = 'mock.patch("houselib.signalstore.pull")\nmock.patch("houselib.signal.from_config")\n'
        out, _ = rewrite(src, "tests/test_x.py")
        self.assertEqual(out, 'mock.patch("houselib.signal.store.pull")\nmock.patch("houselib.signal.client.from_config")\n')

    def test_segment_boundary(self):
        out, _ = rewrite('x = "houselib.signalstore_extra"\n"houselib.signal.store.x"\n', "tests/test_x.py")
        self.assertEqual(out, 'x = "houselib.signalstore_extra"\n"houselib.signal.store.x"\n')

    def test_funcs_patch_target_and_import(self):
        out, _ = rewrite('mock.patch("houselib.notify.data_dir")\n', "tests/test_x.py")
        self.assertEqual(out, 'mock.patch("houselib.common.paths.data_dir")\n')
        out, _ = rewrite("from .notify import data_dir, send\n", "houselib/x.py")
        self.assertEqual(sorted(out.splitlines()), ["from .bridge.notify import send", "from .common.paths import data_dir"])

    def test_file_one_level_deeper_uses_double_dot(self):
        out, _ = rewrite("from .. import fm\n", "houselib/signal/y.py")
        self.assertEqual(out, "from ..common import fm\n")

    def test_moved_file_reads_level_one_imports_as_flat(self):
        # houselib/signal/store.py was moved this phase; its old `from . import signalchats` meant houselib.signalchats
        out, _ = rewrite("from . import signalchats\n", "houselib/signal/store.py")
        self.assertEqual(out, "from . import chats as signalchats\n")
        out, _ = rewrite("from .signalchats import allowed\n", "houselib/signal/store.py")
        self.assertEqual(out, "from .chats import allowed\n")

    def test_moved_file_reaches_flat_modules_with_double_dot(self):
        # contest/registry.py moved from the flat houselib/: HOUSE_ROOT and a still-flat module are one level up now
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "houselib" / "contest").mkdir(parents=True)
            (root / "houselib" / "checks.py").write_text("")
            (root / "houselib" / "contest" / "identity.py").write_text("")
            cfg = relayout.Config(moves={"registry": "contest.registry", "spec": "contest.spec"})
            src = ("from . import HOUSE_ROOT, spec\nfrom .checks import x\nfrom . import identity\n"
                   "from .fm import y\n")
            out, _ = relayout.rewrite_source(src, Path("houselib/contest/registry.py"), cfg, root)
            self.assertEqual(out, "from . import spec\nfrom .. import HOUSE_ROOT\nfrom ..checks import x\n"
                                  "from . import identity\nfrom ..fm import y\n")
            again, _ = relayout.rewrite_source(out, Path("houselib/contest/registry.py"), cfg, root)
            self.assertEqual(again, out)

    def test_comments_and_paths(self):
        out, _ = rewrite("# see houselib/signalstore.py and houselib.notify\nx = 1\n", "houselib/x.py")
        self.assertEqual(out, "# see houselib/signal/store.py and houselib.bridge.notify\nx = 1\n")

    def test_idempotent_including_same_name_move(self):
        src = ("from . import signal, signalstore, fm\nfrom .signal import Signal\nfrom . import signal as s\n"
               'mock.patch("houselib.signal.from_config")\n# houselib/signal.py\n')
        once, _ = rewrite(src, "houselib/x.py")
        twice, _ = rewrite(once, "houselib/x.py")
        self.assertEqual(once, twice)
        self.assertIn("from .signal import client as signal", once)
        self.assertIn("from .signal.client import Signal", once)
        self.assertIn("from .signal import client as s", once)
        out, _ = rewrite("from houselib import signal\n", "tests/test_x.py")
        self.assertEqual(out, "from houselib.signal import client as signal\n")
        self.assertIn("houselib/signal/client.py", once)

    def test_submodule_of_new_package_is_left_alone(self):
        src = "from .signal import store\nfrom .signal import client as signal\n"
        out, _ = rewrite(src, "houselib/x.py")
        self.assertEqual(out, src)

    def test_unrelated_imports_and_stdlib_signal_untouched(self):
        src = "import signal\nimport os\nfrom os import path\nfrom . import other\n"
        out, _ = rewrite(src, "houselib/x.py")
        self.assertEqual(out, src)

    def test_import_with_comment_needs_hand_fix(self):
        with self.assertRaises(relayout.Unsupported):
            rewrite("from . import (  # why\n    fm,\n)\n", "houselib/x.py")

    def test_moved_function_use_is_reported(self):
        src = "from . import notify\n\nnotify.data_dir()\nnotify.send()\n"
        _, reports = rewrite(src, "houselib/x.py")
        self.assertEqual(len(reports), 1)
        self.assertIn("notify.data_dir", reports[0])
        _, reports = rewrite("from .bridge import notify\nnotify.data_dir()\n", "houselib/x.py")
        self.assertEqual(len(reports), 1)  # still reported after the module itself moved


class RunTest(unittest.TestCase):
    def make_tree(self, tmp: Path) -> None:
        (tmp / "houselib").mkdir()
        (tmp / "tests").mkdir()
        (tmp / "houselib" / "a.py").write_text("from . import fm\n")
        (tmp / "tests" / "test_a.py").write_text('from houselib import fm\nx = "houselib.fm"\n')

    def test_diff_apply_check(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self.make_tree(tmp)
            diff, reports, changed = relayout.run(tmp, CFG, apply=False, isort=False)
            self.assertEqual(changed, 2)
            self.assertIn("+from .common import fm", diff)
            self.assertEqual((tmp / "houselib" / "a.py").read_text(), "from . import fm\n")  # dry run
            relayout.run(tmp, CFG, apply=True, isort=False)
            self.assertEqual((tmp / "houselib" / "a.py").read_text(), "from .common import fm\n")
            self.assertEqual((tmp / "tests" / "test_a.py").read_text(),
                             'from houselib.common import fm\nx = "houselib.common.fm"\n')
            _, reports, changed = relayout.run(tmp, CFG, apply=False, isort=False)
            self.assertEqual((changed, reports), (0, []))

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self.make_tree(tmp)
            self.assertEqual(relayout.main(["--check"], tmp, relayout.Config()), 0)  # empty tables: nothing to do
            self.assertEqual(relayout.main(["--check"], tmp, CFG), 1)  # rewrites pending
            self.assertEqual(relayout.main(["--apply"], tmp, CFG), 0)
            self.assertEqual(relayout.main(["--check"], tmp, CFG), 0)
            (tmp / "houselib" / "b.py").write_text("from . import notify\nnotify.data_dir()\n")
            relayout.main(["--apply"], tmp, CFG)
            self.assertEqual(relayout.main(["--check"], tmp, CFG), 1)  # nothing to rewrite, but a moved function is used

    def test_extensionless_bin_script_is_processed(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "bin").mkdir()
            (tmp / "bin" / "tool").write_text("#!/usr/bin/env python3\nfrom houselib import fm\n")
            _, _, changed = relayout.run(tmp, CFG, apply=True, isort=False)
            self.assertEqual(changed, 1)
            self.assertIn("from houselib.common import fm", (tmp / "bin" / "tool").read_text())


if __name__ == "__main__":
    unittest.main()
