import unittest

from vpn_picker import matching_indices


class VPNPickerTests(unittest.TestCase):
    def test_search_is_case_insensitive_and_keeps_original_indices(self):
        files = ["ca-free-1.ovpn", "US-free-90.ovpn", "us-free-91.ovpn"]
        self.assertEqual(matching_indices(files, "US-free"), [1, 2])
        self.assertEqual(matching_indices(files, "missing"), [])

    def test_many_matches_are_returned_without_pagination(self):
        files = ["us-free-" + str(i) + ".ovpn" for i in range(119)]
        self.assertEqual(matching_indices(files, "us"), list(range(119)))
        self.assertEqual(matching_indices(files, ""), list(range(119)))
