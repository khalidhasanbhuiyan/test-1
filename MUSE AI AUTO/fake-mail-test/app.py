import asyncio
import json
import os
import queue
import shutil
import sys
import threading
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

from generation import DOMAINS, choose_domain, request_address
from parsing import extract_otp
from gmail_access import find_gmail_otp, normalise_email, parse_gmail_list, validate_desktop_client, verify_gmail
from gmail_auth_runner import GmailAuthRunner
from redeem_store import RedeemStore
from batch_flow import run_batch
from account_history import final_worker_status, load_attempts, needs_review
from scrolling import wheel_steps
from gmail_selection import selected_accounts, update_selected_counts
from vpn_picker import VPNPicker

BOT = "fakemailbot"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FakeMailLocalTest"
SETTINGS_FILE = DATA_DIR / "flow-settings.json"
HISTORY_FILE = DATA_DIR / "account-test-history.jsonl"
VPN_BRIDGE = Path(__file__).resolve().parent / "vpn-bridge.js"
ACCOUNT_DIR = Path(__file__).resolve().parent.parent / "HM-Muse-Account-Creator"
ACCOUNT_WORKER = ACCOUNT_DIR / "account-test-worker.js"
INVITE_WORKER = ACCOUNT_DIR / "invite-sync-worker.js"
sys.path.insert(0, str(ACCOUNT_DIR / "lib"))
from telegram_otp import select_otp


class App:
    def __init__(self, root):
        self.root = root
        self._closing = False
        self._drain_id = None
        root.title("Muse Local Workflow (Beta)")
        root.geometry("740x760")
        root.minsize(620, 600)
        self.loop = asyncio.new_event_loop()
        self.loop_thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.loop_thread.start()
        self.events = queue.Queue()
        self.client = None
        self.phone = None
        self.needs_password = False
        self.vpn_process = None
        self.vpn_requested = False
        self.vpn_stop_requested = False
        self.vpn_files = []
        self.vpn_index = -1
        self.vpn_picker = None
        self.account_running = False
        self.account_stopped = False
        self.account_process = None
        self.account_future = None
        self.operation_future = None
        self.operation_id = 0
        self.gmail_auth_runner = None
        self.gmail_auth_thread = None
        self.manual_request_id = None
        self.owner_process = None
        self.owner_requested = False
        self.owner_stop_requested = False
        self.gmail_accounts = []
        self.settings_error = False
        try:
            self.redeem_store = RedeemStore(DATA_DIR / "redeem-codes.json")
        except (OSError, ValueError, json.JSONDecodeError):
            self.redeem_store = None
        self.busy = False
        self.status = tk.StringVar(value="Telegram: Not connected")
        self.address = tk.StringVar()
        self.domain = tk.StringVar(value=DOMAINS[0])
        self.otp = tk.StringVar(value="Not checked")
        self.vpn_status = tk.StringVar(value="VPN: Not connected")
        self.vpn_label = tk.StringVar(value="No VPN selected")
        self.oauth_file = tk.StringVar()
        self.redeem_enabled = tk.BooleanVar(value=False)
        self.run_selected_only = tk.BooleanVar(value=True)
        self.gmail_selection_info = tk.StringVar(value="0 selected")
        self.gmail_auth_status = tk.StringVar(value="Gmail connection: idle")
        self.entries = {}
        self.buttons = []

        canvas = tk.Canvas(root, highlightthickness=0)
        self.scroll_canvas = canvas
        scroll_controls = ttk.Frame(root)
        scroll_controls.pack(side="right", fill="y")
        ttk.Button(scroll_controls, text="Up", width=5, command=lambda: canvas.yview_scroll(-1, "pages")).pack(side="top")
        ttk.Button(scroll_controls, text="Down", width=5, command=lambda: canvas.yview_scroll(1, "pages")).pack(side="bottom")
        scrollbar = ttk.Scrollbar(scroll_controls, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y", expand=True)
        canvas.pack(side="left", fill="both", expand=True)
        outer = ttk.Frame(canvas, padding=16)
        window = canvas.create_window((0, 0), window=outer, anchor="nw")
        outer.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        def scroll_page(event):
            steps = wheel_steps(getattr(event, "delta", 0), getattr(event, "num", None))
            if not steps:
                return "break"
            try:
                widget = root.winfo_containing(event.x_root, event.y_root) or event.widget
            except (AttributeError, tk.TclError):
                widget = event.widget
            if widget and widget.winfo_class() in ("Treeview", "Text"):
                try:
                    first, last = widget.yview()
                    if (steps < 0 and first > 0) or (steps > 0 and last < 1):
                        widget.yview_scroll(steps, "units")
                        return "break"
                except tk.TclError:
                    pass
            canvas.yview_scroll(steps, "units")
            return "break"
        root.bind_class("WorkflowWheel", "<MouseWheel>", scroll_page)
        root.bind_class("WorkflowWheel", "<Button-4>", scroll_page)
        root.bind_class("WorkflowWheel", "<Button-5>", scroll_page)
        ttk.Label(outer, text="Muse Local Workflow (Beta)", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(outer, text="Gmail signup, optional code redemption and email change.").pack(anchor="w", pady=(3, 8))
        ttk.Label(outer, textvariable=self.status, foreground="#155e75").pack(anchor="w", pady=(0, 12))

        vpn = ttk.LabelFrame(outer, text="1. Proton VPN", padding=10)
        vpn.pack(fill="x", pady=(0, 10))
        ttk.Button(vpn, text="Import files / folder", command=self.import_vpn).grid(row=0, column=0, sticky="w")
        ttk.Entry(vpn, textvariable=self.vpn_label, state="readonly").grid(row=0, column=1, sticky="ew", padx=(10, 0))
        ttk.Button(vpn, text="Choose VPN", command=self.choose_vpn).grid(row=0, column=2, sticky="e", padx=(8, 0))
        ttk.Button(vpn, text="Connect VPN", command=self.connect_vpn).grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Button(vpn, text="Disconnect VPN", command=self.disconnect_vpn).grid(row=1, column=1, sticky="w", padx=(10, 0), pady=(8, 0))
        ttk.Label(vpn, textvariable=self.vpn_status).grid(row=1, column=2, sticky="w", padx=(10, 0), pady=(8, 0))
        vpn.columnconfigure(1, weight=1)

        gmail = ttk.LabelFrame(outer, text="2. Gmail signup accounts", padding=10)
        gmail.pack(fill="x", pady=(0, 10))
        ttk.Button(gmail, text="Select OAuth client JSON", command=self.select_oauth_file).grid(row=0, column=0, sticky="w")
        ttk.Entry(gmail, textvariable=self.oauth_file, state="readonly").grid(row=0, column=1, columnspan=3, sticky="ew", padx=(8, 0))
        ttk.Label(gmail, text="Gmail addresses").grid(row=1, column=0, sticky="nw", pady=(8, 0))
        self.gmail_input = tk.Text(gmail, height=3, width=32, wrap="word", undo=True)
        self.gmail_input.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(8, 0))
        ttk.Label(gmail, text="Accounts each").grid(row=1, column=2, sticky="n", padx=(8, 4), pady=(8, 0))
        self.gmail_count = ttk.Spinbox(gmail, from_=1, to=100, width=5)
        self.gmail_count.set("1")
        self.gmail_count.grid(row=1, column=3, sticky="nw", pady=(8, 0))
        row = ttk.Frame(gmail)
        row.grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self.button(row, "Add / update all", self.add_gmail).pack(side="left", padx=(0, 6))
        self.button(row, "Import .txt", self.import_gmails).pack(side="left", padx=(0, 6))
        self.button(row, "Edit selected", self.edit_gmail).pack(side="left")
        connection_row = ttk.Frame(gmail)
        connection_row.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self.button(connection_row, "Connect selected", self.authorise_gmail).pack(side="left", padx=(0, 6))
        self.button(connection_row, "Connect all Gmails", self.authorise_all_gmails).pack(side="left", padx=(0, 6))
        self.button(connection_row, "Remove from list", self.remove_gmail).pack(side="left")
        stop_row = ttk.Frame(gmail)
        stop_row.grid(row=4, column=0, columnspan=5, sticky="w", pady=(8, 0))
        self.stop_current_button = ttk.Button(stop_row, text="Stop current operation", command=self.stop_current)
        self.stop_current_button.pack(side="left", padx=(0, 8))
        ttk.Label(stop_row, textvariable=self.gmail_auth_status, wraplength=390).pack(side="left")
        self.gmail_view = ttk.Treeview(gmail, columns=("count", "connection"), height=4, show="tree headings", selectmode="extended")
        self.gmail_view.heading("#0", text="Gmail")
        self.gmail_view.heading("count", text="Accounts")
        self.gmail_view.heading("connection", text="Connection")
        self.gmail_view.column("#0", width=250, stretch=True)
        self.gmail_view.column("count", width=80, stretch=False)
        self.gmail_view.column("connection", width=135, stretch=False)
        self.gmail_view.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        gmail_scroll = ttk.Scrollbar(gmail, orient="vertical", command=self.gmail_view.yview)
        gmail_scroll.grid(row=5, column=4, sticky="ns", pady=(8, 0))
        self.gmail_view.configure(yscrollcommand=gmail_scroll.set)
        self.gmail_view.bind("<<TreeviewSelect>>", lambda _event: self.gmail_selection_info.set(str(len(self.gmail_view.selection())) + " selected"))
        selection_row = ttk.Frame(gmail)
        selection_row.grid(row=6, column=0, columnspan=5, sticky="w", pady=(6, 0))
        self.button(selection_row, "Select all", self.select_all_gmails).pack(side="left", padx=(0, 6))
        self.button(selection_row, "Clear", self.clear_gmail_selection).pack(side="left", padx=(0, 6))
        self.button(selection_row, "Apply count to selected", self.apply_selected_count).pack(side="left", padx=(0, 8))
        ttk.Label(selection_row, textvariable=self.gmail_selection_info).pack(side="left")
        run_scope = ttk.Checkbutton(gmail, text="Run selected Gmails only (untick to run all)", variable=self.run_selected_only)
        run_scope.grid(row=7, column=0, columnspan=5, sticky="w", pady=(6, 0))
        self.buttons.extend((self.gmail_view, self.gmail_count, run_scope))
        ttk.Label(gmail, text="Paste Gmails on separate lines or commas. Ctrl+click or Shift+click selects multiple rows. Stored consent is checked before running.", wraplength=620).grid(row=8, column=0, columnspan=5, sticky="w")
        ttk.Label(gmail, text="Gap between accounts (seconds)").grid(row=9, column=0, sticky="w", pady=(6, 0))
        self.gap_seconds = ttk.Spinbox(gmail, from_=0, to=3600, width=6)
        self.gap_seconds.set("30")
        self.gap_seconds.grid(row=9, column=1, sticky="w", padx=(8, 0), pady=(6, 0))
        self.buttons.append(self.gap_seconds)
        gmail.columnconfigure(1, weight=1)
        self.load_flow_settings()
        self.refresh_gmails()

        redeem = ttk.LabelFrame(outer, text="3. Optional invite codes", padding=10)
        redeem.pack(fill="x", pady=(0, 10))
        redeem_check = ttk.Checkbutton(redeem, text="Redeem one code per account", variable=self.redeem_enabled)
        redeem_check.grid(row=0, column=0, columnspan=4, sticky="w")
        self.buttons.append(redeem_check)
        self.redeem_input = ttk.Entry(redeem, width=24)
        self.redeem_input.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.button(redeem, "Add code", self.add_redeem_code).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(8, 0))
        self.button(redeem, "Review pending", self.review_redeem).grid(row=1, column=2, sticky="w", padx=(8, 0), pady=(8, 0))
        self.button(redeem, "Mark pending full", self.mark_redeem_full).grid(row=1, column=3, sticky="w", padx=(8, 0), pady=(8, 0))
        self.redeem_view = ttk.Treeview(redeem, columns=("confirmed", "remaining", "status", "checked"), height=3, show="tree headings", selectmode="browse")
        self.redeem_view.heading("#0", text="Code")
        self.redeem_view.heading("confirmed", text="Redeemed")
        self.redeem_view.heading("remaining", text="Remaining")
        self.redeem_view.heading("status", text="Status")
        self.redeem_view.heading("checked", text="Checked UTC")
        self.redeem_view.column("#0", width=100, stretch=True)
        self.redeem_view.column("confirmed", width=110, stretch=False)
        self.redeem_view.column("remaining", width=90, stretch=False)
        self.redeem_view.column("status", width=100, stretch=False)
        self.redeem_view.column("checked", width=145, stretch=False)
        self.redeem_view.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        redeem_scroll = ttk.Scrollbar(redeem, orient="vertical", command=self.redeem_view.yview)
        redeem_scroll.grid(row=2, column=4, sticky="ns", pady=(8, 0))
        self.redeem_view.configure(yscrollcommand=redeem_scroll.set)
        ttk.Label(redeem, text="Paste codes separated by spaces or commas. Unknown means external usage is not verified.").grid(row=3, column=0, columnspan=4, sticky="w")
        owner_buttons = ttk.Frame(redeem)
        owner_buttons.grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.button(owner_buttons, "Open owner account", self.open_owner).pack(side="left", padx=(0, 6))
        self.button(owner_buttons, "Read invite panel", self.read_owner).pack(side="left", padx=(0, 6))
        self.button(owner_buttons, "Close owner browser", self.close_owner).pack(side="left")
        redeem.columnconfigure(3, weight=1)
        self.refresh_redeem()

        login = ttk.LabelFrame(outer, text="4. Telegram connection", padding=10)
        login.pack(fill="x")
        for row, (key, label, secret) in enumerate([
            ("api_id", "Telegram API ID", False),
            ("api_hash", "Telegram API hash", True),
            ("phone", "Phone (+ country code)", False),
            ("code", "Telegram login code", True),
            ("password", "2-step password, if requested", True),
        ]):
            ttk.Label(login, text=label).grid(row=row, column=0, sticky="w", pady=3)
            entry = ttk.Entry(login, show="*" if secret else "")
            entry.grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=3)
            self.entries[key] = entry
        login.columnconfigure(1, weight=1)
        actions = ttk.Frame(login)
        actions.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.button(actions, "Connect / Send code", self.connect).pack(side="left", padx=(0, 6))
        self.button(actions, "Sign in", self.sign_in).pack(side="left", padx=(0, 6))
        self.button(actions, "Log out", self.log_out).pack(side="left")

        mail = ttk.LabelFrame(outer, text="5. Fake Mail and account flow", padding=10)
        mail.pack(fill="x", pady=(10, 0))
        ttk.Label(mail, text="Email domain").grid(row=0, column=0, sticky="w")
        ttk.Combobox(mail, textvariable=self.domain, values=(*DOMAINS, "Random"), state="readonly").grid(row=0, column=1, sticky="ew", padx=(10, 0))
        self.button(mail, "Request new address", self.generate).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(mail, text="Test address").grid(row=2, column=0, sticky="w", pady=8)
        ttk.Entry(mail, textvariable=self.address).grid(row=2, column=1, sticky="ew", padx=(10, 0))
        mail.columnconfigure(1, weight=1)
        self.button(mail, "Listen for new test OTP (2 min)", self.listen).grid(row=3, column=0, columnspan=2, sticky="w")
        ttk.Label(mail, text="Start listening, then send a test email containing 'code 123456'.", wraplength=600).grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(mail, text="Detected OTP:").grid(row=5, column=0, sticky="w", pady=(8, 0))
        ttk.Label(mail, textvariable=self.otp, font=("Segoe UI", 12, "bold")).grid(row=5, column=1, sticky="w", padx=(10, 0), pady=(8, 0))
        ttk.Button(mail, text="Start account flow", command=self.start_account).grid(row=6, column=0, sticky="w", pady=(10, 0))
        ttk.Button(mail, text="Stop account test", command=self.stop_account).grid(row=6, column=1, sticky="w", padx=(10, 0), pady=(10, 0))
        ttk.Button(mail, text="Resume after CAPTCHA", command=self.resume_captcha).grid(row=7, column=0, columnspan=2, sticky="w", pady=(8, 0))

        history = ttk.LabelFrame(outer, text="6. Account results", padding=10)
        history.pack(fill="x", pady=(10, 0))
        history_table = ttk.Frame(history)
        history_table.pack(fill="x")
        self.history_view = ttk.Treeview(history_table, columns=("target", "status"), height=4, show="tree headings", selectmode="browse")
        self.history_view.heading("#0", text="Signup Gmail")
        self.history_view.heading("target", text="Target email")
        self.history_view.heading("status", text="Status")
        self.history_view.column("#0", width=190, stretch=True)
        self.history_view.column("target", width=190, stretch=True)
        self.history_view.column("status", width=145, stretch=False)
        self.history_view.pack(side="left", fill="x", expand=True)
        history_scroll = ttk.Scrollbar(history_table, orient="vertical", command=self.history_view.yview)
        history_scroll.pack(side="right", fill="y")
        self.history_view.configure(yscrollcommand=history_scroll.set)
        self.button(history, "Mark selected reviewed", self.review_account).pack(anchor="w", pady=(8, 0))
        self.history_rows = []

        ttk.Label(outer, text="Activity", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(14, 4))
        self.log = tk.Text(outer, height=6, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True)
        def bind_wheel(widget):
            tags = widget.bindtags()
            if "WorkflowWheel" not in tags:
                widget.bindtags(("WorkflowWheel",) + tags)
            for child in widget.winfo_children():
                bind_wheel(child)
        bind_wheel(root)
        self.write("Only @fakemailbot messages are read. The Telegram session can access your account; keep it private.")
        if self.settings_error:
            self.write("Gmail settings could not be read safely. Existing settings will not be overwritten; back up and review the local settings file.")
        self.refresh_history()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._drain_id = root.after(100, self.drain)

    def button(self, parent, text, command):
        button = ttk.Button(parent, text=text, command=command)
        self.buttons.append(button)
        return button

    def write(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def drain(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "log":
                    self.write(value)
                elif kind == "status":
                    self.status.set(value)
                elif kind == "address":
                    self.address.set(value)
                elif kind == "otp":
                    self.otp.set(value)
                elif kind == "vpn_status":
                    self.vpn_status.set(value)
                elif kind == "vpn_ended":
                    self.vpn_requested = False
                elif kind == "account_ended":
                    self.account_running = False
                    self.manual_request_id = None
                    if self.gmail_auth_status.get().startswith("Stopping account"):
                        self.gmail_auth_status.set("Account flow ended; check results.")
                    for button in self.buttons:
                        button.state(["!disabled"])
                elif kind == "manual_captcha":
                    self.manual_request_id = value
                    self.write("CAPTCHA detected. Complete it in the open browser, then select Resume after CAPTCHA.")
                    messagebox.showinfo("Manual CAPTCHA", "Complete the challenge in the open browser. Then return here and select Resume after CAPTCHA.")
                elif kind == "captcha_auto_resumed":
                    self.manual_request_id = None
                    self.write("CAPTCHA widget disappeared. The flow will check the next page state.")
                elif kind == "gmail_connected":
                    self.refresh_gmails()
                    self.write("Gmail connected. Google consent may expire and require reconnecting.")
                elif kind == "gmail_auth_status":
                    self.gmail_auth_status.set(value)
                elif kind == "gmail_auth_finished":
                    self.gmail_auth_runner = None
                    self.gmail_auth_thread = None
                    self.busy = False
                    if value == "stopped":
                        self.gmail_auth_status.set("Stopped. Check Google browser and stored accounts.")
                        self.write("Gmail connection stopped. Any account already authorised remains connected; permission was not revoked.")
                    elif value == "completed":
                        self.gmail_auth_status.set("Gmail connection sequence finished.")
                    else:
                        self.gmail_auth_status.set("Gmail connection stopped; check Activity.")
                    for button in self.buttons:
                        button.state(["!disabled"])
                elif kind == "redeem_updated":
                    self.refresh_redeem()
                elif kind == "history_updated":
                    self.refresh_history()
                elif kind == "owner_ended":
                    self.owner_requested = False
                elif kind == "finished":
                    if value == self.operation_id and self.gmail_auth_runner is None:
                        self.busy = False
                        self.operation_future = None
                        if self.gmail_auth_status.get().startswith("Stopping current"):
                            self.gmail_auth_status.set("Operation stopped.")
                        for button in self.buttons:
                            button.state(["!disabled"])
        except queue.Empty:
            pass
        if not self._closing:
            self._drain_id = self.root.after(100, self.drain)

    def emit(self, kind, value):
        self.events.put((kind, value))

    def submit(self, coro):
        if self.busy:
            coro.close()
            return
        self.busy = True
        self.operation_id += 1
        operation_id = self.operation_id
        for button in self.buttons:
            button.state(["disabled"])

        async def run():
            try:
                await coro
            except Exception as exc:
                # Telegram errors may include sensitive input; show the type only.
                self.emit("log", "Operation failed: " + type(exc).__name__ + ". Check your input or try again later.")
            finally:
                self.emit("finished", operation_id)

        self.operation_future = asyncio.run_coroutine_threadsafe(run(), self.loop)
        self.operation_future.add_done_callback(lambda future: self.emit("finished", operation_id) if future.cancelled() else None)

    def load_flow_settings(self):
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("gmails", []), list) or not isinstance(data.get("oauth_file", ""), str):
                raise ValueError("Invalid Gmail settings.")
            rows = []
            for row in data.get("gmails", []):
                email = normalise_email(row.get("email"))
                raw_count = row.get("count", 1)
                if isinstance(raw_count, bool) or not (isinstance(raw_count, int) or isinstance(raw_count, str) and raw_count.isdigit()):
                    raise ValueError("Invalid Gmail count.")
                count = int(raw_count)
                if not 1 <= count <= 100 or any(item["email"] == email for item in rows):
                    raise ValueError("Invalid or duplicate Gmail settings.")
                rows.append({"email": email, "count": count})
            self.oauth_file.set(data.get("oauth_file", ""))
            self.gmail_accounts = rows
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError, AttributeError):
            self.settings_error = True

    def save_flow_settings(self, *, accounts=None, oauth_file=None):
        if self.settings_error:
            messagebox.showerror("Gmail settings", "Existing local Gmail settings could not be read safely. Back up and review the settings file before changing it.")
            return False
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            temporary = SETTINGS_FILE.with_suffix(".tmp")
            with temporary.open("w", encoding="utf-8") as stream:
                json.dump({"oauth_file": self.oauth_file.get() if oauth_file is None else oauth_file,
                           "gmails": self.gmail_accounts if accounts is None else accounts}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, SETTINGS_FILE)
            return True
        except OSError:
            messagebox.showerror("Gmail settings", "Could not save local Gmail settings; no changes were applied.")
            return False

    def refresh_gmails(self):
        import keyring
        selected = self.gmail_view.selection()
        self.gmail_view.delete(*self.gmail_view.get_children())
        for row in self.gmail_accounts:
            try:
                connected = bool(keyring.get_password("MuseLocalGmail", row["email"]))
            except Exception:
                connected = False
            self.gmail_view.insert("", "end", iid=row["email"], text=row["email"], values=(row["count"], "Stored" if connected else "Not connected"))
        keep = [email for email in selected if self.gmail_view.exists(email)]
        if keep:
            self.gmail_view.selection_set(*keep)
        self.gmail_selection_info.set(str(len(keep)) + " selected")

    def select_all_gmails(self):
        self.gmail_view.selection_set(*self.gmail_view.get_children())

    def clear_gmail_selection(self):
        self.gmail_view.selection_remove(*self.gmail_view.selection())

    def apply_selected_count(self):
        try:
            updated = update_selected_counts(self.gmail_accounts, self.gmail_view.selection(), int(self.gmail_count.get()))
        except ValueError as exc:
            messagebox.showerror("Gmail", str(exc) or "Enter a valid count.")
            return
        if not self.save_flow_settings(accounts=updated):
            return
        self.gmail_accounts = updated
        self.refresh_gmails()
        self.write("Updated the account count for the selected Gmail rows.")

    def select_oauth_file(self):
        file = filedialog.askopenfilename(title="Select Google OAuth Desktop client JSON", filetypes=[("JSON", "*.json")])
        if not file:
            return
        try:
            validate_desktop_client(file)
        except ValueError as exc:
            messagebox.showerror("OAuth client", str(exc))
            return
        if self.save_flow_settings(oauth_file=file):
            self.oauth_file.set(file)

    def refresh_redeem(self):
        self.redeem_view.delete(*self.redeem_view.get_children())
        if not self.redeem_store:
            return
        state = self.redeem_store.rows()
        for row in state["codes"]:
            if row["status"] == "full":
                remaining = "0"
            elif row["baseline"] is None:
                remaining = "Unknown"
            else:
                remaining = str(max(0, row["limit"] - row["baseline"] - row["confirmed"]))
            used = "Local " + str(row["confirmed"]) if row["baseline"] is None else str(row["baseline"] + row["confirmed"])
            checked = str(row.get("checked_at") or "Never")[:16].replace("T", " ")
            self.redeem_view.insert("", "end", iid=row["code"], text=row["code"], values=(used, remaining, row["status"], checked))

    def add_redeem_code(self):
        if not self.redeem_store:
            messagebox.showerror("Invite codes", "Local redeem history could not be opened. Review it before continuing.")
            return
        try:
            added = self.redeem_store.add_many(self.redeem_input.get(), limit=3)
            self.redeem_input.delete(0, "end")
            self.refresh_redeem()
            self.write("Added " + str(added) + " new invite code(s).")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Invite codes", str(exc))

    def review_redeem(self):
        if not self.redeem_store:
            return
        pending = self.redeem_store.rows().get("pending")
        if not pending:
            messagebox.showinfo("Invite codes", "There is no pending redemption to review.")
            return
        result = messagebox.askyesnocancel("Review pending redemption", "After checking Muse manually: was the pending code definitely redeemed successfully?\n\nYes: count success.\nNo: confirmed not redeemed; allow retry.\nCancel: keep paused.")
        if result is None:
            return
        try:
            self.redeem_store.resolve(pending["code"], "success" if result else "not_redeemed")
            self.refresh_redeem()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Invite codes", str(exc))

    def mark_redeem_full(self):
        if not self.redeem_store:
            return
        pending = self.redeem_store.rows().get("pending")
        if not pending:
            messagebox.showinfo("Invite codes", "There is no pending redemption to review.")
            return
        if messagebox.askyesno("Review pending redemption", "Have you verified in Muse that this pending code has no remaining uses? Mark it full?"):
            try:
                self.redeem_store.resolve(pending["code"], "full")
                self.refresh_redeem()
            except (OSError, ValueError) as exc:
                messagebox.showerror("Invite codes", str(exc))

    def open_owner(self):
        if self.owner_requested or self.account_running or self.busy:
            messagebox.showinfo("Invite panel", "Close the existing owner browser or finish the current action first.")
            return
        node = shutil.which("node")
        if not node or not INVITE_WORKER.is_file() or not (ACCOUNT_DIR / "node_modules" / "playwright" / "package.json").is_file():
            messagebox.showerror("Invite panel", "Run Start-Account-Test.bat to install browser dependencies first.")
            return
        if not messagebox.askyesno("Owner account", "A separate browser will open. Sign in only to an account you own or are authorised to use, then open its Invite friends panel. Its local browser profile can retain your session. Continue?"):
            return
        self.owner_requested = True
        self.owner_stop_requested = False
        asyncio.run_coroutine_threadsafe(self.owner_browser(node), self.loop)

    async def owner_browser(self, node):
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(node, str(INVITE_WORKER), cwd=str(ACCOUNT_DIR),
                                                        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.DEVNULL, **subprocess_flags())
            self.owner_process = proc
            if self.owner_stop_requested:
                proc.stdin.close()
                await proc.wait()
                return
            proc.stdin.write(b'{"action":"open"}\n')
            await proc.stdin.drain()
            async for line in proc.stdout:
                event = json.loads(line.decode())
                if event.get("type") == "opened":
                    self.emit("log", "Owner browser open. Sign in and open Invite friends, then select Read invite panel.")
                elif event.get("type") == "panel":
                    try:
                        self.redeem_store.sync_remaining(event.get("code"), event.get("remaining"))
                        self.emit("redeem_updated", None)
                        self.emit("log", "Invite panel count updated for the matching code.")
                    except (OSError, ValueError, AttributeError):
                        self.emit("log", "Panel count was not applied. Check that the code is in the list and no redemption is pending.")
                elif event.get("type") == "not_found":
                    self.emit("log", "Invite panel was not recognised. Open the owner's Invite friends panel and try again.")
                else:
                    self.emit("log", "Owner browser could not complete the request. Check the open browser.")
            await proc.wait()
        except Exception as exc:
            self.emit("log", "Owner browser error: " + type(exc).__name__ + ".")
        finally:
            if proc and proc.returncode is None:
                proc.stdin.close()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=15)
                except asyncio.TimeoutError:
                    self.emit("log", "Owner browser did not close; check it manually.")
            self.owner_process = None
            self.emit("owner_ended", None)

    def read_owner(self):
        async def send():
            if self.owner_process and self.owner_process.returncode is None:
                try:
                    self.owner_process.stdin.write(b'{"action":"read"}\n')
                    await self.owner_process.stdin.drain()
                except (BrokenPipeError, ConnectionResetError):
                    self.emit("log", "Owner browser is closed.")
            else:
                self.emit("log", "Open the owner account browser first.")
        asyncio.run_coroutine_threadsafe(send(), self.loop)

    def close_owner(self):
        asyncio.run_coroutine_threadsafe(self.stop_owner(), self.loop)

    async def stop_owner(self):
        self.owner_stop_requested = True
        for _ in range(50):
            if self.owner_process or not self.owner_requested:
                break
            await asyncio.sleep(0.1)
        proc = self.owner_process
        if proc and proc.returncode is None:
            try:
                proc.stdin.write(b'{"action":"close"}\n')
                await proc.stdin.drain()
                await asyncio.wait_for(proc.wait(), timeout=15)
            except (BrokenPipeError, ConnectionResetError, asyncio.TimeoutError):
                self.emit("log", "Owner browser did not confirm closure.")

    def add_gmail(self):
        try:
            emails = parse_gmail_list(self.gmail_input.get("1.0", "end"))
            count = int(self.gmail_count.get())
            if not 1 <= count <= 100:
                raise ValueError("Accounts each must be between 1 and 100.")
        except ValueError as exc:
            messagebox.showerror("Gmail", str(exc) or "Enter an account count between 1 and 100.")
            return
        updated = [dict(row) for row in self.gmail_accounts]
        existing = {row["email"]: row for row in updated}
        changed = sum(1 for email in emails if email in existing and existing[email]["count"] != count)
        if changed and not messagebox.askyesno("Update Gmail counts", f"Apply {count} account(s) each to {changed} Gmail(s) already in the list?"):
            return
        for email in emails:
            if email in existing:
                existing[email]["count"] = count
            else:
                updated.append({"email": email, "count": count})
        if not self.save_flow_settings(accounts=updated):
            return
        self.gmail_accounts = updated
        self.refresh_gmails()
        self.gmail_view.selection_set(*emails)
        self.gmail_input.delete("1.0", "end")
        self.write("Added or updated " + str(len(emails)) + " Gmail address(es). Authorise each Gmail separately.")

    def import_gmails(self):
        file = filedialog.askopenfilename(title="Import Gmail list", filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not file:
            return
        try:
            path = Path(file)
            if path.stat().st_size > 1024 * 1024:
                raise ValueError("The Gmail list must be 1 MB or smaller.")
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError, ValueError) as exc:
            messagebox.showerror("Import Gmail list", str(exc))
            return
        self.gmail_input.delete("1.0", "end")
        self.gmail_input.insert("1.0", text)
        self.add_gmail()

    def edit_gmail(self):
        selected = self.gmail_view.selection()
        if len(selected) != 1:
            messagebox.showinfo("Gmail", "Select exactly one Gmail, or use Apply count to selected for multiple rows.")
            return
        row = next((item for item in self.gmail_accounts if item["email"] == selected[0]), None)
        if not row:
            return
        self.gmail_input.delete("1.0", "end")
        self.gmail_input.insert("1.0", row["email"])
        self.gmail_count.set(str(row["count"]))

    def remove_gmail(self):
        selected = self.gmail_view.selection()
        if selected and messagebox.askyesno("Remove Gmails", "Remove " + str(len(selected)) + " selected Gmail(s) from the list? Google permissions will not be revoked."):
            chosen = set(selected)
            updated = [row for row in self.gmail_accounts if row["email"] not in chosen]
            if not self.save_flow_settings(accounts=updated):
                return
            self.gmail_accounts = updated
            self.refresh_gmails()
            self.write("Removed from the list; existing Google permission was not revoked.")

    def authorise_gmail(self):
        selected = self.gmail_view.selection()
        if not selected:
            messagebox.showerror("Gmail", "Select one or more Gmail rows first.")
            return
        chosen = set(selected)
        emails = [row["email"] for row in self.gmail_accounts if row["email"] in chosen]
        self.authorise_gmails(emails, skip_connected=len(emails) > 1)

    def authorise_all_gmails(self):
        if not self.gmail_accounts:
            messagebox.showerror("Gmail", "Add Gmail addresses first.")
            return
        self.authorise_gmails([row["email"] for row in self.gmail_accounts], skip_connected=True)

    def authorise_gmails(self, emails, *, skip_connected):
        if not self.oauth_file.get() or not Path(self.oauth_file.get()).is_file():
            messagebox.showerror("Gmail", "Select the Google OAuth Desktop client JSON first.")
            return
        if not messagebox.askyesno("Gmail access", "Google will ask for read-only access to each Gmail inbox. This can include all messages, not only OTPs. You must approve each account separately. Continue?"):
            return
        client_file = self.oauth_file.get()
        self.busy = True
        for button in self.buttons:
            button.state(["disabled"])
        self.write("Google sign-in may open once per Gmail. Approve each requested account within 3 minutes.")
        self.gmail_auth_status.set("Starting Gmail connection...")
        runner = GmailAuthRunner()
        self.gmail_auth_runner = runner
        def notify(status, index, total, email, error):
            if status == "starting":
                self.emit("gmail_auth_status", "Connecting Gmail " + str(index) + "/" + str(total) + "...")
                self.emit("log", "Connect Gmail " + str(index) + "/" + str(total) + " in the Google browser window.")
            elif status == "connected":
                self.emit("gmail_connected", email)
            elif status == "already_connected":
                self.emit("log", "Gmail " + str(index) + "/" + str(total) + " already has stored credentials.")
            else:
                self.emit("log", "Gmail connection stopped: " + error + ". Check the selected account, consent and Test users list.")
        def run():
            try:
                outcome = runner.run(emails, client_file, skip_connected=skip_connected, notify=notify)
            except Exception as exc:
                outcome = "stopped" if runner.cancelled.is_set() else "error"
                if outcome == "error":
                    self.emit("log", "Gmail connection stopped: " + type(exc).__name__ + ".")
            finally:
                self.emit("gmail_auth_finished", outcome)
        self.gmail_auth_thread = threading.Thread(target=run, daemon=True)
        self.gmail_auth_thread.start()

    def stop_current(self):
        if self.gmail_auth_runner:
            self.gmail_auth_status.set("Stopping Gmail connection...")
            self.gmail_auth_runner.stop()
        elif self.account_running:
            self.gmail_auth_status.set("Stopping account flow...")
            self.stop_account()
        elif self.busy and self.operation_future and not self.operation_future.done():
            self.gmail_auth_status.set("Stopping current operation...")
            self.operation_future.cancel()
            self.write("Stop requested. A Telegram action may already have completed.")
        else:
            messagebox.showinfo("Stop", "No stoppable operation is running.")

    def import_vpn(self):
        if self.account_running:
            messagebox.showinfo("VPN", "Finish or stop the account flow before changing its VPN list.")
            return
        if self.vpn_requested:
            messagebox.showinfo("VPN", "Disconnect the active VPN test before changing its file list.")
            return
        selection = messagebox.askyesnocancel("Import Proton files", "Yes: select one or more files.\nNo: select a folder.\nCancel: go back.")
        if selection is None:
            return
        if selection:
            files = list(filedialog.askopenfilenames(title="Select OpenVPN files", filetypes=[("OpenVPN configurations", "*.ovpn")]))
        else:
            folder = filedialog.askdirectory(title="Select folder with OpenVPN files")
            try:
                files = sorted(str(p) for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() == ".ovpn") if folder else []
            except OSError:
                messagebox.showerror("VPN files", "Could not read the selected folder.")
                return
        if not files:
            messagebox.showinfo("VPN files", "No .ovpn files were selected.")
            return
        if len(files) > 1001:
            messagebox.showerror("VPN files", "Import at most 1001 VPN files at a time.")
            return
        self.vpn_files = files
        self.set_vpn_index(0)
        self.write("Imported " + str(len(files)) + " configuration(s). Use Choose VPN to search and select.")

    def set_vpn_index(self, index):
        if 0 <= index < len(self.vpn_files):
            self.vpn_index = index
            self.vpn_label.set(Path(self.vpn_files[index]).name)

    def choose_vpn(self):
        if self.account_running or self.vpn_requested:
            messagebox.showinfo("VPN", "Stop the current account or VPN test before selecting another VPN.")
            return
        if not self.vpn_files:
            messagebox.showinfo("VPN", "Import VPN files or a folder first.")
            return
        if self.vpn_picker:
            self.vpn_picker.window.lift()
            return
        self.vpn_picker = VPNPicker(self.root, self.vpn_files, self.vpn_index, self.set_vpn_index,
                                    lambda: setattr(self, "vpn_picker", None))

    def connect_vpn(self):
        if self.account_running:
            messagebox.showinfo("VPN", "Stop or finish the account test first.")
            return
        if self.vpn_requested:
            messagebox.showinfo("VPN", "A VPN test is already active. Disconnect it first.")
            return
        if self.owner_requested:
            messagebox.showerror("VPN", "Close the owner browser before changing VPN connections.")
            return
        index = self.vpn_index
        if index < 0 or index >= len(self.vpn_files):
            messagebox.showerror("VPN", "Import and select an OpenVPN file first.")
            return
        node = shutil.which("node")
        if not node or not VPN_BRIDGE.is_file():
            messagebox.showerror("VPN", "Node.js 20+ and the complete combined test package are required.")
            return
        default_bin = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "OpenVPN" / "bin" / "openvpn.exe"
        binary = str(default_bin) if default_bin.is_file() else shutil.which("openvpn")
        if not binary:
            binary = filedialog.askopenfilename(title="Select openvpn.exe", filetypes=[("OpenVPN program", "openvpn.exe")])
        if not binary:
            return
        user = simpledialog.askstring("Proton VPN", "Proton OpenVPN username:", parent=self.root)
        password = simpledialog.askstring("Proton VPN", "Proton OpenVPN password:", parent=self.root, show="*") if user else None
        if not user or not password:
            return
        self.vpn_requested = True
        self.vpn_stop_requested = False
        self.vpn_status.set("VPN: Starting...")
        asyncio.run_coroutine_threadsafe(self.start_vpn(node, binary, self.vpn_files[index], user, password), self.loop)

    async def start_vpn(self, node, binary, file, user, password):
        proc = None
        last_state = None
        try:
            flags = subprocess_flags()
            proc = await asyncio.create_subprocess_exec(node, str(VPN_BRIDGE), stdin=asyncio.subprocess.PIPE,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                        **flags)
            self.vpn_process = proc
            if self.vpn_stop_requested:
                proc.stdin.close()
                await proc.wait()
                return
            command = {"action": "start", "file": file, "bin": binary, "user": user, "pass": password}
            proc.stdin.write((json.dumps(command) + "\n").encode())
            await proc.stdin.drain()
            async for line in proc.stdout:
                response = json.loads(line.decode())
                state = response.get("status")
                last_state = state
                if state == "connecting":
                    self.emit("vpn_status", "VPN: Connecting...")
                elif state == "connected":
                    self.emit("vpn_status", "VPN: Connected")
                    self.emit("log", "OpenVPN reports connected. Public IP and routing are not verified.")
                elif state == "failed":
                    self.emit("vpn_status", "VPN: Connection failed")
                    self.emit("log", "VPN connection failed. Check the config, OpenVPN credentials and administrator rights.")
                elif state == "lost":
                    self.emit("vpn_status", "VPN: Connection lost")
                    self.emit("log", "VPN connection was lost. Stop the test and check the VPN.")
                elif state == "stopped":
                    self.emit("vpn_status", "VPN: Disconnected")
            await proc.wait()
        except Exception as exc:
            self.emit("vpn_status", "VPN: Error")
            self.emit("log", "VPN test failed: " + type(exc).__name__ + ".")
        finally:
            if proc and proc.returncode is None:
                try:
                    proc.stdin.close()
                    await asyncio.wait_for(proc.wait(), timeout=40)
                except asyncio.TimeoutError:
                    self.emit("log", "VPN worker did not exit. Check OpenVPN before continuing.")
            if last_state is None:
                self.emit("vpn_status", "VPN: Error")
                self.emit("log", "VPN worker could not start. Check Node.js and the complete package.")
            self.vpn_process = None
            self.emit("vpn_ended", None)

    def disconnect_vpn(self):
        if self.account_running:
            messagebox.showinfo("VPN", "Use Stop account test while an account test is running.")
            return
        asyncio.run_coroutine_threadsafe(self.stop_vpn(), self.loop)

    async def stop_vpn(self):
        self.vpn_stop_requested = True
        for _ in range(50):
            if self.vpn_process or not self.vpn_requested:
                break
            await asyncio.sleep(0.1)
        proc = self.vpn_process
        if not proc or proc.returncode is not None:
            return
        try:
            proc.stdin.write(b'{"action":"stop"}\n')
            await proc.stdin.drain()
            await asyncio.wait_for(proc.wait(), timeout=40)
        except (BrokenPipeError, ConnectionResetError, asyncio.TimeoutError):
            self.emit("log", "VPN did not confirm disconnect. Check OpenVPN before continuing.")

    def start_account(self):
        if self.account_running or self.busy:
            messagebox.showinfo("Account test", "Wait for the current operation to finish.")
            return
        if self.vpn_requested:
            messagebox.showerror("Account test", "Disconnect the connection-test VPN first. The account test controls its own VPN.")
            return
        if self.owner_requested:
            messagebox.showerror("Account flow", "Close the owner browser before starting the account flow.")
            return
        index = self.vpn_index
        if index < 0 or index >= len(self.vpn_files):
            messagebox.showerror("Account test", "Import and select a tested Proton .ovpn file first.")
            return
        node = shutil.which("node")
        if not node or not ACCOUNT_WORKER.is_file() or not (ACCOUNT_DIR / "node_modules" / "playwright" / "package.json").is_file():
            messagebox.showerror("Account test", "Run Start-Account-Test.bat from the complete package to install the browser dependencies.")
            return
        if not self.client:
            messagebox.showerror("Account test", "Connect your Telegram session first.")
            return
        if not self.gmail_accounts:
            messagebox.showerror("Account flow", "Add and connect at least one Gmail account first.")
            return
        try:
            accounts = selected_accounts(self.gmail_accounts, self.gmail_view.selection(), selected_only=self.run_selected_only.get())
        except ValueError as exc:
            messagebox.showerror("Account flow", str(exc))
            return
        try:
            if needs_review(load_attempts(HISTORY_FILE)):
                messagebox.showerror("Account flow", "A previous account attempt is unresolved. Check it and mark it reviewed before starting another batch.")
                return
        except (OSError, ValueError):
            messagebox.showerror("Account flow", "Local account history could not be read safely. Review it before starting.")
            return
        redeem_enabled = self.redeem_enabled.get()
        if redeem_enabled and (not self.redeem_store or not self.redeem_store.rows()["codes"] or self.redeem_store.rows()["pending"]):
            messagebox.showerror("Invite codes", "Add a code and resolve any pending redemption before starting.")
            return
        try:
            gap_seconds = int(self.gap_seconds.get())
            if not 0 <= gap_seconds <= 3600:
                raise ValueError()
        except ValueError:
            messagebox.showerror("Account flow", "Enter a gap from 0 to 3600 seconds.")
            return
        total = sum(row["count"] for row in accounts)
        scope = "SELECTED" if self.run_selected_only.get() else "ALL listed"
        if not messagebox.askyesno("Real account flow", f"This will attempt up to {total} real account(s), using {len(accounts)} {scope} Gmail account(s) in list order. Signup starts with the app-managed VPN off; if a waitlist appears the app tries imported VPN files. Disconnect any other VPN yourself. A config change does not guarantee a new IP. Additional verification, profile details, or uncertain results stop the flow. Continue?"):
            return
        default_bin = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "OpenVPN" / "bin" / "openvpn.exe"
        binary = str(default_bin) if default_bin.is_file() else shutil.which("openvpn")
        if not binary:
            binary = filedialog.askopenfilename(title="Select openvpn.exe", filetypes=[("OpenVPN program", "openvpn.exe")])
        if not binary:
            return
        user = simpledialog.askstring("Proton VPN", "Proton OpenVPN username:", parent=self.root)
        password = simpledialog.askstring("Proton VPN", "Proton OpenVPN password:", parent=self.root, show="*") if user else None
        if not user or not password:
            return
        self.account_running = True
        self.account_stopped = False
        for button in self.buttons:
            button.state(["disabled"])
        domain = choose_domain(self.domain.get())
        configs = list(self.vpn_files)
        self.account_future = asyncio.run_coroutine_threadsafe(self.account_batch(node, binary, configs, index, user, password, domain, accounts, redeem_enabled, gap_seconds), self.loop)

    async def account_address(self, domain):
        addresses = []
        def report(kind, value):
            if kind == "address":
                addresses.append(value)
            elif kind == "log":
                self.emit("log", value)
        await request_address(self.client, BOT, domain, report)
        if not addresses:
            raise RuntimeError("Fake Mail did not return an address.")
        return addresses[0]

    def save_account_event(self, event):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(HISTORY_FILE), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(event) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        self.emit("history_updated", None)

    def refresh_history(self):
        try:
            self.history_rows = load_attempts(HISTORY_FILE)
        except (OSError, ValueError):
            self.history_rows = []
            self.write("Account history could not be read safely. New runs will be blocked.")
        self.history_view.delete(*self.history_view.get_children())
        for index, row in enumerate(self.history_rows):
            self.history_view.insert("", "end", iid=str(index), text=row.get("signup", ""),
                                     values=(row.get("target", ""), row.get("status", "unknown")))

    def review_account(self):
        selected = self.history_view.selection()
        if not selected:
            messagebox.showinfo("Account history", "Select a row to review.")
            return
        row = self.history_rows[int(selected[0])]
        if row.get("status") in ("created", "reviewed"):
            return
        if messagebox.askyesno("Manual review", "Have you checked the actual account, email state and any pending redemption? Marking reviewed only unblocks future runs; it does not finish or change the account."):
            try:
                self.save_account_event({"run": row["run"], "status": "reviewed"})
            except OSError:
                messagebox.showerror("Account history", "Could not save the review status.")

    async def account_otp(self, inbox, address, after):
        cutoff = datetime.fromisoformat(after.replace("Z", "+00:00")).timestamp() * 1000
        deadline = asyncio.get_running_loop().time() + 120
        gmail_lookup = None
        while not self.account_stopped and asyncio.get_running_loop().time() < deadline:
            try:
                if inbox == "creator":
                    if gmail_lookup is None:
                        gmail_lookup = asyncio.create_task(asyncio.to_thread(find_gmail_otp, address, cutoff))
                        gmail_lookup.add_done_callback(lambda task: task.exception() if not task.cancelled() else None)
                    try:
                        code = await asyncio.wait_for(asyncio.shield(gmail_lookup), timeout=10)
                    except asyncio.TimeoutError:
                        continue
                    gmail_lookup = None
                    if code:
                        return code
                elif inbox == "otp":
                    messages = await asyncio.wait_for(self.client.get_messages(BOT, limit=100), timeout=10)
                    found = select_otp(messages, address, cutoff)
                    if found:
                        return found["code"]
                else:
                    return None
            except Exception:
                gmail_lookup = None
                pass
            await asyncio.sleep(5)
        return None

    async def account_batch(self, node, binary, configs, start_index, user, password, domain, accounts, redeem_enabled, gap_seconds):
        try:
            if not await self.require_client():
                return
            async def validate(email):
                await asyncio.wait_for(asyncio.to_thread(verify_gmail, email), timeout=40)
            async def run_one(email, ordered_configs):
                return await self.account_test(node, binary, ordered_configs, user, password, domain, email, redeem_enabled)
            await run_batch(accounts, configs, start_index, validate=validate, run_one=run_one,
                            is_stopped=lambda: self.account_stopped, log=lambda message: self.emit("log", message), gap_seconds=gap_seconds)
        finally:
            self.emit("account_ended", None)

    async def account_test(self, node, binary, configs, user, password, domain, signup, redeem_enabled):
        proc = None
        result_received = False
        finished_received = False
        result_status = "needs_review"
        result_error = ""
        used_vpn_config = None
        run_id = datetime.now(timezone.utc).isoformat()
        try:
            if not await self.require_client():
                return result_status
            if self.account_stopped:
                return result_status
            self.emit("log", "Preparing a target Fake Mail address...")
            target = await self.account_address(domain)
            self.save_account_event({"run": run_id, "status": "prepared", "signup": signup, "target": target})
            if signup.lower() == target.lower():
                raise RuntimeError("The bot returned the same address twice; the test was not started.")
            if self.account_stopped:
                return result_status
            self.emit("log", "Addresses saved locally: " + str(HISTORY_FILE))
            worker_env = os.environ.copy()
            worker_env["MUSE_BASE_URL"] = "https://muse.ai"
            proc = await asyncio.create_subprocess_exec(node, str(ACCOUNT_WORKER), cwd=str(ACCOUNT_DIR),
                                                        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.DEVNULL, env=worker_env, **subprocess_flags())
            self.account_process = proc
            if self.account_stopped:
                proc.stdin.close()
                await proc.wait()
                return result_status
            command = {"action": "start", "config": configs[0], "fallbackConfigs": configs[1:], "bin": binary, "user": user, "pass": password,
                       "signupEmail": signup, "targetEmail": target, "redeemEnabled": redeem_enabled}
            self.save_account_event({"run": run_id, "status": "started", "signup": signup, "target": target})
            proc.stdin.write((json.dumps(command) + "\n").encode())
            await proc.stdin.drain()
            async for line in proc.stdout:
                event = json.loads(line.decode())
                if event.get("type") == "progress":
                    self.emit("log", event.get("message", ""))
                elif event.get("type") == "vpn_status":
                    label = {"connecting": "Connecting...", "connected": "Connected", "disconnected": "Disconnected", "failed": "Connection failed", "lost": "Connection lost"}.get(event.get("status"), "Unknown")
                    self.emit("vpn_status", "VPN: " + label)
                elif event.get("type") == "otp":
                    self.emit("log", "Waiting for a fresh Meta code in " + ("Gmail" if event.get("inbox") == "creator" else "Telegram") + "...")
                    code = await self.account_otp(event.get("inbox"), event["address"], event["after"])
                    response = {"action": "otp", "id": event["id"], "code": code or ""}
                    try:
                        proc.stdin.write((json.dumps(response) + "\n").encode())
                        await proc.stdin.drain()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                elif event.get("type") in ("redeem_next", "redeem_result"):
                    try:
                        if event["type"] == "redeem_next":
                            answer = self.redeem_store.reserve(target)
                        else:
                            self.redeem_store.resolve(event.get("code"), event.get("outcome"))
                            answer = {"status": "saved"}
                        self.emit("redeem_updated", None)
                    except (OSError, ValueError, KeyError, TypeError):
                        answer = {"status": "error"}
                    try:
                        proc.stdin.write((json.dumps({"action": "redeem_reply", "id": event["id"], **answer}) + "\n").encode())
                        await proc.stdin.drain()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                elif event.get("type") == "manual_captcha":
                    self.emit("manual_captcha", event.get("id"))
                elif event.get("type") == "captcha_auto_resumed":
                    self.emit("captcha_auto_resumed", event.get("id"))
                elif event.get("type") == "result":
                    result_status = event.get("status", "needs_review")
                    result_error = event.get("error", "")
                    used_vpn_config = event.get("vpnConfig")
                    result_received = True
                elif event.get("type") == "finished":
                    finished_received = True
            exit_code = await asyncio.wait_for(proc.wait(), timeout=30)
            result_status = final_worker_status(result_status if result_received else None, finished_received, exit_code)
            self.save_account_event({"run": run_id, "status": result_status, "signup": signup, "target": target})
            if result_status == "needs_review" and (not result_received or not finished_received or exit_code != 0):
                self.emit("log", "Worker completion was not confirmed. Check the account and local history before retrying.")
            else:
                self.emit("log", "Account test result: " + result_status + ". " + result_error)
            used_config = used_vpn_config if isinstance(used_vpn_config, str) and used_vpn_config in configs else None
            return {"status": result_status, "vpn_config": used_config}
        except Exception as exc:
            self.emit("log", "Account test stopped: " + type(exc).__name__ + ". Check local history before retrying.")
            return "needs_review"
        finally:
            if proc and proc.returncode is None:
                try:
                    proc.stdin.close()
                    await asyncio.wait_for(proc.wait(), timeout=120)
                except asyncio.TimeoutError:
                    self.emit("log", "Account worker did not exit. Check browser and OpenVPN before continuing.")
            self.account_process = None
            self.emit("vpn_status", "VPN: Account test ended")

    def stop_account(self):
        if self.account_running:
            self.account_stopped = True
            asyncio.run_coroutine_threadsafe(self.stop_account_async(), self.loop)

    def resume_captcha(self):
        if self.manual_request_id is None:
            messagebox.showinfo("CAPTCHA", "No CAPTCHA is currently waiting.")
            return
        request_id = self.manual_request_id
        self.manual_request_id = None
        async def send():
            if self.account_process and self.account_process.returncode is None:
                try:
                    self.account_process.stdin.write((json.dumps({"action": "manual_resume", "id": request_id}) + "\n").encode())
                    await self.account_process.stdin.drain()
                except (BrokenPipeError, ConnectionResetError):
                    self.emit("log", "The account worker closed before CAPTCHA resume.")
        asyncio.run_coroutine_threadsafe(send(), self.loop)

    async def stop_account_async(self):
        if self.account_process and self.account_process.returncode is None:
            try:
                self.account_process.stdin.write(b'{"action":"stop"}\n')
                await self.account_process.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                pass
        self.emit("log", "Stop requested. The account may still need manual review.")

    def connect(self):
        api_id = self.entries["api_id"].get().strip()
        api_hash = self.entries["api_hash"].get().strip()
        phone = self.entries["phone"].get().strip()
        if not api_id.isdigit() or not api_hash or not phone.startswith("+"):
            messagebox.showerror("Missing setup", "Enter a numeric API ID, API hash, and phone number starting with +.")
            return
        self.submit(self.connect_async(int(api_id), api_hash, phone))

    async def connect_async(self, api_id, api_hash, phone):
        if self.client:
            await self.client.disconnect()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.client = TelegramClient(str(DATA_DIR / "telegram"), api_id, api_hash)
        await self.client.connect()
        self.phone = phone
        self.needs_password = False
        if await self.client.is_user_authorized():
            self.emit("status", "Telegram: Connected")
            self.emit("log", "Existing Telegram session connected. Start @fakemailbot in Telegram if you have not already.")
        else:
            await self.client.send_code_request(phone)
            self.emit("status", "Telegram: Login code requested")
            self.emit("log", "Enter the Telegram login code and select Sign in. Enter your 2-step password if Telegram requests it.")

    def sign_in(self):
        code = self.entries["code"].get().strip()
        password = self.entries["password"].get()
        if not self.client or not code:
            messagebox.showerror("Login", "Connect first and enter the Telegram login code.")
            return
        self.submit(self.sign_in_async(code, password))

    async def sign_in_async(self, code, password):
        try:
            if self.needs_password:
                if not password:
                    self.emit("log", "Enter your Telegram 2-step password and select Sign in.")
                    return
                await self.client.sign_in(password=password)
            else:
                await self.client.sign_in(self.phone, code)
        except SessionPasswordNeededError:
            self.needs_password = True
            if not password:
                self.emit("log", "Telegram requires your 2-step password. Enter it and select Sign in again.")
                return
            await self.client.sign_in(password=password)
        self.needs_password = False
        self.emit("status", "Telegram: Connected")
        self.emit("log", "Telegram connected. Start @fakemailbot in Telegram before requesting an address.")

    def generate(self):
        self.submit(self.generate_async(choose_domain(self.domain.get())))

    async def require_client(self):
        if not self.client or not self.client.is_connected() or not await self.client.is_user_authorized():
            self.emit("log", "Connect and sign in to Telegram first.")
            return False
        return True

    async def generate_async(self, domain):
        if not await self.require_client():
            return
        self.emit("address", "")
        await request_address(self.client, BOT, domain, self.emit)

    def listen(self):
        address = self.address.get().strip()
        if "@" not in address:
            messagebox.showerror("Address needed", "Enter a Fake Mail address first.")
            return
        self.otp.set("Waiting for a new matching message...")
        self.submit(self.listen_async(address))

    async def listen_async(self, address):
        if not await self.require_client():
            return
        latest = await self.client.get_messages(BOT, limit=1)
        last_id = latest[0].id if latest else 0
        self.emit("log", "Listening started. Send a test email now; only new messages mentioning this address are checked.")
        for _ in range(60):
            await asyncio.sleep(2)
            messages = await self.client.get_messages(BOT, limit=100, min_id=last_id)
            for msg in reversed(messages):
                last_id = max(last_id, msg.id)
                if msg.out:
                    continue
                code = extract_otp(msg.raw_text or "", address)
                if code:
                    self.emit("otp", code)
                    self.emit("log", "A matching test code was found in a new bot message.")
                    return
        self.emit("otp", "No matching OTP found")
        self.emit("log", "Timed out. The bot message may not include the address and code as plain text.")

    def log_out(self):
        if messagebox.askyesno("Log out", "Log out this local Telegram session?"):
            self.submit(self.log_out_async())

    async def log_out_async(self):
        if self.client and self.client.is_connected():
            await self.client.log_out()
            self.client = None
            self.emit("status", "Telegram: Logged out")
            self.emit("log", "Local Telegram session logged out.")
        else:
            self.emit("log", "Connect the saved session before logging it out.")

    def close(self):
        if self._closing:
            return
        self._closing = True
        if self.gmail_auth_runner:
            self.gmail_auth_runner.stop()
            if self.gmail_auth_thread:
                self.gmail_auth_thread.join(timeout=5)
        if self._drain_id is not None:
            try:
                self.root.after_cancel(self._drain_id)
            except tk.TclError:
                pass
        async def shutdown():
            self.account_stopped = True
            if self.account_running:
                await self.stop_account_async()
            if self.account_future and not self.account_future.done():
                try:
                    await asyncio.wait_for(asyncio.wrap_future(self.account_future), timeout=120)
                except asyncio.TimeoutError:
                    self.emit("log", "Account worker did not exit. Check browser and OpenVPN.")
            await self.stop_vpn()
            await self.stop_owner()
            if self.client:
                await self.client.disconnect()
            current = asyncio.current_task()
            pending = [task for task in asyncio.all_tasks() if task is not current]
            for task in pending:
                task.cancel()
            if pending:
                try:
                    await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), timeout=5)
                except asyncio.TimeoutError:
                    pass
        future = asyncio.run_coroutine_threadsafe(shutdown(), self.loop)
        try:
            future.result(timeout=125)
        except Exception:
            pass
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.loop_thread.join(timeout=5)
        if not self.loop_thread.is_alive():
            self.loop.close()
        self.root.destroy()


def subprocess_flags():
    if os.name == "nt":
        import subprocess
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
