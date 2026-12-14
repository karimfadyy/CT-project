"""
gui_client.py  --  Tkinter GUI client (alternative to client.py)

Run:  python gui_client.py
Uses the SAME protocol.py / config.py and talks to the SAME server.py.

How it stays responsive:
  * Every network action runs in a background thread (the window never freezes).
  * Only ONE request uses the socket at a time (net_lock), because the protocol
    is request/response and file bytes share the same connection.
  * Background threads never touch widgets directly; they put messages into
    ui_queue and the main thread (poll_queue) updates the screen.
"""
import os
import queue
import socket
import threading
import uuid
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

import config
import protocol


def human_size(n):
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def payload_of(reply):
    """'OK|a,b' -> 'a,b'"""
    return reply.split(config.DELIMITER, 1)[1] if config.DELIMITER in reply else ""


class ClientApp:
    RUN_COMMANDS = ["TIME", "HOSTNAME", "SERVER_INFO", "LIST_FILES"]

    def __init__(self, root):
        self.root = root
        root.title("TCP File & Command Client")
        root.geometry("1040x680")
        root.minsize(860, 560)
        root.configure(bg="#0A1124")

        self.sock = None
        self.reader = None
        self.connected = False
        self.net_lock = threading.Lock()
        self.ui_queue = queue.Queue()
        self.file_names = []  # real filenames, same order as the files listbox

        self.build_ui()
        self.set_connected(False)
        self.root.after(100, self.poll_queue)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------ UI layout
    def build_ui(self):
        # ---- Arch Linux dark-blue palette ----
        BG_ROOT = "#0A1124"
        BG_CARD = "#111C36"
        BG_INPUT = "#0B1326"
        BG_HOVER = "#1A2B50"
        BORDER = "#1E325C"
        ACCENT = "#1793D1"       # Arch Linux official cyan-blue
        ACCENT_HOVER = "#22A7E8"
        ACCENT_PRESS = "#1170A1"
        BTN_SEC = "#18284A"
        BTN_SEC_HOVER = "#213663"
        FG_TEXT = "#E2E8F0"
        FG_MUTED = "#94A3B8"
        FG_DISABLED = "#475569"

        # ---- ttk modern theme styling ----
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TFrame", background=BG_CARD)
        style.configure("Root.TFrame", background=BG_ROOT)
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure(
            "TLabel",
            background=BG_CARD,
            foreground=FG_MUTED,
            font=("Segoe UI", 9),
        )
        style.configure(
            "CardTitle.TLabel",
            background=BG_CARD,
            foreground=FG_TEXT,
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "HeaderTitle.TLabel",
            background=BG_CARD,
            foreground=FG_TEXT,
            font=("Segoe UI", 13, "bold"),
        )
        style.configure(
            "HeaderSub.TLabel",
            background=BG_CARD,
            foreground=ACCENT,
            font=("Segoe UI", 8, "bold"),
        )
        style.configure(
            "Modern.TEntry",
            fieldbackground=BG_INPUT,
            foreground=FG_TEXT,
            insertcolor=ACCENT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=(8, 6),
            font=("Segoe UI", 10),
        )
        style.map(
            "Modern.TEntry",
            fieldbackground=[("disabled", "#0E172E")],
            foreground=[("disabled", FG_DISABLED)],
            bordercolor=[("focus", ACCENT)],
            lightcolor=[("focus", ACCENT)],
        )
        style.configure(
            "Modern.TCombobox",
            fieldbackground=BG_INPUT,
            background=BTN_SEC,
            foreground=FG_TEXT,
            arrowcolor=ACCENT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=(8, 5),
            font=("Segoe UI", 10),
        )
        style.map(
            "Modern.TCombobox",
            fieldbackground=[("readonly", BG_INPUT), ("disabled", "#0E172E")],
            foreground=[("readonly", FG_TEXT), ("disabled", FG_DISABLED)],
            bordercolor=[("focus", ACCENT)],
        )
        self.root.option_add("*TCombobox*Listbox.background", BG_INPUT)
        self.root.option_add("*TCombobox*Listbox.foreground", FG_TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")

        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="#FFFFFF",
            borderwidth=0,
            focusthickness=0,
            padding=(14, 7),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[
                ("disabled", "#152340"),
                ("pressed", ACCENT_PRESS),
                ("active", ACCENT_HOVER),
            ],
            foreground=[("disabled", FG_DISABLED)],
        )

        style.configure(
            "Secondary.TButton",
            background=BTN_SEC,
            foreground=FG_TEXT,
            bordercolor=BORDER,
            borderwidth=1,
            focusthickness=0,
            padding=(10, 6),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Secondary.TButton",
            background=[
                ("disabled", "#0E172E"),
                ("pressed", BG_HOVER),
                ("active", BTN_SEC_HOVER),
            ],
            foreground=[("disabled", FG_DISABLED)],
        )

        style.configure(
            "Modern.Horizontal.TProgressbar",
            troughcolor=BG_INPUT,
            background=ACCENT,
            bordercolor=BORDER,
            lightcolor=ACCENT_HOVER,
            darkcolor=ACCENT,
            thickness=10,
        )
        style.configure(
            "Modern.Vertical.TScrollbar",
            background=BTN_SEC,
            troughcolor=BG_INPUT,
            bordercolor=BG_INPUT,
            arrowcolor=FG_MUTED,
        )
        style.map("Modern.Vertical.TScrollbar", background=[("active", ACCENT)])

        def draw_arch_logo(canvas, cx, cy, size, fill, inner_fill):
            """Draw the geometric Arch Linux 'A' emblem on a tk.Canvas."""
            s = size / 2.0
            outer = [
                cx, cy - s,
                cx + s * 0.24, cy - s * 0.42,
                cx + s * 0.08, cy - s * 0.28,
                cx + s * 0.34, cy - s * 0.14,
                cx + s * 0.92, cy + s * 0.92,
                cx + s * 0.42, cy + s * 0.68,
                cx + s * 0.18, cy + s * 0.56,
                cx, cy + s * 0.18,
                cx - s * 0.18, cy + s * 0.56,
                cx - s * 0.42, cy + s * 0.68,
                cx - s * 0.92, cy + s * 0.92,
                cx - s * 0.34, cy - s * 0.14,
                cx - s * 0.14, cy - s * 0.30,
                cx - s * 0.24, cy - s * 0.42,
            ]
            canvas.create_polygon(outer, fill=fill, outline="", smooth=False)
            cutout = [
                cx, cy + s * 0.14,
                cx + s * 0.20, cy + s * 0.64,
                cx + s * 0.07, cy + s * 0.60,
                cx, cy + s * 0.46,
                cx - s * 0.07, cy + s * 0.60,
                cx - s * 0.20, cy + s * 0.64,
            ]
            canvas.create_polygon(cutout, fill=inner_fill, outline="", smooth=False)

        # ---- background canvas with subtle Arch Linux watermark ----
        bg_canvas = tk.Canvas(self.root, bg=BG_ROOT, highlightthickness=0, bd=0)
        bg_canvas.place(x=0, y=0, relwidth=1, relheight=1)

        def redraw_bg(_event=None):
            bg_canvas.delete("all")
            w = bg_canvas.winfo_width()
            h = bg_canvas.winfo_height()
            if w < 10 or h < 10:
                return
            for x in range(0, w, 48):
                bg_canvas.create_line(x, 0, x, h, fill="#0D1730", width=1)
            for y in range(0, h, 48):
                bg_canvas.create_line(0, y, w, y, fill="#0D1730", width=1)
            logo_size = min(w, h) * 0.65
            draw_arch_logo(bg_canvas, w * 0.62, h * 0.52, logo_size, "#101E3E", BG_ROOT)

        bg_canvas.bind("<Configure>", redraw_bg)

        def make_card(parent, **pack_opts):
            card = tk.Frame(
                parent,
                bg=BG_CARD,
                highlightbackground=BORDER,
                highlightthickness=1,
                bd=0,
            )
            card.pack(**pack_opts)
            return card

        # ---- main container with outer margin so background peeks through ----
        shell = tk.Frame(self.root, bg=BG_ROOT)
        shell.pack(fill="both", expand=True, padx=14, pady=14)

        # ---- top bar: Arch branding + connection ----
        top_card = make_card(shell, fill="x", pady=(0, 12))
        top = ttk.Frame(top_card, style="Card.TFrame", padding=(14, 10))
        top.pack(fill="x")

        brand = ttk.Frame(top, style="Card.TFrame")
        brand.pack(side="left")
        logo_canvas = tk.Canvas(
            brand, width=36, height=36, bg=BG_CARD, highlightthickness=0, bd=0
        )
        logo_canvas.pack(side="left", padx=(0, 10))
        draw_arch_logo(logo_canvas, 18, 18, 30, ACCENT, BG_CARD)

        title_box = ttk.Frame(brand, style="Card.TFrame")
        title_box.pack(side="left")
        ttk.Label(title_box, text="TCP File & Command Client", style="HeaderTitle.TLabel").pack(anchor="w")
        ttk.Label(title_box, text="ARCH LINUX EDITION  //  SECURE SOCKET", style="HeaderSub.TLabel").pack(anchor="w")

        # status pill badge on far right
        self.status_var = tk.StringVar(value="Disconnected")
        status_pill = tk.Frame(top, bg="#19243E", highlightbackground=BORDER, highlightthickness=1)
        status_pill.pack(side="right", padx=(12, 0))
        self.status_label = tk.Label(
            status_pill,
            textvariable=self.status_var,
            bg="#19243E",
            fg=FG_MUTED,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
        )
        self.status_label.pack()

        conn_box = ttk.Frame(top, style="Card.TFrame")
        conn_box.pack(side="right")

        ttk.Label(conn_box, text="Server IP:").pack(side="left", padx=(0, 4))
        self.ip_var = tk.StringVar(value=config.DEFAULT_SERVER_IP)
        self.ip_entry = ttk.Entry(conn_box, textvariable=self.ip_var, width=15, style="Modern.TEntry")
        self.ip_entry.pack(side="left", padx=(0, 10))

        ttk.Label(conn_box, text="Username:").pack(side="left", padx=(0, 4))
        self.user_var = tk.StringVar()
        self.user_entry = ttk.Entry(conn_box, textvariable=self.user_var, width=15, style="Modern.TEntry")
        self.user_entry.pack(side="left", padx=(0, 10))
        self.user_entry.bind("<Return>", lambda e: self.toggle_connection())

        self.connect_btn = ttk.Button(
            conn_box, text="Connect", command=self.toggle_connection, style="Accent.TButton"
        )
        self.connect_btn.pack(side="left")

        # ---- body: left panel + activity log ----
        body = tk.Frame(shell, bg=BG_ROOT)
        body.pack(fill="both", expand=True)

        left = tk.Frame(body, bg=BG_ROOT, width=300)
        left.pack(side="left", fill="y", padx=(0, 12))

        # online users card
        uf_card = make_card(left, fill="x")
        uf = ttk.Frame(uf_card, style="Card.TFrame", padding=12)
        uf.pack(fill="x")
        ttk.Label(uf, text="ONLINE USERS", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 6))
        self.users_list = tk.Listbox(
            uf,
            height=5,
            width=32,
            exportselection=False,
            bg=BG_INPUT,
            fg=FG_TEXT,
            selectbackground=ACCENT,
            selectforeground="#FFFFFF",
            highlightbackground=BORDER,
            highlightthickness=1,
            bd=0,
            font=("Segoe UI", 10),
        )
        self.users_list.pack(fill="x")
        self.users_btn = ttk.Button(
            uf,
            text="Refresh users",
            command=lambda: self.run_task(self._do_users),
            style="Secondary.TButton",
        )
        self.users_btn.pack(fill="x", pady=(8, 0))

        # server files card
        ff_card = make_card(left, fill="both", expand=True, pady=12)
        ff = ttk.Frame(ff_card, style="Card.TFrame", padding=12)
        ff.pack(fill="both", expand=True)
        ttk.Label(ff, text="SERVER FILES", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 6))
        self.files_list = tk.Listbox(
            ff,
            height=8,
            width=32,
            exportselection=False,
            bg=BG_INPUT,
            fg=FG_TEXT,
            selectbackground=ACCENT,
            selectforeground="#FFFFFF",
            highlightbackground=BORDER,
            highlightthickness=1,
            bd=0,
            font=("Segoe UI", 10),
        )
        self.files_list.pack(fill="both", expand=True)
        self.files_list.bind("<Double-Button-1>", lambda e: self.download_selected())

        row = ttk.Frame(ff, style="Card.TFrame")
        row.pack(fill="x", pady=(8, 0))
        self.files_btn = ttk.Button(
            row,
            text="Refresh",
            command=lambda: self.run_task(self._do_files),
            style="Secondary.TButton",
        )
        self.files_btn.pack(side="left", expand=True, fill="x")
        self.download_btn = ttk.Button(
            row, text="Download", command=self.download_selected, style="Accent.TButton"
        )
        self.download_btn.pack(side="left", expand=True, fill="x", padx=6)
        self.upload_btn = ttk.Button(
            row, text="Upload...", command=self.upload_dialog, style="Secondary.TButton"
        )
        self.upload_btn.pack(side="left", expand=True, fill="x")

        # approved server commands card
        rf_card = make_card(left, fill="x")
        rf = ttk.Frame(rf_card, style="Card.TFrame", padding=12)
        rf.pack(fill="x")
        ttk.Label(rf, text="RUN SERVER COMMAND", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 6))
        self.run_var = tk.StringVar(value=self.RUN_COMMANDS[0])
        self.run_combo = ttk.Combobox(
            rf,
            textvariable=self.run_var,
            values=self.RUN_COMMANDS,
            state="readonly",
            style="Modern.TCombobox",
        )
        self.run_combo.pack(fill="x")
        self.run_btn = ttk.Button(
            rf, text="Run", command=self.run_selected_command, style="Accent.TButton"
        )
        self.run_btn.pack(fill="x", pady=(8, 0))

        # right: activity log card with subtle Arch watermark header
        right_card = make_card(body, side="left", fill="both", expand=True)
        right = ttk.Frame(right_card, style="Card.TFrame", padding=12)
        right.pack(fill="both", expand=True)

        log_hdr = ttk.Frame(right, style="Card.TFrame")
        log_hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(log_hdr, text="ACTIVITY & INTEGRITY LOG", style="CardTitle.TLabel").pack(side="left")
        ttk.Label(log_hdr, text="SHA-256 VERIFIED", style="HeaderSub.TLabel").pack(side="right")

        log_wrap = tk.Frame(right, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1)
        log_wrap.pack(fill="both", expand=True)
        self.log_box = scrolledtext.ScrolledText(
            log_wrap,
            state="disabled",
            wrap="word",
            font=("Consolas", 10),
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=ACCENT,
            selectbackground=ACCENT,
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=8,
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.tag_config("ok", foreground="#34D399")
        self.log_box.tag_config("error", foreground="#F87171")
        self.log_box.tag_config("info", foreground="#38BDF8")
        self.log_box.tag_config("hash", foreground="#A78BFA")

        # ---- bottom: raw command + progress ----
        bottom_card = make_card(shell, fill="x", pady=(12, 0))
        bottom = ttk.Frame(bottom_card, style="Card.TFrame", padding=(14, 10))
        bottom.pack(fill="x")

        ttk.Label(bottom, text="Raw command:", style="CardTitle.TLabel").pack(side="left")
        self.raw_var = tk.StringVar()
        self.raw_entry = ttk.Entry(bottom, textvariable=self.raw_var, style="Modern.TEntry")
        self.raw_entry.pack(side="left", fill="x", expand=True, padx=10)
        self.raw_entry.bind("<Return>", lambda e: self.send_raw())
        self.raw_btn = ttk.Button(bottom, text="Send", command=self.send_raw, style="Accent.TButton")
        self.raw_btn.pack(side="left")
        self.progress = ttk.Progressbar(
            bottom, length=190, mode="determinate", style="Modern.Horizontal.TProgressbar"
        )
        self.progress.pack(side="left", padx=(14, 0))

        # widgets that only work while connected
        self.connected_widgets = [
            self.users_btn,
            self.files_btn,
            self.download_btn,
            self.upload_btn,
            self.run_btn,
            self.run_combo,
            self.raw_entry,
            self.raw_btn,
            self.users_list,
            self.files_list,
        ]

    # ------------------------------------------------------------ thread-safe UI updates
    def ui(self, kind, *data):
        """Called from ANY thread: queue an update for the main thread."""
        self.ui_queue.put((kind, data))

    def log(self, text, tag=None):
        self.ui("log", text, tag)

    def poll_queue(self):
        """Main thread: apply queued updates, then run again in 100 ms."""
        try:
            while True:
                kind, data = self.ui_queue.get_nowait()
                if kind == "log":
                    self.log_box.config(state="normal")
                    self.log_box.insert("end", data[0] + "\n", data[1])
                    self.log_box.see("end")
                    self.log_box.config(state="disabled")
                elif kind == "users":
                    self.users_list.delete(0, "end")
                    for name in data[0]:
                        self.users_list.insert("end", name)
                elif kind == "files":
                    self.file_names = [n for n, _s in data[0]]
                    self.files_list.delete(0, "end")
                    for name, size in data[0]:
                        self.files_list.insert("end", f"{name}  ({human_size(size)})")
                elif kind == "progress":
                    self.progress["maximum"] = max(data[1], 1)
                    self.progress["value"] = data[0]
                elif kind == "state":
                    self.set_connected(data[0])
                elif kind == "error":
                    messagebox.showerror(data[0], data[1])
                elif kind == "info":
                    messagebox.showinfo(data[0], data[1])
        except queue.Empty:
            pass
        self.root.after(100, self.poll_queue)

    def set_connected(self, connected):
        self.connected = connected
        for w in self.connected_widgets:
            if isinstance(w, ttk.Combobox):
                w.config(state="readonly" if connected else "disabled")
            else:
                w.config(state="normal" if connected else "disabled")
        self.ip_entry.config(state="disabled" if connected else "normal")
        self.user_entry.config(state="disabled" if connected else "normal")
        self.connect_btn.config(text="Disconnect" if connected else "Connect", state="normal")
        self.status_var.set(
            f"● Connected as {self.user_var.get()}" if connected else "● Disconnected"
        )
        if hasattr(self, "status_label"):
            self.status_label.config(fg="#34D399" if connected else "#94A3B8")
        if not connected:
            self.users_list.delete(0, "end")
            self.files_list.delete(0, "end")
            self.file_names = []
            self.progress["value"] = 0

    # ------------------------------------------------------------ networking helpers
    def run_task(self, func, *args):
        """Run func(*args) in a background thread, one network task at a time."""
        def worker():
            with self.net_lock:
                if not self.connected:
                    return
                try:
                    func(*args)
                except (ConnectionError, OSError) as e:
                    self.log(f"Connection lost: {e}", "error")
                    self._close_socket()
                    self.ui("state", False)
                except Exception as e:  # never let a bug kill the thread silently
                    self.log(f"Unexpected error: {e}", "error")
        threading.Thread(target=worker, daemon=True).start()

    def request(self, *parts):
        """Send one request, wait for one reply (raises if the server closed the connection)."""
        protocol.send_msg(self.sock, protocol.build_msg(*parts))
        reply = protocol.recv_msg(self.reader)
        if reply is None:
            raise ConnectionError("Server closed the connection")
        return reply

    def _close_socket(self):
        for obj in (self.reader, self.sock):
            try:
                if obj:
                    obj.close()
            except OSError:
                pass
        self.reader = self.sock = None

    def show_reply(self, reply):
        status = protocol.parse_msg(reply)[0]
        text = payload_of(reply) or status
        self.log(("[ERROR] " if status == "ERROR" else "") + text, "error" if status == "ERROR" else None)

    # ------------------------------------------------------------ connect / disconnect
    def toggle_connection(self):
        if self.connected:
            self.disconnect()
        else:
            ip = self.ip_var.get().strip() or config.DEFAULT_SERVER_IP
            name = self.user_var.get().strip()
            if not name:
                messagebox.showwarning("Username", "Please type a username first.")
                return
            self.connect_btn.config(state="disabled")
            self.status_var.set("● Connecting...")
            threading.Thread(target=self._connect_worker, args=(ip, name), daemon=True).start()

    def _connect_worker(self, ip, name):
        try:
            sock = socket.create_connection((ip, config.PORT), timeout=5)
            sock.settimeout(None)
        except OSError as e:
            self.log(f"Could not connect to {ip}:{config.PORT} -> {e}", "error")
            self.ui("state", False)
            return
        reader = protocol.make_reader(sock)
        try:
            protocol.send_msg(sock, protocol.build_msg("LOGIN", name))
            reply = protocol.recv_msg(reader)
        except OSError as e:
            reply = None
            self.log(f"Login failed: {e}", "error")
        if reply is None or protocol.parse_msg(reply)[0] != "OK":
            if reply:
                self.show_reply(reply)  # e.g. username already taken
            reader.close()
            sock.close()
            self.ui("state", False)
            return
        with self.net_lock:
            self.sock, self.reader = sock, reader
            self.log(f"Connected to {ip}:{config.PORT}  -  {payload_of(reply)}", "ok")
            self.ui("state", True)
            self.connected = True  # allow tasks to run right away
            try:
                self._do_users()
                self._do_files()
            except (ConnectionError, OSError) as e:
                self.log(f"Connection lost: {e}", "error")
                self._close_socket()
                self.ui("state", False)

    def disconnect(self):
        self.connect_btn.config(state="disabled")
        self.run_task(self._do_logout)

    def _do_logout(self):
        try:
            self.show_reply(self.request("LOGOUT"))
        except (ConnectionError, OSError):
            pass
        self._close_socket()
        self.log("Disconnected.", "info")
        self.ui("state", False)

    # ------------------------------------------------------------ actions (run inside run_task)
    def _do_users(self):
        reply = self.request("USERS")
        if protocol.parse_msg(reply)[0] == "OK":
            self.ui("users", [u for u in payload_of(reply).split(",") if u])
        else:
            self.show_reply(reply)

    def _do_files(self):
        reply = self.request("LIST_FILES")
        if protocol.parse_msg(reply)[0] != "OK":
            self.show_reply(reply)
            return
        files = []
        for item in payload_of(reply).split(";"):
            if item:
                name, _, size = item.rpartition(":")
                files.append((name, int(size)))
        self.ui("files", files)

    def _do_run(self, name):
        self.show_reply(self.request("RUN", name))

    def _do_raw(self, text):
        protocol.send_msg(self.sock, text)
        reply = protocol.recv_msg(self.reader)
        if reply is None:
            raise ConnectionError("Server closed the connection")
        self.show_reply(reply)

    def _progress_callback(self, total):
        """Return a callback that updates the progress bar (only when the percent changes)."""
        last = {"pct": -1}

        def cb(done):
            pct = int(done * 100 / total) if total else 100
            if pct != last["pct"]:
                last["pct"] = pct
                self.ui("progress", done, total)
        return cb

    def _do_upload(self, path):
        name = os.path.basename(path)
        size = os.path.getsize(path)
        self.log(f"Uploading {name} ({human_size(size)}) ...", "info")
        sha = protocol.sha256_file(path)  # calculated BEFORE sending
        self.log(f"SHA-256 (sent):      {sha}", "hash")

        reply = self.request("UPLOAD", name, size, sha)
        if protocol.parse_msg(reply) != ("OK", ["READY"]):
            self.show_reply(reply)  # server refused -> no bytes are sent
            return
        protocol.send_file_bytes(self.sock, path, self._progress_callback(size))

        result = protocol.recv_msg(self.reader)
        if result is None:
            raise ConnectionError("Server closed the connection")
        status, args = protocol.parse_msg(result)
        if status == "FILE_OK":
            self.log(f"SHA-256 (server):    {args[1]}", "hash")
            self.log(f"[OK] Upload verified - hashes match: {name}", "ok")
        elif status == "FILE_ERROR":
            self.log(f"SHA-256 (server):    {args[2] if len(args) > 2 else '?'}", "hash")
            self.log(f"[INTEGRITY ERROR] Hashes do NOT match - upload of {name} FAILED.", "error")
            self.ui("error", "Integrity error", f"Upload of '{name}' failed: SHA-256 mismatch.")
        else:
            self.show_reply(result)
        self._do_files()  # refresh the list

    def _do_download(self, name):
        reply = self.request("DOWNLOAD", name)
        status, args = protocol.parse_msg(reply)
        if status != "FILE" or len(args) != 3:
            self.show_reply(reply)  # e.g. File not found
            return

        server_name, size_text, expected = args
        size = int(size_text)
        filename = os.path.basename(server_name)  # never trust a path from the network
        os.makedirs(config.DOWNLOADS_DIR, exist_ok=True)
        final_path = os.path.join(config.DOWNLOADS_DIR, filename)
        temp_path = os.path.join(config.DOWNLOADS_DIR, f".{uuid.uuid4().hex}.part")

        self.log(f"Downloading {filename} ({human_size(size)}) ...", "info")
        try:
            protocol.recv_file_bytes(self.reader, temp_path, size, self._progress_callback(size))
        except Exception:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise
        actual = protocol.sha256_file(temp_path)  # calculated AFTER receiving
        self.log(f"SHA-256 (expected):   {expected}", "hash")
        self.log(f"SHA-256 (calculated): {actual}", "hash")

        if actual == expected:
            os.replace(temp_path, final_path)
            self.log(f"[OK] Hashes match. Saved to {final_path}", "ok")
            verdict = ("FILE_OK", filename, actual)
        else:
            os.remove(temp_path)  # corrupted file is discarded
            self.log("[INTEGRITY ERROR] Hashes do NOT match - download FAILED, file discarded.", "error")
            self.ui("error", "Integrity error", f"Download of '{filename}' failed: SHA-256 mismatch.")
            verdict = ("FILE_ERROR", filename, expected, actual)
        self.request(*verdict)  # tell the server the result (it answers OK|...)

    # ------------------------------------------------------------ button handlers (main thread)
    def run_selected_command(self):
        self.run_task(self._do_run, self.run_var.get())

    def send_raw(self):
        text = self.raw_var.get().strip()
        if text:
            self.raw_var.set("")
            self.log(f"> {text}", "info")
            self.run_task(self._do_raw, text)

    def upload_dialog(self):
        path = filedialog.askopenfilename(title="Choose a file to upload")
        if path:
            self.run_task(self._do_upload, path)

    def download_selected(self):
        sel = self.files_list.curselection()
        if not sel:
            messagebox.showinfo("Download", "Select a file from the list first.")
            return
        self.run_task(self._do_download, self.file_names[sel[0]])

    def on_close(self):
        if self.connected:
            try:
                with self.net_lock:  # wait for any running transfer, then say goodbye
                    protocol.send_msg(self.sock, "LOGOUT")
            except (OSError, AttributeError):
                pass
            self._close_socket()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    ClientApp(root)
    root.mainloop()