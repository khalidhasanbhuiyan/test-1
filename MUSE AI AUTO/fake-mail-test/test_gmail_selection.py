import unittest

from gmail_selection import selected_accounts, update_selected_counts


class GmailSelectionTests(unittest.TestCase):
    def setUp(self):
        self.accounts = [{"email": "a@gmail.com", "count": 1}, {"email": "b@gmail.com", "count": 2}, {"email": "c@gmail.com", "count": 3}]

    def test_selected_accounts_keep_list_order(self):
        result = selected_accounts(self.accounts, ["c@gmail.com", "a@gmail.com"], selected_only=True)
        self.assertEqual([row["email"] for row in result], ["a@gmail.com", "c@gmail.com"])
        self.assertEqual(len(selected_accounts(self.accounts, [], selected_only=False)), 3)
        with self.assertRaises(ValueError):
            selected_accounts(self.accounts, [], selected_only=True)

    def test_apply_count_updates_only_selected_without_mutating_original(self):
        result = update_selected_counts(self.accounts, ["a@gmail.com", "c@gmail.com"], 5)
        self.assertEqual([row["count"] for row in result], [5, 2, 5])
        self.assertEqual([row["count"] for row in self.accounts], [1, 2, 3])
        with self.assertRaises(ValueError):
            update_selected_counts(self.accounts, [], 5)
        with self.assertRaises(ValueError):
            update_selected_counts(self.accounts, ["missing@gmail.com"], 5)
