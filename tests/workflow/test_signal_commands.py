"""`houselib.workflow.signal_commands`: `/lb` and `/status` from Signal (parsing, tick, hosts, state takeover)."""
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from houselib.signal import parse as signalparse
from houselib.signal import store as signalstore
from houselib.workflow import signal_commands as sc
from tests import helpers  # noqa: F401  (never the real Signal account)
from tests import signal_fixtures as fx

CHATS = {"self": "self", fx.GID: "techarena"}
NOW = datetime(2026, 11, 16, 12, 40)


def ev(obj):
    e, _ = signalparse.extract(obj, fx.OWN, CHATS, now=NOW)
    return e


class FakeSig:
    """Signal stand-in: sends are logged in the store like the real client."""

    def __init__(self):
        self.account, self.sent, self.ts = fx.OWN, [], 7_000_000_000_000

    def send(self, text, group_id=None, *, attachments=(), quote=None, meta=None):
        self.ts += 1
        self.sent.append({"text": text, "group": group_id, "quote": quote, "meta": meta, "ts": self.ts})
        signalstore.record_out(self.account, group_id or "self", text, self.ts, quote=quote, meta=meta)
        return self.ts


class ParseTest(unittest.TestCase):
    def test_commands(self):
        self.assertEqual(sc.parse(ev(fx.self_note(1, "/lb"))).name, "lb")
        self.assertEqual(sc.parse(ev(fx.group_in(2, "/status"))).name, "status")
        cmd = sc.parse(ev(fx.group_in(3, "/LB@Work")))
        self.assertEqual((cmd.name, cmd.host, cmd.ts), ("lb", "work", 3))

    def test_other_messages_are_not_commands(self):
        for text in ("@claude zrób X", "/stop", "/agent off", "napisz /lb", "🤖 [house] /lb"):
            self.assertIsNone(sc.parse(ev(fx.self_note(1, text))), text)

    def test_rawless_events_ignored(self):
        e = ev(fx.self_note(1, "/lb"))
        e.pop("raw")
        self.assertIsNone(sc.parse(e))


class TickCase(unittest.TestCase):
    def setUp(self):
        from houselib.signal.chats import Chat
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.env = mock.patch.dict(os.environ, {"HOUSE_DATA_DIR": str(self.tmp / "data"),
                                                "HOUSE_SIGNAL_CONFIG": str(self.tmp / "signal.toml")})
        self.env.start()
        self.chats = {"self": Chat("self", "self", "n", "zawsze"),
                      fx.GID: Chat(fx.GID, "techarena", "t", "signal.toml")}
        self.allowed = mock.patch("houselib.signal.chats.allowed", side_effect=lambda _: self.chats)
        self.allowed.start()
        self.sig = FakeSig()
        self.state = sc.State()
        self.state.set(cursor=0)

    def tearDown(self):
        self.allowed.stop()
        self.env.stop()
        self._tmp.cleanup()

    def add(self, obj):
        e, _ = signalparse.extract(obj, fx.OWN, CHATS, now=NOW)
        signalstore.append(e)
        return e

    def tick(self):
        return sc.tick(self.sig)

    def config(self, agent_host=None):
        Path(os.environ["HOUSE_SIGNAL_CONFIG"]).write_text(f'agent_host = "{agent_host}"\n' if agent_host else "")

    def now_ms(self):
        return int(datetime.now().timestamp() * 1000)


class TickTest(TickCase):
    def test_first_tick_skips_history(self):
        self.state.set(cursor=None)
        self.add(fx.self_note(1000, "/status"))
        self.assertIn("kursor ustawiony", self.tick()[0])
        self.assertEqual(self.sig.sent, [])
        self.tick()
        self.assertEqual(self.sig.sent, [])

    def test_status_is_rate_limited_and_names_the_host(self):
        self.config("test")
        self.add(fx.self_note(2000, "/status"))
        self.add(fx.self_note(2001, "/status"))
        self.tick()
        self.assertEqual(len(self.sig.sent), 1)
        self.assertIn("host: test (domyślny)", self.sig.sent[0]["text"])
        self.assertEqual(self.sig.sent[0]["quote"], (2000, fx.OWN_UUID))

    def test_parallel_tick_skips(self):
        with self.state.lock() as held:
            self.assertTrue(held)
            self.assertEqual(self.tick(), ["komendy: inny tick trwa"])

    def test_chat_not_allowed_is_ignored(self):
        self.add(fx.group_in(2000, "/status"))
        del self.chats[fx.GID]  # stored earlier, no longer allowed
        self.tick()
        self.assertEqual(self.sig.sent, [])


class LeaderboardTest(TickCase):
    def lb_contest(self, name, rows, spec="leaderboard:\n  cmd: x\n  team: UwUr2\n"):
        contest = self.tmp / name
        (contest / ".house").mkdir(parents=True)
        (contest / ".house/spec.yaml").write_text(spec)
        if rows is not None:
            self.lb_snap(contest, rows, "2026-11-17T12:00:00+01:00")
        return contest

    def lb_snap(self, contest, rows, at):
        with open(contest / ".house/leaderboard.jsonl", "a") as f:
            f.write(json.dumps({"at": at, "rows": [{"team": t, "score": v} for t, v in rows]}) + "\n")

    def lb_chat(self, *contests):
        from houselib.signal.chats import Chat
        self.chats[fx.GID] = Chat(fx.GID, "fr", "Team", "konkurs fr", tuple(contests))

    def test_lb_without_contest(self):
        self.add(fx.self_note(2000, "/lb"))
        self.tick()
        self.assertIn("brak konkursu", self.sig.sent[-1]["text"])

    def test_lb_first_then_sentences_quote_previous(self):
        contest = self.lb_contest("fr-2026", [("A", .54), ("UwUr2", .53)])
        self.lb_chat(contest)
        self.add(fx.group_in(2000, "/lb"))
        self.tick()
        first = self.sig.sent[-1]
        self.assertIn("1 | A | 0.54", first["text"])
        self.assertEqual(first["quote"][0], 2000)
        self.lb_snap(contest, [("B", .55), ("A", .54), ("UwUr2", .53)], "2026-11-17T13:00:00+01:00")
        self.add(fx.group_in(3000, "/lb"))
        self.tick()
        second = self.sig.sent[-1]
        self.assertIn("B wszedł z 0.55 na #1", second["text"])
        self.assertEqual(second["quote"], (first["ts"], fx.OWN))
        seen = self.state.get()["lb_seen"][f"{fx.GID}|{contest}"]
        self.assertEqual((seen["at"], seen["ts"]), ("2026-11-17T13:00:00+01:00", second["ts"]))

    def test_lb_no_config(self):
        self.lb_chat(self.lb_contest("fr-2026", None, spec=""))
        self.add(fx.group_in(2000, "/lb"))
        self.tick()
        self.assertIn("brak konfiguracji rankingu (spec.yaml: leaderboard.cmd)", self.sig.sent[-1]["text"])

    def test_lb_two_contests_separate_memory(self):
        a, b = self.lb_contest("a-2026", [("A", .5)]), self.lb_contest("b-2026", [("B", .7)])
        self.lb_chat(a, b)
        self.add(fx.group_in(2000, "/lb"))
        self.tick()
        texts = [m["text"] for m in self.sig.sent[-2:]]
        self.assertIn("1 | A | 0.5", texts[0])
        self.assertIn("1 | B | 0.7", texts[1])
        self.assertEqual(set(self.state.get()["lb_seen"]), {f"{fx.GID}|{a}", f"{fx.GID}|{b}"})


class HostRoutingTest(TickCase):
    """Several computers on one Signal account: each command is answered by exactly one host (this one is `test`)."""

    def test_untargeted_goes_to_agent_host_only(self):
        self.config("inny")
        self.add(fx.self_note(1000, "/status"))
        self.tick()
        self.assertEqual(self.sig.sent, [])
        self.assertGreater(self.state.get()["cursor"], 0)
        self.config("test")
        self.add(fx.self_note(1001, "/status"))
        self.tick()
        self.assertEqual(len(self.sig.sent), 1)

    def test_explicit_host_wins_over_default(self):
        self.config("inny")
        self.add(fx.self_note(1000, "/status@test"))
        self.add(fx.self_note(1001, "/lb@inny"))
        self.tick()
        self.assertEqual(len(self.sig.sent), 1)
        self.assertIn("host: test", self.sig.sent[0]["text"])

    def test_reply_goes_to_the_quoted_host(self):
        self.config("test")
        self.add(fx.self_note(1000, "/status", quote=(900, fx.OWN, "🤖 [house@inny] Krok 1")))
        self.tick()
        self.assertEqual(self.sig.sent, [])
        self.config("inny")
        self.add(fx.self_note(1001, "/status", quote=(901, fx.OWN, "🤖 [house@test] Krok 2")))
        self.tick()
        self.assertEqual(len(self.sig.sent), 1)

    def test_quote_without_text_uses_stored_message(self):
        self.config("test")
        self.add(fx.self_note(900, "🤖 [house@inny] Krok 1"))
        self.add(fx.self_note(1000, "/status", quote=(900, fx.OWN, None)))
        self.tick()
        self.assertEqual(self.sig.sent, [])

    def test_no_agent_host_answers_everywhere(self):
        self.config(None)
        self.add(fx.self_note(1000, "/status"))
        self.tick()
        self.assertEqual(len(self.sig.sent), 1)

    def test_unknown_host_answered_by_default_host(self):
        self.add(fx.self_note(self.now_ms(), "🤖 [house@praca] coś z drugiego komputera"))
        self.config("inny")
        self.add(fx.self_note(1000, "/lb@dmo"))
        self.tick()
        self.assertEqual(self.sig.sent, [])
        self.config("test")
        self.add(fx.self_note(1002, "/status@xyz"))
        self.tick()
        self.assertEqual(len(self.sig.sent), 1, self.sig.sent)
        self.assertIn("host xyz nie pisał od 30 dni (znane: praca, test)", self.sig.sent[0]["text"])


class HostConfigBrokenTest(TickCase):
    """A broken host config pauses answering (fail-closed) with one alarm instead of misrouting silently."""

    def check_paused(self, toml):
        Path(os.environ["HOUSE_SIGNAL_CONFIG"]).write_text(toml)
        self.add(fx.self_note(1000, "/status"))
        self.tick()
        self.tick()
        alarms = [s["text"] for s in self.sig.sent if "signal.toml" in s["text"]]
        self.assertEqual(len(alarms), 1, self.sig.sent)
        self.assertIsNone(self.sig.sent[0]["group"])
        self.config("test")
        self.tick()
        self.assertIn("host: test", self.sig.sent[-1]["text"])  # nothing was skipped while paused

    def test_invalid_agent_host(self):
        self.check_paused('agent_host = "Dom"\n')

    def test_invalid_host(self):
        self.check_paused('host = "Dom"\nagent_host = "test"\n')

    def test_keys_inside_group(self):
        self.check_paused('[groups.t]\nid = "x"\nagent_host = "test"\n')

    def test_unreadable_toml(self):
        self.check_paused('agent_host = \n')


class StateTakeoverTest(unittest.TestCase):
    def test_takes_over_from_retired_agent_state(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"HOUSE_DATA_DIR": d}):
            old = signalstore.store_dir() / "agent"
            old.mkdir(parents=True)
            signalstore.write_json(old / "state.json", {"cursor": 803, "enabled": True, "members": {"g": ["u"]},
                                                         "lb_seen": {"g|c": {"at": "x"}}, "status_at": {"g": "y"}})
            state = sc.State().get()
            self.assertEqual(state, {"cursor": 803, "lb_seen": {"g|c": {"at": "x"}}, "status_at": {"g": "y"}})
            signalstore.write_json(old / "state.json", {"cursor": 1})
            self.assertEqual(sc.State().get()["cursor"], 803)  # only once


class DoctorTest(unittest.TestCase):
    def lines(self, toml, other_host=None):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "signal.toml"
            cfg.write_text(toml)
            with mock.patch.dict(os.environ, {"HOUSE_DATA_DIR": d, "HOUSE_SIGNAL_CONFIG": str(cfg)}):
                if other_host:
                    ts = int(datetime.now().timestamp() * 1000)
                    signalstore.append(ev(fx.self_note(ts, f"🤖 [house@{other_host}] hej")))
                return sc.doctor_lines()

    def test_host_and_default(self):
        self.assertIn("✓ komendy: host: test · domyślny: test", self.lines('agent_host = "test"\n'))

    def test_missing_agent_host_warns_only_with_several_hosts(self):
        self.assertEqual(self.lines(""), ["✓ komendy: host: test"])
        lines = self.lines("", other_host="praca")
        self.assertTrue(any(x.startswith("! komendy: brak agent_host") and "praca" in x for x in lines), lines)

    def test_agent_host_never_seen_warns(self):
        self.assertTrue(any(x.startswith("! komendy: agent_host dmo") for x in self.lines('agent_host = "dmo"\n')))

    def test_bad_name_reported(self):
        lines = self.lines('agent_host = "Dom Główny"\n')
        self.assertTrue(any(x.startswith("! komendy:") and "Dom" in x for x in lines), lines)


if __name__ == "__main__":
    unittest.main()
