"""Offline tests. Run alongside soak.py with python3 -m unittest test_soak."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import soak


class Monitor(unittest.TestCase):
    def exercise(self, events, oversleep=0, interval=15):
        clock = [0.0]
        starts = []
        samples = iter(events)
        out, log = io.StringIO(), io.StringIO()

        def fake_probe(host, counts=None):
            starts.append(clock[0])
            duration, error = next(samples)
            clock[0] += duration
            if error:
                raise error
            print("private probe output")

        def sleep(seconds):
            self.assertGreaterEqual(seconds, 1)
            clock[0] += seconds + oversleep

        with patch.object(soak.probe, "check", side_effect=fake_probe), \
                patch.object(soak.continuity, "clocks", side_effect=lambda: (clock[0],0)), \
                patch.object(soak.time, "sleep", side_effect=sleep), contextlib.redirect_stdout(out):
            success = soak.sample("127.0.0.1", len(events), interval, log=log)
        self.assertEqual(success, all(exc is None for _, exc in events))
        for secret in ("127.0.0.1", "private probe output", "peer.example"):
            self.assertNotIn(secret, log.getvalue() + out.getvalue())
        records = [json.loads(line) for line in log.getvalue().splitlines()]
        self.assertEqual(len(records), len(events) + 1)
        self.assertEqual(len({record["run"] for record in records}), 1)
        self.assertEqual(records[-1]["type"], "summary")
        return starts, records[:-1], records[-1]

    def test_simulated_day_no_schedule_drift(self):
        events = [(1 + i % 9, None) for i in range(1440)]
        starts, _, report = self.exercise(events, interval=60)
        self.assertEqual(starts, list(range(0, 86400, 60)))
        self.assertEqual(report["verified"], 1440)
        self.assertEqual(report["skipped_slots"], 0)
        self.assertEqual(report["elapsed_s"], 86349)

    def test_startup_is_not_an_interruption(self):
        fail = (1, RuntimeError("Waiting for state, peer.example"))
        passed = (2, None)
        starts, samples, report = self.exercise([fail]*3 + [passed, fail, fail, passed, fail])
        self.assertEqual(starts, list(range(0, 120, 15)))
        self.assertEqual(samples[0]["phase"], "startup")
        self.assertEqual(samples[0]["error"], "not_ready")
        self.assertEqual(samples[4]["phase"], "interruption")
        self.assertEqual(report["first_verified_s"], 47)
        self.assertEqual(report["startup_failures"], 3)
        self.assertEqual(report["verified"], 2)
        self.assertEqual(report["service_samples"], 5)
        self.assertEqual(report["service_verified_pct"], 40)
        self.assertEqual(report["interruptions"], 2)
        self.assertEqual(report["longest_failed_service_samples"], 2)
        self.assertTrue(report["interruption_open"])

    def test_no_verified_response(self):
        _, samples, report = self.exercise([(1, TimeoutError("peer.example")),
                                             (2, OSError()), (3, ValueError())])
        self.assertEqual([x["error"] for x in samples], ["timeout", "transport", "invalid_response"])
        self.assertEqual(report["startup_failures"], 3)
        self.assertEqual(report["interruptions"], 0)
        self.assertFalse(report["interruption_open"])
        for field in ("first_verified_s", "service_verified_pct", "verified_mean_ms",
                      "verified_p95_ms", "verified_max_ms"):
            self.assertIsNone(report[field])

    def test_successful_latency_excludes_failed_checks(self):
        _, samples, report = self.exercise([(1, None)]*19 + [(7, OSError()), (3, None)])
        self.assertEqual(samples[-2]["latency_ms"], 7000)
        self.assertEqual(report["verified_mean_ms"], 1100)
        self.assertEqual(report["verified_p95_ms"], 1000)
        self.assertEqual(report["verified_max_ms"], 3000)
        self.assertFalse(report["interruption_open"])

    def test_slow_checks_never_overlap_or_trigger_a_burst(self):
        starts, _, report = self.exercise([(35, None), (15, None), (1, None)])
        self.assertEqual(starts, [0, 45, 75])
        self.assertEqual(report["skipped_slots"], 3)
        self.assertEqual(report["elapsed_s"], 76)
        self.assertEqual(report["service_verified_pct"], 100)

    def test_sleep_gap_is_unobserved(self):
        starts, _, report = self.exercise([(1, None), (1, None)], oversleep=61)
        self.assertEqual(starts, [0, 76])
        self.assertEqual(report["skipped_slots"], 4)
        self.assertEqual(report["interruptions"], 0)
        self.assertEqual(report["completed"], 2)

    def test_strict_screen_off(self):
        for paused, oversleep, reboot in [(0,0,False),(8,0,False),(0,60,False),(0,0,True)]:
            with self.subTest(paused=paused, oversleep=oversleep, reboot=reboot):
                clock = [0,0]
                def sleep(duration):
                    clock[0]+=duration+paused+oversleep
                    clock[1]+=paused
                def success(host, counts):
                    counts["uptimeSec"]=1 if reboot and clock[0] else 200+clock[0]
                log=io.StringIO()
                with patch.object(soak.continuity,"clocks",side_effect=lambda:tuple(clock)), \
                        patch.object(soak.time,"sleep",side_effect=sleep), \
                        patch.object(soak.probe,"check",side_effect=success), contextlib.redirect_stdout(io.StringIO()):
                    ok=soak.sample("127.0.0.2",2,15,log=log,screen_off=True)
                self.assertEqual(ok,not (paused or oversleep or reboot))
                rows=[json.loads(line) for line in log.getvalue().splitlines()]
                self.assertEqual(rows[-1]["detected_restarts"],int(reboot))
                self.assertEqual(rows[-1]["gaps"],int(bool(paused or oversleep)))
                self.assertEqual(rows[-2]["suspend_s"],paused)
                self.assertEqual(rows[-1]["verified"],2)

    def test_probe_verifies_reads_at_the_same_block(self):
        # Exercise probe.check itself. No socket is created.
        replies = [{"chainId":369, "source":"p2p", "ready":True, "stateProbe":{"ok":True}},
                   {"result":"0x171"}, {"result":"0xff"}, {"result":"0x0"}, {"result":"0x12"}]
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = 200
        with patch.object(soak.probe.http.client, "HTTPConnection", return_value=conn):
            response.read.side_effect = [json.dumps(r).encode() for r in replies]
            self.assertIsNone(soak.check("127.0.0.2"))
            calls = [json.loads(req.args[2]) for req in conn.request.call_args_list[1:]]
            self.assertEqual([call["method"] for call in calls],
                             ["eth_chainId", "eth_blockNumber", "eth_getBalance", "eth_call"])
            self.assertTrue(all(call["params"][-1]=="0xff" for call in calls[-2:]))
            replies[-1] = {"result":"0x13"}
            response.read.side_effect = [json.dumps(r).encode() for r in replies]
            self.assertEqual(soak.check("127.0.0.2"), "rpc_error")
            response.read.side_effect = [b'{"chainId":1}']
            self.assertEqual(soak.check("127.0.0.2"), "wrong_chain_or_source")

    def test_waiting_records_counters_without_identifiers(self):
        s = dict(chainId=369, source="p2p", ready=False, proofPeers=0, uptimeSec=47,
                 p2p={"eth":8,"snap":4,"node":"peer.example"},
                 peerDiagnostics={"accountAttempts":17,"accountReplies":0,"validProofs":0,
                                  "rejectedReplies":True,"accountTimeouts":-1,"emptyReplies":"private"},
                 checks=[{"id":"state","ok":False,"detail":"private"}])
        conn = Mock()
        res = conn.getresponse.return_value
        res.status = 200
        res.read.side_effect = [json.dumps(s).encode(), b'{"result":"0x171"}']
        with patch.object(soak.probe.http.client, "HTTPConnection", return_value=conn), contextlib.redirect_stdout(io.StringIO()):
            log = io.StringIO()
            self.assertFalse(soak.sample("127.0.0.2",1,15,log=log))
        sample = json.loads(log.getvalue().splitlines()[0])
        self.assertEqual(sample["error"],"not_ready")
        self.assertEqual(sample["peer_counters"],dict(eth=8,snap=4,uptimeSec=47,proofPeers=0,
                                                    accountAttempts=17,accountReplies=0,validProofs=0))
        for secret in ("peer.example","private","127.0.0.2"):
            self.assertNotIn(secret,log.getvalue())

    def test_cli_append_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                patch.object(soak.probe, "check", side_effect=[None, TimeoutError(), KeyboardInterrupt()]) as check:
            path = Path(tmp) / "monitor.jsonl"
            args = ["--jsonl", str(path), "--count", "1", "--interval", "15"]
            self.assertEqual(soak.main(args), 0)
            check.assert_called_with("127.0.0.2", {})
            self.assertEqual(soak.main(args + ["--ssh"]), 1)
            check.assert_called_with("127.0.0.1", {})
            self.assertEqual(soak.main(args), 130)
            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(len({row["run"] for row in records}), 3)
            self.assertEqual(records[-1]["completed"], 0)
            self.assertEqual(records[-1]["type"], "summary")


if __name__ == "__main__":
    unittest.main()
