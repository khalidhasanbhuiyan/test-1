import unittest
from types import SimpleNamespace
from unittest.mock import patch

from generation import DOMAINS, choose_domain, request_address


class DomainTests(unittest.TestCase):
    def test_manual_and_random_selection(self):
        self.assertEqual(choose_domain("@hi2.in"), "@hi2.in")
        with patch("generation.random.choice", return_value="@telegmail.com") as choose:
            self.assertEqual(choose_domain("Random"), "@telegmail.com")
            choose.assert_called_once_with(DOMAINS)

    def test_unknown_domain_rejected(self):
        with self.assertRaises(ValueError):
            choose_domain("@unknown.example")


class FakeButton:
    def __init__(self, text):
        self.text = text
        self.clicked = False

    async def click(self):
        self.clicked = True


class GenerationTests(unittest.IsolatedAsyncioTestCase):
    async def test_selects_requested_button_and_reads_new_address(self):
        first = FakeButton("@hi2.in")
        second = FakeButton("@telegmail.com")
        prompt = SimpleNamespace(out=False, raw_text="Select a domain", buttons=[[first], [second]])
        reply = SimpleNamespace(out=False, raw_text="Your new fakemail address is\ntest@telegmail.com\nsend /id to see the full list.", buttons=[])

        class FakeClient:
            async def send_message(self, bot, text):
                self.command = (bot, text)
                return SimpleNamespace(id=10)

            async def get_messages(self, bot, limit, min_id):
                self.asserted_min_id = min_id
                return [reply, prompt] if second.clicked else [prompt]

        async def no_wait(_):
            pass

        events = []
        client = FakeClient()
        result = await request_address(client, "fakemailbot", "@telegmail.com", lambda *event: events.append(event), no_wait)
        self.assertTrue(result)
        self.assertFalse(first.clicked)
        self.assertTrue(second.clicked)
        self.assertEqual(client.command, ("fakemailbot", "/generate"))
        self.assertEqual(client.asserted_min_id, 10)
        self.assertIn(("address", "test@telegmail.com"), events)

    async def test_wrong_domain_is_not_accepted(self):
        class FakeClient:
            async def send_message(self, bot, text):
                return SimpleNamespace(id=10)

            async def get_messages(self, bot, limit, min_id):
                return [SimpleNamespace(out=False, raw_text="Your new fake mail id is test@hi2.in", buttons=[])]

        async def no_wait(_):
            pass

        events = []
        result = await request_address(FakeClient(), "fakemailbot", "@telegmail.com", lambda *event: events.append(event), no_wait)
        self.assertFalse(result)
        self.assertFalse(any(kind == "address" for kind, _ in events))
