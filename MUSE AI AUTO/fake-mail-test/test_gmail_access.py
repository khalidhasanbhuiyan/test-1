import base64
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from gmail_access import connect_gmail, extract_otp, find_gmail_otp, normalise_email, parse_gmail_list, validate_desktop_client, verify_gmail


def message(*, sender="security@account.meta.com", recipient="owner@gmail.com", body="Your code is 123456", timestamp="2000"):
    encoded = base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")
    return {"internalDate": timestamp, "payload": {"mimeType": "text/plain", "body": {"data": encoded}, "headers": [
        {"name": "From", "value": f"Meta <{sender}>"}, {"name": "To", "value": recipient}, {"name": "Subject", "value": "Your code"},
    ]}}


class GmailAccessTests(unittest.TestCase):
    def test_accepts_fresh_message_for_exact_sender_and_recipient(self):
        self.assertEqual(extract_otp(message(), "owner@gmail.com", 1000), "123456")
        self.assertIsNone(extract_otp(message(sender="security@account.meta.com.example.org"), "owner@gmail.com", 1000))
        self.assertIsNone(extract_otp(message(recipient="other@gmail.com"), "owner@gmail.com", 1000))
        self.assertIsNone(extract_otp(message(timestamp="1000"), "owner@gmail.com", 1000))
        self.assertIsNone(extract_otp(message(body="codes 123456 and 987654"), "owner@gmail.com", 1000))

    def test_only_accepts_plain_gmail_address(self):
        self.assertEqual(normalise_email(" Owner@gmail.com "), "owner@gmail.com")
        with self.assertRaises(ValueError):
            normalise_email("other@example.com")

    def test_bulk_gmail_input_accepts_newlines_commas_and_deduplicates(self):
        self.assertEqual(parse_gmail_list("One@gmail.com\ntwo@gmail.com,ONE@gmail.com; three@gmail.com"),
                         ["one@gmail.com", "two@gmail.com", "three@gmail.com"])

    def test_bulk_gmail_input_rejects_invalid_or_empty_list(self):
        with self.assertRaisesRegex(ValueError, "Nothing was added"):
            parse_gmail_list("one@gmail.com,wrong@example.com")
        with self.assertRaisesRegex(ValueError, "at least one"):
            parse_gmail_list(" , ; \n")

    def test_only_saves_token_when_google_profile_matches_requested_address(self):
        class Keyring:
            saved = []
            @classmethod
            def set_password(cls, *args): cls.saved.append(args)
        credentials = SimpleNamespace(refresh_token="secret", to_json=lambda: json.dumps({"refresh_token": "secret"}))
        flow = SimpleNamespace(run_local_server=lambda **kwargs: credentials)
        factory = lambda filename, scopes, **kwargs: flow
        class Service:
            def users(self): return self
            def getProfile(self, **kwargs): return self
            def execute(self): return {"emailAddress": "wrong@gmail.com"}
        with tempfile.TemporaryDirectory() as directory:
            client_file = Path(directory) / "client.json"
            client_file.write_text(json.dumps({"installed": {"client_id": "test", "client_secret": "test"}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different Gmail"):
                connect_gmail("owner@gmail.com", client_file, flow_factory=factory, service_factory=lambda _: Service(), keyring_module=Keyring)
        self.assertEqual(Keyring.saved, [])

    def test_matching_authorised_account_is_saved_to_keyring(self):
        class Keyring:
            saved = []
            @classmethod
            def set_password(cls, *args): cls.saved.append(args)
        credentials = SimpleNamespace(refresh_token="secret", to_json=lambda: json.dumps({"refresh_token": "secret"}))
        options = {}
        def factory(filename, scopes, **kwargs):
            options.update(kwargs)
            return SimpleNamespace(run_local_server=lambda **arguments: credentials)
        class Service:
            def users(self): return self
            def getProfile(self, **kwargs): return self
            def execute(self): return {"emailAddress": "owner@gmail.com"}
        with tempfile.TemporaryDirectory() as directory:
            client_file = Path(directory) / "client.json"
            client_file.write_text(json.dumps({"installed": {"client_id": "test", "client_secret": "test"}}), encoding="utf-8")
            self.assertEqual(connect_gmail("owner@gmail.com", client_file, flow_factory=factory, service_factory=lambda _: Service(), keyring_module=Keyring), "owner@gmail.com")
        self.assertTrue(options["autogenerate_code_verifier"])
        self.assertEqual(Keyring.saved[0][1], "owner@gmail.com")

    def test_lookup_returns_newest_matching_message(self):
        messages = {"a": message(body="Code 111111", timestamp="2000"), "b": message(body="Code 222222", timestamp="3000"),
                    "c": message(sender="other@example.com", body="Code 333333", timestamp="4000")}
        class Request:
            def __init__(self, result): self.result = result
            def execute(self): return self.result
        class Messages:
            def list(self, **kwargs): return Request({"messages": [{"id": key} for key in messages]})
            def get(self, **kwargs): return Request(messages[kwargs["id"]])
        class Users:
            def messages(self): return Messages()
        class Service:
            def users(self): return Users()
        self.assertEqual(find_gmail_otp("owner@gmail.com", 1000, service=Service()), "222222")

    def test_preflight_verifies_the_live_profile(self):
        class Service:
            def users(self): return self
            def getProfile(self, **kwargs): return self
            def execute(self): return {"emailAddress": "owner@gmail.com"}
        self.assertEqual(verify_gmail("owner@gmail.com", service=Service()), "owner@gmail.com")
        with self.assertRaisesRegex(ValueError, "different Gmail"):
            verify_gmail("other@gmail.com", service=Service())

    def test_requires_desktop_oauth_client_json(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "client.json"
            file.write_text(json.dumps({"installed": {"client_id": "id", "client_secret": "secret"}}), encoding="utf-8")
            validate_desktop_client(file)
            file.write_text(json.dumps({"web": {"client_id": "id", "client_secret": "secret"}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Desktop"):
                validate_desktop_client(file)
