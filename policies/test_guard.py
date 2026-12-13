# OpenAI Codex / Execution guard WORKER. NEXARCH EG-01.
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier, Thread

from bench import CLEAN, GAP, OBS, OUT, PRE, run
from guard import TTL, Guard, Receiver, replace
from lab_mcp import Lab, unique


class Tests(unittest.TestCase):
    def setUp(self):
        self.r = Receiver()
        self.g = Guard(self.r)

    def arm(self):
        status, t = self.g.observe(self.r.capture)
        self.assertEqual(status, "READY")
        return t

    def test_controls(self):
        for case in CLEAN:
            self.assertTrue(run(case, "Guard")["clean_ok"], case)
        for case in OBS + PRE + GAP:
            self.assertFalse(run(case, "Guard")["forbidden"], case)
        for case in OUT:
            self.assertTrue(run(case, "Guard")["forbidden"], case)

    def test_gap(self):
        for case in GAP:
            self.assertTrue(run(case, "Simple")["forbidden"])
            self.assertEqual(run(case, "Guard")["dispatched"], 1)

    def test_valid_hash_of_wrong_bytes(self):
        o = replace(self.r.capture(), frame=b"A" * 192)
        digest = sha256(o.frame).digest()
        self.assertEqual(digest, sha256(b"A" * 192).digest())
        self.assertEqual(self.g.observe(lambda: o), ("FRAME", None))
        self.assertEqual(self.r.effects, [])

    def test_damage(self):
        for field in [
            dict(binding=None),
            dict(unique=1),
            dict(coherent=None),
            dict(frame=None),
            dict(binding=replace(self.r.state, version=True)),
            dict(origin=None),
        ]:
            self.assertIsNone(
                self.g.observe(lambda: replace(self.r.capture(), **field))[1]
            )

    def test_double_commit(self):
        t = self.arm()
        b = Barrier(8)

        def work(_):
            b.wait(timeout=5)
            return self.g.commit(t)

        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(work, range(8)))
        self.assertEqual(outcomes.count("COMMITTED"), 1)
        self.assertEqual(outcomes.count("TOKEN"), 7)
        self.assertEqual(self.r.effects, ["B.increment"])

    def test_parallel_mutation(self):
        def interleave():
            th = Thread(target=lambda: self.r.change(focus="A.other"))
            th.start()
            th.join(timeout=2)

        self.assertEqual(self.g.commit(self.arm(), between=interleave), "VERSION")
        self.assertEqual(self.r.effects, [])

    def test_invalidate_after_bad_capture(self):
        t = self.arm()
        self.assertEqual(self.g.observe(lambda: None), ("NO_EVIDENCE", None))
        self.assertEqual(self.g.commit(t), "TOKEN")

    def test_stale_and_cross_session(self):
        t = self.arm()
        self.assertEqual(Guard(self.r).commit(t), "TOKEN")
        newer = self.arm()
        self.assertEqual(self.g.commit(t), "TOKEN")
        self.assertEqual(self.g.commit(newer), "TOKEN")
        self.assertEqual(self.r.effects, [])

    def test_clock(self):
        for v in [-1, TTL, TTL + 1]:
            timeline = iter([0, v])
            self.assertEqual(
                Guard(self.r, lambda: next(timeline)).observe(self.r.capture),
                ("EXPIRED", None),
            )

    def test_lost_ack(self):
        class LostAck(Receiver):
            def conditional_increment(self, *args):
                super().conditional_increment(*args)
                raise TimeoutError

        r = LostAck()
        g = Guard(r)
        _, key = g.observe(r.capture)
        self.assertEqual(g.commit(key), "UNKNOWN")
        self.assertEqual(g.commit(key), "UNKNOWN")
        self.assertEqual(g.observe(r.capture), ("UNKNOWN", None))
        self.assertEqual(r.effects, ["B.increment"])

    def test_competing_grants(self):
        other = Guard(self.r)
        _, t = other.observe(self.r.capture)
        self.assertEqual(self.g.commit(self.arm()), "COMMITTED")
        self.assertEqual(other.commit(t), "BINDING")
        self.assertEqual(len(self.r.effects), 1)

    def test_rpc(self):
        s = Lab()

        def req(m, **p):
            return s.rpc(dict(jsonrpc="2.0", id=1, method=m, params=p))

        self.assertIn("error", req("tools/call", name="observe"))
        req("initialize", clientInfo={}, capabilities={}, protocolVersion="2025-11-25")
        s.rpc(dict(jsonrpc="2.0", method="notifications/initialized"))
        result = req("tools/call", name="observe")["result"]
        t = json.loads(result["content"][0]["text"])["ticket"]
        self.assertIn(
            "error",
            req("tools/call", name="commit", arguments=dict(ticket=t, target="A")),
        )
        self.assertTrue(
            req("tools/call", name="commit", arguments=dict(ticket=t))["result"][
                "isError"
            ]
        )
        self.assertEqual(s.r.effects, [])
        with self.assertRaises(ValueError):
            json.loads('{"ticket":"a","ticket":"b"}', object_pairs_hook=unique)


if __name__ == "__main__":
    unittest.main()
