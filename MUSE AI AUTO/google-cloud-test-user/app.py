import json
import os
import queue
import re
import shutil
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

PROJECT = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
EMAIL = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$", re.I)
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "GoogleCloudTestUser"
SETTINGS = DATA_DIR / "settings.json"

MESSAGES = {
    "added": "Added and confirmed in the Test users list.",
    "already_present": "This email is already visible in the Test users list.",
    "wrong_page": "Open the Audience page for the entered project and complete Google sign-in first.",
    "not_testing": "Test users / Testing was not found. Check that this is an External app in Testing mode and the page is in English.",
    "add_button_missing": "Could not identify a unique Add users button. Check the browser; no change was made.",
    "dialog_unclear": "The add-user dialog was not recognised. No save was attempted.",
    "email_not_confirmed": "Google did not show the email as a chip. No save was attempted.",
    "save_unavailable": "The Save button was not available. Check the browser; no save was attempted.",
    "unconfirmed": "The save result could not be verified. Check the Test users list manually before retrying.",
    "invalid": "Enter a valid project ID and email, then open the correct project.",
}


class App:
    def __init__(self, root):
        self.root = root
        self.proc = None
        self.events = queue.Queue()
        self.open_project = None
        self.pending_project = None
        self.busy = False
        self.status = tk.StringVar(value="Browser not open")
        root.title("Google Cloud Test User - Local Test")
        root.geometry("670x550")
        root.minsize(600, 500)
        frame = ttk.Frame(root, padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Google Cloud Test User", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Local proof of concept. Google sign-in and permission stay under your control.", wraplength=620).pack(anchor="w", pady=(5, 14))
        form = ttk.LabelFrame(frame, text="Project and email", padding=12)
        form.pack(fill="x")
        ttk.Label(form, text="Google Cloud project ID").grid(row=0, column=0, sticky="w", pady=5)
        self.project = ttk.Entry(form)
        self.project.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=5)
        try:
            saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
            if PROJECT.fullmatch(saved.get("project", "")):
                self.project.insert(0, saved["project"])
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        ttk.Label(form, text="Gmail / Google account").grid(row=1, column=0, sticky="w", pady=5)
        self.email = ttk.Entry(form)
        self.email.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=5)
        form.columnconfigure(1, weight=1)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(14, 8))
        self.open_button = ttk.Button(buttons, text="1. Open Google Console", command=self.open_console)
        self.open_button.pack(side="left", padx=(0, 8))
        self.add_button = ttk.Button(buttons, text="2. Add test user", command=self.add_user)
        self.add_button.pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Close browser", command=self.close_browser).pack(side="left")
        ttk.Label(frame, textvariable=self.status, foreground="#155e75", wraplength=620).pack(anchor="w", pady=(4, 6))
        ttk.Label(frame, text="First sign in as the project admin in the opened Chrome window. Confirm the project ID in Google's project selector and keep the Audience page open in English.", wraplength=620).pack(anchor="w", pady=(2, 10))
        ttk.Label(frame, text="Activity", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.log = tk.Text(frame, height=8, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, pady=(4, 0))
        self.write("This changes only the selected project's Test users list. Gmail permission is a separate Google consent step.")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.drain)

    def write(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def set_busy(self, value):
        self.busy = value
        for button in (self.open_button, self.add_button):
            button.state(["disabled"] if value else ["!disabled"])

    def drain(self):
        try:
            while True:
                item = self.events.get_nowait()
                kind = item.get("type")
                if kind == "opened":
                    self.open_project = self.pending_project
                    try:
                        DATA_DIR.mkdir(parents=True, exist_ok=True)
                        temp = SETTINGS.with_suffix(".tmp")
                        temp.write_text(json.dumps({"project": self.open_project}), encoding="utf-8")
                        os.replace(temp, SETTINGS)
                    except OSError:
                        self.write("Could not save the project ID locally; enter it again next time.")
                    self.status.set("Browser open. Sign in and verify the project before adding.")
                    self.write("Google Console opened. Complete login in Chrome, then verify the selected project ID.")
                    self.set_busy(False)
                elif kind == "progress":
                    self.write(item.get("message", ""))
                elif kind == "result":
                    message = MESSAGES.get(item.get("status"), "Unknown result. Check the list manually before retrying.")
                    self.status.set(message)
                    self.write(message)
                    self.set_busy(False)
                elif kind == "error":
                    self.status.set("Action could not be completed.")
                    self.write(item.get("message", "Unknown error. Check the browser."))
                    self.set_busy(False)
                elif kind == "exited":
                    self.open_project = None
                    self.status.set("Browser closed")
                    self.set_busy(False)
        except queue.Empty:
            pass
        self.root.after(100, self.drain)

    def start_worker(self):
        if self.proc and self.proc.poll() is None:
            return True
        node = shutil.which("node")
        if not node:
            messagebox.showerror("Setup", "Node.js 20 or newer is required.")
            return False
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self.proc = subprocess.Popen([node, str(Path(__file__).resolve().parent / "worker.js")],
                                         cwd=Path(__file__).resolve().parent, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         text=True, encoding="utf-8", creationflags=flags, bufsize=1)
        except OSError:
            messagebox.showerror("Setup", "Could not start the local worker.")
            return False
        proc = self.proc
        def read_output():
            for line in proc.stdout:
                try:
                    self.events.put(json.loads(line))
                except json.JSONDecodeError:
                    self.events.put({"type": "error", "message": "Unexpected worker output."})
            self.events.put({"type": "exited"})
        threading.Thread(target=read_output, daemon=True).start()
        return True

    def send(self, data):
        try:
            self.proc.stdin.write(json.dumps(data) + "\n")
            self.proc.stdin.flush()
            return True
        except (BrokenPipeError, OSError, ValueError):
            self.status.set("The browser worker stopped. Open the console again.")
            self.set_busy(False)
            return False

    def open_console(self):
        project = self.project.get().strip()
        if not PROJECT.fullmatch(project):
            messagebox.showerror("Project ID", "Enter the Google Cloud project ID, not the project name (6 to 30 lowercase letters, digits or hyphens).")
            return
        if not self.start_worker():
            return
        self.pending_project = project
        self.set_busy(True)
        self.status.set("Opening Chrome...")
        self.send({"action": "open", "project": project})

    def add_user(self):
        project = self.project.get().strip()
        email = self.email.get().strip()
        if not PROJECT.fullmatch(project) or not EMAIL.fullmatch(email) or len(email) > 254:
            messagebox.showerror("Input", "Enter a valid project ID and one Google account email address.")
            return
        if not self.proc or self.proc.poll() is not None or self.open_project != project:
            messagebox.showerror("Browser", "Open Google Console for this project first and sign in.")
            return
        warning = ("Confirm in the Google Console project selector that the selected project ID is:\n\n" + project +
                   "\n\nAdd this account as a test user?\n" + email +
                   "\n\nOnly continue if the project and account are yours or authorised.")
        if not messagebox.askyesno("Confirm project and change", warning):
            return
        self.set_busy(True)
        self.status.set("Checking the project and adding the test user...")
        self.send({"action": "add", "project": project, "email": email})

    def close_browser(self):
        if self.proc and self.proc.poll() is None:
            if self.busy and not messagebox.askyesno("Action in progress", "Closing now may leave the save result uncertain. Close the browser anyway?"):
                return False
            self.send({"action": "close"})
            self.status.set("Closing browser...")
        return True

    def close(self):
        if not self.close_browser():
            return
        if self.proc:
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
