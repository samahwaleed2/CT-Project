"""Midnight Indigo — native TCP client."""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

from client import Client, DEFAULT_PORT, DOWNLOADS, validate_username

BG, PANEL, FIELD, EDGE = "#070f26", "#101e3d", "#192e54", "#304970"
INK, MUTED, CYAN, GREEN, PURPLE = "#f4f7ff", "#a6bcdf", "#65edff", "#83eeac", "#7838db"
FONT = "Segoe UI"
DISPLAY = FONT
if sys.platform == "win32":
    import ctypes
    asset = Path(__file__).resolve().parents[1] / "fortnite.otf"
    if ctypes.windll.gdi32.AddFontResourceExW(str(asset), 16, None):
        DISPLAY = "Burbank Big Condensed"


def label(parent, text, size=10, color=INK, font=FONT):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=(font, size), anchor="w")


def button(parent, title, action, primary=False):
    b = tk.Button(parent, text=title, command=action, font=(FONT, 10, "bold"),
                  bg=PURPLE if primary else FIELD, fg=INK if primary else CYAN,
                  bd=0, relief="flat", activebackground="#51359f", activeforeground=INK,
                  cursor="hand2", padx=14, pady=7)
    b.bind("<Enter>", lambda e: b.config(bg="#9154f0" if primary else "#254575"))
    b.bind("<Leave>", lambda e: b.config(bg=PURPLE if primary else FIELD))
    return b


def frame(parent, **kwargs):
    return tk.Frame(parent, bg=parent["bg"], **kwargs)


class App:
    def __init__(self, root):
        self.root = root
        self.client = None
        self.busy = False
        self.queue = queue.Queue()
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.option_add("*Font", (FONT, 10))
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background=PANEL, foreground=INK, bordercolor=EDGE,
                        lightcolor=EDGE, darkcolor=EDGE, arrowcolor=CYAN)
        for kind in ("TEntry", "TCombobox"):
            style.configure(kind, padding=8, fieldbackground=FIELD, insertcolor=INK,
                            foreground=INK, selectbackground=PURPLE, selectforeground=INK)
            style.map(kind, bordercolor=[("focus", CYAN)], background=[("active", EDGE)])
        root.option_add("*TCombobox*Listbox.background", FIELD)
        root.option_add("*TCombobox*Listbox.foreground", INK)
        root.option_add("*TCombobox*Listbox.selectBackground", PURPLE)
        style.configure("Treeview", rowheight=40, background=BG, fieldbackground=BG, borderwidth=0)
        style.map("Treeview", background=[("selected", "#27417a")], foreground=[("selected", INK)])
        style.configure("Treeview.Heading", background=FIELD, foreground=MUTED, padding=9)
        style.map("Treeview.Heading", background=[("active", FIELD)])
        style.configure("Vertical.TScrollbar", troughcolor=BG, background=EDGE)
        bar = tk.Frame(root, bg=PANEL, padx=22, pady=10)
        bar.pack(fill="x")
        label(bar, "⇄", 22, CYAN).pack(side="left", padx=(0, 12))
        label(bar, "CT Project", 22, INK, DISPLAY).pack(side="left")
        button(bar, "+ New client", self.new_window).pack(side="right")
        tk.Frame(root, bg=EDGE, height=1).pack(fill="x")
        self.status = tk.StringVar()
        footer = tk.Label(root, bg=BG, fg=CYAN, textvariable=self.status,
                          anchor="w", justify="left", padx=24, pady=12)
        footer.pack(side="bottom", fill="x")
        footer.bind("<Configure>", lambda e: footer.config(wraplength=max(200, e.width-52)))
        self.body = frame(root)
        self.body.pack(fill="both", expand=True)
        self.host = tk.StringVar(value="127.0.0.1")
        self.port = tk.StringVar(value=str(DEFAULT_PORT))
        self.name = tk.StringVar()
        self.login_screen()

    def new_window(self):
        subprocess.Popen([sys.executable, str(Path(__file__).resolve())])

    def reset(self, title, width, height):
        for widget in self.body.winfo_children():
            widget.destroy()
        self.root.title(title)
        self.root.minsize(width, height)
        self.root.geometry(f"{width}x{height}")
        self.status.set("")

    def login_screen(self):
        self.reset("CT Project", 560, 480)
        box = frame(self.body, padx=38, pady=24)
        box.pack(fill="both", expand=True)
        label(box, "Connect to server", 28, INK, DISPLAY).pack(anchor="w")
        label(box, "Use a different username for each client window.", 10, MUTED).pack(anchor="w")
        row = frame(box)
        row.pack(fill="x", pady=(22, 14))
        row.columnconfigure(0, weight=1)
        for i, (title, var) in enumerate([("Server IP", self.host), ("Port", self.port)]):
            label(row, title, 10, CYAN).grid(row=0, column=i, sticky="w", padx=(14*i, 0))
            ttk.Entry(row, textvariable=var, width=10).grid(row=1, column=i, sticky="ew", padx=(14*i, 0))
        label(box, "Username", 10, CYAN).pack(anchor="w")
        entry = ttk.Entry(box, textvariable=self.name)
        entry.pack(fill="x")
        entry.focus_set()
        entry.bind("<Return>", lambda e: self.connect())
        button(box, "Connect", self.connect, True).pack(fill="x", pady=(22, 0))

    def connect(self):
        host, port, name = (v.get().strip() for v in (self.host, self.port, self.name))

        def login():
            validate_username(name)
            if not host or not port.isdecimal() or not 1 <= int(port) <= 65535:
                raise ValueError("Enter a host and a port from 1 to 65535.")
            c = Client(host, int(port))
            try:
                c.socket.settimeout(30)
                c.login(name)
            except Exception:
                c.close()
                raise
            return c

        self.work("Connecting…", login, self.dashboard)

    def dashboard(self, client):
        self.client = client
        self.reset(f"CT Project — {client.username}", 1000, 640)
        self.history = []
        self.log_popup = None
        self.verified = {}
        side = tk.Frame(self.body, bg=PANEL, width=210, padx=16, pady=20)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        label(side, "●  Connected", 11, GREEN).pack(anchor="w")
        label(side, client.username, 20, INK, DISPLAY).pack(anchor="w")
        label(side, f"{self.host.get()}:{self.port.get()}", 9, MUTED).pack(anchor="w", pady=(0, 20))
        button(side, "Transfer log", self.log_window).pack(fill="x", pady=3)
        button(side, "Open downloads", lambda: os.startfile(str(DOWNLOADS))).pack(fill="x", pady=3)
        button(side, "Disconnect", self.disconnect).pack(side="bottom", fill="x")
        self.count = label(side, "Online users", 12, CYAN)
        self.count.pack(anchor="w", pady=(22, 8))
        self.online = tk.Listbox(side, bg=PANEL, fg=INK, font=(FONT, 11), bd=0,
                                 highlightthickness=0, selectbackground=FIELD, activestyle="none")
        self.online.pack(fill="both", expand=True, pady=(0, 10))
        tk.Frame(self.body, bg=EDGE, width=1).pack(side="left", fill="y")
        main = frame(self.body, padx=22, pady=18)
        main.pack(fill="both", expand=True)
        tools = frame(main)
        tools.pack(fill="x", pady=(0, 18))
        self.heading = label(tools, "Server files", 25, INK, DISPLAY)
        self.heading.pack(side="left")
        button(tools, "Refresh", self.refresh).pack(side="right")
        button(tools, "↑  Upload file", self.upload, True).pack(side="right", padx=10)
        table = frame(main, highlightbackground=EDGE, highlightthickness=1)
        table.pack(fill="both", expand=True, pady=(0, 16))
        self.files = ttk.Treeview(table, columns=("name", "size", "hash", "action"),
                                  show="headings", height=4, selectmode="browse")
        for key, title, width in (("name","File name",200), ("size","Size",110),
                                  ("hash","Last SHA-256 check",180), ("action","Action",120)):
            self.files.heading(key, text=title, anchor="w")
            self.files.column(key, width=width, stretch=key=="name", anchor="w")
        self.files.tag_configure("alternate", background="#0d1933")
        self.files.tag_configure("verified", foreground=GREEN)
        scroll = ttk.Scrollbar(table, command=self.files.yview)
        self.files.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.files.pack(fill="both", expand=True)
        self.files.bind("<<TreeviewSelect>>", self.select_file)
        self.files.bind("<ButtonRelease-1>", self.action_click)
        self.files.bind("<Double-1>", lambda e: self.download() if self.files.identify_row(e.y) else None)
        self.files.bind("<Motion>", lambda e: self.files.config(cursor="hand2" if self.files.identify_column(e.x)=="#4" else ""))
        self.filename = tk.StringVar()
        for title, text, action in [("Download by name", "Download", self.download),
                                     ("Server command", "Run command", self.run)]:
            row = frame(main)
            row.pack(fill="x", pady=5)
            label(row, title, 10, MUTED).pack(side="left", padx=(0, 12))
            if title == "Server command":
                field = self.command = ttk.Combobox(row, values=("TIME", "HOSTNAME", "SERVER_INFO", "LIST_FILES"))
                field.current(0)
            else:
                field = ttk.Entry(row, textvariable=self.filename)
            button(row, text, action).pack(side="right", padx=(10, 0))
            field.pack(side="left", fill="x", expand=True)
            field.bind("<Return>", lambda e, fn=action: fn())
        self.refresh()

    def action_click(self, event):
        row = self.files.identify_row(event.y)
        if row and self.files.identify_column(event.x) == "#4" and not self.busy:
            self.filename.set(self.files.set(row, "name"))
            self.download()

    def select_file(self, event):
        if self.files.selection():
            self.filename.set(self.files.set(self.files.selection()[0], "name"))

    def refresh(self, receipt=""):
        c = self.client

        def display(result):
            users, files = result
            self.count.config(text=f"Online users ({len(users)})")
            self.online.delete(0, "end")
            for user in users:
                self.online.insert("end", "  •  " + user)
            self.heading.config(text=f"Server files ({len(files)})")
            self.files.delete(*self.files.get_children())
            for index, item in enumerate(files):
                digest = self.verified.get(item["name"])
                check = "✓  " + digest[:12] + "…" if digest else "—"
                tag = "verified" if digest else ("alternate" if index % 2 else "normal")
                values = (item["name"], f'{item["size"]:,} B', check, "↓  Download")
                self.files.insert("", "end", values=values, tags=(tag,))
            self.status.set(receipt or ("Select a file or double-click to download." if files else "No files yet. Upload a file to get started."))

        self.work("Refreshing…", lambda: (c.users(), c.files()), display, receipt)

    def record(self, name, direction, digest):
        self.verified[name] = digest
        self.log_event(f"{direction}   {name}\nSHA-256 matched: {digest}")
        for row in self.files.get_children():
            if self.files.set(row, "name") == name:
                self.files.set(row, "hash", "✓  " + digest[:12] + "…")
                self.files.item(row, tags=("verified",))

    def upload(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(parent=self.root, title="Upload file")
        if path:
            c = self.client

            def uploaded(result):
                self.record(result["filename"], "Uploaded", result["sha256"])
                self.refresh(f"Uploaded {result['filename']} · SHA-256 matched\n{result['sha256']}")
            self.work("Uploading…", lambda: c.upload(Path(path)), uploaded, activity=f"Upload {Path(path).name}")

    def download(self):
        c, name = self.client, self.filename.get()
        if not name.strip():
            return self.error("Select a file or enter its name.")

        def saved(path):
            self.record(name, "Downloaded", c.last_download_hash)
            self.status.set(f"SHA-256 matched · Saved to {path}")
        self.work("Downloading…", lambda: c.download(name), saved, activity=f"Download {name}")

    def run(self):
        c, command = self.client, self.command.get().strip()
        if not command:
            return self.error("Enter a command.")
        def completed(output):
            self.log_event(f"Command   {command.upper()}\n{output}")
            self.show_output(output)

        self.work("Running command…", lambda: c.run(command), completed, activity=f"Command {command}")

    def log_event(self, text):
        self.history.append(f"{datetime.now():%H:%M:%S}   {text}")
        if self.log_popup is not None and self.log_popup.winfo_exists():
            self.render_log()

    def render_log(self):
        view = self.log_view
        view.configure(state="normal")
        view.delete("1.0", "end")
        view.insert("1.0", "\n\n".join(reversed(self.history)) or "No transfers or commands in this session.")
        view.configure(state="disabled")
        view.yview_moveto(0)

    def log_window(self):
        if self.log_popup is not None and self.log_popup.winfo_exists():
            self.log_popup.deiconify()
            self.log_popup.lift()
            return
        self.log_popup = tk.Toplevel(self.root)
        self.log_popup.title(f"Transfer log — {self.client.username}")
        self.log_view = ScrolledText(self.log_popup, wrap="word", width=84, height=18,
                                     bg=BG, fg=CYAN, padx=18, pady=18, font=("Consolas", 10))
        self.log_view.pack(fill="both", expand=True)
        self.render_log()

    def show_output(self, output, title="Command output"):
        if title == "Command output" and len(output) < 180 and output.count("\n") < 3:
            self.status.set(output)
            return
        window = tk.Toplevel(self.root)
        window.title(title)
        view = ScrolledText(window, wrap="word", width=80, height=15, bg=BG, fg=CYAN,
                            padx=18, pady=18, font=("Consolas", 10))
        view.pack(fill="both", expand=True)
        view.insert("1.0", output)
        view.configure(state="disabled")
        if title == "Command output":
            self.status.set("Command complete")

    def disconnect(self):
        self.work("Disconnecting…", self.client.logout, lambda _: self.drop())

    def drop(self):
        if self.log_popup is not None and self.log_popup.winfo_exists():
            self.log_popup.destroy()
        if self.client:
            self.client.close()
            self.client = None
        self.login_screen()

    def error(self, message):
        messagebox.showerror("CT Project", message, parent=self.root)

    def work(self, message, task, done, receipt="", activity=""):
        if self.busy:
            return
        self.busy = True
        self.status.set(message)
        self.root.config(cursor="watch")

        def worker():
            try:
                self.queue.put((task(), None))
            except Exception as exc:
                self.queue.put((None, exc))

        # Keep Tk calls on the main thread and serialize requests per connection.
        def poll():
            try:
                result, error = self.queue.get_nowait()
            except queue.Empty:
                self.root.after(40, poll)
                return
            self.busy = False
            self.root.config(cursor="")
            if error is None:
                done(result)
            else:
                if activity:
                    self.log_event(f"{activity} failed: {error}")
                if isinstance(error, (EOFError, OSError)) and self.client:
                    self.drop()
                self.status.set(receipt)
                self.error(str(error) or "Connection closed.")

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(40, poll)

    def close(self):
        if self.busy:
            return self.error("Wait for the current operation to finish.")
        if self.client:
            self.client.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()

