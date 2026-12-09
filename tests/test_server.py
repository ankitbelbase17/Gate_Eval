import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from gateeval.server import make_handler
from gateeval.store import RunStore


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.store = RunStore(Path(cls.folder.name) / "runs.sqlite3")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.store))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.folder.cleanup()

    def request(self, method, path, headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path, headers=headers or {})
        response = connection.getresponse()
        status, body, content_type = response.status, response.read(), response.getheader("Content-Type")
        connection.close()
        return status, body, content_type

    def test_assets_and_dataset_are_served(self):
        for path, expected in [("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css"), ("/api/dataset", "application/json")]:
            with self.subTest(path=path):
                status, body, content_type = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(expected, content_type)
                self.assertTrue(body)

    def test_demo_end_to_end_report_comparison_and_exports(self):
        status, body, _ = self.request("POST", "/api/demo", {"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(status, 201)
        ids = json.loads(body)
        status, body, _ = self.request("GET", f"/api/compare?baseline={ids['baseline_id']}&candidate={ids['candidate_id']}")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["gate_passed"])
        status, body, content_type = self.request("GET", f"/api/runs/{ids['candidate_id']}?format=csv")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", content_type)
        self.assertIn(b"single-item", body)

    def test_remote_origin_and_rebound_host_are_rejected(self):
        for headers in [{"Origin":"https://example.com"}, {"Host":"example.com"}]:
            self.assertEqual(self.request("POST", "/api/demo", headers)[0], 403)
        self.assertEqual(self.request("GET", "/api/runs", {"Host":"example.com"})[0], 403)

    def test_missing_runs_and_arbitrary_files_are_not_served(self):
        for path in ("/api/runs/missing", "/.env", "/../pyproject.toml", "/api/compare"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)
