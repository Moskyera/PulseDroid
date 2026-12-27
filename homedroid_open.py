"""Local landing page for Homedroid's Open button. Never proxy an RPC request."""
from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Event, Thread

OPEN_IP = "127.0.0.1"
RPC_IP = "127.0.0.2"
PORT = 8545
DASHBOARD = f"http://{RPC_IP}:{PORT}/dashboard"

LABELS = {
    "en": ("Starting PulseDroid", "The dashboard will open automatically. If this takes several minutes, check the deployment logs in Homedroid.", "Open dashboard"),
    "el": ("Το PulseDroid ξεκινά", "Ο πίνακας θα ανοίξει αυτόματα. Αν περάσουν αρκετά λεπτά, έλεγξε τα Logs της εγκατάστασης στο Homedroid.", "Άνοιγμα πίνακα"),
    "fr": ("Démarrage de PulseDroid", "Le tableau de bord va s’ouvrir automatiquement. Si cela prend plusieurs minutes, consultez les journaux du déploiement dans Homedroid.", "Ouvrir le tableau de bord"),
    "de": ("PulseDroid startet", "Das Dashboard öffnet sich automatisch. Falls es mehrere Minuten dauert, prüfe die Protokolle der Bereitstellung in Homedroid.", "Dashboard öffnen"),
}


def dashboard_available():
    # Probe the page itself. Discovery and /ready can take much longer.
    conn = http.client.HTTPConnection(RPC_IP, PORT, timeout=1.5)
    try:
        conn.request("GET", "/dashboard")
        with conn.getresponse() as response:
            return (response.status == 200 and response.headers.get_content_type() == "text/html"
                    and b"Modified by PulseDroid" in response.read(256))
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        conn.close()


def starting_page(language):
    lang = language.lower()[:2]
    if lang not in LABELS:
        lang = "en"
    title, hint, link = LABELS[lang]
    return f"""<!doctype html><html lang="{lang}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="4"><title>{title}</title>
<style>body{{margin:12vh auto;padding:0 24px;max-width:29rem;background:#090e18;
color:#bbcae0;font:1rem/1.6 system-ui,sans-serif}}h1{{color:#f4f7ff;font-size:1.55rem}}
a{{color:#79dafa}}progress{{width:100%;accent-color:#75e4c4}}</style>
<h1>{title}</h1><progress aria-label="{title}"></progress><p>{hint}</p>
<a href="{DASHBOARD}">{link}</a></html>""".encode()


class OpenHandler(BaseHTTPRequestHandler):
    timeout = 2

    def log_message(self, *args):
        pass  # No browser URLs, headers or cookies in the deployment logs.

    def reply(self, status, body=b""):
        self.send_response_only(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        if status == 302:
            self.send_header("Location", DASHBOARD)
        elif status == 405:
            self.send_header("Allow", "GET, HEAD")
        if body:
            self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        if self.headers.get_all("Host") != [f"{OPEN_IP}:{self.server.server_port}"]:
            return self.reply(403)
        if self.path != "/":
            return self.reply(404)
        if self.server.verified.is_set() and dashboard_available():
            return self.reply(302)
        self.reply(200, starting_page(self.headers.get("Accept-Language", "")))

    do_HEAD = do_GET

    def do_POST(self):
        self.reply(405)

    do_OPTIONS = do_POST


@contextmanager
def open_button(log):
    verified = Event()
    try:
        server = HTTPServer((OPEN_IP, PORT), OpenHandler)
    except OSError:
        log(f"Homedroid Open unavailable. On this phone use {DASHBOARD}")
        yield verified
        return
    server.verified = verified
    # One bounded worker, no extra processes and no periodic probes while idle.
    worker = Thread(target=server.serve_forever, name="homedroid-open", daemon=True)
    with server:
        worker.start()
        try:
            yield verified
        finally:
            server.shutdown()
            worker.join()
