import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from redeem_store import RedeemStore


class RedeemStoreTests(unittest.TestCase):
    def test_confirmed_uses_rotate_and_do_not_repeat_account(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RedeemStore(Path(directory) / "redeem.json")
            store.add("abc123")
            store.add("xyz789")
            for account in ("one", "two", "three"):
                self.assertEqual(store.reserve(account)["code"], "ABC123")
                store.resolve("ABC123", "success")
            self.assertEqual(store.reserve("ONE")["status"], "already_processed")
            self.assertEqual(store.reserve("four")["code"], "XYZ789")

    def test_bulk_add_is_deduplicated_and_invalid_input_does_not_partially_add(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RedeemStore(Path(directory) / "redeem.json")
            self.assertEqual(store.add_many("abc123, xyz789 ABC123"), 2)
            self.assertEqual(store.add_many("abc123"), 0)
            with self.assertRaises(ValueError):
                store.add_many("VALID1, bad")
            self.assertEqual(len(store.rows()["codes"]), 2)

    def test_pending_survives_restart_and_requires_review(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "redeem.json"
            store = RedeemStore(file)
            store.add("ABC123")
            store.reserve("one")
            store.resolve("ABC123", "unknown")
            restored = RedeemStore(file)
            self.assertEqual(restored.reserve("two")["status"], "needs_review")
            restored.resolve("ABC123", "not_redeemed")
            self.assertEqual(restored.reserve("two")["status"], "ready")

    def test_full_skips_code_without_fabricating_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RedeemStore(Path(directory) / "redeem.json")
            store.add("ABC123")
            store.add("XYZ789")
            store.reserve("one")
            store.resolve("ABC123", "full")
            self.assertEqual(store.rows()["codes"][0]["confirmed"], 0)
            self.assertEqual(store.reserve("one")["code"], "XYZ789")

    def test_owner_panel_sync_does_not_double_count_local_successes(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RedeemStore(Path(directory) / "redeem.json")
            store.add("ABC123")
            store.reserve("one")
            store.resolve("ABC123", "success")
            store.sync_remaining("ABC123", 2)
            row = store.rows()["codes"][0]
            self.assertEqual((row["baseline"], row["confirmed"]), (0, 1))
            self.assertIn("checked_at", row)
            with self.assertRaisesRegex(ValueError, "conflicts"):
                store.sync_remaining("ABC123", 3)

    def test_owner_panel_sync_stops_when_a_redemption_is_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RedeemStore(Path(directory) / "redeem.json")
            store.add("ABC123")
            store.reserve("one")
            with self.assertRaisesRegex(ValueError, "pending"):
                store.sync_remaining("ABC123", 2)

    def test_stale_panel_observation_cannot_reduce_previously_known_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RedeemStore(Path(directory) / "redeem.json")
            store.add("ABC123", used=2)
            with self.assertRaisesRegex(ValueError, "conflicts"):
                store.sync_remaining("ABC123", 3)

    def test_failed_save_keeps_pending_redemption_in_memory_and_on_disk(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "redeem.json"
            store = RedeemStore(file)
            store.add("ABC123")
            store.reserve("one")
            with patch.object(store, "save", side_effect=OSError("disk failed")):
                with self.assertRaises(OSError):
                    store.resolve("ABC123", "success")
            self.assertEqual(store.reserve("two")["status"], "needs_review")
            self.assertEqual(RedeemStore(file).reserve("two")["status"], "needs_review")

    def test_malformed_redeem_history_is_not_silently_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "redeem.json"
            file.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                RedeemStore(file)
