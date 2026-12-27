#!/usr/bin/env python3
"""Check wallet RPC reads locally or through SSH. No signing, sending or wallet address required."""
import argparse
import http.client
import json
import re
import sys
import time


WPLS = "0xA1077a294dDE1B09bB078844df40758a5D0f9a27"
HEX = "0x2b591e99afE9f32eAA6214f7B7629768c40Eeb39"
PLSX = "0x95B303987A60C71504D99Aa1b13B4DA07b0790ab"
# PulseX mainnet addresses from pulsex-server e5733524, exchange.ts and swap-sdk.
PULSEX_V2_ROUTER = "0x165C3410fC91EF562C50559f7d2289fEbed552d9"
PULSEX_V2_FACTORY = "0x29eA7545DEf87022BAdc76323F373EA1e707C523"
TOKENS = (("WPLS", WPLS, 18), ("HEX", HEX, 8), ("PLSX", PLSX, 18))
DECIMALS = "0x313ce567"
CURRENT_DAY = "0x5c9302c9"
FACTORY = "0xc45a0155"
ORIGIN = re.compile(r"(?:chrome-extension://[a-p]{32}|"
                    r"moz-extension://[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})")
READS = frozenset({
    "eth_chainId", "net_version", "eth_blockNumber", "eth_getBalance",
    "eth_getTransactionCount", "eth_getCode", "eth_gasPrice",
    "eth_maxPriorityFeePerGas", "eth_feeHistory", "eth_call", "eth_estimateGas",
})
MAX_RESPONSE = 512 * 1024


class Problem(Exception):
    """Only print locally generated diagnostics, never raw RPC errors or response bodies."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def require(condition, message="unexpected response"):
    if not condition:
        raise Problem("INVALID", message)


def quantity(value):
    require(isinstance(value, str) and re.fullmatch(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]{0,63})", value),
            "expected a hex quantity")
    return int(value, 16)


def extension(value):
    if not ORIGIN.fullmatch(value):
        raise argparse.ArgumentTypeError("Use the exact Chrome or Firefox extension origin without a trailing slash")
    return value


class Local:
    """Use a fixed loopback destination. HTTPConnection does not use proxies or follow redirects."""

    def __init__(self, ssh=False, origin=None):
        self.host = "127.0.0.1" if ssh else "127.0.0.2"
        self.origin = extension(origin) if origin is not None else None
        self.seq = 0

    def request(self, verb, path, body=None):
        headers = {}
        if verb == "POST":
            headers["Content-Type"] = "application/json"
        if self.origin and verb in ("POST", "OPTIONS"):
            headers["Origin"] = self.origin
        if verb == "OPTIONS":
            headers.update({"Access-Control-Request-Method": "POST",
                            "Access-Control-Request-Headers": "content-type"})
        conn = http.client.HTTPConnection(self.host, 8545, timeout=35)
        try:
            conn.request(verb, path, body=body, headers=headers)
            response = conn.getresponse()
            status = response.status
            if status in (401, 403, 405):
                raise Problem("BLOCKED", f"HTTP {status}, check Host and the exact allowed origin")
            if status != 200 and not (verb == "OPTIONS" and status == 204):
                raise Problem("UNAVAILABLE", f"HTTP {status}")
            if "Origin" in headers and response.getheader("Access-Control-Allow-Origin") != self.origin:
                raise Problem("BLOCKED", "CORS did not allow the exact extension origin")
            if verb == "OPTIONS":
                methods = response.getheader("Access-Control-Allow-Methods", "").split(",")
                fields = response.getheader("Access-Control-Allow-Headers", "").split(",")
                if "POST" not in [s.strip() for s in methods] or "content-type" not in [
                        s.strip().lower() for s in fields]:
                    raise Problem("BLOCKED", "preflight did not allow POST with Content-Type")
                return True
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, "response too large")
            try:
                obj = json.loads(raw)
            except (ValueError, RecursionError):
                raise Problem("INVALID", "invalid JSON") from None
            require(isinstance(obj, dict), "expected a JSON object")
            return obj
        finally:
            conn.close()

    def rpc(self, method, *params):
        require(method in READS, "method outside the read-only diagnostic")
        self.seq += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self.seq, "method": method, "params": params})
        doc = self.request("POST", "/", body)
        require(doc.get("jsonrpc") == "2.0" and type(doc.get("id")) is int and
                doc["id"] == self.seq, "unexpected JSON-RPC version or request ID")
        if "error" in doc:
            err = doc["error"]
            require("result" not in doc and isinstance(err, dict) and type(err.get("code")) is int,
                    "invalid JSON-RPC error")
            code = err["code"]
            if code == -32601:
                raise Problem("UNSUPPORTED", "method not found")
            if code in (-32600, -32602, 3):
                raise Problem("REJECTED", f"RPC code {code}")
            raise Problem("UNAVAILABLE", f"RPC code {code}")
        require("result" in doc, "missing JSON-RPC result")
        return doc["result"]


def check(ssh=False, origin=None):
    client = Local(ssh, origin)
    failures = []
    print(f"PulseDroid wallet reads on {client.host}:8545 "
          f"({'extension origin' if origin else 'no Origin header'})", flush=True)

    def run(label, action):
        start = time.monotonic()
        try:
            value = action()
        except Problem as ex:
            kind, detail = ex.kind, str(ex)
        except (OSError, http.client.HTTPException):
            kind, detail = "UNAVAILABLE", "local connection failed or timed out"
        else:
            elapsed = time.monotonic() - start
            print(f"PASS         {label}  {elapsed:.2f}s", flush=True)
            return value
        failures.append(kind)
        print(f"{kind:12} {label}  {detail}", flush=True)
        return None

    def identity():
        status = client.request("GET", "/api/status")
        require(type(status.get("chainId")) is int and status["chainId"] == 369 and
                status.get("source") == "p2p", "expected PulseChain mainnet 369 in p2p mode")
        return status

    def readiness():
        ready = client.request("GET", "/ready")
        probe = status.get("stateProbe")
        if not (status.get("ready") is True and ready.get("ready") is True and
                isinstance(probe, dict) and probe.get("ok") is True):
            raise Problem("UNAVAILABLE", "waiting for a successful state read and node readiness")
        return True

    def chain():
        require(quantity(client.rpc("eth_chainId")) == 369, "wrong chain ID")
        return True

    def head():
        block = client.rpc("eth_blockNumber")
        require(quantity(block) > 0, "missing current block")
        return block

    def fees():
        result = client.rpc("eth_feeHistory", "0x1", "latest", [])
        require(isinstance(result, dict))
        quantity(result.get("oldestBlock"))
        base, ratios = result.get("baseFeePerGas"), result.get("gasUsedRatio")
        require(isinstance(base, list) and len(base) == 2 and
                isinstance(ratios, list) and len(ratios) == 1 and
                type(ratios[0]) in (int, float) and 0 <= ratios[0] <= 1, "invalid fee history")
        for fee in base:
            quantity(fee)

    def code():
        result = client.rpc("eth_getCode", WPLS, block)
        require(isinstance(result, str) and re.fullmatch(r"0x(?:[0-9a-fA-F]{2})+", result),
                "expected deployed WPLS bytecode")

    def word(address, selector):
        result = client.rpc("eth_call", {"to": address, "data": selector}, block)
        require(isinstance(result, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", result),
                "expected one 32-byte ABI word")
        return int(result, 16)

    def decimals(address, expected):
        require(word(address, DECIMALS) == expected,
                f"expected ABI-encoded decimals {expected}")

    def hex_day():
        # A day count since HEX launched must be positive and smaller than
        # the number of days since the Unix epoch. No exact local clock needed.
        require(0 < word(HEX, CURRENT_DAY) < time.time() // 86400, "unexpected HEX day")

    def router_factory():
        # Compare the entire word, including the zero padding of the address.
        require(word(PULSEX_V2_ROUTER, FACTORY) == int(PULSEX_V2_FACTORY, 16),
                "unexpected PulseX V2 factory")

    def estimate():
        gas = client.rpc("eth_estimateGas", {"to": WPLS, "data": DECIMALS}, block)
        require(quantity(gas) >= 21000, "invalid gas estimate")

    status = run("PulseChain 369 / p2p", identity)
    if status is None:
        print("SKIPPED      RPC checks require a local PulseChain p2p node")
        return False
    ready = run("Ready with a verified state read", readiness)
    if origin and not run("Extension CORS preflight", lambda: client.request("OPTIONS", "/")):
        print("SKIPPED      Extension POST checks require a successful preflight")
        return False
    if not run("eth_chainId = 369", chain):
        print("SKIPPED      Chain identity was not confirmed")
        return False
    run("net_version = 369", lambda: require(client.rpc("net_version") == "369", "unexpected network"))
    block = run("eth_blockNumber", head)
    run("eth_gasPrice", lambda: require(quantity(client.rpc("eth_gasPrice")) > 0))
    run("eth_maxPriorityFeePerGas", lambda: quantity(client.rpc("eth_maxPriorityFeePerGas")))
    run("eth_feeHistory", fees)
    if not ready or not block:
        print("SKIPPED      State reads require a ready node and a current block")
        return False
    print(f"Using block {quantity(block)} for account and contract reads", flush=True)
    run("eth_getBalance on WPLS", lambda: quantity(client.rpc("eth_getBalance", WPLS, block)))
    run("eth_getTransactionCount on WPLS", lambda: quantity(client.rpc("eth_getTransactionCount", WPLS, block)))
    run("eth_getCode on WPLS", code)
    for symbol, address, expected in TOKENS:
        run(f"eth_call {symbol}.decimals() = {expected}", lambda: decimals(address, expected))
    run("eth_call HEX.currentDay()", hex_day)
    run("eth_call PulseX V2 router.factory()", router_factory)
    run("eth_estimateGas for WPLS.decimals()", estimate)
    print("Signing, transaction broadcast and swaps were not tested.")
    if failures:
        print(f"{len(failures)} checks did not pass.")
    return not failures


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh", action="store_true", help="use the forwarded local port 127.0.0.1:8545")
    parser.add_argument("--origin", type=extension, help="exact extension origin configured in PD_WALLET_ORIGINS")
    args = parser.parse_args(argv)
    try:
        return 0 if check(args.ssh, args.origin) else 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
