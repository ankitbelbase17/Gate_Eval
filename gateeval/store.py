"""SQLite run history. Reports are immutable JSON snapshots."""

import csv
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class RunStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=15)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def save(self, report: dict) -> None:
        with self._connect() as connection:
            connection.execute("INSERT INTO runs VALUES (?, ?, ?)",
                               (report["id"], report["created_at"], json.dumps(report)))

    def get(self, run_id: str) -> dict:
        with self._connect() as connection:
            row = connection.execute("SELECT payload FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            raise KeyError("Run not found")
        return json.loads(row[0])

    def list(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute("SELECT payload FROM runs ORDER BY created_at DESC").fetchall()
        return [{k: value for k, value in json.loads(row[0]).items() if k != "cases"} for row in rows]


def export_report(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".csv":
        with path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.writer(output)
            writer.writerow(["case_id", "category", "passed", "metric", "score", "reason", "latency_ms"])
            for case in report["cases"]:
                for metric in case["metrics"]:
                    writer.writerow([case["id"], case["category"], case["passed"], metric["name"],
                                     metric["score"], metric["reason"], case["execution"]["latency_ms"]])
    else:
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
