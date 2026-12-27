#!/usr/bin/env python3
"""Recreate the Linux/arm64 consensus runtime in a staging directory.

Usage: python3 fetch.py DEST [--cache DIR] [--offline]
Needs only the Python 3 standard library. No downloaded program is executed.
"""
import argparse
import hashlib
import io
from pathlib import Path
import shutil
import tarfile
import tempfile
import urllib.error
import urllib.request

PROJECT = "https://gitlab.com/pulsechaincom/lighthouse-pulse"
COMMIT = "e671e9dbf55f132e3189f618d2779a133f583086"
LICENSE = "https://gitlab.com/api/v4/projects/44478503/repository/files/LICENSE/raw?ref=" + COMMIT
TAR = PROJECT + "/-/jobs/13717573284/artifacts/raw/bin/lighthouse-v2.5.1-aarch64-unknown-linux-gnu-portable.tar.gz"
ELF = "ed8d91031faedb184424699fc8a69afedb3ff05a6ab11b40a72e130f127f0ca9"
DEB = "https://deb.debian.org/debian/"
GCC = DEB + "pool/main/g/gcc-12/"
GLIBC = "https://deb.debian.org/debian-security/pool/updates/main/g/glibc/"
BASE = DEB + "pool/main/b/base-files/"
FILES = {
    "lighthouse.tar.gz": (TAR, "22ebf9d90a7bee06aac4d0ee84dfb8ec5ee74ab4e5cf8c25a3155ef558251e94"),
    "lighthouse.LICENSE": (LICENSE, "91d7b651aa6c6ffe6c36445f2652b49ff86134f6dc558a8bf35a8d407dfe2578"),
    "libc6.deb": (GLIBC + "libc6_2.36-9+deb12u15_arm64.deb", "dff0a62dbb82a2ddb37dfd8e5726e283aa69c8fae4863effb06256a3989d154d"),
    "libstdc6.deb": (GCC + "libstdc++6_12.2.0-14+deb12u1_arm64.deb", "26e138c677a985775331373828a6c286c551ff397cb735d00e2383cb273d1cb2"),
    "libgcc.deb": (GCC + "libgcc-s1_12.2.0-14+deb12u1_arm64.deb", "576926b283613db80168ddf76380a3bd877602778cf0d226caa7bfbfa71eacf3"),
    "gcc-base.deb": (GCC + "gcc-12-base_12.2.0-14+deb12u1_arm64.deb", "674cf6cba6d432bd200c45fe866c1652c7a53523cc2e7a613e05bc4abf7b5440"),
    "base-files.deb": (BASE + "base-files_12.4+deb12u15_arm64.deb", "b1272fbdc197f7d5bd22c05b741a03840f8bec66ca68c8d797f567ff2c99d42d"),
}
SOURCES = {
    GLIBC + "glibc_2.36-9+deb12u15.dsc": "9990603d1c3cb9c732d6a78d47f01311cf6b874db1bb859f74744ab8033a6500",
    GLIBC + "glibc_2.36.orig.tar.xz": "a543c02070d46ccaf866957efd13f10c924daa74c86a90a0254db09a92a708ee",
    GLIBC + "glibc_2.36-9+deb12u15.debian.tar.xz": "d1c14cfb165f1c81f5adf11a8bc49f51362ca476ff411f7569401c57e0677ed1",
    GCC + "gcc-12_12.2.0-14+deb12u1.dsc": "3aed0b189189c744dc9f4b74798a51d3e512ea85e492568db788a927c88e20ba",
    GCC + "gcc-12_12.2.0.orig.tar.gz": "b8298be16aeeb96a889c6afed0a8e2241b47452e89cc81fe65ea849d5c740fcb",
    GCC + "gcc-12_12.2.0-14+deb12u1.debian.tar.xz": "59f7f7763a0c355e3f27ff9e7ac80d06382b29939361a87e7b139226bfe7402e",
    BASE + "base-files_12.4+deb12u15.dsc": "e531274d0c3916dacfe55bbd27148d775b004e1836bc2fbb01549f142d524e8c",
    BASE + "base-files_12.4+deb12u15.tar.xz": "9fb369194365fe9da74621da247ea70884fc3d1d9c063db310764ef0e43c02c5",
}
GLIBC_LIBS = ("ld-linux-aarch64.so.1", "libc.so.6", "libm.so.6", "libdl.so.2", "libpthread.so.0")
LICENSES = ("GPL-2", "GPL-3", "LGPL-2", "LGPL-2.1", "LGPL-3")
MEMBERS = {
    "libc6.deb": {
        **{"./lib/aarch64-linux-gnu/" + s: "lib/" + s for s in GLIBC_LIBS},
        "./usr/share/doc/libc6/copyright": "licenses/glibc-copyright",
    },
    "libstdc6.deb": {"./usr/lib/aarch64-linux-gnu/libstdc++.so.6.0.30": "lib/libstdc++.so.6"},
    "libgcc.deb": {"./lib/aarch64-linux-gnu/libgcc_s.so.1": "lib/libgcc_s.so.1"},
    "gcc-base.deb": {"./usr/share/doc/gcc-12-base/copyright": "licenses/gcc-12-copyright"},
    "base-files.deb": {"./usr/share/common-licenses/" + s: "licenses/" + s for s in LICENSES},
}


def verify(path, expected):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"SHA256 mismatch for {path.name}")


def obtain(name, cache, offline):
    url, expected = FILES[name]
    path = cache / name
    if not path.is_file() and not offline:
        target = path.with_suffix(path.suffix + ".part")
        try:
            response = urllib.request.urlopen(url, timeout=100)
        except urllib.error.HTTPError as error:
            if error.code not in (404, 410) or not name.endswith(".deb"):
                raise
            archive, tail = url.split("deb.debian.org/")[1].split("/", 1)
            mirror = f"https://snapshot.debian.org/archive/{archive}/20261226T180000Z/{tail}"
            response = urllib.request.urlopen(mirror, timeout=100)
        with response, target.open("wb") as fd:
            shutil.copyfileobj(response, fd)
        verify(target, expected)
        target.replace(path)
    verify(path, expected)
    return path


def deb_payload(path):
    # Read the ar container without installing a package or unpacking its scripts.
    with path.open("rb") as f:
        if f.read(8) != b"!<arch>\n":
            raise ValueError("Invalid Debian archive")
        for header in iter(lambda: f.read(60), b""):
            if header[58:60] != b"`\n":
                raise ValueError("Invalid ar header")
            size = int(header[48:58])
            if header[:16].strip().rstrip(b"/") == b"data.tar.xz":
                return io.BytesIO(f.read(size))
            f.seek(size + size % 2, 1)
    raise ValueError(f"Missing payload in {path.name}")


def copy_member(archive, src, dest):
    member = archive.getmember(src)
    if not member.isfile():
        raise ValueError(f"Not a regular file: {src}")
    with archive.extractfile(member) as f, dest.open("wb") as out:
        shutil.copyfileobj(f, out)
    dest.chmod(0o755 if dest.name in ("lighthouse", "ld-linux-aarch64.so.1") else 0o644)


def stage(dest, cache, offline):
    cache.mkdir(parents=True, exist_ok=True)
    files = {name: obtain(name, cache, offline) for name in FILES}
    lic = dest / "licenses"
    lic.mkdir(parents=True, exist_ok=True)
    (dest / "lib").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(files["lighthouse.LICENSE"], lic / "lighthouse-pulse-LICENSE")
    with tarfile.open(files["lighthouse.tar.gz"], "r:gz") as archive:
        copy_member(archive, "lighthouse", dest / "lighthouse")
    verify(dest / "lighthouse", ELF)
    for package, mapping in MEMBERS.items():
        with tarfile.open(fileobj=deb_payload(files[package]), mode="r:xz") as archive:
            for name, output in mapping.items():
                copy_member(archive, name, dest / output)
    text = [
        "Linux ARM64 consensus runtime",
        "",
        "Unmodified portable Lighthouse-Pulse v2.5.1 executable, Apache-2.0.",
        PROJECT + "/-/releases/v2.5.1",
        PROJECT + "/-/tree/" + COMMIT,
        ELF + "  lighthouse",
        "The hashes for the GitLab files were recorded from the downloaded release.",
        "No publisher signature for the executable was supplied with the release.",
        "",
        "The unmodified Debian runtime libraries are dynamically linked and replaceable.",
        "glibc supplies ld-linux-aarch64.so.1, libc, libpthread, libm and libdl.",
        "gcc-12 supplies libstdc++ and libgcc_s, with the GCC Runtime Library Exception.",
        "See glibc-copyright, gcc-12-copyright and the accompanying license texts.",
        "Debian package and source hashes came from the signed Debian 12 bookworm",
        "and bookworm-security metadata retrieved 2026-12-26.",
        "",
        "Runtime downloads (SHA-256)",
        *(digest + "  " + url for url, digest in FILES.values()),
        "",
        "Corresponding Debian source downloads (SHA-256)",
        *(digest + "  " + url for url, digest in SOURCES.items()),
        "",
        "Historical copies",
        "https://snapshot.debian.org/package/glibc/2.36-9%2Bdeb12u15/",
        "https://snapshot.debian.org/package/gcc-12/12.2.0-14%2Bdeb12u1/",
        "https://snapshot.debian.org/package/base-files/12.4%2Bdeb12u15/",
        "",
    ]
    (lic / "CONSENSUS-SOURCES.txt").write_bytes("\n".join(text).encode())
    print(f"Verified Lighthouse-Pulse v2.5.1 and staged its Linux ARM64 runtime in {dest}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dest", type=Path)
    cli.add_argument("--cache", type=Path, help="directory for verified input archives")
    cli.add_argument("--offline", action="store_true", help="use only previously cached files")
    args = cli.parse_args()
    if args.offline and not args.cache:
        cli.error("--offline requires --cache")
    if args.cache:
        stage(args.dest, args.cache, args.offline)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            stage(args.dest, Path(tmp), False)
