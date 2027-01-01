import json
import tempfile
import unittest
from pathlib import Path

from account_history import final_worker_status, load_attempts, needs_review


class AccountHistoryTests(unittest.TestCase):
    def test_latest_state_keeps_addresses_and_blocks_partial_attempts(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "history.jsonl"
            rows = [{"run": "one", "status": "prepared", "signup": "a@gmail.com", "target": "b@hi2.in"},
                    {"run": "one", "status": "started"}, {"run": "two", "status": "created"}]
            file.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            attempts = load_attempts(file)
            self.assertEqual(attempts[0]["target"], "b@hi2.in")
            self.assertEqual([row["run"] for row in needs_review(attempts)], ["one"])

    def test_malformed_history_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "history.jsonl"
            file.write_text('{"run":', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "damaged"):
                load_attempts(file)

    def test_success_requires_finished_event_and_clean_worker_exit(self):
        self.assertEqual(final_worker_status("created", True, 0), "created")
        self.assertEqual(final_worker_status("created", False, 0), "needs_review")
        self.assertEqual(final_worker_status("created", True, 1), "needs_review")
        self.assertEqual(final_worker_status(None, True, 0), "needs_review")
