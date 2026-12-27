#!/usr/bin/env python3
"""Read-only end-to-end check for PulseDroid. Uses no wallet or third-party RPC."""
import argparse
import http.client
import json
import sys

WPLS = "0xA1077a294dDE1B09bB078844df40758a5D0f9a27"


def copy_counts(status, counts):
    """Keep only integer counters. Ignore remote text, IDs and error details."""
    for section, keys in (
        (status, ("uptimeSec", "proofPeers")),
        (status.get("p2p"), ("eth", "snap")),
        (status.get("peerDiagnostics"), ("snapEth69", "accountAttempts", "accountReplies",
            "accountTimeouts", "emptyReplies", "rejectedReplies", "validProofs",
            "neighborCandidates", "refreshedCandidates")),
    ):
        if isinstance(section, dict):
            for key in keys:
                v = section.get(key)
                if type(v) is int and 0 <= v < (1 << 64):
                    counts[key] = v


def check(host, counts=None):
    def request(method=None, params=None):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                           "params": params or []}) if method else None
        conn = http.client.HTTPConnection(host, 8545, timeout=35)
        try:
            conn.request("POST" if body else "GET", "/" if body else "/api/status",
                         body, {"Content-Type": "application/json"})
            res = conn.getresponse()
            if res.status != 200:
                raise RuntimeError(f"HTTP {res.status}")
            doc = json.loads(res.read(256 * 1024))
        finally:
            conn.close()
        if not method:
            return doc
        if "error" in doc:
            raise RuntimeError(f"{method}: {doc['error'].get('message')}")
        return doc["result"]

    s = request()
    if s.get("chainId") != 369 or s.get("source") != "p2p" or request("eth_chainId") != "0x171":
        raise RuntimeError("Expected PulseChain mainnet 369 in p2p mode")
    if counts is not None:
        copy_counts(s, counts)
    if not s.get("ready") or not s.get("stateProbe", {}).get("ok"):
        raise RuntimeError("Waiting for " + ", ".join(c["id"] for c in s["checks"] if not c["ok"]))
    block = request("eth_blockNumber")
    bal = request("eth_getBalance", [WPLS, block])
    decimals = request("eth_call", [{"to": WPLS, "data": "0x313ce567"}, block])
    if int(bal, 16) < 0 or int(decimals, 16) != 18:
        raise RuntimeError("Unexpected WPLS response")
    print(f"PASS · PulseChain 369 · #{int(block,16)} · WPLS balance {int(bal,16)} wei · decimals 18")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ssh", action="store_true", help="use 127.0.0.1 instead of the phone's 127.0.0.2")
    try:
        check("127.0.0.1" if cli.parse_args().ssh else "127.0.0.2")
    except (RuntimeError, ValueError, OSError, KeyError, http.client.HTTPException) as e:
        print(f"NOT READY · {e}", file=sys.stderr)
        sys.exit(1)
