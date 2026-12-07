"""`house signal …` commands (fake Signal, temporary data dir; never the real account or config)."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from houselib import cli
from houselib.signal import store as signalstore
from tests import helpers  # noqa: F401  (never the real Signal account)


class CliCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.env = mock.patch.dict(os.environ, {"HOUSE_DATA_DIR": str(self.tmp / "data"),
                                                "HOUSE_SIGNAL_CONFIG": str(self.tmp / "cfg/signal.toml")})
        self.env.start()
        # the owner's checkout has real contests in contests/; their Signal groups must not leak into these tests
        self.no_contests = mock.patch("houselib.contest.registry.all_running", return_value=[])
        self.no_contests.start()

    def tearDown(self):
        self.no_contests.stop()
        self.env.stop()
        self._tmp.cleanup()

    def run_cli(self, *argv) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["signal", *argv])
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()


class PullMigrateTest(CliCase):
    def test_pull_without_signal(self):
        with mock.patch("houselib.signal.client.from_config", return_value=None):
            code, out, _ = self.run_cli("pull")
        self.assertEqual(code, 0)
        self.assertIn("Signal wyłączony", out)

    def test_pull_reports_counts(self):
        from tests import signal_fixtures as fx
        from tests.signal.test_signalstore import FakeSig
        sig = FakeSig([fx.self_note(100, "a"), fx.dm(101, "b")])
        with mock.patch("houselib.signal.client.from_config", return_value=sig):
            code, out, _ = self.run_cli("pull", "--timeout", "5")
        self.assertEqual(code, 0)
        self.assertIn("odebrano 1, odrzucono 1 (spoza dozwolonych)", out)

    def test_migrate_command(self):
        from houselib.common.paths import data_dir
        (data_dir() / "inbox.jsonl").write_text('{"ts": 1, "chat": "self", "sender": "W", "text": "x"}\n')
        code, out, _ = self.run_cli("migrate")
        self.assertEqual(code, 0)
        self.assertEqual(len(list(signalstore.iter_events())), 1)
        code, out, _ = self.run_cli("migrate")
        self.assertIn("nic do migracji", out)


if __name__ == "__main__":
    unittest.main()


class FakeRun:
    def __init__(self, stdout="1794822101442\n", rc=0):
        self.calls, self.stdout, self.rc = [], stdout, rc

    def __call__(self, argv, **kw):
        import subprocess
        self.calls.append(argv)
        return subprocess.CompletedProcess(argv, self.rc, self.stdout, "")


class SendTest(CliCase):
    def setUp(self):
        super().setUp()
        from houselib.signal.client import Signal
        self.run = FakeRun()
        self.sig = Signal("+48111", "sc", run=self.run)
        self.patch = mock.patch("houselib.signal.client.from_config", return_value=self.sig)
        self.patch.start()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.home_patch = mock.patch("pathlib.Path.home", return_value=self.home)
        self.home_patch.start()

    def tearDown(self):
        self.home_patch.stop()
        self.patch.stop()
        super().tearDown()

    def argv(self):
        return self.run.calls[-1]

    def kuba(self, ts=50, author="u-kuba", name="Kuba Nowak", text="Spoko, a jaki wynik ma teraz baseline?"):
        from datetime import datetime
        t = datetime(2026, 11, 16, 12, 18).astimezone().isoformat()
        signalstore.append({"v": 1, "key": f"self:{author}:{ts}", "kind": "message", "dir": "in", "chat": "self",
                            "ts": ts, "time": t, "text": text,
                            "sender": {"name": name, "number": "+48999", "uuid": author}})

    def test_send_prefixes_and_logs(self):
        code, out, _ = self.run_cli("send", "self", "hej", "tam")
        self.assertEqual(code, 0)
        self.assertEqual(self.argv()[3:], ["send", "--note-to-self", "--notify-self", "-m", "🤖 [house@test] hej tam"])
        self.assertEqual(out.strip(), "✓ self 1794822101442")
        out_events = [e for e in signalstore.iter_events() if e["dir"] == "out"]
        self.assertEqual(out_events[0]["meta"], {"origin": "cli", "contest": None})

    def test_prefix_not_doubled(self):
        for text in ("🤖 [house] hej", "🤖 [house@test] hej", "🤖 [house@inny] hej"):
            self.run_cli("send", "self", text)
            self.assertEqual(self.argv()[-1], "🤖 [house@test] hej", text)  # never another host's name

    def test_prefix_in_contest_repo(self):
        c = self.tmp / "fr-2026"
        (c / ".house").mkdir(parents=True)
        (c / ".git").mkdir()
        (c / ".house/spec.yaml").write_text("notify:\n  alias: fr\n")
        old = os.getcwd()
        os.chdir(c)
        try:
            self.run_cli("send", "self", "hej")
        finally:
            os.chdir(old)
        self.assertEqual(self.argv()[-1], "🤖 [fr@test] hej")

    def test_reply_to(self):
        self.kuba()
        code, out, _ = self.run_cli("send", "self", "LB 0.806", "--reply-to", "50")
        self.assertEqual(code, 0)
        self.assertEqual(self.argv()[-4:], ["--quote-timestamp", "50", "--quote-author", "u-kuba"])
        self.assertIn("(cytat: Kuba Nowak 12:18 „Spoko, a jaki wynik ma teraz…”)", out)

    def test_reply_to_unknown_ts(self):
        code, _, err = self.run_cli("send", "self", "x", "--reply-to", "77")
        self.assertEqual(code, 2)
        self.assertIn("77", err)
        self.assertEqual(self.run.calls, [])

    def test_reply_to_ambiguous_ts(self):
        self.kuba()
        self.kuba(author="u-ola", name="Ola")
        code, _, err = self.run_cli("send", "self", "x", "--reply-to", "50")
        self.assertEqual(code, 2)
        self.assertIn("--from", err)
        self.assertEqual(self.run.calls, [])
        code, _, _ = self.run_cli("send", "self", "x", "--reply-to", "50", "--from", "ola")
        self.assertEqual(code, 0)
        self.assertEqual(self.argv()[-1], "u-ola")

    def test_phone_number_refused(self):
        code, _, err = self.run_cli("send", "+48123456789", "x")
        self.assertEqual(code, 2)
        self.assertIn("DM", err)

    def test_unknown_alias(self):
        code, _, err = self.run_cli("send", "nieznana", "x")
        self.assertEqual(code, 2)
        self.assertIn("nieznana", err)
        self.assertEqual(self.run_cli("send", "all", "x")[0], 2)

    def test_file_rules(self):
        ok = self.tmp / "lb.png"
        ok.write_bytes(b"x" * 86016)
        code, out, _ = self.run_cli("send", "self", "wykres", "--file", str(ok))
        self.assertEqual(code, 0)
        self.assertIn("--attachment", self.argv())
        self.assertIn("(📎 lb.png, 84 KB)", out)
        big = self.tmp / "big.bin"
        with big.open("wb") as f:
            f.truncate(100 * 1024 * 1024 + 1)
        bad = [big, self.home / ".ssh/id", self.home / ".config/x", self.home / ".local/share/signal-cli/x",
               self.tmp / "a.env", self.tmp / ".env", self.tmp / ".env.local", self.tmp / "k.pem", self.tmp / "k.key",
               self.tmp / "missing.txt"]
        for p in bad[1:-1]:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("s")
        calls = len(self.run.calls)
        for p in bad:
            code, _, _ = self.run_cli("send", "self", "x", "--file", str(p))
            self.assertEqual(code, 2, p)
        self.assertEqual(len(self.run.calls), calls)

    def test_file_without_text(self):
        f = self.tmp / "a.csv"
        f.write_text("1")
        self.assertEqual(self.run_cli("send", "self", "--file", str(f))[0], 0)
        self.assertEqual(self.argv()[self.argv().index("-m") + 1], "🤖 [house@test]")

    def test_empty_message_refused(self):
        self.assertEqual(self.run_cli("send", "self")[0], 2)

    def test_failed_send(self):
        self.run.rc = 1
        code, out, _ = self.run_cli("send", "self", "x")
        self.assertEqual(code, 1)
        self.assertIn("✗ nie wysłano", out)

    def test_mention(self):
        self.kuba()
        code, _, _ = self.run_cli("send", "self", "😀 @Kuba patrz", "--mention", "@Kuba=kuba")
        self.assertEqual(code, 0)
        # prefix "🤖 [house@test] " is 16 UTF-16 units, the emoji 2 more: "@Kuba" starts at 19
        self.assertEqual(self.argv()[-2:], ["--mention", "19:5:u-kuba"])

    def test_mention_errors(self):
        self.kuba()
        self.kuba(author="u-kuba2", name="Kuba Kowalski")
        for spec, needle in (("@Kuba", "TEKST=KTO"), ("@Ola=kuba nowak", "nie występuje"),
                             ("@Kuba=kuba", "2 osób"), ("@Kuba=nikt", "0 osób")):
            code, _, err = self.run_cli("send", "self", "hej @Kuba", "--mention", spec)
            self.assertEqual(code, 2, spec)
            self.assertIn(needle, err, spec)
        self.assertEqual(self.run.calls, [])

    def test_not_configured(self):
        with mock.patch("houselib.signal.client.from_config", return_value=None):
            code, _, err = self.run_cli("send", "self", "x")
        self.assertEqual(code, 1)
        self.assertIn("Signal nie jest skonfigurowany", err)


class GroupSig:
    account = "+48111"

    def __init__(self, groups):
        self.groups = groups

    def list_groups(self):
        return self.groups


class AllowDenyTest(CliCase):
    GROUPS = ({"id": "JsNv4TnmFZy5=", "name": "techarena_claude"}, {"id": "gA1=", "name": "Dup"},
              {"id": "gA2=", "name": "Dup"}, {"id": "gPriv=", "name": "Rodzina"})

    def setUp(self):
        super().setUp()
        self.patch = mock.patch("houselib.signal.client.from_config", return_value=GroupSig(list(self.GROUPS)))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        super().tearDown()

    def tty(self, answer="t"):
        return mock.patch.multiple("houselib.cli.signal_cmds", _tty=lambda: True, _ask=lambda prompt: answer)

    def config(self):
        from houselib.signal import chats as signalchats
        return signalchats.load_config()

    def test_allow_without_tty_refused(self):
        with mock.patch("houselib.cli.signal_cmds._tty", return_value=False):
            code, _, err = self.run_cli("allow", "techarena_claude", "--alias", "techarena")
        self.assertEqual(code, 2)
        self.assertIn("decyzja człowieka", err)
        self.assertIn("poproś Wojtka", err)
        from houselib.signal import chats as signalchats
        self.assertFalse(signalchats.config_path().exists())

    def test_allow_with_tty(self):
        with self.tty("t"):
            code, out, _ = self.run_cli("allow", "techarena_claude", "--alias", "techarena")
        self.assertEqual(code, 0)
        self.assertIn("✓ techarena → techarena_claude (JsNv4Tnm…)", out)
        entry = self.config()["techarena"]
        self.assertEqual((entry["id"], entry["name"]), ("JsNv4TnmFZy5=", "techarena_claude"))
        self.assertTrue(entry["added"])

    def test_allow_declined(self):
        with self.tty("n"):
            code, _, _ = self.run_cli("allow", "techarena_claude")
        self.assertEqual(code, 1)
        self.assertEqual(self.config(), {})

    def test_allow_default_alias(self):
        with self.tty():
            self.run_cli("allow", "techarena_claude")
        self.assertIn("techarena-claude", self.config())

    def test_allow_ambiguous_name_lists_ids(self):
        with self.tty():
            code, _, err = self.run_cli("allow", "Dup")
        self.assertEqual(code, 2)
        self.assertIn("gA1=", err)
        self.assertIn("gA2=", err)
        self.assertIn("--id", err)

    def test_allow_by_id(self):
        with self.tty():
            code, _, _ = self.run_cli("allow", "Dup", "--id", "gA2=", "--alias", "dup")
        self.assertEqual(code, 0)
        self.assertEqual(self.config()["dup"]["id"], "gA2=")

    def test_allow_unknown_group(self):
        with self.tty():
            code, _, err = self.run_cli("allow", "Nieznana")
        self.assertEqual(code, 2)
        self.assertIn("Nieznana", err)

    def test_allow_bad_alias(self):
        with self.tty():
            self.assertEqual(self.run_cli("allow", "techarena_claude", "--alias", "self")[0], 2)

    def test_deny_removes_entry_keeps_history(self):
        with self.tty():
            self.run_cli("allow", "techarena_claude", "--alias", "techarena")
        signalstore.append({"v": 1, "key": "k", "kind": "message", "dir": "in", "chat": "JsNv4TnmFZy5=", "ts": 1})
        with self.tty():
            code, _, _ = self.run_cli("deny", "techarena")
        self.assertEqual(code, 0)
        self.assertEqual(self.config(), {})
        self.assertEqual(len(list(signalstore.iter_events())), 1)

    def test_deny_without_tty_refused(self):
        with self.tty():
            self.run_cli("allow", "techarena_claude", "--alias", "techarena")
        with mock.patch("houselib.cli.signal_cmds._tty", return_value=False):
            self.assertEqual(self.run_cli("deny", "techarena")[0], 2)
        self.assertIn("techarena", self.config())

    def test_deny_contest_group_refused(self):
        from houselib.signal import chats as signalchats
        contest = signalchats.Chat("gFR", "fr", "Team", "konkurs fr-2026")
        with self.tty(), mock.patch("houselib.signal.chats.allowed",
                                    return_value={"self": signalchats.Chat("self", "self", "n", "zawsze"),
                                                  "gFR": contest}):
            code, _, err = self.run_cli("deny", "fr")
        self.assertEqual(code, 2)
        self.assertIn("notify.signal_group", err)


class GroupsTest(CliCase):
    def setUp(self):
        super().setUp()
        from houselib.signal import chats as signalchats
        signalchats.save_config({"techarena": {"id": "gT", "name": "techarena_claude", "added": "x"}})
        from datetime import datetime
        for i, chat in enumerate(["gT", "gT", "self"]):
            t = datetime(2026, 11, 16, 12, 18 + i).astimezone().isoformat()
            signalstore.append({"v": 1, "key": f"{chat}:a:{i}", "kind": "message", "dir": "in", "chat": chat,
                                "ts": i, "time": t, "text": "x", "sender": {"name": "A"}})
        self.patch = mock.patch("houselib.signal.client.from_config", return_value=GroupSig(
            [{"id": "gT", "name": "techarena_claude"}, {"id": "gP1", "name": "Rodzina"},
             {"id": "gP2", "name": "Szkoła"}]))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        super().tearDown()

    def test_groups_table(self):
        code, out, _ = self.run_cli("groups")
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0].split(), ["alias", "grupa", "źródło", "wiadomości", "ostatnia"])
        row = next(x for x in lines if x.startswith("techarena"))
        self.assertIn("signal.toml", row)
        self.assertEqual(row.split()[3], "2")
        self.assertTrue(any(x.startswith("self") and "zawsze" in x for x in lines))
        self.assertNotIn("Rodzina", out)

    def test_groups_all_without_tty_hides_names(self):
        with mock.patch("houselib.cli.signal_cmds._tty", return_value=False):
            code, out, _ = self.run_cli("groups", "--all")
        self.assertEqual(code, 0)
        self.assertIn("+ 2 innych grup konta (nazwy tylko w terminalu)", out)
        self.assertNotIn("Rodzina", out)
        self.assertNotIn("gP1", out)

    def test_groups_all_with_tty_lists_names(self):
        with mock.patch("houselib.cli.signal_cmds._tty", return_value=True):
            _, out, _ = self.run_cli("groups", "--all")
        self.assertIn("Rodzina", out)
        self.assertIn("[dozwolona]", out)


class ReadShowTest(CliCase):
    def setUp(self):
        super().setUp()
        from houselib.signal import chats as signalchats
        signalchats.save_config({"techarena": {"id": "gT", "name": "techarena_claude", "added": "x"}})
        from tests.signal.test_signalread import sample
        self.events = sample()
        for e in self.events:
            signalstore.append(e)
        self.ts = [e["ts"] for e in self.events]
        self.noconf = mock.patch("houselib.signal.client.from_config", return_value=None)
        self.noconf.start()

    def tearDown(self):
        self.noconf.stop()
        super().tearDown()

    def test_read_chat(self):
        code, out, _ = self.run_cli("read", "techarena", "-n", "2", "--offline")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("techarena · techarena_claude · 2 z 4 · odebrano nigdy"), out)
        self.assertIn(str(self.ts[4]), out)
        self.assertNotIn(str(self.ts[1]), out)

    def test_read_json_has_no_raw(self):
        import json
        _, out, _ = self.run_cli("read", "techarena", "--json", "--offline", "--from", "kuba")
        rows = [json.loads(x) for x in out.splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertNotIn("raw", rows[0])
        self.assertEqual(rows[0]["reactions"], [["👍", "Wojciech Fiołka"]])
        self.assertEqual(rows[0]["text"], "Spoko, a jaki wynik ma teraz baseline?")

    def test_read_offline_never_pulls(self):
        with mock.patch("houselib.signal.store.pull") as pull:
            self.run_cli("read", "--offline")
        pull.assert_not_called()

    def test_read_without_signal_notes_header(self):
        code, out, _ = self.run_cli("read")
        self.assertEqual(code, 0)
        self.assertIn("Signal wyłączony, pokazuję zapisane", out.splitlines()[0])

    def test_read_pull_error_keeps_exit_0(self):
        from houselib.signal.store import PullResult
        with mock.patch("houselib.signal.client.from_config", return_value=object()), \
                mock.patch("houselib.signal.store.pull", return_value=PullResult(error="timeout")):
            code, out, _ = self.run_cli("read")
        self.assertEqual(code, 0)
        self.assertIn("błąd odbioru: timeout", out.splitlines()[0])

    def test_read_skips_pull_within_60s(self):
        from datetime import datetime
        signalstore.update_state(last_pull_ok=datetime.now().astimezone().isoformat(timespec="seconds"))
        with mock.patch("houselib.signal.client.from_config", return_value=object()), \
                mock.patch("houselib.signal.store.pull") as pull:
            self.run_cli("read")
        pull.assert_not_called()

    def test_unknown_chat_exit_2(self):
        self.assertEqual(self.run_cli("read", "nieznana", "--offline")[0], 2)

    def test_bad_since_exit_2(self):
        self.assertEqual(self.run_cli("read", "--since", "wczoraj", "--offline")[0], 2)

    def test_show(self):
        code, out, _ = self.run_cli("show", str(self.ts[2]), "--offline")
        self.assertEqual(code, 0)
        self.assertIn("↩ cytuje", out)
        self.assertIn("odpowiedzi cytatem", out)

    def test_show_unknown_exit_2(self):
        self.assertEqual(self.run_cli("show", "123", "--offline")[0], 2)

    def test_show_ambiguous(self):
        from tests.signal.test_signalread import msg
        e = dict(self.events[2])
        e.update(key=f"self:u-x:{e['ts']}", chat="self", sender={"name": "Inny", "number": "+1", "uuid": "u-x"})
        signalstore.append(e)
        code, _, err = self.run_cli("show", str(self.ts[2]), "--offline")
        self.assertEqual(code, 2)
        self.assertIn("--chat", err)
        self.assertEqual(self.run_cli("show", str(self.ts[2]), "--chat", "techarena", "--offline")[0], 0)
        self.assertEqual(self.run_cli("show", str(self.ts[2]), "--from", "inny", "--offline")[0], 0)
        del msg

    def test_show_raw(self):
        _, out, _ = self.run_cli("show", str(self.ts[2]), "--raw", "--offline")
        self.assertIn('"kind": "message"', out)


class UnreadStatusTest(CliCase):
    def setUp(self):
        super().setUp()
        from houselib.signal import chats as signalchats
        signalchats.save_config({"techarena": {"id": "gT", "name": "techarena_claude", "added": "x"}})
        from datetime import datetime, timedelta

        from tests.signal.test_signalread import msg
        now = datetime.now().astimezone()
        for i in range(3):
            signalstore.append(msg(now - timedelta(minutes=10 - i), f"m{i}"))
        self.noconf = mock.patch("houselib.signal.client.from_config", return_value=None)
        self.noconf.start()

    def tearDown(self):
        self.noconf.stop()
        super().tearDown()

    def test_unread_as_and_peek(self):
        code, out, _ = self.run_cli("unread", "--as", "proj", "--peek")
        self.assertEqual(code, 0)
        self.assertIn("3 nowe", out)
        self.assertIn("(dla: proj)", out)
        self.assertIn("3 nowe", self.run_cli("unread", "--as", "proj")[1])
        self.assertIn("brak nowych", self.run_cli("unread", "--as", "proj")[1])

    def test_unread_json(self):
        import json
        _, out, _ = self.run_cli("unread", "--as", "p", "--json")
        self.assertEqual([json.loads(x)["text"] for x in out.splitlines()], ["m0", "m1", "m2"])

    def test_status_uses_alias_for_migrated_events(self):
        signalstore.append({"v": 1, "key": "gT:migrated:9", "kind": "message", "dir": "in", "chat": "gT",
                            "chat_alias": None, "ts": 9, "text": "x"})
        signalstore.append({"v": 1, "key": "gZZZZZZZZZZ:migrated:9", "kind": "message", "dir": "in",
                            "chat": "gZZZZZZZZZZ", "chat_alias": None, "ts": 9, "text": "x"})
        _, out, _ = self.run_cli("status")
        self.assertIn("techarena 4", out)
        self.assertIn("gZZZZZZZ…", out)
        self.assertNotIn("gZZZZZZZZZZ ", out)

    def test_status_lines(self):
        signalstore.update_state(last_pull_error="timeout", dropped_last_pull=4)
        code, out, _ = self.run_cli("status")
        self.assertEqual(code, 0)
        for needle in ("Signal wyłączony", "ostatni odbiór", "timeout", "odrzucono w ostatnim odbiorze: 4",
                       "magazyn: 3 zdarzeń", "techarena 3"):
            self.assertIn(needle, out)


class AutoMigrateTest(CliCase):
    def test_reading_command_migrates_first(self):
        from houselib.common.paths import data_dir
        (data_dir() / "inbox.jsonl").write_text(
            '{"ts": 1794572848072, "chat": "self", "sender": "W", "text": "stara"}\n')
        with mock.patch("houselib.signal.client.from_config", return_value=None):
            code, out, err = self.run_cli("read", "self", "--offline")
        self.assertEqual(code, 0)
        self.assertIn("stara", out)
        self.assertIn("migracja:", err)


class MaintenanceCliTest(CliCase):
    def setUp(self):
        super().setUp()
        from houselib.signal import chats as signalchats
        signalchats.save_config({"techarena": {"id": "gT", "name": "techarena_claude", "added": "x"}})
        self.noconf = mock.patch("houselib.signal.client.from_config", return_value=None)
        self.noconf.start()

    def tearDown(self):
        self.noconf.stop()
        super().tearDown()

    def test_compact_command(self):
        signalstore.append({"v": 1, "key": "gT:a:1", "kind": "message", "dir": "in", "chat": "gT", "ts": 1})
        code, out, _ = self.run_cli("compact")
        self.assertEqual(code, 0)
        self.assertIn("compact: 1 zdarzeń", out)

    def test_deny_purge(self):
        signalstore.append({"v": 1, "key": "gT:a:1", "kind": "message", "dir": "in", "chat": "gT", "ts": 1})
        with mock.patch.multiple("houselib.cli.signal_cmds", _tty=lambda: True, _ask=lambda prompt: "t"):
            code, out, _ = self.run_cli("deny", "techarena", "--purge")
        self.assertEqual(code, 0)
        self.assertEqual(list(signalstore.iter_events()), [])
        self.assertIn("historia usunięta", out)

    def test_reparse_needs_signal(self):
        code, _, err = self.run_cli("reparse")
        self.assertEqual(code, 1)
        self.assertIn("Signal", err)

    def test_pull_maintenance_compacts_once_a_day(self):
        from tests.signal.test_signalstore import FakeSig
        with mock.patch("houselib.signal.client.from_config", return_value=FakeSig([])), \
                mock.patch("houselib.signal.store.compact", return_value={"events": 0, "scrubbed": 0, "purged": 0,
                                                                         "bad_lines": 0}) as compact:
            self.run_cli("pull", "--maintenance")
            self.assertEqual(compact.call_count, 1)
            signalstore.update_state(compacted_at=__import__("datetime").datetime.now().astimezone().isoformat())
            self.run_cli("pull", "--maintenance")
            self.assertEqual(compact.call_count, 1)


class ArchiveCliTest(CliCase):
    def setUp(self):
        super().setUp()
        from houselib.signal import chats as signalchats
        signalchats.save_config({"techarena-claude": {"id": "gT", "name": "techarena_claude", "added": "x"}})
        signalstore.append({"v": 1, "key": "gT:a:1794821893403", "kind": "message", "dir": "in", "chat": "gT",
                            "chat_alias": "techarena-claude", "ts": 1794821893403,
                            "time": "2026-11-16T10:38:13+01:00", "text": "x", "sender": {"name": "A"}})
        self.noconf = mock.patch("houselib.signal.client.from_config", return_value=None)
        self.noconf.start()

    def tearDown(self):
        self.noconf.stop()
        super().tearDown()

    def test_archive_alias_now(self):
        code, out, _ = self.run_cli("archive", "techarena-claude")
        self.assertEqual(code, 0)
        self.assertIn("techarena-claude-20261116-20261116.zip", out)
        code, out, _ = self.run_cli("archive")
        self.assertIn("techarena-claude-20261116-20261116.zip", out)
        self.assertIn("bez streszczenia", out)

    def test_archive_unknown_alias(self):
        self.assertEqual(self.run_cli("archive", "nie-ma")[0], 2)

    def test_summarize_uses_alias_with_dash(self):
        self.run_cli("archive", "techarena-claude")
        seen = {}

        def fake(run=None, which=None, timeout=600):
            seen["called"] = True
            return ["techarena-claude-20261116-20261116.md"]
        with mock.patch("houselib.signal.store.summarize_pending", side_effect=fake):
            code, out, _ = self.run_cli("archive", "--summarize")
        self.assertEqual(code, 0)
        self.assertTrue(seen)
        self.assertIn("techarena-claude-20261116-20261116.md", out)

    def test_maintenance_summarizes_new_archives(self):
        from tests.signal.test_signalstore import FakeSig
        with mock.patch("houselib.signal.client.from_config", return_value=FakeSig([])), \
                mock.patch("houselib.signal.store.compact",
                           return_value={"events": 1, "scrubbed": 0, "purged": 0, "bad_lines": 0,
                                         "archived": ["a.zip"]}), \
                mock.patch("houselib.signal.store.summarize_pending", return_value=["a.md"]) as summ:
            _, out, _ = self.run_cli("pull", "--maintenance")
        summ.assert_called_once()
        self.assertIn("archiwum: a.zip", out)


class MaintenanceCliReviewTest(MaintenanceCliTest):
    def test_deny_purge_reports_when_compact_is_skipped(self):
        signalstore.append({"v": 1, "key": "gT:a:1", "kind": "message", "dir": "in", "chat": "gT", "ts": 1})
        with mock.patch.multiple("houselib.cli.signal_cmds", _tty=lambda: True, _ask=lambda prompt: "t"), \
                mock.patch("houselib.signal.store.compact", return_value={"skipped": "magazyn zajęty"}):
            code, out, _ = self.run_cli("deny", "techarena", "--purge")
        self.assertEqual(code, 1)
        self.assertNotIn("historia usunięta", out)
        self.assertIn("najbliższym compact", out)
        self.assertEqual(signalstore.read_state()["purge"], {"gT": "techarena"})

    def test_deny_purge_keeps_config_when_store_busy(self):
        from houselib.signal import chats as signalchats
        with mock.patch.multiple("houselib.cli.signal_cmds", _tty=lambda: True, _ask=lambda prompt: "t"), \
                mock.patch("houselib.signal.store.request_purge", side_effect=RuntimeError("magazyn zajęty")):
            code, _, _ = self.run_cli("deny", "techarena", "--purge")
        self.assertEqual(code, 1)
        self.assertIn("techarena", signalchats.load_config())

    def test_archive_self_refused(self):
        code, _, err = self.run_cli("archive", "self")
        self.assertEqual(code, 2)
        self.assertIn("Notatkę do siebie", err)


class AgentOnTest(CliCase):
    def test_on_resets_cursor_and_snapshots_members(self):
        from houselib.agent import jobs as signalagent
        from houselib.signal import chats as signalchats
        signalchats.save_config({"techarena": {"id": "gT", "name": "t", "added": "x"}})
        store = signalagent.JobStore()
        store.set_state(cursor=0)
        signalstore.append({"v": 1, "key": "self:a:1", "kind": "message", "dir": "own", "chat": "self", "ts": 1})

        class Sig:
            account = "+48111"

            def group_members(self, gid):
                return ["u-a"]
        with mock.patch("houselib.cli.signal_cmds._tty", return_value=True), \
                mock.patch("houselib.signal.client.from_config", return_value=Sig()), \
                mock.patch("houselib.toolchain.setup.install_signal_timer") as timer:
            self.assertEqual(self.run_cli("agent", "on")[0], 0)
        self.assertEqual(store.state()["cursor"], signalstore.last_seq())
        self.assertEqual(store.members("gT"), ["u-a"])
        self.assertTrue(timer.call_args.kwargs.get("agent"))

    def test_off_keeps_tick_in_timer(self):
        with mock.patch("houselib.toolchain.setup.install_signal_timer") as timer:
            self.run_cli("agent", "off")
        self.assertTrue(timer.call_args.kwargs.get("agent"))

    def test_human_commands_refused_inside_claude_code(self):
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}), \
                mock.patch("houselib.cli.signal_cmds._tty", return_value=True):
            for argv in (("agent", "on"), ("agent", "members", "techarena"), ("allow", "x"), ("deny", "x")):
                self.assertEqual(self.run_cli(*argv)[0], 2, argv)


class AgentDockerCliTest(CliCase):
    def test_token_needs_tty_and_is_not_echoed(self):
        from houselib.agent import docker as agentdocker
        with mock.patch("houselib.cli.signal_cmds._tty", return_value=False):
            self.assertEqual(self.run_cli("agent", "token")[0], 2)
        with mock.patch("houselib.cli.signal_cmds._tty", return_value=True), \
                mock.patch("getpass.getpass", return_value="sk-ant-oat01-XYZ"):
            code, out, err = self.run_cli("agent", "token")
        self.assertEqual(code, 0)
        self.assertNotIn("XYZ", out + err)
        self.assertEqual(agentdocker.read_token(), "sk-ant-oat01-XYZ")

    def test_image_builds_and_starts_proxy(self):
        import subprocess
        with mock.patch("houselib.agent.docker.build_image",
                        return_value=subprocess.CompletedProcess([], 0, "", "")) as build, \
                mock.patch("houselib.agent.docker.ensure_networks") as nets, \
                mock.patch("houselib.agent.docker.ensure_proxy") as proxy:
            code, _, _ = self.run_cli("agent", "image")
        self.assertEqual(code, 0)
        build.assert_called_once()
        nets.assert_called_once()
        proxy.assert_called_once()

    def test_image_build_failure_exit_1(self):
        import subprocess
        with mock.patch("houselib.agent.docker.build_image",
                        return_value=subprocess.CompletedProcess([], 1, "", "no space")):
            code, _, err = self.run_cli("agent", "image")
        self.assertEqual(code, 1)
        self.assertIn("no space", err)


class TokenArgumentTest(CliCase):
    def test_token_given_as_argument_is_refused(self):
        with mock.patch("houselib.cli.signal_cmds._tty", return_value=True), \
                mock.patch("getpass.getpass", return_value="should-not-be-read") as gp:
            code, out, err = self.run_cli("agent", "token", "sk-ant-oat01-LEAKED")
        self.assertEqual(code, 2)
        gp.assert_not_called()
        self.assertNotIn("LEAKED", out + err)
        self.assertIn("historii", err)
