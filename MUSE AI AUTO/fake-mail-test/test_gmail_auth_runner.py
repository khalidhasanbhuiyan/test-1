import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from gmail_auth_runner import GmailAuthRunner
from gmail_auth_worker import run_one


class GmailAuthTests(unittest.TestCase):
    def test_worker_skips_stored_credentials_and_connects_otherwise(self):
        calls = []
        self.assertEqual(run_one({"email": "one@gmail.com", "skip_connected": True}, load=lambda _: object(), connect=lambda *args: calls.append(args)), {"status": "already_connected"})
        self.assertEqual(calls, [])
        def missing(_): raise ValueError("missing")
        self.assertEqual(run_one({"email": "two@gmail.com", "skip_connected": True, "client_file": "x"}, load=missing, connect=lambda *args: calls.append(args)), {"status": "connected"})
        self.assertEqual(calls, [("two@gmail.com", "x")])

    def test_stop_interrupts_current_process_and_does_not_start_next_gmail(self):
        started = threading.Event()
        released = threading.Event()
        processes = []
        class FakeProcess:
            returncode = None
            def communicate(self, input=None, timeout=None):
                started.set()
                if not released.wait(3): raise AssertionError("worker not stopped")
                self.returncode = -1
                return ("", "")
            def poll(self): return self.returncode
            def terminate(self): released.set()
            def kill(self): released.set()
        def popen(*args, **kwargs):
            proc = FakeProcess()
            processes.append(proc)
            return proc
        runner = GmailAuthRunner(popen=popen)
        result = []
        thread = threading.Thread(target=lambda: result.append(runner.run(["one@gmail.com", "two@gmail.com"], "file.json", skip_connected=True, notify=lambda *args: None)))
        thread.start()
        self.assertTrue(started.wait(2))
        runner.stop()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, ["stopped"])
        self.assertEqual(len(processes), 1)

    def test_success_runs_all_accounts_in_order(self):
        requests = []
        class FakeProcess:
            returncode = 0
            def communicate(self, input=None, timeout=None):
                requests.append(json.loads(input))
                return (json.dumps({"status": "connected"}), "")
            def poll(self): return self.returncode
        runner = GmailAuthRunner(popen=lambda *args, **kwargs: FakeProcess())
        events = []
        result = runner.run(["one@gmail.com", "two@gmail.com"], "file.json", skip_connected=False, notify=lambda *args: events.append(args))
        self.assertEqual(result, "completed")
        self.assertEqual([request["email"] for request in requests], ["one@gmail.com", "two@gmail.com"])
        self.assertEqual([event[0] for event in events], ["starting", "connected", "starting", "connected"])

    def test_stop_terminates_a_real_local_child_process(self):
        with tempfile.TemporaryDirectory() as directory:
            worker = Path(directory) / "waiting_worker.py"
            worker.write_text("import json, sys, time\njson.load(sys.stdin)\ntime.sleep(30)\n", encoding="utf-8")
            spawned = threading.Event()
            processes = []
            def popen(*args, **kwargs):
                proc = subprocess.Popen(*args, **kwargs)
                processes.append(proc)
                spawned.set()
                return proc
            runner = GmailAuthRunner(worker=worker, popen=popen)
            result = []
            thread = threading.Thread(target=lambda: result.append(runner.run(["one@gmail.com", "two@gmail.com"], "file.json", skip_connected=False, notify=lambda *args: None)))
            thread.start()
            self.assertTrue(spawned.wait(5))
            runner.stop()
            thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(result, ["stopped"])
            self.assertEqual(len(processes), 1)
            self.assertIsNotNone(processes[0].poll())
