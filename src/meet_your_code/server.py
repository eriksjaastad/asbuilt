"""Localhost HTTP server for the live chart page, SSE event stream, component overview, and AI Teacher."""

import http.server
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs

from meet_your_code import changes, teach, teacher
from meet_your_code.connections import ConnectionFailed
from meet_your_code.state import PlanError

PAGE = Path(__file__).with_name("page")
FILES = (  # exactly what the page loads, as paths under the page folder
    "index.html main.js pipeline.js marks.js code.js render.js latest.js prepare.js layout.js lanes.js shapes.js draw.js "
    "arrows.js annotated.js vendor/elk.js vendor/rough.js"
).split()
OVERVIEW_FILES = ("overview.html", "overview.js", "annotated.js", "code.js", "shapes.js", "fonts.css")
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
MAX_POST_BYTES = 64_000


class Handler(http.server.BaseHTTPRequestHandler):
    """Serve only the page's static files, `/events` SSE stream, `/overview.json`, `/teach.json`, `/changes.json`, and `/teacher` on localhost."""

    def _write_json(self, status: int, body: dict | bytes) -> None:
        """Write a JSON response with `status` and `Content-Type: application/json; charset=utf-8`."""
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        """Route GET requests for `/overview.json`, `/teach.json`, `/events`, and allowlisted static assets."""
        # The request line as sent: self.path has leading slashes folded away.
        path = self.requestline.split()[1].partition("?")[0]
        if path == "/overview.json":
            if self.server.overview_json is None:
                return self.send_error(404)
            return self._write_json(200, self.server.overview_json)
        if path == "/teach.json":
            if self.server.teach_json is None:
                return self.send_error(404)
            return self._write_json(200, self.server.teach_json)
        if path == "/changes.json":
            return self.changes()
        if path == "/events":
            if self.server.hub is None:
                return self.send_error(404)
            return self.events()
        file = self.server.files.get(path)
        if file is None:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", TYPES[file.suffix] + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(file.read_bytes())

    def do_POST(self):
        """Handle POST `/teacher` requests for interactive explanations and Teach-Back verification."""
        path = self.requestline.split()[1].partition("?")[0]
        if path != "/teacher" or self.server.teach_packet is None:
            return self.send_error(404)
        # Another site open in the browser may POST here: a JSON content type forces the
        # browser to ask first (this server never answers yes), and a sent Origin must be ours.
        kind = (self.headers.get("Content-Type") or "").partition(";")[0].strip().lower()
        origin = self.headers.get("Origin")
        if kind != "application/json" or (
            origin is not None and origin not in {f"http://{h}" for h in self.server.hosts}
        ):
            return self.send_error(403)
        length = 0
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = -1
        if length <= 0 or length > MAX_POST_BYTES:
            return self._write_json(400, {"error": "invalid request body size"})
        data = None
        try:
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            data = None
        if not isinstance(data, dict):
            return self._write_json(400, {"error": "request body must be a JSON object"})

        action = data.get("action", "explain")
        question_id = data.get("question_id", "secrets")
        try:
            if action == "teach_back":
                result = teacher.check_teach_back(
                    self.server.teach_packet,
                    question_id,
                    data.get("student_text", ""),
                    connection=self.server.teacher_connection,
                )
            elif action == "explain":
                result = teacher.explain(
                    self.server.teach_packet,
                    question_id,
                    style=data.get("style", "analogy"),
                    follow_up=data.get("follow_up"),
                    connection=self.server.teacher_connection,
                    avoid=data.get("avoid"),
                )
            elif action == "pair":  # how two components work together (#9296): parsed, never a model
                result = teach.pair_lesson(self.server.teach_packet, str(question_id))
            else:
                return self._write_json(400, {"error": f"unknown action {action!r}"})
        except (PlanError, ConnectionFailed) as exc:
            return self._write_json(400, {"error": str(exc)})
        return self._write_json(200, result)

    def changes(self):
        """What the merge `?from=SHA&to=SHA` changed, from git in the project folder (#9326); 404 outside git,
        500 with git's reason when git could not be read as the overview was drawn."""
        snap = self.server.git
        if snap is None:
            return self.send_error(404)
        if "error" in snap:
            return self._write_json(500, {"error": snap["error"]})
        query = parse_qs(self.requestline.split()[1].partition("?")[2])
        start, end = (query.get(name, [""])[-1] for name in ("from", "to"))
        try:
            found = changes.changes(snap, self.server.overview, start, end)
        except PlanError as exc:
            return self._write_json(400, {"error": str(exc)})
        return self._write_json(200, found)

    def events(self):
        """Stream newer state messages from the hub as Server-Sent Events with periodic keep-alives."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        version = -1
        while True:
            hub = self.server.hub
            version, message = hub.newer_than(version, self.server.keep_alive)
            line = ": keep-alive" if message is None else f"data: {message}"
            self.wfile.write(f"{line}\n\n".encode())

    def parse_request(self):
        """Refuse any request, of any kind, whose Host is not this server's own address."""
        if not super().parse_request():
            return False
        if self.headers.get("Host") not in self.server.hosts:
            self.send_error(403)
            return False
        return True

    def log_message(self, *args):
        """Say nothing per request: the command line prints the address once."""

    def end_headers(self):
        """Attach `Cache-Control: no-store` so the browser always reads fresh assets and state."""
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class Server(http.server.ThreadingHTTPServer):
    """Localhost-bound HTTP server that serves the live chart page and streams plan updates from a Hub."""

    daemon_threads = True

    def __init__(self, port, hub, keep_alive=15):
        """Bind to `127.0.0.1:port` and serve the chart page backed by `hub`."""
        self.files = {"/" if n == "index.html" else f"/{n}": PAGE / n for n in FILES}
        self._start(port)
        self.hub, self.keep_alive = hub, keep_alive
        self.overview_json = None
        self.teach_packet = None
        self.teach_json = None
        self.teacher_connection = None
        self.overview = self.git = None

    def _start(self, port):
        """Verify all static page assets exist, refuse port 80, and bind the server to 127.0.0.1."""
        for file in self.files.values():
            if not file.is_file():
                raise FileNotFoundError(f"{file} is missing from the installed package")
        # For http:// a browser drops only the default port, 80, from Host; the check below needs it.
        if port == 80:
            raise OSError(
                "browsers leave port 80 out of the address, which this server checks"
            )
        super().__init__(("127.0.0.1", port), Handler)
        self.hosts = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}

    def handle_error(self, request, client_address):
        """A page that closes its tab ends its stream with a broken pipe or reset: not an error to print."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class OverviewServer(Server):
    """Serve the component overview page, `/overview.json`, `/teach.json`, `/changes.json`, and POST `/teacher` on localhost only."""

    def __init__(self, port, payload, teach_packet=None, teacher_connection=None, git=None):
        self.files = {
            "/" if n == "overview.html" else f"/{n}": PAGE / n for n in OVERVIEW_FILES
        }
        self._start(port)
        self.hub, self.keep_alive = None, 15
        self.overview_json = (
            payload
            if isinstance(payload, bytes)
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
        if teach_packet is None and isinstance(payload, dict):
            teach_packet = teach.from_overview(payload)
        self.teach_packet = teach_packet
        self.teach_json = (
            json.dumps(teach_packet, ensure_ascii=False).encode("utf-8")
            if isinstance(teach_packet, dict)
            else None
        )
        self.teacher_connection = teacher_connection
        # /changes.json maps a merge's files onto this payload, so it needs the parsed form and where it was drawn.
        self.overview = payload if isinstance(payload, dict) else json.loads(self.overview_json)
        self.git = git  # changes.snapshot as the payload was drawn, None outside git, or {"error": why}
