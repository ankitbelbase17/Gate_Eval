import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gateeval.cli import main
from gateeval.config import load_env


class CliTests(unittest.TestCase):
    def test_gate_exit_codes_and_report_file(self):
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "runs.sqlite3")
            output = Path(folder) / "report.json"
            with contextlib.redirect_stdout(io.StringIO()):
                passed = main(["--db", database, "run", "--agent", "policy", "--fail-on-gate", "--output", str(output)])
                blocked = main(["--db", database, "run", "--agent", "baseline", "--fail-on-gate"])
            self.assertEqual(passed, 0)
            self.assertEqual(blocked, 2)
            self.assertTrue(output.is_file())

    def test_unknown_case_is_an_input_error(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stderr(io.StringIO()):
            status = main(["--db", str(Path(folder) / "runs.sqlite3"), "run", "--case", "not-a-case"])
            self.assertEqual(status, 1)

    def test_missing_live_key_fails_without_network(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"OPENAI_API_KEY":""}), contextlib.redirect_stderr(io.StringIO()):
            status = main(["--db", str(Path(folder) / "runs.sqlite3"), "run", "--agent", "live", "--case", "single-item"])
            self.assertEqual(status, 1)

    def test_primary_deepeval_command_requires_a_key_without_falling_back(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY":""}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["evaluate", "--case", "headset-return"]), 1)

    def test_env_loading_respects_existing_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text('# comment\nGATEEVAL_TEST_EXISTING=file\nGATEEVAL_TEST_NEW="local"\n', encoding="utf-8")
            with patch.dict(os.environ, {"GATEEVAL_TEST_EXISTING":"environment"}):
                os.environ.pop("GATEEVAL_TEST_NEW", None)
                load_env(path)
                self.assertEqual(os.environ["GATEEVAL_TEST_EXISTING"], "environment")
                self.assertEqual(os.environ["GATEEVAL_TEST_NEW"], "local")
