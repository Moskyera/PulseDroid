"""Loopback-only checks for the Homedroid Open shortcut."""
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import socket
from threading import Thread
import unittest
from unittest.mock import patch

import homedroid_open as shortcut


class FakeDashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append((self.path, self.headers))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(self.server.page)

    def log_message(self, *args):
        pass


class ShortcutTests(unittest.TestCase):
    def setUp(self):
        self.backend = HTTPServer((shortcut.RPC_IP, 0), FakeDashboard)
        self.addCleanup(self.backend.server_close)
        self.backend.page = (Path(__file__).resolve().parents[1] /
                             "pulselite/internal/status/dashboard.html").read_bytes()[:256]
        self.backend.requests = []
        self.port = self.backend.server_port
        self.messages = []
        p = patch.object(shortcut, "PORT", self.port)
        p.start()
        self.addCleanup(p.stop)

    def launch_backend(self):
        worker = Thread(target=self.backend.serve_forever, kwargs={"poll_interval": .025}, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.backend.shutdown)

    def request(self, method="GET", path="/", headers=None):
        client = http.client.HTTPConnection(shortcut.OPEN_IP, self.port, timeout=4)
        try:
            client.request(method, path, headers=headers or {})
            with client.getresponse() as r:
                return r.status, r.headers, r.read()
        finally:
            client.close()

    def test_start_then_redirect_without_forwarding(self):
        self.launch_backend()
        with shortcut.open_button(self.messages.append) as verified:
            status, headers, body = self.request(headers={"Accept-Language": "el-GR,en;q=0.9"})
            self.assertEqual(status, 200)
            self.assertIn(b'lang="el"', body)
            self.assertIn(b'http-equiv="refresh"', body)
            self.assertEqual(self.backend.requests, [])
            verified.set()
            status, headers, body = self.request(headers={"Cookie": "example=local", "Authorization": "test"})
            self.assertEqual(status, 302)
            self.assertEqual(headers["Location"], "http://127.0.0.2:8545/dashboard")
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
            self.assertIsNone(headers.get("Access-Control-Allow-Origin"))
            self.assertEqual(body, b"")
            self.assertEqual(len(self.backend.requests), 1)
            path, backend_headers = self.backend.requests[0]
            self.assertEqual(path, "/dashboard")
            self.assertNotIn("Cookie", backend_headers)
            self.assertNotIn("Authorization", backend_headers)
            self.assertEqual(self.request("HEAD")[0], 302)
        self.assertFalse(self.messages)
        with self.assertRaises(OSError):
            self.request()

    def test_wrong_service_is_not_redirected(self):
        self.backend.page = b"<html>Unrelated service</html>"
        self.launch_backend()
        with shortcut.open_button(self.messages.append) as verified:
            verified.set()
            status, headers, body = self.request()
            self.assertEqual(status, 200)
            self.assertNotIn("Location", headers)
            self.assertIn(b"Starting PulseDroid", body)

    def test_wait_while_node_not_listening(self):
        self.backend.server_close()
        with shortcut.open_button(self.messages.append) as verified:
            verified.set()
            status, headers, body = self.request("HEAD")
            self.assertEqual(status, 200)
            self.assertNotIn("Location", headers)
            self.assertEqual(body, b"")

    def test_reject_other_hosts_routes_and_rpc(self):
        with shortcut.open_button(self.messages.append) as verified:
            verified.set()
            for method in ("POST", "OPTIONS"):
                self.assertEqual(self.request(method)[0], 405)
            for path in ("/api/status", "/ready", "/?next=https://example.com", "/dashboard"):
                self.assertEqual(self.request(path=path)[0], 404)
            self.assertEqual(self.request(headers={"Host": "example.com"})[0], 403)
            self.assertEqual(self.request(headers={"Host": "localhost:8545"})[0], 403)
        self.assertEqual(self.backend.requests, [])

    def test_conflict_does_not_block_supervisor(self):
        with socket.socket() as other:
            other.bind((shortcut.OPEN_IP, self.port))
            other.listen()
            with shortcut.open_button(self.messages.append) as verified:
                verified.set()
        self.assertIn(shortcut.DASHBOARD, self.messages[0])

    def test_four_languages_and_fallback(self):
        for lang in ("el", "en", "de", "fr"):
            self.assertIn(f'lang="{lang}"'.encode(), shortcut.starting_page(lang))
        self.assertIn(b'lang="en"', shortcut.starting_page("xx"))
