"""Offline tests for wallet_check.py. No node, network connection or wallet required."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

import wallet_check as wc


CHROME = "chrome-extension://" + "a" * 32
FIREFOX = "moz-extension://01234567-89ab-cdef-0123-456789abcdef"
ROUTER = "0x165C3410fC91EF562C50559f7d2289fEbed552d9"
FACTORY_WORD = "0x" + "0"*24 + "29eA7545DEf87022BAdc76323F373EA1e707C523"


class Reply:
    def __init__(self, status, doc, headers):
        self.status, self.doc, self.headers = status, doc, headers

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read(self, size):
        raw = self.doc if isinstance(self.doc, bytes) else json.dumps(self.doc).encode()
        return raw[:size]


class WalletChecks(unittest.TestCase):
    def setUp(self):
        self.status = {"chainId": 369, "source": "p2p", "ready": True, "stateProbe": {"ok": True}}
        self.ready_code = 200
        self.options_code = 204
        self.reads = {
            "eth_chainId": "0x171", "net_version": "369", "eth_blockNumber": "0xabc",
            "eth_getBalance": "0x0", "eth_getTransactionCount": "0x1", "eth_getCode": "0x60ff",
            "eth_gasPrice": "0x1234", "eth_maxPriorityFeePerGas": "0x10", "eth_estimateGas": "0x7000",
            "eth_feeHistory": {"oldestBlock": "0xabc", "baseFeePerGas": ["0x1", "0x2"], "gasUsedRatio": [0.5]},
        }
        self.calls, self.connections, self.errors = [], [], {}
        self.decimals = {wc.WPLS: 18, wc.HEX: 8, wc.PLSX: 18}
        self.views = {(wc.HEX, "0x5c9302c9"): f"0x{2400:064x}",
                      (ROUTER, "0xc45a0155"): FACTORY_WORD}
        self.cors = {}
        self.id_offset = 0

    def connection(self, host, port, timeout):
        self.connections.append((host, port, timeout))
        return self

    def request(self, verb, path, body, headers):
        self.calls.append((verb, path, json.loads(body) if body else None, headers))

    def close(self):
        pass

    def getresponse(self):
        verb, path, body, _ = self.calls[-1]
        if verb == "GET":
            if path == "/api/status":
                return Reply(200, self.status, {})
            self.assertEqual(path, "/ready")
            return Reply(self.ready_code, {"ready": self.ready_code == 200}, {})
        self.assertEqual(path, "/")
        if verb == "OPTIONS":
            return Reply(self.options_code, {}, self.cors)
        self.assertEqual(verb, "POST")
        method, params = body["method"], body["params"]
        doc = {"jsonrpc": "2.0", "id": body["id"] + self.id_offset}
        if method in self.errors:
            doc["error"] = {"code": self.errors[method], "message": "untrusted server diagnostic"}
        elif method == "eth_call":
            address, selector = params[0]["to"], params[0]["data"]
            doc["result"] = (f"0x{self.decimals[address]:064x}" if selector == "0x313ce567"
                             else self.views[address, selector])
        else:
            doc["result"] = self.reads[method]
        return Reply(200, doc, self.cors)

    def exercise(self, *args):
        out = io.StringIO()
        with patch.object(wc.http.client, "HTTPConnection", side_effect=self.connection), \
                contextlib.redirect_stdout(out):
            code = wc.main(list(args))
        return code, out.getvalue()

    def posts(self):
        return [body for verb, _, body, _ in self.calls if verb == "POST"]

    def test_native_reads_are_local_and_pinned(self):
        code, out = self.exercise()
        self.assertEqual(code, 0, out)
        self.assertTrue(all(c[:2] == ("127.0.0.2", 8545) for c in self.connections))
        self.assertTrue(all("Origin" not in headers for _, _, _, headers in self.calls))
        self.assertEqual({p["method"] for p in self.posts()}, set(self.reads) | {"eth_call"})
        contracts = []
        for rpc in self.posts():
            method, params = rpc["method"], rpc["params"]
            if method in {"eth_getBalance", "eth_getCode", "eth_getTransactionCount"}:
                self.assertEqual(params, [wc.WPLS, "0xabc"])
            if method in {"eth_call", "eth_estimateGas"}:
                self.assertEqual(params[1], "0xabc")
                self.assertEqual(set(params[0]), {"to", "data"})
                contracts.append((method, params[0]["to"], params[0]["data"]))
        self.assertEqual(contracts, [
            ("eth_call", wc.WPLS, "0x313ce567"), ("eth_call", wc.HEX, "0x313ce567"),
            ("eth_call", wc.PLSX, "0x313ce567"), ("eth_call", wc.HEX, "0x5c9302c9"),
            ("eth_call", ROUTER, "0xc45a0155"), ("eth_estimateGas", wc.WPLS, "0x313ce567")])

    def test_hex_day_requires_one_plausible_uint256(self):
        for day in ("0x960", "0x" + "0"*64, "0x" + "f"*64, "0x" + "z"*64,
                    f"0x{2400:064x}00", None):
            with self.subTest(day=day):
                self.views[wc.HEX, "0x5c9302c9"] = day
                code, out = self.exercise()
                self.assertEqual(code, 1)
                self.assertIn("INVALID      eth_call HEX.currentDay()", out)
                self.assertIn("PASS         eth_call PulseX V2 router.factory()", out)

    def test_router_requires_zero_padded_v2_factory(self):
        for word in ("0x" + FACTORY_WORD[-40:], "0x1" + FACTORY_WORD[3:], FACTORY_WORD+"00",
                     "0x" + "0"*24 + "1715a3E4A142d8b698131108995174F37aEBA10D", None):
            with self.subTest(word=word):
                self.views[ROUTER, "0xc45a0155"] = word
                code, out = self.exercise()
                self.assertEqual(code, 1)
                self.assertIn("INVALID      eth_call PulseX V2 router.factory()", out)
                self.assertIn("PASS         eth_call HEX.currentDay()", out)

    def test_exact_origin_and_preflight(self):
        for origin in (CHROME, FIREFOX):
            self.calls.clear()
            self.cors = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS",
                         "Access-Control-Allow-Headers": "Content-Type"}
            code, out = self.exercise("--ssh", "--origin", origin)
            self.assertEqual(code, 0, out)
            self.assertTrue(all(c[:2] == ("127.0.0.1", 8545) for c in self.connections))
            self.assertEqual(self.calls[2][:3], ("OPTIONS", "/", None))
            self.assertEqual(self.calls[2][3]["Access-Control-Request-Method"], "POST")
            self.assertEqual(self.calls[2][3]["Access-Control-Request-Headers"], "content-type")
            for verb, _, _, headers in self.calls:
                self.assertEqual(headers.get("Origin"), None if verb == "GET" else origin)

    def test_failed_preflight_sends_no_post(self):
        for origin in ("*", FIREFOX, CHROME):
            self.cors = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET"}
            code, out = self.exercise("--origin", CHROME)
            self.assertEqual(code, 1)
            self.assertIn("BLOCKED", out)
            self.assertFalse(self.posts())
        self.options_code = 403
        self.assertIn("HTTP 403", self.exercise("--origin", CHROME)[1])

    def test_reject_unsafe_origin_or_unknown_method(self):
        for invalid in ("*", "null", "https://example.com", CHROME + "/", CHROME + "\r\nX: v", FIREFOX.upper()):
            with self.assertRaises(wc.argparse.ArgumentTypeError):
                wc.Local(origin=invalid)
        with patch.object(wc.http.client, "HTTPConnection") as conn:
            with self.assertRaises(wc.Problem):
                wc.Local().rpc("eth_sendRawTransaction", "0x")
            conn.assert_not_called()

    def test_no_state_queries_before_readiness(self):
        self.ready_code = 503
        code, out = self.exercise()
        self.assertEqual(code, 1)
        self.assertIn("UNAVAILABLE", out)
        self.assertIn("SKIPPED", out)
        self.assertIn("eth_feeHistory", out)
        self.assertNotIn("eth_call", out)
        self.ready_code = 200
        self.status["stateProbe"]["ok"] = False
        self.assertIn("SKIPPED", self.exercise()[1])

    def test_identity_failures_stop_checks(self):
        self.status["source"] = "upstream"
        self.assertEqual(self.exercise()[0], 1)
        self.assertFalse(self.posts())
        self.status["source"] = "p2p"
        self.reads["eth_chainId"] = "0x1"
        self.assertEqual(self.exercise()[0], 1)
        self.assertEqual([p["method"] for p in self.posts()], ["eth_chainId"])
        self.id_offset = 1
        self.assertIn("request ID", self.exercise()[1])

    def test_rpc_errors_are_distinct_and_redacted(self):
        self.errors = {"eth_feeHistory": -32601, "eth_getCode": -32000, "eth_estimateGas": 3}
        code, out = self.exercise()
        self.assertEqual(code, 1)
        self.assertIn("UNSUPPORTED  eth_feeHistory", out)
        self.assertIn("UNAVAILABLE  eth_getCode", out)
        self.assertIn("REJECTED     eth_estimateGas", out)
        self.assertNotIn("untrusted server diagnostic", out)
        self.assertIn("PASS         eth_call HEX", out)

    def test_malformed_contract_and_fee_results(self):
        self.reads["eth_getCode"] = "0x"
        self.reads["eth_getBalance"] = "0x00"
        self.reads["eth_feeHistory"]["baseFeePerGas"] = []
        self.reads["eth_estimateGas"] = "0x0"
        self.decimals[wc.HEX] = 18
        code, out = self.exercise()
        self.assertEqual(code, 1)
        self.assertEqual(out.count("INVALID"), 5)

    def test_large_or_unparseable_status(self):
        for self.status in (b"{}", b"not-json", b" " * (wc.MAX_RESPONSE + 1), b"null"):
            self.assertIn("INVALID", self.exercise()[1])
        self.assertFalse(self.posts())

    def test_network_failure(self):
        with patch.object(self, "getresponse", side_effect=TimeoutError("do not print")):
            code, out = self.exercise()
        self.assertEqual(code, 1)
        self.assertIn("UNAVAILABLE", out)
        self.assertNotIn("do not print", out)


if __name__ == "__main__":
    unittest.main()
