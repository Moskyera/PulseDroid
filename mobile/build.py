#!/usr/bin/env python3
"""Rebuild PulseDroid-ARM64.zip on Windows, Linux or macOS with Go and Python."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

import fetch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GO = ROOT / "pulselite"
VERSION = "0.9.12-pd.5"

# Re-audit these files when refreshing the Go-Pulse vendor tree. Both are
# byte-for-byte copies of the corresponding go-ethereum v1.16.9 sources.
GETH_SECURITY = {
    "crypto/ecies/ecies.go": "d3c298e599f0fbe463783fc27d262414b063528a696aa5ccb6bb79cbd3be7a66",
    "crypto/secp256k1/curve.go": "6e65c7cc2d2ae1ca809bb449904390b17b4558fa753c88c3b4fc1897b5aeba48",
}


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(data)
    return digest.hexdigest()


def source_notices(dest):
    for path in sorted((GO / "vendor").rglob("*")):
        if path.is_file() and path.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "COPYRIGHT", "PATENTS", "AUTHORS")):
            out = dest / "licenses" / path.relative_to(GO)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, out)
    goroot = subprocess.check_output(["go", "env", "GOROOT"], text=True).strip()
    shutil.copyfile(Path(goroot) / "LICENSE", dest / "licenses" / "go-LICENSE")


def check_execution_sources(env):
    base = GO / "vendor/github.com/ethereum/go-ethereum"
    for path, digest in GETH_SECURITY.items():
        if checksum(base / path) != digest:
            raise RuntimeError(f"Unreviewed security dependency: {path}")
    # CVE-2026-22868 affected the full node's transaction fetcher. PulseDroid
    # ignores transaction gossip. Block any change to this assumption.
    deps = subprocess.check_output(["go", "list", "-deps", "./cmd/pulselite"],
                                   cwd=GO, env=env, text=True).splitlines()
    if "github.com/ethereum/go-ethereum/eth/fetcher" in deps:
        raise RuntimeError("Review transaction fetcher security before building")
    if "github.com/ethereum/go-ethereum/crypto/ecies" not in deps:
        raise RuntimeError("Unexpected P2P dependency graph")


def build(dest, cache, offline):
    env = {**os.environ, "GOFLAGS": "-mod=vendor", "GOTOOLCHAIN": "local", "GOPROXY": "off",
           "GOOS": "linux", "GOARCH": "arm64", "CGO_ENABLED": "0", "GOWORK": "off"}
    check_execution_sources(env)
    fetch.stage(dest, cache, offline)
    subprocess.run(["go", "build", "-buildvcs=false", "-trimpath", "-ldflags",
                    "-s -w -X main.mobileBuild=1 -X github.com/pulsechainlite/pulselite/internal/engineapi.Version=" + VERSION,
                    "-o", str(dest / "pulselite"), "./cmd/pulselite"], cwd=GO, check=True, env=env)
    source_notices(dest)
    shutil.copyfile(ROOT / "LICENSE.txt", dest / "LICENSE.txt")
    for name in ("NOTICE.txt", "main.py", "continuity.py", "probe.py", "wallet_check.py", "soak.py", "requirements.txt", "START.html"):
        shutil.copyfile(HERE / name, dest / name)
    sums = "".join(f"{checksum(f)}  {f.relative_to(dest).as_posix()}\n"
                   for f in sorted(dest.rglob("*")) if f.is_file())
    (dest / "SHA256SUMS").write_bytes(sums.encode())


def pack(dest, output):
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(dest.rglob("*")):
            if f.is_file():
                info = zipfile.ZipInfo(f.relative_to(dest).as_posix(), (2026, 12, 26, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (0o100755 if f.name in ("pulselite", "lighthouse", "ld-linux-aarch64.so.1") else 0o100644) << 16
                with zf.open(info, "w") as out, f.open("rb") as inp:
                    shutil.copyfileobj(inp, out, length=1024 * 1024)
    print(checksum(output), output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", type=Path)
    cli.add_argument("--offline", action="store_true")
    cli.add_argument("--out", type=Path, default=Path("PulseDroid-ARM64.zip"))
    args = cli.parse_args()
    if args.offline and not args.cache:
        cli.error("--offline requires --cache")
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "app"
        build(stage, args.cache or Path(tmp) / "cache", args.offline)
        pack(stage, args.out)
