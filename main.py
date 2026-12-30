#!/usr/bin/env python3
"""Homedroid From Git entry point. Install one pinned release and run its supervisor."""
import fcntl
import hashlib
import http.client
import os
from pathlib import Path
import platform
import runpy
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
import zipfile

from homedroid_open import open_button

VERSION = "v0.3.3-beta"
URL = f"https://github.com/Moskyera/PulseDroid/releases/download/{VERSION}/PulseDroid-ARM64.zip"
SIZE = 87255872
SHA256 = "59a8c247e02390563a651ae7640b5e92225fee581305f9257a81a7e6751d2f70"
MANIFEST = "2a29ec52d1955bc40d612e97b140d7664a259b2390abb3b389f9e40b085e784c"
CHUNK = 1024 * 1024
MAX_EXPANDED = 512 * CHUNK


def log(message):
    print(f"[PulseDroid {VERSION}] {message}", flush=True)


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if dest.scheme != "https" or dest.netloc not in {
            "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"
        }:
            raise RuntimeError("Unexpected release download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(path):
    client = urllib.request.build_opener(GitHubRedirect())
    for attempt in range(3):
        try:
            log(f"Downloading ARM64 package from GitHub ({SIZE // CHUNK} MiB)")
            digest = hashlib.sha256()
            count = 0
            with client.open(URL, timeout=60) as response, path.open("wb") as out:
                while data := response.read(CHUNK):
                    count += len(data)
                    if count > SIZE:
                        raise RuntimeError("Release exceeds expected size")
                    digest.update(data)
                    out.write(data)
            if count != SIZE:
                raise EOFError("Incomplete download")
            if digest.hexdigest() != SHA256:
                raise RuntimeError("Release checksum mismatch. Stopping before extraction.")
            return
        except (urllib.error.URLError, TimeoutError, ConnectionError, EOFError, http.client.HTTPException):
            if attempt == 2:
                raise RuntimeError("Download failed. Check Wi-Fi, GitHub access and CA certificates.") from None
            log("Download interrupted. Retrying.")
            time.sleep(3 * (attempt + 1))


def unpack(path, root):
    with zipfile.ZipFile(path) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_EXPANDED:
            raise RuntimeError("Package exceeds storage budget")
        for item in archive.infolist():
            name = item.filename
            if (not stat.S_ISREG(item.external_attr >> 16) or "\\" in name
                    or any(p in {"", ".", ".."} for p in name.split("/"))):
                raise RuntimeError("Invalid archive entry")
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst, CHUNK)


def verify(root):
    # Check before importing *any* downloaded Python. Reject injected modules too.
    if root.is_symlink() or not root.is_dir():
        raise RuntimeError("Invalid package directory")
    files = set()
    for path in root.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise RuntimeError("Unexpected link or special file in package")
        if path.is_file():
            files.add(path.relative_to(root).as_posix())
    manifest = root / "SHA256SUMS"
    if "SHA256SUMS" not in files or manifest.stat().st_size > CHUNK:
        raise RuntimeError("Missing or invalid package manifest")
    data = manifest.read_bytes()
    if hashlib.sha256(data).hexdigest() != MANIFEST:
        raise RuntimeError("Package manifest checksum mismatch")
    expected = {name: digest for digest, name in
                (line.split("  ", 1) for line in data.decode().splitlines())}
    if files != set(expected) | {"SHA256SUMS"} or "main.py" not in expected:
        raise RuntimeError("Unexpected package contents")
    for name, checksum in expected.items():
        digest = hashlib.sha256()
        with (root / name).open("rb") as stream:
            while block := stream.read(CHUNK):
                digest.update(block)
        if digest.hexdigest() != checksum:
            raise RuntimeError(f"Package checksum mismatch for {name}")


def install(base):
    if base.is_symlink():
        raise RuntimeError("Invalid runtime location")
    base.mkdir(mode=0o700, exist_ok=True)
    target = base / f"{VERSION}-{SHA256[:12]}"
    # Keep code outside the checkout that Homedroid cleans on redeploy.
    with os.fdopen(os.open(base / "install.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if target.is_symlink():
            raise RuntimeError("Invalid runtime link")
        if target.exists():
            log("Checking cached ARM64 package")
            try:
                verify(target)
                return target
            except RuntimeError as err:
                log(f"{err}. Replacing damaged cache with a verified release.")
        if shutil.disk_usage(base).free < 1024 * CHUNK:
            raise RuntimeError("Free at least 1 GiB before installing")
        with tempfile.TemporaryDirectory(dir=base, prefix=".stage-") as temp:
            path = Path(temp) / "download.zip"
            stage = Path(temp) / "package"
            stage.mkdir()
            fetch(path)
            log("Checking release files")
            unpack(path, stage)
            verify(stage)
            if target.exists():
                target.rename(Path(temp) / "damaged")
            stage.rename(target)
    return target


def main(args):
    os.umask(0o077)
    if args not in ([], ["--prepare-only"], ["--check"]):
        raise SystemExit("Usage: python3 main.py [--prepare-only | --check]")
    if args != ["--prepare-only"]:
        if platform.machine().lower() not in ("aarch64", "arm64") or sys.maxsize < 2**32:
            raise RuntimeError("Requires 64-bit ARM Linux inside Homedroid on ARM64 Android")
        if os.environ.get("PORT", "8545") != "8545":
            raise RuntimeError("Set the Homedroid deployment port to 8545")
    base = Path.home() / ".pulsedroid-runtime"
    if args:
        target = install(base)
        log("Verified ARM64 package")
        if args == ["--check"]:
            os.chdir(target)
            os.execv(sys.executable, [sys.executable, "-E", "-s", "-B", str(target / "main.py"), *args])
        return
    with open_button(log) as verified:
        target = install(base)
        log("Verified ARM64 package")
        # Retain the Open listener and run the verified supervisor on the main
        # thread so it owns the same PID and receives Homedroid's stop signals.
        os.chdir(target)
        sys.path.insert(0, str(target))
        try:
            verified.set()
            runpy.run_path(str(target / "main.py"), run_name="__main__")
        finally:
            sys.path.remove(str(target))


if __name__ == "__main__":
    try:
        # Start with the same Python isolation flags as the packaged supervisor.
        if len(sys.argv) == 1 and not (sys.flags.ignore_environment and sys.flags.no_user_site
                                      and sys.flags.dont_write_bytecode):
            os.execv(sys.executable, [sys.executable, "-E", "-s", "-B", str(Path(__file__).resolve())])
        main(sys.argv[1:])
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        sys.exit(f"[PulseDroid] {exc}")
