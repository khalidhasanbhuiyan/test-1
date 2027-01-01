import os
import asyncio
import tempfile
import threading
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(os.environ.get("RUN_UI_TESTS") == "1", "requires a desktop display")
class WorkflowUiTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import app as module
        self.module = module
        self.temp = tempfile.TemporaryDirectory()
        directory = Path(self.temp.name)
        self.patches = [patch.object(module, "DATA_DIR", directory),
                        patch.object(module, "SETTINGS_FILE", directory / "flow-settings.json"),
                        patch.object(module, "HISTORY_FILE", directory / "history.jsonl"),
                        patch("keyring.get_password", return_value=None),
                        patch.object(module.messagebox, "askyesno", return_value=True),
                        patch.object(module.messagebox, "showerror"),
                        patch.object(module.messagebox, "showinfo")]
        for item in self.patches:
            item.start()
        self.root = tk.Tk()
        self.app = module.App(self.root)
        self.root.update()

    def tearDown(self):
        self.app.close()
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_select_multiple_and_apply_count(self):
        self.app.gmail_input.insert("1.0", "one@gmail.com\ntwo@gmail.com\nthree@gmail.com")
        self.app.gmail_count.set("1")
        self.app.add_gmail()
        self.root.update()
        self.app.gmail_view.selection_set("one@gmail.com", "three@gmail.com")
        self.app.gmail_count.set("5")
        self.app.apply_selected_count()
        self.root.update()
        self.assertEqual([row["count"] for row in self.app.gmail_accounts], [5, 1, 5])
        self.assertEqual(set(self.app.gmail_view.selection()), {"one@gmail.com", "three@gmail.com"})
        self.assertTrue(self.app.run_selected_only.get())
        self.app.select_all_gmails()
        self.assertEqual(len(self.app.gmail_view.selection()), 3)
        self.app.clear_gmail_selection()
        self.assertEqual(len(self.app.gmail_view.selection()), 0)

    def test_connect_selected_uses_all_highlighted_rows(self):
        self.app.gmail_input.insert("1.0", "one@gmail.com\ntwo@gmail.com\nthree@gmail.com")
        self.app.add_gmail()
        self.root.update()
        self.app.gmail_view.selection_set("one@gmail.com", "three@gmail.com")
        with patch.object(self.app, "authorise_gmails") as connect:
            self.app.authorise_gmail()
        connect.assert_called_once_with(["one@gmail.com", "three@gmail.com"], skip_connected=True)

    def test_stop_interrupts_gmail_connection_and_reenables_controls(self):
        import tkinter as tk
        started = threading.Event()
        release = threading.Event()
        class FakeRunner:
            def __init__(self): self.cancelled = threading.Event()
            def run(self, emails, client_file, *, skip_connected, notify):
                started.set()
                if not release.wait(3): raise AssertionError("not stopped")
                return "stopped"
            def stop(self): self.cancelled.set(); release.set()
        self.app.gmail_input.insert("1.0", "one@gmail.com\ntwo@gmail.com")
        self.app.add_gmail()
        self.app.oauth_file.set(str(Path(__file__)))
        with patch.object(self.module, "GmailAuthRunner", FakeRunner):
            self.app.authorise_all_gmails()
            self.assertTrue(started.wait(2))
            self.assertTrue(self.app.busy)
            self.assertTrue(self.app.stop_current_button.instate(["!disabled"]))
            self.app.stop_current_button.invoke()
            waited = tk.BooleanVar(master=self.root, value=False)
            self.root.after(250, lambda: waited.set(True))
            self.root.wait_variable(waited)
        self.assertFalse(self.app.busy)
        self.assertIsNone(self.app.gmail_auth_runner)
        self.assertIn("Stopped", self.app.gmail_auth_status.get())

    def test_stop_current_requests_account_flow_stop(self):
        self.app.account_running = True
        with patch.object(self.app, "stop_account") as stop:
            self.app.stop_current()
        stop.assert_called_once_with()
        self.app.account_running = False

    def test_stop_cancels_other_pending_async_operation(self):
        import tkinter as tk
        self.app.submit(asyncio.sleep(60))
        self.assertTrue(self.app.busy)
        self.app.stop_current()
        waited = tk.BooleanVar(master=self.root, value=False)
        self.root.after(250, lambda: waited.set(True))
        self.root.wait_variable(waited)
        self.assertFalse(self.app.busy)

    def test_small_wheel_events_reach_canvas_before_spinbox_class(self):
        canvas = self.app.scroll_canvas
        widget = self.app.gmail_count
        start = canvas.yview()[0]
        original = widget.get()
        widget.event_generate("<MouseWheel>", delta=-1, x=4, y=4,
                              rootx=widget.winfo_rootx() + 4, rooty=widget.winfo_rooty() + 4)
        self.root.update()
        self.assertGreater(canvas.yview()[0], start)
        self.assertEqual(widget.get(), original)
        canvas.event_generate("<MouseWheel>", delta=1, x=4, y=4,
                              rootx=canvas.winfo_rootx() + 4, rooty=canvas.winfo_rooty() + 4)
        self.root.update()
        self.assertEqual(canvas.yview()[0], start)

    def test_touchpad_scrolls_list_then_page_at_list_boundary(self):
        self.app.gmail_input.insert("1.0", "\n".join("user" + str(i) + "@gmail.com" for i in range(15)))
        self.app.add_gmail()
        self.root.update()
        widget = self.app.gmail_view
        canvas = self.app.scroll_canvas
        def scroll_down():
            widget.event_generate("<MouseWheel>", delta=-1, x=8, y=8,
                                  rootx=widget.winfo_rootx() + 8, rooty=widget.winfo_rooty() + 8)
            self.root.update()
        start = canvas.yview()[0]
        scroll_down()
        self.assertGreater(widget.yview()[0], 0)
        self.assertEqual(canvas.yview()[0], start)
        widget.yview_moveto(1)
        self.root.update()
        scroll_down()
        self.assertGreater(canvas.yview()[0], start)

    def test_failed_settings_write_does_not_change_the_gmail_list(self):
        self.app.gmail_input.insert("1.0", "one@gmail.com")
        with patch.object(self.module.os, "replace", side_effect=OSError("disk error")):
            self.app.add_gmail()
        self.assertEqual(self.app.gmail_accounts, [])

    def test_damaged_settings_are_not_overwritten(self):
        self.module.SETTINGS_FILE.write_text("{invalid", encoding="utf-8")
        self.app.load_flow_settings()
        self.app.gmail_input.insert("1.0", "one@gmail.com")
        self.app.add_gmail()
        self.assertEqual(self.app.gmail_accounts, [])
        self.assertEqual(self.module.SETTINGS_FILE.read_text(encoding="utf-8"), "{invalid")

    def test_start_snapshots_only_selected_gmails(self):
        self.app.gmail_input.insert("1.0", "one@gmail.com\ntwo@gmail.com\nthree@gmail.com")
        self.app.add_gmail()
        self.root.update()
        self.app.gmail_view.selection_set("one@gmail.com", "three@gmail.com")
        self.app.vpn_files = ["sample.ovpn"]
        self.app.set_vpn_index(0)
        self.app.client = object()
        captured = []
        def schedule(coro, loop):
            captured.append(coro.cr_frame.f_locals["accounts"])
            coro.close()
            result = Future()
            result.set_result(None)
            return result
        with patch.object(self.module.Path, "is_file", return_value=True), \
             patch.object(self.module.shutil, "which", return_value="node"), \
             patch.object(self.module.simpledialog, "askstring", side_effect=["user", "password"]), \
             patch.object(self.module.asyncio, "run_coroutine_threadsafe", side_effect=schedule):
            self.app.start_account()
        self.assertEqual([row["email"] for row in captured[0]], ["one@gmail.com", "three@gmail.com"])
        self.app.account_running = False
        self.app.client = None

    def test_vpn_picker_scrolls_without_changing_selected_file(self):
        import tkinter as tk
        self.app.vpn_files = ["us-free-" + str(i).zfill(2) + ".ovpn" for i in range(119)]
        self.app.set_vpn_index(0)
        self.app.choose_vpn()
        self.root.update()
        picker = self.app.vpn_picker
        self.assertEqual(len(picker.tree.get_children()), 119)
        self.assertIn("119 matching", picker.count_label.get())
        start = picker.tree.yview()[0]
        picker.tree.event_generate("<MouseWheel>", delta=-120)
        self.root.update()
        self.assertGreater(picker.tree.yview()[0], start)
        self.assertEqual(picker.tree.selection(), ("0",))
        self.assertEqual(self.app.vpn_index, 0)
        position = picker.tree.yview()[0]
        picker.tree.event_generate("<B1-Leave>", x=-5, y=-5)
        waited = tk.BooleanVar(master=self.root, value=False)
        self.root.after(250, lambda: waited.set(True))
        self.root.wait_variable(waited)
        self.assertEqual(picker.tree.yview()[0], position)
        picker.tree.selection_set("80")
        self.root.update()
        picker.use_button.invoke()
        self.root.update()
        self.assertEqual(self.app.vpn_index, 80)
        self.assertIsNone(self.app.vpn_picker)

    def test_vpn_picker_search_and_cancel_preserve_existing_choice(self):
        self.app.vpn_files = ["ca-free-12.ovpn", "us-free-90.ovpn", "us-free-91.ovpn"]
        self.app.set_vpn_index(0)
        self.app.choose_vpn()
        self.root.update()
        picker = self.app.vpn_picker
        picker.query.set("us-free-90")
        self.root.update()
        self.assertIn("1 matching", picker.count_label.get())
        picker.tree.selection_set("1")
        picker.close()
        self.root.update()
        self.assertEqual(self.app.vpn_index, 0)
