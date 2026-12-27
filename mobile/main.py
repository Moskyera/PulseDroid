#!/usr/bin/env python3
"""PulseDroid for Homedroid. Supervise a private execution/consensus pair.

The bounded checkpoint database and peer-recovery strategy adapt the
upstream deploy/consensus/lighthouse-run.sh (Dev Juyoung, Apache-2.0).
Only standard-library Python is needed. The nodes do all protocol work.
"""
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import continuity

ROOT = Path(__file__).resolve().parent
DATA = Path.home() / ".pulsedroid"
IP = "127.0.0.2"
STOP = threading.Event()
CHECKPOINT = "https://checkpoint.pulsechain.com"
# EL Go soft memory target, parallelism, CL peer target, CL DB budget in MiB
PROFILES = {"eco": ("512MiB", "2", 16, 1024), "home": ("896MiB", "4", 32, 1800)}
LIB = ROOT / "lib"
LOADER = LIB / "ld-linux-aarch64.so.1"
NODE = ROOT / "pulselite"
BEACON = ROOT / "lighthouse"


def log(*args):
    print("[PulseDroid]", *args, flush=True)


def options(env):
    profile = env.get("PD_PROFILE", "eco")
    tx = env.get("PD_BROADCAST", "0")
    if profile not in PROFILES or tx not in ("0", "1"):
        raise ValueError("Set PD_PROFILE=eco or home and PD_BROADCAST=0 or 1")
    if env.get("PORT", "8545") != "8545":
        raise ValueError("Set the Homedroid deployment port to 8545")
    return profile, tx


def verify():
    if platform.machine().lower() not in ("aarch64", "arm64") or sys.maxsize < 2**32:
        raise RuntimeError("Requires 64-bit ARM Linux inside Homedroid on ARM64 Android")
    for spec in (ROOT / "SHA256SUMS").read_text().splitlines():
        expected, file = spec.split("  ", 1)
        path = ROOT / file
        if not path.resolve().is_relative_to(ROOT) or path.is_symlink():
            raise RuntimeError("Unexpected package path")
        h = hashlib.sha256()
        with path.open("rb") as f:
            while buf := f.read(1024 * 1024):
                h.update(buf)
        if h.hexdigest() != expected:
            raise RuntimeError(f"Checksum mismatch: {file}. Re-upload a clean archive.")
    for path in (LOADER, NODE, BEACON):
        path.chmod(0o700)
    if not Path("/etc/ssl/certs/ca-certificates.crt").is_file():
        raise RuntimeError("Install ca-certificates in Homedroid Alpine before starting")


def runtime_env(profile, tx):
    mem, cpu, _, _ = PROFILES[profile]
    return {
        "HOME": str(Path.home()), "PATH": "/usr/local/bin:/usr/bin:/bin",
        "SSL_CERT_FILE": "/etc/ssl/certs/ca-certificates.crt", "LANG": "C",
        "GOMAXPROCS": cpu, "GOMEMLIMIT": mem, "RAYON_NUM_THREADS": cpu,
        "TOKIO_WORKER_THREADS": cpu, "PD_PROFILE": profile, "PD_BROADCAST": tx,
    }


def execution():
    return [str(NODE), "--mode=rpc", "--rpc.port=8545", "--log.level=warn",
            "--datadir=" + str(DATA / "execution"), "--authrpc.jwtsecret=" + str(DATA / "jwt.hex"),
            "--disk.watch=" + str(DATA / "consensus")]


def lighthouse():
    return [str(LOADER), "--library-path", str(LIB), str(BEACON)]


def usable_ipv4(value):
    ip = ipaddress.IPv4Address(value)
    return not (ip.is_loopback or ip.is_unspecified or ip.is_link_local
                or ip.is_multicast or ip.is_reserved or ip.packed[0] == 0)


def peer_ipv4():
    """Ask the kernel for the P2P source address without enumerating interfaces.

    UDP connect selects a route without sending a datagram. The destinations
    are two existing PulseChain bootnodes. No DNS or RPC query is involved.
    """
    for host in ("5.9.124.244", "148.251.54.222"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                route.connect((host, 30303))
                address = route.getsockname()[0]
            if usable_ipv4(address):
                return address
        except (OSError, ValueError):
            continue
    return None


def consensus(profile, fresh, peers, address):
    # A wildcard bind starts libp2p interface watchers that can fail with
    # "rtnetlink socket closed" on Android. Bind only the P2P transports here.
    if not address or not usable_ipv4(address):
        raise ValueError("A local IPv4 route is required for Lighthouse P2P")
    args = lighthouse() + [
        "bn", "--network=pulsechain", "--datadir=" + str(DATA / "consensus"),
        "--listen-address=" + address,
        f"--execution-endpoint=http://{IP}:8551", "--execution-jwt=" + str(DATA / "jwt.hex"),
        "--checkpoint-sync-url=" + CHECKPOINT, "--http", f"--http-address={IP}",
        "--http-port=3500", "--port=13000", "--disable-upnp", "--disable-deposit-contract-sync",
        f"--target-peers={PROFILES[profile][2]}", "--prune-payloads=true", "--logfile-max-number=0",
        "--suggested-fee-recipient=0x0000000000000000000000000000000000000000",
    ]
    # Only Lighthouse's disposable checkpoint DB in the dedicated app directory.
    if fresh:
        args.append("--purge-db")
    if peers:
        args += ["--disable-discovery", "--libp2p-addresses=" + ",".join(peers)]
    return args


def local_get(port, path):
    c = http.client.HTTPConnection(IP, port, timeout=3)
    try:
        c.request("GET", path)
        r = c.getresponse()
        if r.status == 200:
            return json.loads(r.read(512 * 1024))
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        c.close()
    return None


def rpc_failure():
    """Probe the private wallet endpoint without rendering the dashboard.

    Chain ID works even before Lighthouse is started. The independent
    /health probe checks chain access. Proof readiness remains separate.
    """
    c = http.client.HTTPConnection(IP, 8545, timeout=3)
    try:
        c.request("POST", "/", b'{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}',
                  {"Content-Type": "application/json"})
        response = c.getresponse()
        if response.status != 200:
            return f"RPC HTTP {response.status}"
        result = json.loads(response.read(4096))
        if not (isinstance(result, dict) and result.get("jsonrpc") == "2.0"
                and type(result.get("id")) is int and result["id"] == 1
                and result.get("result") == "0x171" and "error" not in result):
            return "unexpected chain ID response"
    except TimeoutError:
        return "RPC timeout"
    except ConnectionRefusedError:
        return "RPC connection refused"
    except (OSError, ValueError, http.client.HTTPException):
        return "RPC transport or response error"
    finally:
        c.close()
    return None


def execution_check(health, started=False):
    if not isinstance(health, dict) or health.get("mode") != "rpc":
        return "metrics health unavailable"
    if not (DATA / "jwt.hex").is_file():
        return "engine JWT unavailable"
    failure = rpc_failure()
    # A full set of client slots still gives us a live HTTP response. Require
    # an actual chain ID before the first launch of the consensus client.
    if started and failure == "RPC HTTP 429":
        return None
    return failure


def known_peers():
    # Lighthouse-Pulse 2.5.1 can stop on bad discovery records. Keep only
    # public outbound TCP peers to recover without repeating discovery.
    result = local_get(3500, "/eth/v1/node/peers?state=connected&direction=outbound")
    if not isinstance(result, dict) or not isinstance(result.get("data"), list):
        return []
    out = {}
    for p in result["data"]:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("peer_id", ""))
        addr = str(p.get("last_seen_p2p_address", "")).split("/p2p/")[0]
        m = re.fullmatch(r"/ip4/([0-9.]{7,15})/tcp/([0-9]{1,5})", addr)
        if not m or not re.fullmatch(r"[a-zA-Z0-9]{32,100}", pid):
            continue
        try:
            ip = ipaddress.IPv4Address(m[1])
        except ValueError:
            continue
        if ip.is_global and not ip.is_multicast and 0 < int(m[2]) < 65536:
            out[pid] = f"{addr}/p2p/{pid}"
    return list(out.values())[:48]


def terminate(p):
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


class Service:
    """Track one child independently. Readiness is distinct from liveness."""
    def __init__(self, name):
        self.name = name
        self.proc = None
        self.since = self.due = self.failures = self.misses = 0
        self.next_miss = 0
        self.started = False

    def launch(self, argv, env, now):
        self.proc = subprocess.Popen(argv, env=env)
        self.since, self.misses, self.started = now, 0, False

    def stopped(self, now, reason):
        terminate(self.proc)
        self.proc = None
        self.started = False
        self.failures = min(self.failures + 1, 8)
        delay = min(180, 2 ** self.failures)
        self.due = now + delay
        log(self.name, reason, "| next attempt in", delay, "s")

    def running(self, now):
        if self.proc is None:
            return False
        rc = self.proc.poll()
        if rc is None:
            return True
        if self.name == "pulselite" and rc == 2:
            raise RuntimeError("Execution stopped at its disk limit. Check storage before restarting.")
        self.stopped(now, f"exited ({rc})")
        return False

    def watch(self, alive, now, grace, reason=None):
        if alive:
            if self.misses:
                log(self.name, "health recovered after", self.misses, "failed checks")
            self.started = True
            self.misses = 0
            if now - self.since >= 300:
                self.failures = 0
        elif (self.started or now - self.since >= grace) and (not self.misses or now >= self.next_miss):
            # A starting execution process can make the supervisor poll every
            # two seconds. Never let this shorten either service's failure window.
            self.next_miss = now + 15
            self.misses += 1
            if reason:
                log(self.name, "health check", self.misses, "of 5 failed |", reason)
            if self.misses >= 5:
                self.stopped(now, "local API unresponsive for five consecutive checks")


def new_checkpoint(now):
    # Record only successful contact with an up-to-date consensus head.
    # After short stops Lighthouse reuses its own database and network identity.
    stamp = DATA / "recent-sync"
    return not stamp.is_file() or not 0 <= now - stamp.stat().st_mtime < 6 * 3600


def resumed(watch, el, cl):
    gap, sleep = watch.update(*continuity.clocks())
    if gap < 30 and sleep < 3:
        return False
    # Health samples before a pause may be stale. Give network interfaces
    # time to return. Recheck both APIs immediately without discarding peers.
    el.misses = cl.misses = 0
    log("Supervisor gap", round(gap, 1), "s | rechecking local services")
    return True


def supervisor(profile, tx):
    env = runtime_env(profile, tx)
    execution_env = dict(env)
    for key in ("PD_STATE_PEERS", "PD_WALLET_ORIGINS"):
        if os.environ.get(key):
            execution_env[key] = os.environ[key]
    budget = PROFILES[profile][3] << 20
    log("PulseChain 369 |", profile, "| broadcast", "ON" if tx == "1" else "OFF")
    log(f"On this phone open http://{IP}:8545/dashboard and wait for Ready")
    el, cl = Service("pulselite"), Service("Lighthouse")
    fresh, recovery, peers = new_checkpoint(time.time()), False, []
    bound, pending, route = None, None, None
    waiting_for_route = False
    next_check = next_save = next_peers = 0
    last_rotation = -1000
    watch = continuity.ResumeWatch()
    log("For screen-off operation check Homedroid > Settings > Phone & permissions > Background running > Allowed")
    try:
        while not STOP.is_set():
            now = time.monotonic()
            if resumed(watch, el, cl):
                next_check = next_peers = 0
            if not el.running(now) and now >= el.due:
                el.launch(execution(), execution_env, now)
                next_check = 0
            if cl.proc is not None and not cl.running(now):
                recovery = bool(peers) and not recovery
            if now >= next_check:
                next_check = now + 15
                route = peer_ipv4()
                # Require the same new route twice. A brief sleep or a lost
                # signal alone should never tear down a working consensus node.
                if cl.proc is not None and route and route != bound:
                    if pending == route:
                        log("IPv4 route changed. Restarting Lighthouse only.")
                        terminate(cl.proc)
                        cl.proc = None
                        cl.due, cl.failures = now, 0
                        recovery, pending = False, None
                    else:
                        pending = route
                else:
                    pending = None
                if shutil.disk_usage(DATA).free < (512 << 20):
                    raise RuntimeError("Less than 512 MiB free. Stopping to protect phone storage.")
                health = {}
                if el.proc is not None:
                    health = local_get(6060, "/health")
                    if not isinstance(health, dict):
                        health = {}
                    failure = execution_check(health, el.started)
                    el.watch(failure is None, now, 90, failure)
                    if not el.started and now - el.since < 90:
                        next_check = now + 2
                if cl.proc is not None:
                    beacon = local_get(3500, "/eth/v1/node/syncing") or {}
                    cl.watch(bool(beacon.get("data")), now, 300, "consensus API unavailable")
                    if cl.proc is None:
                        recovery = False
                        continue
                    # The execution monitor samples disk once per minute.
                    # Ignore its stale pre-rotation reading after a restart.
                    if health.get("watchedDisk", 0) > budget and now - last_rotation > 180:
                        log("Refreshing the beacon database after reaching its budget")
                        fresh, recovery, last_rotation = True, False, now
                        terminate(cl.proc)
                        cl.proc = None
                        continue
                    if beacon and now >= next_peers:
                        next_peers = now + 45
                        current = known_peers()
                        if current:
                            peers = current
                        if recovery and now - cl.since > 180 and len(current) < 3:
                            log("Returning to normal peer discovery")
                            recovery, peers = False, []
                            terminate(cl.proc)
                            cl.proc = None
                            continue
                    info = beacon.get("data") or {}
                    if now >= next_save and info.get("is_syncing") is False and str(info.get("sync_distance")) in ("0","1","2"):
                        (DATA / "recent-sync").touch(mode=0o600)
                        next_save = now + 180
            if el.started and cl.proc is None and now >= cl.due and not STOP.is_set():
                if route:
                    log("Starting Lighthouse", "(new checkpoint)" if fresh else "(resume)",
                        "| P2P bound to the active IPv4 route")
                    cl.launch(consensus(profile, fresh, peers if recovery else [], route), env, now)
                    bound, pending, waiting_for_route = route, None, False
                    if fresh:
                        last_rotation = now
                    fresh = False
                elif not waiting_for_route:
                    log("Waiting for an IPv4 network to start Lighthouse. Check Wi-Fi.")
                    waiting_for_route = True
            STOP.wait(2)
    finally:
        terminate(cl.proc)
        terminate(el.proc)
        log("Both processes stopped")


def main():
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: STOP.set())
    profile, tx = options(os.environ)
    verify()
    DATA.mkdir(mode=0o700, exist_ok=True)
    if DATA.is_symlink() or any((DATA / p).is_symlink() for p in ("consensus", "execution", "jwt.hex", "lock", "recent-sync")):
        raise RuntimeError("Symlinks not allowed in state paths")
    with (DATA / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        subprocess.run(lighthouse() + ["--version"], env=runtime_env(profile, tx), check=True, timeout=45)
        if sys.argv[1:] == ["--check"]:
            log("ARM64 files and runtime OK")
            return
        if shutil.disk_usage(DATA).free < (1 << 30):
            raise RuntimeError("Less than 1 GiB free. Free phone storage and restart.")
        for port in (8545, 8551, 6060, 3500):
            with socket.socket() as test:
                test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                test.bind((IP, port))
        supervisor(profile, tx)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as err:
        log("Stopped:", err)
        sys.exit(1)
