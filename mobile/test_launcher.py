"""Offline tests for the Homedroid supervisor (run under Linux)."""
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import main as m


class Phone(unittest.TestCase):
    def test_resume_rechecks_without_disconnecting(self):
        el, cl = m.Service("pulselite"),m.Service("Lighthouse")
        for svc in (el,cl):
            svc.proc=Mock()
            svc.misses=4
        watch=m.continuity.ResumeWatch()
        with patch.object(m.continuity,"clocks",side_effect=[(65,0),(67,0),(76,7),(136,None)]):
            self.assertFalse(m.resumed(watch,el,cl))
            self.assertFalse(m.resumed(watch,el,cl))
            self.assertEqual(el.misses,4)
            self.assertTrue(m.resumed(watch,el,cl))
            self.assertTrue(m.resumed(watch,el,cl))
        for svc in (el,cl):
            self.assertEqual(svc.misses,0)
            svc.proc.terminate.assert_not_called()

    def test_clock_fallback(self):
        with patch.object(m.time,"clock_gettime",side_effect=OSError()),patch.object(m.time,"monotonic",return_value=10):
            self.assertEqual(m.continuity.clocks(),(10,None))

    def test_profiles(self):
        self.assertEqual(m.options({"HOST":"0.0.0.0", "PORT":"8545"}), ("eco","0"))
        self.assertEqual(m.options({"PD_PROFILE":"home", "PD_BROADCAST":"1"}), ("home","1"))
        for bad in [{"PD_PROFILE":"full"}, {"PD_BROADCAST":"enabled"}, {"PORT":"8080"}]:
            with self.assertRaises(ValueError):
                m.options(bad)

    def test_do_not_inherit_public_rpc_or_proxy(self):
        with patch.dict(m.os.environ, {"PULSELITE_UPSTREAM":"https://example.invalid", "HTTP_PROXY":"http://example.invalid"}):
            env = m.runtime_env("eco", "0")
            self.assertNotIn("PULSELITE_UPSTREAM", env)
            self.assertNotIn("HTTP_PROXY", env)
            self.assertEqual(env["GOMEMLIMIT"], "512MiB")

    def test_consensus(self):
        for profile in m.PROFILES:
            args = m.consensus(profile, True, [], "192.168.10.2")
            self.assertIn("--network=pulsechain", args)
            self.assertIn("--listen-address=192.168.10.2", args)
            self.assertNotIn("--disable-quic", args)
            self.assertNotIn("--disable-discovery", args)
            self.assertIn("--http-address=127.0.0.2", args)
            self.assertIn("--disable-upnp", args)
            self.assertIn("--execution-endpoint=http://127.0.0.2:8551", args)
            self.assertIn("--execution-jwt=" + str(m.DATA / "jwt.hex"), args)
            self.assertIn("--purge-db", args)
            self.assertNotIn("--purge-db", m.consensus(profile, False, [], "192.168.10.2"))

    def test_refuse_unsuitable_listener_addresses(self):
        for value in (None, "", "0.0.0.0", "127.0.0.1", "169.254.1.2", "224.1.1.1",
                      "255.255.255.255", "0.1.0.1", "::", "invalid"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                m.consensus("eco", False, [], value)

    def test_route_lookup_does_not_send_packets(self):
        with patch.object(m.socket, "socket") as create:
            sock = create.return_value.__enter__.return_value
            sock.connect.side_effect = [OSError("no route"), None]
            sock.getsockname.return_value = ("10.0.2.15", 39999)
            self.assertEqual(m.peer_ipv4(), "10.0.2.15")
            self.assertEqual(sock.connect.call_count, 2)
            sock.send.assert_not_called()
            sock.sendto.assert_not_called()
            self.assertEqual(create.return_value.__exit__.call_count, 2)

    def test_no_ipv4_route(self):
        with patch.object(m.socket, "socket", side_effect=OSError("offline")):
            self.assertIsNone(m.peer_ipv4())

    def test_wait_for_route_and_restart_only_consensus_on_stable_change(self):
        a, b = "192.168.1.10", "10.0.0.12"
        # A brief change, then an outage, followed by two stable samples.
        routes = [None, a, b, a, None, b, b, b]
        now = [0]
        children = []
        def launch(argv, env):
            p = Mock()
            p.poll.return_value = None
            children.append((now[0], argv, p))
            return p
        def sleep(seconds):
            now[0] += seconds
            if now[0] >= 120:
                m.STOP.set()
        def get(port, path):
            if port == 6060:
                return {"watchedDisk": 0, "mode": "rpc"}
            if port == 8545:
                return {"state": "starting"}
            if port == 3500:
                return {"data": {"is_syncing": True}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, "DATA", Path(tmp)), \
                patch.object(m.subprocess, "Popen", side_effect=launch), \
                patch.object(m.time, "monotonic", side_effect=lambda: now[0]), \
                patch.object(m.STOP, "wait", side_effect=sleep), \
                patch.object(m, "local_get", side_effect=get), \
                patch.object(m, "peer_ipv4", side_effect=routes):
            (m.DATA / "jwt.hex").touch()
            m.STOP.clear()
            try:
                m.supervisor("eco", "0")
            finally:
                m.STOP.clear()
        self.assertEqual([start for start, _, _ in children], [0, 16, 96])
        self.assertIn("--mode=rpc", children[0][1])
        self.assertIn("--listen-address=" + a, children[1][1])
        self.assertIn("--purge-db", children[1][1])
        self.assertIn("--listen-address=" + b, children[2][1])
        self.assertNotIn("--purge-db", children[2][1])
        self.assertNotIn("--disable-discovery", children[2][1])
        for _, _, proc in children:
            proc.terminate.assert_called_once()

    def test_peer_recovery(self):
        pid = "a" * 50
        good = "/ip4/1.1.1.1/tcp/13000"
        peers = [{"last_seen_p2p_address": a, "peer_id":pid} for a in
                 [good, "??", "/ip4/127.0.0.1/tcp/1", "/ip4/10.0.0.2/tcp/8000", "/ip4/1.2.3.4/tcp/99999"]]
        with patch.object(m, "local_get", return_value={"data":peers}):
            self.assertEqual(m.known_peers(), [good + "/p2p/" + pid])

    def test_stop(self):
        child=Mock()
        child.poll.return_value=None
        child.wait.side_effect=[subprocess.TimeoutExpired("test", 30), 0]
        m.terminate(child)
        child.terminate.assert_called_once()
        child.kill.assert_called_once()

    def test_short_stop_preserves_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, "DATA", Path(tmp)):
            self.assertTrue(m.new_checkpoint(time.time()))
            (m.DATA / "recent-sync").touch()
            self.assertFalse(m.new_checkpoint(time.time() + 300))
            self.assertTrue(m.new_checkpoint(time.time() + 7 * 3600))

    def test_short_outage_does_not_restart(self):
        svc=m.Service("pulselite")
        svc.proc=Mock()
        svc.proc.poll.return_value=None
        svc.watch(True, 10, 90)
        for i in range(4):
            svc.watch(False, 30+i*15, 90)
        svc.watch(True, 90, 90)
        self.assertEqual(svc.misses, 0)
        svc.proc.terminate.assert_not_called()
        for i in range(5):
            svc.watch(False, 100+i*15, 90)
        self.assertIsNone(svc.proc)
        self.assertEqual(svc.due, 162)

    def test_bounded_backoff(self):
        svc=m.Service("Lighthouse")
        for i, delay in enumerate([2,4,8,16,32,64,128,180,180]):
            svc.stopped(i, "test")
            self.assertEqual(svc.due-i, delay)
        svc.watch(True, 400, 60)
        self.assertEqual(svc.failures, 0)

    def test_never_retry_disk_failure(self):
        svc=m.Service("pulselite")
        svc.proc=Mock()
        svc.proc.poll.return_value=2
        with self.assertRaises(RuntimeError):
            svc.running(100)

    def test_supervisor_independent_restarts(self):
        # Simulate nine minutes including an EL crash, a CL crash, a short
        # Wi-Fi loss and a period of live APIs still waiting for peers.
        now=[0]
        launches=[]
        children={}
        def launch(argv,env):
            which="cl" if "bn" in argv else "el"
            launches.append((which,now[0],"--purge-db" in argv))
            children[which]=p=Mock()
            p.poll.return_value=None
            return p
        def sleep(sec):
            now[0]+=sec
            if now[0]==60: children["el"].poll.return_value=1
            if now[0]==160: children["cl"].poll.return_value=1
            if now[0]>=540: m.STOP.set()
        def get(port,path):
            if 310<=now[0]<=340: return None
            if port==6060: return {"watchedDisk":0, "mode":"rpc"}
            if port==8545: return {"ready":False,"state":"syncing"}
            if port==3500: return {"data":{"is_syncing":True,"sync_distance":"32"}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,"DATA",Path(tmp)), \
                patch.object(m.subprocess,"Popen",side_effect=launch), \
                patch.object(m.time,"monotonic",side_effect=lambda: now[0]), \
                patch.object(m.STOP,"wait",side_effect=sleep), \
                patch.object(m,"local_get",side_effect=get), \
                patch.object(m,"peer_ipv4",return_value="192.168.1.2"):
            (m.DATA/"jwt.hex").touch()
            m.STOP.clear()
            try: m.supervisor("eco","0")
            finally: m.STOP.clear()
        self.assertEqual(launches,[("el",0,False),("cl",0,True),("el",62,False),("cl",162,False)])


if __name__ == "__main__":
    unittest.main()
