# Package layout and import layers for `houselib` (T0–T12) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the flat `houselib/` (38 files on `origin/main` 6380b40, 13.1k lines) into packages with a one-directional import rule,
without changing behaviour. Requirements R1–R12 are in the spec and are referenced below.

**Spec:** `docs/specs/2026-11-17-package-layout-design.md` (read it first: target tree §4, layers and the edges to
repair §5, decisions §6, risks §7). This plan does not repeat them.

**Architecture of the work:** bottom-up, one phase per layer, each phase one commit series that is green on its own.
A throwaway script (`tools/relayout.py`) does the mechanical part (moving imports and `mock.patch` strings); a test
(`tests/test_layers.py`) grows one package per phase and fails on any import that points upward.

**Tech Stack:** Python 3.11+ stdlib only (`ast`, `subprocess`), `unittest`, `ruff`, `git mv`.

## Ground rules

- **Preconditions (T0 verifies them):** the bugfix plan `2026-11-17-bugfix-guard-proxy-hook.md` is merged; local
  `main` is pulled up to `origin/main` (uncommitted copies of modules in the main checkout dropped or reconciled first); branches in flight
  (`feat/agno-short-context`) merged or waiting until after T12; it is after Collabothon (20–22.11);
  no other work touches `houselib/` or `tests/`; `house night` and `signal agent` are off.
- **Layers** (spec §5): `common` 0, `contest` 1, `signal` and `guard` 2, `bridge` 3, `workflow` and `agent` 4,
  `toolchain` 5, `cli` and `hook` 6. `signalchats` goes to `signal/chats.py`, not `bridge/`.
- **Never change behaviour in a move commit.** A phase commit contains `git mv`, import rewrites and the fixes the
  spec lists for that phase, nothing else. Unrelated cleanups go to a later commit or are not done.
- **Green at every commit** (R9): `python3 -m unittest discover -s tests -q` (until T11 changes the command to
  `-s tests -t .`), `ruff check houselib bin tests` (count must stay at the T0 number), the CLI-surface test.
- **No shims** (R5). After a move the old module must not import. If a test still imports the old path, change the
  test, do not add an alias.
- **Commit message form:** `refactor(layout): <phase> — <what>`. Never mix two phases in one commit.
- **Phase recipe** (used by T2–T10; each task lists only what differs):
  1. In `tools/relayout.py` set the `MOVES` table for this phase (old module → new module).
  2. `git mv` the files. 3. `python3 tools/relayout.py --apply` (rewrites `houselib/`, `tests/`, `bin/`, comments
  that name a module path). 4. Apply the phase's code fixes (extractions, `HOUSE_ROOT` use).
  5. Add the new package to `LAYERS` in `tests/test_layers.py`; it must pass with no exception list (phases go
  bottom-up, so a mapped package imports only lower mapped packages or flat modules, which the test skips).
  6. Run the three checks above and `relayout.py --check`. 7. Commit. Every phase's acceptance includes these
  checks; the tasks list only what is extra.

---

## T0 — Baseline and preconditions (R1, R2, R11)

**Files:** none changed except the snapshot below (committed).

- [ ] Check the preconditions and stop if one fails: `git log --oneline -30` (the bugfix plan commits B1–B9 are on
  `main`; they are `fix(guard|agentproxy|hook|agent): …`, so look for those, not the word "bugfix"), `git ls-files houselib/githook.py houselib/leaderboard.py` lists both, `git status` clean, `systemctl --user list-units 'house*'` shows no running agent/night unit,
  `bin/house signal agent status` is off, local `main` equals `origin/main` (`git status -sb` shows no `behind`), every `.worktrees/*` checkout merged or removed (`git worktree list`; on 2026-11-17 `signal-agent`, `git-hooks`, `signal-groups`, `signal-host` were all merged). Do **not** remove
  `~/.local/share/house-runtime`: it is the checkout the systemd units and the Docker proxy run from (T8).
- [ ] Record the T0 commit hash (`git rev-parse HEAD`; later checks diff against it, not against `main`, which will
  contain the refactor commits) and the numbers in the first commit message of T1: test count and skips
  (`python3 -m unittest discover -s tests -q 2>&1 | tail -3`). Save the list of test ids too, **before** writing the
  snapshot test below (`python3 -m unittest discover -s tests -v 2>&1 | grep -E ' \.\.\. (ok|skipped)'` →
  `/tmp/tests-before.txt`): R1 is checked per test id, not by total count, because the plan adds and removes tests. `ruff check houselib bin tests | tail -2`, `ruff check --show-settings houselib/fm.py` saved to
  `/tmp/ruff-settings-before.txt` (for R11).
- [ ] Write `tests/test_cli_surface.py` + `tests/data/cli_surface.json`. The test calls `cli.build_parser()`, walks every
  `argparse._SubParsersAction.choices` recursively, and compares `{"house signal pull": parser.format_help(), ...}`
  to the stored JSON. Set `COLUMNS=100` and force `parser.prog = "house"` inside the test so the wrapping is stable.
  A first run with `UPDATE_SNAPSHOT=1` writes the file; check it contains every subcommand listed in
  `bin/house --help` (spot check: `signal`, `signal agent`, `exp`, `guard`, `night`).
- [ ] Acceptance: snapshot test green on current `main`; second run unchanged (deterministic).

## T1 — Tools: `pyproject.toml`, `relayout.py`, layer test skeleton (R11, R5, R4)

**Files:** `pyproject.toml`, `tools/relayout.py`, `tests/test_relayout.py`, `tests/test_layers.py`.

- [ ] `pyproject.toml`: `[tool.ruff]` with exactly what the T0 settings dump shows is non-default (if nothing is
  non-default, only `line-length` as in the code; check the longest lines are ≤ the value); `[tool.unittest]` is not
  a thing, so put the test command in a comment and in `CLAUDE.md` (T11). Verify: `ruff check --show-settings` after
  equals the dump from T0 (`diff` empty) and the finding count is unchanged.
- [ ] `tools/relayout.py` (stdlib only). Contract: `relayout.py [--apply] [--check] [paths…]` rewrites in place
  with `--apply`, otherwise prints a unified diff; `--check` exits 1 if anything would change (used at the end of every
  phase to prove nothing was missed). Default paths: `houselib bin tests`. `MOVES: dict[str, str]` maps old module
  names to new dotted names (`"signalstore": "signal.store"`), plus `FUNCS: dict[tuple[str, str], str]` for functions
  that change module (`("notify", "data_dir"): "common.paths"`).
  Rewrites, all driven by `ast` node positions (`lineno`, `col_offset`, `end_col_offset`) and applied bottom-up so offsets
  stay valid:
  Every rule applies to relative imports (`from . import x`, `from .x import y`, in `houselib/`) **and** absolute ones
  (`from houselib import x`, `from houselib.x import y`, `import houselib.x`, in `tests/` and `bin/`; e.g.
  `from houselib import signalchats` ×18, `from houselib.signalchats import Chat` ×5).
  1. `from . import a, b` → one statement per target package: `from .common import fm` / `from .signal import store as signalstore`
     (relative depth computed from the file's own package).
  2. **Local name stays.** When the last segment of the new path differs from the old name, the import keeps the
     old name with `as`: `from . import signalstore` → `from .signal import store as signalstore`,
     `from houselib import signal` → `from houselib.signal import client as signal`. Uses in the file
     (`signalstore.pull()`, `mock.patch.object(signalstore, …)`) are not touched, so there is no name rewrite and
     no collision with locals such as `read` or `store`. Dropping the aliases is an optional cosmetic commit after
     T12, not part of this plan.
  3. `from .a import x, y` → `from .pkg.a import x, y` (and `from .a import f` where `FUNCS` moves `f`: split).
  4. Attribute uses of a function in `FUNCS` through the old module (`notify.alias(c)`) are not rewritten; the script
     reports them for a hand fix (the caller usually needs a new import). Such a report is a failure: `--check` exits 1
     while any `<old module>.<moved function>` use remains (`inbox`, `signalagent`, `signalcli` and tests call
     `notify.alias`/`contest_name`), not only when a rewrite is pending.
     "Nothing would change" alone does not prove the migration is done.
  5. String literals `"houselib.<old>"` or `"houselib.<old>.<rest>"` (`mock.patch`, `mock.patch.multiple`, the
     `-m houselib.agentproxy` argument and the test that asserts it). Match on a segment boundary (`.` or end of string),
     so `houselib.signal` never matches `houselib.signalstore`. For `"houselib.<old>.<func>"` with `(old, func)` in
     `FUNCS`, the target becomes `"houselib.<new>.<func>"` (`houselib.inbox.all_running` → `houselib.contest.registry.all_running`).
  6. **Same name before and after** (`signal` → `signal.client`, `guard` → `guard.*`): rewrite only when the next segment
     is not a submodule of the new package (`houselib.signal.from_config` → `houselib.signal.client.from_config`, but
     `houselib.signal.client.…` and `from .signal import store` stay). This is what makes the second `--apply` a no-op.
     `guard` is never rewritten as a whole: its public names stay valid through `guard/__init__.py`; private names are
     fixed in T5.
  7. Comments and docstrings: only the exact token `houselib/<old>.py` and `houselib.<old>` (same boundary rule).
- [ ] `tests/test_relayout.py` (temp tree fixtures, one case per rewrite kind): a multi-name `from . import` split over two
  packages; a lazy import inside a function; an absolute `from houselib import signalstore` in a test file (becomes
  `from houselib.signal import store as signalstore`, uses untouched); a name that does not change
  (`from . import notify` → `from .bridge import notify`, no alias); a `patch("houselib.signalstore.pull")` string; `"houselib.signal.from_config"` →
  `"houselib.signal.client.from_config"` while `"houselib.signalstore.x"` is left to its own entry; a `FUNCS` patch target;
  a file one level deeper (relative depth `..`); idempotence (second `--apply` changes nothing, including after the
  `signal` → `signal.client` move); `--check` exit codes.
- [ ] `tests/test_layers.py`: `LAYERS = {}` (filled per phase with the numbers from Ground rules: `common` 0, `contest` 1,
  `signal`/`guard` 2, `bridge` 3, `workflow`/`agent` 4, `toolchain` 5, `cli`/`hook` 6), `ALLOWED_EDGES = {("agent.jobs", "workflow.leaderboard")}`
  (one module edge, spec §5). For every `*.py` under `houselib/` in a mapped package, parse
  with `ast`, walk **all** `Import` and `ImportFrom` nodes (module level and inside functions), resolve the target
  package (`from houselib import HOUSE_ROOT` / `from .. import HOUSE_ROOT` resolve to the root, which every package may
  import), and fail when `LAYERS[target] > LAYERS[source]`, or when the layers are equal **and the packages differ** and
  the module edge is not in `ALLOWED_EDGES`. Imports within
  one package (`signal.store → signal.chats`, `contest.registry → contest.spec`) are always allowed. A stale `ALLOWED_EDGES` entry (edge no
  longer present) fails the test. Flat legacy modules (as source or target) are ignored until T12 turns that into a failure (R3).
  Print, without failing, the number of function-level imports per package (spec §6.5).
  Add `test_stdlib_signal`: `import signal; assert hasattr(signal, "SIGTERM")` from inside a `workflow`-like module
  context, i.e. `importlib` of `houselib.checks` still sees stdlib `signal` (guards §6.2).
- [ ] Acceptance: `relayout.py --check` exits 0 on the unchanged tree; tests green; ruff count unchanged.

## T2 — `common/` and one `HOUSE_ROOT` (R6, R3)

**Moves:** `fm`→`common.fm`, `gitutil`→`common.gitutil`. **New:** `common/secrets.py`, `common/paths.py`.
**Layer:** `common` = 0.

- [ ] **First, before any move,** replace both `CODE_ROOT` definitions (module level in `agentdocker.py` and `signalagent.py`)
  with `from . import HOUSE_ROOT` and use it at every `CODE_ROOT` site (`grep -n CODE_ROOT houselib/*.py`).
  Test `tests/test_paths.py` (new): `HOUSE_ROOT / "core/docker/agent"` and `HOUSE_ROOT / "bin/house-hook"` exist; a static
  assertion that no `houselib/**/*.py` except `__init__.py` contains `parents[`. Commit separately (this is the only
  change that is not a move; it must be green before files go deeper).
- [ ] `common/secrets.py`: move `SECRET_RES` and `has_secret` from `export.py` (verbatim); `export`, `guard` and
  `signalagent` (two lazy imports; `grep -n export houselib/signalagent.py`) import them from `common`. `test_review_fixes` reads
  `export.SECRET_RES`; it keeps working because `export` imports the name, but rewrite it to `common.secrets` anyway.
- [ ] `common/paths.py`: move `data_dir()` from `notify.py` (verbatim: it honours `$HOUSE_DATA_DIR`); update the code call
  sites (`signalstore` ×4, `signalchats`, `inbox`, and `notify.resolve_group` itself) and the tests that call
  `notify.data_dir()` (`test_notify`, `test_inbox`, `test_signalstore`, `test_signalchats`, `test_signal_cli`; check with
  `grep -rn "data_dir" houselib tests`, ignoring guard's unrelated `data_dir` local in `check_signal`). The helper
  `tests/helpers.py` sets the env var, so behaviour is unchanged.
- [ ] Apply the phase recipe for `fm` and `gitutil`.
- [ ] Tests to add: `tests/common/` is not created yet (T11); put `test_secrets_moved` in `tests/test_paths.py`:
  `common.secrets.SECRET_RES` matches a sample key from `test_secrets_preflight`; `export.SECRET_RES is
  common.secrets.SECRET_RES` (moved, not copied).
- [ ] Acceptance: R6 holds; `common` imports nothing from `houselib` except `HOUSE_ROOT` (layers test).

## T3 — `contest/` model (R3, R4)

**Moves:** `spec`, `registry`, `questions`, `manifest` → `contest.*`. **New:** `contest/identity.py`. **Layer:** 1.

- [ ] Move `contest_name`, `alias` and their helper `_notify_spec` from `notify.py` into `contest/identity.py`
  (verbatim; they use `spec` and `registry`, both in this package). `notify` imports them from `contest.identity`.
  `prefix` and `house_prefix` stay in `notify`: they call `signalhost.prefix` (layer 2), so in `contest` they would
  be an upward edge (spec §4). Callers found by `grep -rn "notify\.\(contest_name\|alias\)"` (`signalread`, `signalchats`, `signalagent` ×3,
  `signalcli`, `doctor`, `inbox`, tests) are updated by hand, because `relayout.py` only reports them (rule 4).
- [ ] Move `running`, `all_running` and their helper `_end_of` from `inbox.py` into `contest/registry.py`. Not quite
  verbatim: `all_running` says `running(registry.contests())`, which becomes `running(contests())` inside `registry`;
  bring the imports they need (`re`, `datetime`, `timedelta`, `spec`). Callers: `signalchats._allowed_contests`, `doctor`, `night`, `hook`, `cli`, `inbox`
  itself. Callers call them as `registry.all_running()` (module attribute), so that the two
  `mock.patch("houselib.inbox.all_running")` in `test_signalchats` can become `"houselib.contest.registry.all_running"`
  (relayout rule 5 with a `FUNCS` entry) and still take effect.
- [ ] Move `_next_decision_id` from `checks.py` into `contest/questions.py` (verbatim). Today `questions` imports it from
  `checks` (a `contest` → `workflow` edge); `checks` and `merge` import it from
  `contest.questions` instead.
- [ ] Apply the phase recipe. `questions` and `manifest` import only `common` (and `questions` → `registry`/`spec`
  within the package); confirm with the layers test.
- [ ] Acceptance: `contest` has no import from `signal`, `bridge`, `guard`, `workflow`, `agent` (layers test).

## T4 — `signal/` transport, chats, and `bridge/reader.py` (R4)

**Moves:** `signal`→`signal.client`, `signalstore`→`signal.store`, `signalparse`→`signal.parse`, `signalread`→`signal.read`,
`signalchats`→`signal.chats`, `signalhost`→`signal.host`. **New:** `bridge/reader.py` (creates the package `bridge`, layer 3). **Layer:** `signal` = 2.

- [ ] Move `resolve_group` from `notify.py` into `signalchats.py` (verbatim; it needs only `data_dir` and a client).
  Callers: `notify.send`, `signalchats._group_id`. After T2 and T3 `signalchats` then imports only `common.paths`,
  `contest.identity`, `contest.registry`, `contest.spec` and `signal.host`, so it can sit in `signal` (spec §5 explains why it must:
  `signalstore` imports it 5 times and `signalread` twice).
- [ ] Move `reader_name` out of `signalread` into `bridge/reader.py` (it needs `guard.contest_root` and
  `identity.contest_name`; both are lower layers than `bridge` = 3). Callers: `hook.py`, `cli.py`, `signalcli.py`, tests
  (`grep -rn reader_name`).
- [ ] `signalstore` mentions `inbox.process` once (line ~552): it is a docstring (`inbox_locked: The caller
  (`inbox.process`) …`), not an import. Leave it; relayout rule 7 does not touch it because it is not a `houselib.` path.
- [ ] `signalcli.py` and `signalread.py` do `from . import signal` inside functions: rule 2 turns this into
  `from .signal import client as signal`; uses stay. Read the diff for these two files by hand.
- [ ] Apply the phase recipe. After it, `signal.*` imports only `common`, `contest` and each other.
- [ ] `test_signal_static.py` (static test: only the store calls `.receive(`). Today it is
  `{p.name for p in (HOUSE_ROOT / "houselib").glob("*.py") …} == {"signalstore.py"}`; after the move that set is empty and
  the test fails. Change it to `rglob`, compare paths relative to `houselib/` (file names such as `__init__.py`
  repeat across packages), and expect `{"signal/store.py"}`.
- [ ] `signalcli.py` is still flat here and still imports `signal` modules; `relayout.py` fixes the paths. It moves in T10.
- [ ] `signalhost` imports only the stdlib. `signalchats.config_path = signalhost.config_path` becomes an alias
  inside the package; leave it. `notify`, `signalagent`, `signalcli` import it from above (allowed).
- [ ] Acceptance: `grep -rn "notify\|inbox\|guard"
  houselib/signal --include=*.py | grep import` is empty; patch strings such as `"houselib.signal.client.from_config"`
  (20 uses) all resolve (the suite is green).

## T5 — `guard/` split (R3, R5 exception, R4)

**Precondition:** bugfix plan merged. **Layer:** 2.

- [ ] Split `guard.py` into the files in spec §4 with no logic change. Re-read `grep -n "^def \|^[A-Z_]* = " houselib/guard.py`
  first: the list below is from `origin/main` 8a75959 and PR #23 (B1–B9) changed it: `_unwrap` and `_argv` (next to
  `WRAPPERS`) go to `shell.py`, `_toplevel` to `gitpaths.py`, `SQUASH_REASON` and the `gh pr merge` rule inside `check_bash` to `rules.py`.
  `guard.py` is 893 lines now. Assignment:
  `shell.py`: `CONTROL`, `REDIRECTS`, `_HEREDOC_RE`, `_normalize`, `_tokens`, `_segments`, `_git_parts`, `_written_paths`,
  `WRAPPERS`, and the helper the bugfix plan adds in place of `_runs_signal_cli`/`_command_name` (if those two still exist,
  they go to `signal_rules.py`); `gitpaths.py`: `_git`, `contest_root`, `repo_relative`, `_status` (git plumbing, used by
  `rules`, `diff` and `githook`);
  `rules.py`: `FINISHED`, `_checks`, `_tracked`, `_local_imports`, `scorer_files`, `protected_paths`, `_in_checks`,
  `_git_internal`, `HOOKS_REASON`, `HOOKSPATH_RE`, `CONFIG_READ_RE`, `pinned_sha`, `protected_violation`, `check_edit`,
  `MAX_SCAN_BYTES`, `looks_secret`, `_secret_file`, `_staging_candidates`, `_push_remote`, `_push_problem`, `check_bash`;
  `signal_rules.py`: everything from `SIGNAL_CLI_DIR` through the `check_job` block, including `_protected_in_worktree`;
  `diff.py`: `_sha`, `_at_head`, `frozen_tampering`, `_secrets_in_history`, `diff_violations`.
- [ ] `githook.py` → `guard/githook.py` (`git mv`). It uses only public names (`guard.contest_root`, `check_bash`,
  `protected_paths`, `protected_violation`, `looks_secret`); inside the package it imports them from the submodules
  (`from .rules import …`), not from `guard/__init__.py`, to avoid an import cycle. Tests that use `guard._status` or
  `guard._secret_file` import them from `guard.paths` / `guard.rules`. `bin/house-githook`: `from houselib import githook` → `from houselib.guard import githook`
  (the only change in `bin/` besides docstrings). `adapters` and `cli` import `guard.githook`. Hook wrapper scripts
  already installed in contest repos call `<root>/bin/house-githook`, so they keep working (check with
  `test_githook` unchanged).
- [ ] `guard/__init__.py` re-exports exactly: `contest_root, repo_relative, check_edit, check_bash, check_signal, check_job,
  protected_paths, scorer_files, protected_violation, looks_secret, diff_violations, frozen_tampering` (spec §6.3; check
  with `grep -rhno "guard\.[a-zA-Z_]*" tests houselib | sort | uniq -c`, ignoring `guard.push_allow`, which is a spec key in
  docstrings; any private name found there is imported from its new module, not exported).
- [ ] Tests: `test_guard.py`, `test_githook.py` unchanged except import paths of private names. Add to `test_layers.py`
  that `guard/__init__.py` defines `__all__` equal to the list above (R5 exception stays exactly this size).
- [ ] `hook.py` stays flat for good (R3: it is one of the three files left in `houselib/`) and keeps `guard.check_*` calls.
- [ ] Acceptance: `guard` imports only `HOUSE_ROOT`, `common`, `contest.spec` (layers test); `wc -l houselib/guard/*.py`
  shows no file above ~300 lines (`rules.py` is the largest).

## T6 — `bridge/` (R4)

**Moves:** `notify`→`bridge.notify`, `inbox`→`bridge.inbox` (plus `reader.py` from T4). **Layer:** 3.

- [ ] After T2–T4, `notify` is reduced to `send`, `question_message`, `ask`, `ask_new`, `prefix`, `house_prefix` (+ the module docstring, which
  still describes the Signal behaviour; keep it, but point it to `common.paths` and `signal.chats` for what moved).
  Confirm with `grep -n "^def " houselib/notify.py`.
- [ ] Apply the phase recipe. `inbox → notify` is now within `bridge`; `bridge → signal`, `bridge → contest`,
  `reader → guard` point down.
- [ ] Acceptance: nothing in `common`, `contest`, `signal`, `guard` imports `bridge` (layers test).

## T7 — `workflow/` (R4)

**Moves:** `checks`, `merge`, `review`, `exp`, `night`, `export`, `leaderboard`, `epic` → `workflow.*`. **Layer:** 4.
`epic` imports only `common.fm` (spec §5).

- [ ] Apply the phase recipe. `night` imports `bridge`, `signal` and `guard`: allowed (higher layer). `leaderboard`
  imports `signal.store.replace_durably` and `signal.read.parse_iso` (lazy): allowed; moving those two helpers to
  `common` is out of scope (spec §5).
- [ ] Four of the modules moved here import stdlib `signal` (`checks`, `exp`, `review`, `night`; `signalstore` is the fifth
  and moved in T4). They keep the absolute `import signal` as is; `night` aliases it `sig_mod`. Run the T1
  `test_stdlib_signal` again.
- [ ] Acceptance: `workflow` has no importer in lower layers (layers test).

## T8 — `agent/` and the Docker proxy (R8, R4)

**Moves:** `signalagent`→`agent.jobs`, `agentdocker`→`agent.docker`, `agentproxy`→`agent.proxy`. **Layer:** 4,
`ALLOWED_EDGES = {("agent.jobs", "workflow.leaderboard")}` (in `_leaderboard`; `signalagent` does not import `exp`,
and `export` is no longer needed after T2).

- [ ] Apply the phase recipe. The recipe's `-m houselib.agentproxy` rewrite changes the `-m` argument in `agentdocker` to
  `houselib.agent.proxy`; also update the docstrings that name the module (`agentdocker` module docstring, `agentproxy`
  docstring).
- [ ] `agent/docker.py::ensure_proxy`: today it returns when `proxy_running()` is true, so a running container with the
  old command (it has `--restart unless-stopped`) would crash-loop after the next reboot. Add a label to the container,
  `--label house.proxy.cmd=<sha1 of the command list>`, and make `proxy_running` return true only when the label equals
  the expected one; otherwise `ensure_proxy` removes and recreates (the existing `docker rm -f` path). Test in
  `tests/test_agentdocker.py` with the fake `run` used there: (a) container exists with the same label → no `docker run`,
  (b) label differs or absent → `rm -f` then `run`.
- [ ] The live system does not run from this checkout. On 2026-11-17 the `house-signal-pull` unit runs
  `~/.local/share/house-runtime/bin/house …`, and `house-agent-proxy` mounts `~/.local/share/house-runtime` as `/house`
  (a detached worktree, moved by hand to `origin/main`). Nothing breaks while the refactor lands in `~/house`. It breaks when the runtime
  checkout is moved to a post-refactor commit. Manual note for the commit message and the final report: after updating
  `house-runtime`, run `docker rm -f house-agent-proxy` (or let the new `ensure_proxy` recreate it) and
  `systemctl --user restart house-signal-pull.timer`. Check the paths again then (`systemctl --user cat 'house-*'`,
  `docker inspect house-agent-proxy`).
- [ ] Acceptance: `agent` has no importer from lower layers; `python3 -m houselib.agent.proxy --help` is not needed, but
  `python3 -c "import houselib.agent.proxy"` works from the repo root (the container runs it with `-w /house`).

## T9 — `toolchain/` (R4)

**Moves:** `doctor`, `setup`, `adapters`, `scaffold`, `context`, `repo_settings` → `toolchain.*`. **Layer:** 5.
`repo_settings` has no `houselib` imports; `cli` passes `repo_settings.apply` to `scaffold`.

- [ ] Apply the phase recipe. `scaffold` imported `doctor` from `workflow`'s perspective earlier; both are now in
  `toolchain`, so that edge is gone.
- [ ] `setup.py` writes systemd units with `ExecStart={root}/bin/house …` and `install_user_skills` reads `user-skills/`:
  none of these use module paths, confirm with `grep -n "houselib" houselib/toolchain/setup.py` (expected: empty).
- [ ] Acceptance: `test_setup_adopt`, `test_adapt`, `test_doctor`, `test_new` green without assertion changes.

## T10 — `cli/` (R2, R7)

**Moves:** `cli`→`cli/__init__.py` + `cli/base.py` + the four `*_cmds.py`; `signalcli`→`cli/signal_cmds.py`. **Layer:** 6.
`cmd_lb` (`house lb`, from the leaderboard PR) goes to `work_cmds.py`; keep its position in the parser.

- [ ] Split by the mapping in spec §4. The current parser interleaves the groups (`doctor`, `check`, `merge`, `guard`,
  `notify`, `ask`, `inbox`, `signal`, `deadlines`, `night`, `review`, `exp`, `new`, `adapt`, `export`, `sync`, `setup`,
  `lb`, `adopt`, `epic`, `repo-settings`, `yc`; `build_parser` in `cli.py`), so one `register(sub)` per group file would reorder `--help`.
  Instead each group file exposes one `add_<command>(sub)` per command (`signal_cmds.register` stays as one call), and
  `build_parser()` in `cli/__init__.py` calls them in exactly the current order. `cmd_*` function names stay.
- [ ] `HOUSE_ROOT` lookups: `contest_dir`, `_all_contests` and `cmd_setup` read it today as the `cli` module global
  (`cli.py:56,330–331,553–577`), and six tests patch it with `mock.patch.object(cli, "HOUSE_ROOT", …)`
  (`test_check_cli:24`, `test_exp:437`, `test_leaderboard:303`, `test_merge:254,290`, `test_signal_hook:146`). After the
  split every one of these reads `base.HOUSE_ROOT` (the command modules call `base.contest_dir(…)` and read
  `base.HOUSE_ROOT`, never `from .base import HOUSE_ROOT`), and the six patches become
  `mock.patch.object(cli.base, "HOUSE_ROOT", …)`. Do this by hand: the patch still resolves on `cli/__init__.py` if it
  imports `HOUSE_ROOT`, but it would no longer take effect. `cli/__init__.py` must not import `HOUSE_ROOT`, so a
  missed patch fails with `AttributeError` instead.
- [ ] `test_video_skills.py:83–85` uses `cli.doctor` and `cli.cmd_setup`: point it at `cli.machine_cmds.doctor` and
  `cli.machine_cmds.cmd_setup`. Search for the rest: `grep -rnE "cli\.(cmd_[a-z_]+|[a-z]+\.)" tests`.
- [ ] Docstrings of `bin/house` and `bin/house-hook` name `houselib/cli.py` and `houselib.hook`: update the former to
  `houselib/cli/`.
- [ ] Acceptance: `tests/test_cli_surface.py` green with the T0 snapshot unchanged (R2); `bin/house --help` and
  `bin/house signal --help` run; `test_signal_cli.py` patches such as `"houselib.signalcli._tty"` now read
  `"houselib.cli.signal_cmds._tty"` (script-rewritten) and pass.

## T11 — `tests/` mirrors the packages (R10)

- [ ] Add `tests/__init__.py` and `__init__.py` in every new test directory. Change the documented command to
  `python3 -m unittest discover -s tests -t . -q`; update `README.md` (the test command, line ~78 since the README was
  slimmed down in PR #13), `docs/modules/maintenance.md` if it repeats it, `CLAUDE.md` and the `pyproject.toml`
  comment. Reason (spec §6.6): without `-t .`, `tests/signal/` imports as top-level `signal` and shadows the stdlib.
- [ ] Move with `git mv` (module under test decides):
  `tests/common/`: `test_fm`, `test_secrets_preflight`, `test_paths`; `tests/contest/`: `test_spec`, `test_registry`,
  `test_questions`, `test_manifest`; `tests/signal/`: `test_signal`, `test_signalstore`, `test_signalparse`,
  `test_signalread`, `test_signalchats`, `test_signalhost`, `test_signal_timer`, `test_signal_static`; `tests/guard/`: `test_guard`,
  `test_githook`; `tests/bridge/`: `test_notify`, `test_inbox`, `test_signal_hook`; `tests/workflow/`: `test_checks`,
  `test_check_cli`, `test_merge`, `test_review`, `test_review_fixes`, `test_exp`, `test_night`, `test_export`,
  `test_leaderboard`, `test_epic`; `tests/agent/`: `test_signalagent`,
  `test_agentdocker`, `test_agentproxy`; `tests/toolchain/`: `test_doctor`, `test_adapt`, `test_new`, `test_setup_adopt`,
  `test_sync`, `test_context`, `test_repo_settings`; `tests/cli/`: `test_signal_cli`, `test_cli_surface`; `tests/content/`: `test_core_content`,
  `test_agents`, `test_prior_art`, `test_vendor_skills`, `test_video_skills`, `test_yc`; `tests/integration/`:
  `test_e2e_fixes`, `test_matt_updates`, `test_research_adoptions`, `test_hook`. Rename the files to drop the redundant
  prefix only if the test count stays the same; otherwise leave names alone (renames are optional, not part of R10).
- [ ] `tests/helpers.py` and `tests/signal_fixtures.py` stay at `tests/` root (imported as `tests.helpers`, which works with
  `-t .`). After the move `tests/cli/test_cli_surface.py` resolves the snapshot as `Path(__file__).resolve().parents[1] /
  "data/cli_surface.json"` (one level more than in T0); the snapshot file itself does not change.
- [ ] Acceptance: every id from `/tmp/tests-before.txt` (mapped to its new module path) is found and passes, and the
  same ids are skipped; the old command (`-s tests` without `-t .`) is not
  documented anywhere (`grep -rn "discover -s tests" README.md CLAUDE.md docs/SPEC.md docs/modules` shows only the new
  form). Check against `git ls-files 'tests/test_*.py'` that every test file landed in a directory (new test files
  from merged branches are not in the list above).

## T12 — Finish (R3, R4, R5, R12)

- [ ] Flat modules: `ls houselib/*.py` is `__init__.py`, `hook.py`, `yc.py`. Turn the "ignore flat legacy modules" branch of
  `test_layers.py` into an allow-list failure (R3). `ALLOWED_EDGES` holds only `agent.jobs → workflow.leaderboard` (R4).
- [ ] Lazy imports stay where they are (spec §6.5): the layers test already sees them, and hoisting would change
  import order. Only the six imports of the cycle inside `signal` get `# lazy: cycle` (`client.Signal.send` →
  `store`; `store._archive_chat`, `_inactive_chats`, `compact`, `_transcript` → `read.parse_iso`;
  `read.maybe_pull` → `client`, `store`). Record the function-level import count the layers test prints in the
  commit message (on 6380b40: 95 `from … import`, 100 with `import …`).
- [ ] R5 test in `test_layers.py`: for every retired module name in the spec's move table (all flat modules except
  `hook`, `yc` and the three names reused as packages: `signal`, `guard`, `cli`), `importlib.import_module("houselib.<old>")`
  raises `ModuleNotFoundError`. For the reused names, assert they are packages without the old API:
  `not hasattr(houselib.signal, "from_config")`, `not hasattr(houselib.cli, "contest_dir")`, and `guard.__all__` as in T5.
- [ ] Delete `tools/relayout.py`, `tests/test_relayout.py` and `tools/` if empty, in a separate commit
  `chore(layout): remove the relayout script`.
- [ ] Docs (R12): `README.md`, `docs/SPEC.md` §3, `docs/README.md`, `docs/modules/*.md` (the module table in
  `architecture.md` becomes the package table; its "planned refactor" section is replaced by a pointer to this spec as
  history), `CLAUDE.md`, docstrings of `bin/*`; then
  `grep -rnE "houselib/(signal[a-z]*|agent[a-z]+|guard|githook|cli|notify|inbox|leaderboard)\.py|houselib\.(signal[a-z]+|agent[a-z]+|notify|inbox|githook)\b" . --include="*.md" --include="*.py"`
  outside `docs/plans`, `docs/specs`, `docs/research`, `.worktrees`, `contests` returns nothing.
- [ ] Final verification against the spec (write the result into the PR/commit text, one line per requirement):
  R1 every T0 test id passes (additions/removals listed separately); R2 snapshot green; R3 file list; R4 layers test green with an empty exceptions list;
  R5 old imports fail; R6 `grep -rn "parents\[" houselib` shows only `__init__.py`; R7 `bin/house`, `bin/house-hook`,
  `bin/house-githook`, `bin/codex-task` unchanged (`git diff <T0 commit> -- bin` shows only docstring lines and the one
  `githook` import); R8 proxy test; R9 history
  (`git log --follow houselib/signal/store.py` reaches `signalstore.py`); R10 command works from the repo root;
  R11 ruff settings dump equals T0 and finding count equals T0; R12 grep empty.
- [ ] Manual smoke (not automated, record the output): `bin/house doctor`, `bin/house signal --help`,
  `bin/house check --help`, and `bin/house guard diff <contest> <T###>` against an existing contest in `contests/` and one of its task branches. Docker is out of scope
  for the smoke unless it is running on the machine; if so, also `bin/house signal agent doctor`.

---

## Risk checklist per phase (read before each phase)

- Did the phase touch a `__file__`-relative path? After T2 there must be none.
- Does any test patch a name by string? `grep -rn 'patch("houselib' tests` before and after must give the same count;
  every target must resolve (a typo in a patch target raises only when the test runs that line).
- Did the move create an import inside a function that the layers test cannot see? It sees them (`ast.walk`), but the
  string form `importlib.import_module("houselib…")` is invisible: `grep -rn "import_module\|__import__" houselib` must be empty.
- Did another branch land in `houselib/` or `tests/` during the freeze (spec §8)? Stop and decide the merge order by
  hand; the relayout script does not port branches.
