"""Searchable VPN list with direct, user-controlled scrolling."""
from pathlib import Path
from scrolling import wheel_steps


def matching_indices(files, query):
    needle = str(query or "").strip().casefold()
    return [index for index, file in enumerate(files) if needle in Path(file).name.casefold()]


class VPNPicker:
    def __init__(self, parent, files, current_index, on_select, on_close):
        import tkinter as tk
        from tkinter import ttk
        self.tk = tk
        self.files = list(files)
        self.on_select = on_select
        self.on_close = on_close
        self.closed = False
        self.matches = matching_indices(self.files, "")
        self.initial_index = current_index if 0 <= current_index < len(self.files) else -1
        self.query = tk.StringVar(master=parent)
        self.count_label = tk.StringVar(master=parent)
        self.window = tk.Toplevel(parent)
        self.window.title("Choose VPN configuration")
        self.window.geometry("700x490")
        self.window.minsize(540, 440)
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _event: self.close())
        body = ttk.Frame(self.window, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Search VPN files by country or name:").pack(anchor="w")
        search = ttk.Entry(body, textvariable=self.query)
        search.pack(fill="x", pady=(4, 10))
        list_frame = ttk.Frame(body)
        list_frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(list_frame, show="tree", selectmode="browse", height=12)
        self.tree.column("#0", width=610, stretch=True)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.update_use_button())
        self.tree.bind("<Double-1>", lambda _event: self.use_selected())
        self.tree.bind("<MouseWheel>", self.scroll_list)
        self.tree.bind("<Button-4>", self.scroll_list)
        self.tree.bind("<Button-5>", self.scroll_list)
        self.tree.bind("<B1-Leave>", lambda _event: "break")
        controls = ttk.Frame(body)
        controls.pack(fill="x", pady=(8, 0))
        ttk.Label(controls, textvariable=self.count_label).pack(side="left")
        self.use_button = ttk.Button(controls, text="Use selected VPN", command=self.use_selected)
        self.use_button.pack(side="right")
        ttk.Button(controls, text="Cancel", command=self.close).pack(side="right", padx=(0, 6))
        self.query.trace_add("write", lambda *_args: self.search_changed())
        self.render(select_index=self.initial_index)
        self.window.grab_set()
        search.focus_set()

    def search_changed(self):
        self.matches = matching_indices(self.files, self.query.get())
        self.render()

    def render(self, select_index=None):
        selected = self.tree.selection()
        keep = str(select_index) if select_index is not None and select_index >= 0 else (selected[0] if selected else None)
        self.tree.delete(*self.tree.get_children())
        for index in self.matches:
            self.tree.insert("", "end", iid=str(index), text=Path(self.files[index]).name)
        if keep is not None and self.tree.exists(keep):
            self.tree.selection_set(keep)
            if select_index is not None:
                self.tree.see(keep)
        self.count_label.set(str(len(self.matches)) + " matching VPN file(s)")
        self.update_use_button()

    def update_use_button(self):
        self.use_button.state(["!disabled"] if self.tree.selection() else ["disabled"])

    def scroll_list(self, event):
        steps = wheel_steps(getattr(event, "delta", 0), getattr(event, "num", None))
        if steps:
            self.tree.yview_scroll(steps, "units")
        return "break"

    def use_selected(self):
        selected = self.tree.selection()
        if selected:
            index = int(selected[0])
            self.on_select(index)
            self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.window.grab_release()
        except self.tk.TclError:
            pass
        self.window.destroy()
        self.on_close()
