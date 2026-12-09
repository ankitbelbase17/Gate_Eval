"""A loopback-only dashboard with no framework or external asset dependencies."""

import io
import json
import csv
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .dataset import load_cases
from .runner import compare_runs, run_suite
from .store import RunStore

WEB = Path(__file__).parent / "web"


def make_handler(store: RunStore):
    demo_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send(self, value, status=200, content_type="application/json; charset=utf-8", filename=None):
            body = json.dumps(value).encode() if content_type.startswith("application/json") else value
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(body)

        def allowed_host(self):
            port = self.server.server_port
            return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

        def do_GET(self):
            if not self.allowed_host():
                return self.send({"error": "Use the local dashboard URL."}, 403)
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            try:
                if url.path == "/api/runs":
                    return self.send(store.list())
                if url.path == "/api/dataset":
                    return self.send(load_cases())
                if url.path == "/api/compare":
                    return self.send(compare_runs(store.get(query["baseline"][0]), store.get(query["candidate"][0])))
                if url.path.startswith("/api/runs/"):
                    run_id = url.path.removeprefix("/api/runs/")
                    report = store.get(run_id)
                    if query.get("format") == ["csv"]:
                        output = io.StringIO(newline="")
                        writer = csv.writer(output)
                        writer.writerow(["case_id", "passed", "metric", "score", "reason"])
                        for case in report["cases"]:
                            for metric in case["metrics"]:
                                writer.writerow([case["id"], case["passed"], metric["name"], metric["score"], metric["reason"]])
                        return self.send(output.getvalue().encode(), content_type="text/csv; charset=utf-8", filename=f"{report['id']}.csv")
                    return self.send(report)
                assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
                if url.path in assets:
                    filename, content_type = assets[url.path]
                    return self.send((WEB / filename).read_bytes(), content_type=content_type + "; charset=utf-8")
                self.send({"error": "Not found"}, 404)
            except KeyError:
                self.send({"error": "Run or required parameter not found"}, 404)
            except ValueError as exc:
                self.send({"error": str(exc)}, 400)

        def do_POST(self):
            port = self.server.server_port
            origin = self.headers.get("Origin")
            if not self.allowed_host() or origin not in {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}:
                return self.send({"error": "This action requires the local dashboard."}, 403)
            if self.path != "/api/demo":
                return self.send({"error": "Not found"}, 404)
            if not demo_lock.acquire(blocking=False):
                return self.send({"error": "A demo is already running."}, 409)
            try:
                baseline = run_suite("baseline")
                candidate = run_suite("policy")
                store.save(baseline)
                store.save(candidate)
                self.send({"baseline_id": baseline["id"], "candidate_id": candidate["id"]}, 201)
            finally:
                demo_lock.release()

    return Handler


def serve(store: RunStore, port: int = 8787):
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store))
    print(f"GateEval dashboard: http://127.0.0.1:{server.server_port}", flush=True)
    print("Offline demo runs only. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
