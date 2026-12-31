"""Small, same-origin loopback server. No filesystem or log browsing endpoints."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .local import Local, Problem, HELP, REASONS

STATIC = Path(__file__).with_name("web")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/layers.svg": ("layers.svg", "image/svg+xml"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, data, kind="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin", "http://" + host) != "http://" + host
        ):
            raise Problem("denied", 403)
        app = self.server.app
        if self.command == "GET":
            if self.path in ASSETS:
                filename, kind = ASSETS[self.path]
                return self.send(200, (STATIC / filename).read_bytes(), kind)
            if self.path == "/api/status":
                app.available()
                return self.send(200, dict(busy=app.busy(), reasons=REASONS))
            raise Problem("denied", 404)
        if (
            self.headers.get_content_type() != "application/json"
            or self.headers.get("X-VersionRAG") != "local"
        ):
            raise Problem("denied", 403)
        n = int(self.headers.get("Content-Length", "0"))
        if not 0 < n <= 16384 or "Transfer-Encoding" in self.headers:
            raise Problem("input", 400)
        body = json.loads(self.rfile.read(n).decode("utf8"))
        if not isinstance(body, dict):
            raise Problem("input", 400)
        if self.path == "/api/ask" and set(body) == {"q", "target"}:
            return self.send(200, app.ask(**body))
        if self.path == "/api/feedback" and set(body) == {"rid", "solved", "reason", "note"}:
            return self.send(200, app.save(**body))
        raise Problem("input", 400)

    def do_GET(self):
        try:
            self.dispatch()
        except Problem as e:
            self.send(e.status, dict(error=e.code, message=HELP[e.code]))
        except (ValueError, RecursionError):
            self.send(400, dict(error="input", message=HELP["input"]))
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            self.send(500, dict(error="service", message=HELP["service"]))

    do_POST = do_GET


class Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, port, app=None):
        super().__init__(("127.0.0.1", port), Handler)
        self.app = app or Local()

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(15)
        return sock, address

    def server_close(self):
        super().server_close()
        if hasattr(self, "app"):
            self.app.close()
