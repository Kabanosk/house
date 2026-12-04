"""R3, R4, R5: the layout of `houselib/` and the direction of its imports (spec §3, §5).

R3: `houselib/` holds only `__init__.py`, `hook.py`, `yc.py` and the packages of `LAYERS`.
R4: imports point only down the layers, also those inside functions; the one exception is `ALLOWED_EDGES`.
R5: a retired module path fails to import (no shims)."""
import ast
import importlib
import unittest
from collections import Counter
from pathlib import Path

from houselib import HOUSE_ROOT
from tests import helpers  # noqa: F401  (sets the test environment before houselib is imported)

LAYERS: dict[str, int] = {
    "common": 0, "contest": 1, "signal": 2, "guard": 2, "bridge": 3, "workflow": 4, "agent": 4, "toolchain": 5,
    "cli": 6, "hook": 6,
    "yc": 0,  # stands alone: imports nothing from houselib (a same-layer import of another package fails)
}

# The flat files that stay in houselib/ (spec §4); everything else is a package listed in LAYERS.
FLAT_FILES = {"__init__.py", "hook.py", "yc.py"}

# Modules retired by the layout refactor (spec §4 move table). `signal`, `guard` and `cli` are not listed: the names
# are packages now.
RETIRED = (
    "fm", "gitutil", "spec", "registry", "questions", "manifest", "signalstore", "signalparse", "signalread",
    "signalchats", "signalhost", "notify", "inbox", "checks", "merge", "review", "exp", "night", "export",
    "leaderboard", "epic", "signalagent", "agentdocker", "agentproxy", "doctor", "setup", "adapters", "scaffold",
    "context", "repo_settings", "signalcli", "githook",
)

# The only edge allowed between two packages of the same layer (spec §5): agent.jobs answers `/lb` with the
# leaderboard. An entry whose edge no longer exists fails the test.
ALLOWED_EDGES: set[tuple[str, str]] = {("agent.jobs", "workflow.leaderboard")}

HOUSELIB = HOUSE_ROOT / "houselib"


def _module_of(path: Path) -> tuple[str, list[str]]:
    """(dotted module, package parts) of a file under houselib/."""
    parts = list(path.relative_to(HOUSELIB).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
        return ".".join(parts), parts
    return ".".join(parts), parts[:-1]


def _exists(dotted: str) -> bool:
    p = HOUSELIB.joinpath(*dotted.split("."))
    return p.with_suffix(".py").is_file() or (p / "__init__.py").is_file()


def imports_of(path: Path) -> list[tuple[str, bool]]:
    """Every import in a file as (target dotted module relative to houselib/, inside a function?).

    The root (`houselib/__init__.py`, i.e. `HOUSE_ROOT`) is the empty string."""
    tree = ast.parse(path.read_text())
    _, pkg = _module_of(path)
    in_function: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            in_function.update(id(n) for n in ast.walk(node) if isinstance(n, (ast.Import, ast.ImportFrom)))
    found = []
    for node in ast.walk(tree):
        lazy = id(node) in in_function
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "houselib" or a.name.startswith("houselib."):
                    found.append((a.name[len("houselib."):], lazy))
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                if node.module == "houselib" or (node.module or "").startswith("houselib."):
                    base = (node.module or "")[len("houselib."):] if node.module != "houselib" else ""
                else:
                    continue
            else:
                up = pkg[: len(pkg) - (node.level - 1)]
                base = ".".join([*up, *([node.module] if node.module else [])])
            for a in node.names:
                full = f"{base}.{a.name}" if base else a.name
                found.append((full if _exists(full) else base, lazy))
    return found


def _package(dotted: str) -> str:
    return dotted.split(".")[0] if dotted else ""


class LayersTest(unittest.TestCase):
    def test_imports_point_down(self):
        problems, edges_seen = [], set()
        lazy_count: Counter = Counter()
        for path in sorted(HOUSELIB.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            module, _ = _module_of(path)
            src_pkg = _package(module)
            if src_pkg not in LAYERS:
                continue
            for target, lazy in imports_of(path):
                tgt_pkg = _package(target)
                if lazy:
                    lazy_count[src_pkg] += 1
                if tgt_pkg == src_pkg or not tgt_pkg:
                    continue  # the same package, or the root (HOUSE_ROOT)
                edges_seen.add((module, target))
                if LAYERS[tgt_pkg] > LAYERS[src_pkg]:
                    problems.append(f"{module} imports {target} (layer {LAYERS[src_pkg]} -> {LAYERS[tgt_pkg]})")
                elif LAYERS[tgt_pkg] == LAYERS[src_pkg] and (module, target) not in ALLOWED_EDGES:
                    problems.append(f"{module} imports {target} (same layer {LAYERS[src_pkg]}, different package)")
        self.assertEqual(problems, [], "imports that point up the layers")
        self.assertEqual(ALLOWED_EDGES, {("agent.jobs", "workflow.leaderboard")})
        for src, tgt in sorted(ALLOWED_EDGES):
            self.assertIn((src, tgt), edges_seen, f"stale ALLOWED_EDGES entry {src} -> {tgt}")
        print(f"\nfunction-level imports per package: {dict(sorted(lazy_count.items()))}")

    def test_only_the_planned_files_are_flat(self):
        """R3: no flat module besides `hook.py` and `yc.py`; every directory is a package of `LAYERS`."""
        flat = {p.name for p in HOUSELIB.glob("*.py")}
        self.assertEqual(flat, FLAT_FILES)
        dirs = {p.name for p in HOUSELIB.iterdir() if p.is_dir() and p.name != "__pycache__"}
        self.assertEqual(dirs, set(LAYERS) - {"hook", "yc"})
        for d in dirs:
            self.assertTrue((HOUSELIB / d / "__init__.py").is_file(), f"{d} is not a package")

    def test_retired_modules_do_not_import(self):
        """R5: no shims. A retired path fails loudly; the names reused as packages have no old API."""
        for name in RETIRED:
            with self.subTest(module=name), self.assertRaises(ModuleNotFoundError):
                importlib.import_module(f"houselib.{name}")
        from houselib import cli, signal
        self.assertTrue(hasattr(signal, "__path__") and hasattr(cli, "__path__"), "signal and cli are packages")
        self.assertFalse(hasattr(signal, "from_config"))
        self.assertFalse(hasattr(cli, "contest_dir"))
        self.assertFalse(hasattr(cli, "HOUSE_ROOT"))

    def test_no_dynamic_imports_or_path_arithmetic(self):
        """R6 and the risk list: no `import_module` / `__import__` in houselib, `parents[n]` only in `__init__.py`."""
        for path in sorted(HOUSELIB.rglob("*.py")):
            text = path.read_text()
            rel = path.relative_to(HOUSELIB)
            self.assertNotIn("import_module", text, rel)
            self.assertNotIn("__import__", text, rel)
            if rel != Path("__init__.py"):
                self.assertNotIn("parents[", text, rel)

    def test_stdlib_signal_is_not_shadowed(self):
        """§6.2: modules that `import signal` get the standard library, not houselib/signal."""
        checked = 0
        for path in sorted(HOUSELIB.rglob("*.py")):
            module, _ = _module_of(path)
            tree = ast.parse(path.read_text())
            names = [a.asname or a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names
                     if a.name == "signal"]
            if not names:
                continue
            mod = importlib.import_module(f"houselib.{module}")
            for name in names:
                self.assertTrue(hasattr(getattr(mod, name), "SIGTERM"), f"{module}.{name} is not the stdlib signal")
            checked += 1
        self.assertGreaterEqual(checked, 5)

    def test_guard_public_api(self):
        """R5 exception (spec §6.3): `guard/__init__.py` exports exactly the public rules API, nothing else."""
        from houselib import guard
        self.assertEqual(sorted(guard.__all__), sorted([
            "contest_root", "repo_relative", "check_edit", "check_bash", "check_signal", "check_job",
            "protected_paths", "scorer_files", "protected_violation", "looks_secret", "diff_violations",
            "frozen_tampering"]))
        public = {n for n in vars(guard) if not n.startswith("_")}
        submodules = {p.stem for p in (HOUSELIB / "guard").glob("*.py") if p.stem != "__init__"}
        self.assertEqual(public - submodules, set(guard.__all__))


if __name__ == "__main__":
    unittest.main()
