"""Offline tests for the From Git bootstrapper. Run from the repository root on Linux."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import main


def package(files):
    out = BytesIO()
    manifest = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                       for name, data in files.items()).encode()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in {**files, "SHA256SUMS": manifest}.items():
            entry = zipfile.ZipInfo(name)
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    return out.getvalue(), sha256(manifest).hexdigest()


class InstallTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name) / "runtime"
        self.data, manifest = package({"main.py": b"pass", "lib/test": b"ok"})
        self.start(patch.multiple(main, SIZE=len(self.data), SHA256=sha256(self.data).hexdigest(),
                                  MANIFEST=manifest))
        self.client = self.start(patch("urllib.request.build_opener")).return_value
        self.client.open.side_effect = lambda *a, **k: BytesIO(self.data)
        self.start(patch("time.sleep"))
        self.start(patch.object(main, "log"))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_second_start_offline(self):
        root = main.install(self.base)
        self.assertEqual(root, main.install(self.base))
        self.client.open.assert_called_once_with(main.URL, timeout=60)
        self.assertEqual((root / "main.py").read_bytes(), b"pass")

    def test_repair_cache_before_start(self):
        root = main.install(self.base)
        for file in ("main.py", "SHA256SUMS", "extra.py", "lib/test"):
            (root / file).write_bytes(b"corrupted")
            main.install(self.base)
            main.verify(root)
        self.assertEqual(self.client.open.call_count, 5)

    def test_failed_repair_does_not_run(self):
        root = main.install(self.base)
        (root / "main.py").write_bytes(b"corrupted")
        self.data = b"x" * len(self.data)
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            main.install(self.base)
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            main.verify(root)

    def test_reject_modified_download_without_extracting(self):
        self.data = b"x" * len(self.data)
        with patch.object(main, "unpack") as extract, self.assertRaisesRegex(RuntimeError, "checksum"):
            main.install(self.base)
        extract.assert_not_called()
        self.assertEqual([p.name for p in self.base.iterdir()], ["install.lock"])

    def test_refuse_oversize(self):
        self.data += b"x"
        with self.assertRaisesRegex(RuntimeError, "size"):
            main.install(self.base)

    def test_retry_then_recover(self):
        self.client.open.side_effect = [TimeoutError(), BytesIO(b"short"), BytesIO(self.data)]
        main.install(self.base)
        self.assertEqual(self.client.open.call_count, 3)

    def test_no_partial_install(self):
        self.data = b""
        with self.assertRaisesRegex(RuntimeError, "Download failed"):
            main.install(self.base)
        self.assertEqual([p.name for p in self.base.iterdir()], ["install.lock"])

    def test_check_pinned_manifest(self):
        with patch.object(main, "MANIFEST", "0" * 64), self.assertRaisesRegex(RuntimeError, "manifest"):
            main.install(self.base)

    def test_reject_unsafe_paths(self):
        for name in ("../escape", "/abs", "lib/../../escape", "lib\\escape", "./file"):
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, "entry"):
                main.unpack(BytesIO(package({name: b"bad"})[0]), self.base)

    def test_symlink_never_followed(self):
        root = main.install(self.base)
        original = self.base / "original"
        original.write_bytes(b"pass")
        (root / "main.py").unlink()
        (root / "main.py").symlink_to(original)
        with self.assertRaisesRegex(RuntimeError, "link"):
            main.verify(root)
        main.install(self.base)
        self.assertFalse((root / "main.py").is_symlink())
        self.assertEqual(original.read_bytes(), b"pass")

    def test_reject_unexpected_redirects(self):
        for url in ("http://github.com/x", "https://github.com.example.com/x", "file:///local"):
            with self.assertRaisesRegex(RuntimeError, "redirect"):
                main.GitHubRedirect().redirect_request(None, None, 302, "", {}, url)

    def test_validate_platform_and_port_before_install(self):
        old = os.umask(0o077)
        self.addCleanup(os.umask, old)
        with patch.object(main, "install") as install:
            with patch("platform.machine", return_value="x86_64"), self.assertRaisesRegex(RuntimeError, "ARM"):
                main.main([])
            with patch("platform.machine", return_value="aarch64"), patch.dict(os.environ, PORT="8000"):
                with self.assertRaisesRegex(RuntimeError, "8545"):
                    main.main([])
            install.assert_not_called()

    def test_run_verified_supervisor(self):
        old = os.umask(0o077)
        self.addCleanup(os.umask, old)
        with patch("platform.machine", return_value="aarch64"), patch.dict(os.environ, PORT="8545"), \
                patch.object(Path, "home", return_value=self.base.parent), patch("os.chdir") as cd, \
                patch.object(main, "open_button") as button, patch("runpy.run_path") as run:
            main.main([])
            script = cd.call_args.args[0] / "main.py"
            self.assertEqual(script.read_bytes(), b"pass")
            button.return_value.__enter__.return_value.set.assert_called_once()
            run.assert_called_once_with(str(script), run_name="__main__")
            self.assertNotIn(str(script.parent), main.sys.path)
