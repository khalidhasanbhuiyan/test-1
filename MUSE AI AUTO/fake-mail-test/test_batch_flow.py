import unittest

from batch_flow import run_batch


class BatchFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_reuses_config_within_gmail_group_and_changes_for_next_group(self):
        calls = []
        async def validate(email): pass
        async def run_one(email, configs):
            calls.append((email, configs))
            return "created"
        status = await run_batch([{"email": "a", "count": 2}, {"email": "b", "count": 1}], ["first", "second"], 0,
                                 validate=validate, run_one=run_one, is_stopped=lambda: False, log=lambda _: None)
        self.assertEqual(status, "completed")
        self.assertEqual(calls, [("a", ["first", "second"]), ("a", ["first", "second"]), ("b", ["second", "first"])])

    async def test_partial_result_stops_all_later_attempts(self):
        calls = []
        async def validate(email): pass
        async def run_one(email, config):
            calls.append(email)
            return "created_needs_removal"
        status = await run_batch([{"email": "a", "count": 3}], ["first"], 0,
                                 validate=validate, run_one=run_one, is_stopped=lambda: False, log=lambda _: None)
        self.assertEqual(status, "needs_review")
        self.assertEqual(calls, ["a"])

    async def test_all_gmails_are_validated_before_starting(self):
        calls = []
        async def validate(email):
            if email == "b": raise ValueError("not connected")
        async def run_one(email, config): calls.append(email)
        status = await run_batch([{"email": "a", "count": 1}, {"email": "b", "count": 1}], ["first"], 0,
                                 validate=validate, run_one=run_one, is_stopped=lambda: False, log=lambda _: None)
        self.assertEqual(status, "needs_review")
        self.assertEqual(calls, [])

    async def test_stop_during_gap_prevents_next_account(self):
        calls = []
        stopped = False
        async def validate(email): pass
        async def run_one(email, config):
            calls.append(email)
            return "created"
        async def sleep(_):
            nonlocal stopped
            stopped = True
        status = await run_batch([{"email": "a", "count": 2}], ["first"], 0,
                                 validate=validate, run_one=run_one, is_stopped=lambda: stopped,
                                 log=lambda _: None, gap_seconds=3, sleep=sleep)
        self.assertEqual(status, "stopped")
        self.assertEqual(calls, ["a"])

    async def test_working_fallback_is_reused_until_the_next_gmail_group(self):
        calls = []
        async def validate(email): pass
        async def run_one(email, configs):
            calls.append((email, list(configs)))
            return {"status": "created", "vpn_config": "second" if len(calls) == 1 else configs[0]}
        status = await run_batch([{"email": "a", "count": 2}, {"email": "b", "count": 1}], ["first", "second", "third"], 0,
                                 validate=validate, run_one=run_one, is_stopped=lambda: False, log=lambda _: None)
        self.assertEqual(status, "completed")
        self.assertEqual(calls, [("a", ["first", "second", "third"]), ("a", ["second", "third", "first"]), ("b", ["third", "first", "second"])])
