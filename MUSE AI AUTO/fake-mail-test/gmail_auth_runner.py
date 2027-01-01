"""Runs Gmail consent processes sequentially and can cancel the current one."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path


class GmailAuthRunner:
    def __init__(self, *, popen=subprocess.Popen, executable=sys.executable, worker=None):
        self.popen = popen
        self.executable = executable
        self.worker = str(worker or Path(__file__).resolve().parent / "gmail_auth_worker.py")
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.current = None

    def stop(self):
        self.cancelled.set()
        with self.lock:
            proc = self.current
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

    def run(self, emails, client_file, *, skip_connected, notify):
        for index, email in enumerate(emails, 1):
            if self.cancelled.is_set():
                return "stopped"
            notify("starting", index, len(emails), email, "")
            with self.lock:
                if self.cancelled.is_set():
                    return "stopped"
                flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                self.current = self.popen([self.executable, self.worker], stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          text=True, encoding="utf-8", creationflags=flags)
                proc = self.current
            try:
                request = json.dumps({"email": email, "client_file": str(client_file), "skip_connected": skip_connected})
                try:
                    output, _ = proc.communicate(input=request, timeout=200)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.communicate(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.communicate()
                    if self.cancelled.is_set():
                        return "stopped"
                    notify("error", index, len(emails), email, "Timeout")
                    return "error"
                except OSError:
                    if self.cancelled.is_set():
                        return "stopped"
                    raise
            finally:
                with self.lock:
                    if self.current is proc:
                        self.current = None
            if self.cancelled.is_set():
                return "stopped"
            try:
                response = json.loads(output)
                status = response.get("status")
                if proc.returncode != 0 or status not in ("connected", "already_connected"):
                    notify("error", index, len(emails), email, str(response.get("error") or "WorkerError"))
                    return "error"
            except (ValueError, TypeError, AttributeError):
                notify("error", index, len(emails), email, "WorkerError")
                return "error"
            notify(status, index, len(emails), email, "")
        return "stopped" if self.cancelled.is_set() else "completed"
