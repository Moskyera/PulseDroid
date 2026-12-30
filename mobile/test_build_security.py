"""Offline release checks. No compiler, peer sockets or private data required."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build


ECIES = "github.com/ethereum/go-ethereum/crypto/ecies"
FETCHER = "github.com/ethereum/go-ethereum/eth/fetcher"


class ReleaseSecurity(unittest.TestCase):
    def test_pinned_sources(self):
        with patch.object(build.subprocess, "check_output", return_value=ECIES + "\n"):
            build.check_execution_sources({})

    def test_rejects_transaction_fetcher(self):
        with patch.object(build.subprocess, "check_output", return_value=ECIES + "\n" + FETCHER + "\n"):
            with self.assertRaisesRegex(RuntimeError, "transaction fetcher"):
                build.check_execution_sources({})

    def test_rejects_changed_sources_before_compiling(self):
        with tempfile.TemporaryDirectory() as testdir:
            vendor = Path(testdir) / "vendor/github.com/ethereum/go-ethereum"
            for name in build.GETH_SECURITY:
                file = vendor / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"unreviewed")
            with patch.object(build, "GO", Path(testdir)), patch.object(build.subprocess, "check_output") as run:
                with self.assertRaisesRegex(RuntimeError, "Unreviewed security dependency"):
                    build.check_execution_sources({})
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
