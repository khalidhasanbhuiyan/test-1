import unittest

from parsing import extract_otp, new_address


class ParsingTests(unittest.TestCase):
    def test_generated_address(self):
        self.assertEqual(new_address("Your new fake mail id is test@telegmail.com"), "test@telegmail.com")

    def test_current_bot_response(self):
        self.assertEqual(new_address("Your new fakemail address is\ntest@hi2.in\nsend /id to see the full list."), "test@hi2.in")

    def test_ignores_help_examples(self):
        self.assertIsNone(new_address("For example test@telegmail.com"))
        self.assertIsNone(new_address("Your new fakemail address is unavailable. Contact test@hi2.in"))

    def test_matching_address_and_code(self):
        self.assertEqual(extract_otp("To: A@hi2.in\nYour verification code: 123456", "a@hi2.in"), "123456")

    def test_wrong_address_or_no_keyword(self):
        self.assertIsNone(extract_otp("To: b@hi2.in code 123456", "a@hi2.in"))
        self.assertIsNone(extract_otp("To: a@hi2.in 123456", "a@hi2.in"))


if __name__ == "__main__":
    unittest.main()
