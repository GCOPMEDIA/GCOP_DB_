"""The window people see. Double-click the desktop icon to open it."""
import ctypes
import queue
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup
import common
from engine import Engine

TITLE = "GCOP Membership System"
COLOURS = {"ok": "#1a7f37", "busy": "#b26a00", "off": "#6b7280", "bad": "#c62828"}
SYMBOLS = {"ok": "●", "busy": "◌", "off": "○", "bad": "▲"}


class Window:
    def __init__(self, root):
        self.root = root
        self.engine = Engine()
        self.jobs = queue.Queue()
        self.backing_up = False
        self.backup_note = ""
        self.busy = ""

        root.title(TITLE)
        root.resizable(False, False)
        icon = common.DATA / "gcop.ico"
        if icon.exists():
            root.iconbitmap(str(icon))
        ttk.Style().configure("TButton", font=("Segoe UI", 10), padding=6)

        box = tk.Frame(root, padx=24, pady=20)
        box.pack()
        tk.Label(box, text=TITLE, font=("Segoe UI Semibold", 16)).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 12))
        self.rows = {}
        for number, name in enumerate(("Database", "App", "Online now", "Public link", "Last backup"), 1):
            dot = tk.Label(box, font=("Segoe UI Symbol", 12), width=2)
            dot.grid(row=number, column=0, sticky="w", pady=3)
            tk.Label(box, text=name, font=("Segoe UI", 11), width=12, anchor="w").grid(
                row=number, column=1, sticky="w")
            text = tk.Label(box, font=("Segoe UI", 11), width=44, anchor="w", justify="left",
                            wraplength=370)
            text.grid(row=number, column=2, sticky="w")
            self.rows[name] = (dot, text)

        self.link = tk.StringVar()
        ttk.Entry(box, textvariable=self.link, state="readonly", font=("Segoe UI", 11),
                  width=58).grid(row=6, column=0, columnspan=3, sticky="we", pady=(14, 4))

        main = tk.Frame(box)
        main.grid(row=7, column=0, columnspan=3, sticky="we", pady=6)
        self.open = ttk.Button(main, text="Open the app",
                               command=lambda: webbrowser.open(common.LOCAL_URL))
        self.power = ttk.Button(main, text="Start", command=self.toggle_app)
        self.share = ttk.Button(main, text="Share online", command=self.toggle_share)
        self.copy = ttk.Button(main, text="Copy link", command=self.copy_link)
        extra = tk.Frame(box)
        extra.grid(row=8, column=0, columnspan=3, sticky="we")
        self.save = ttk.Button(extra, text="Back up now", command=self.start_backup)
        folder = ttk.Button(extra, text="Second backup folder…", command=self.choose_folder)
        self.address = ttk.Button(extra, text="Web address…", command=self.choose_domain)
        for row in ((self.open, self.power, self.share, self.copy),
                    (self.save, folder, self.address)):
            for button in row:
                button.pack(side="left", expand=True, fill="x", padx=3, pady=3)

        tk.Label(box, text="Keep this window open and this PC on while people use the app.",
                 font=("Segoe UI", 9), fg="#6b7280").grid(
            row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))

        root.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self.work, daemon=True).start()
        self.do("start", self.engine.start)
        self.refresh()

    # ---- slow work happens off the window's thread, one thing at a time
    def do(self, name, action):
        self.busy = name
        self.jobs.put(action)

    def work(self):
        while True:
            try:
                action = self.jobs.get(timeout=5)
            except queue.Empty:
                action = None
            try:
                (action or self.engine.watch)()
            except Exception as exc:
                self.engine.app = ("bad", f"Unexpected problem: {exc}")
            if action and self.jobs.empty():
                self.busy = ""

    def refresh(self):
        engine = self.engine
        self.show("Database", *engine.database)
        self.show("App", *engine.app)
        self.show("Online now", *self.online_status())
        self.show("Public link", *engine.share)
        self.show("Last backup", *self.backup_status())
        self.link.set(engine.link or (common.LOCAL_URL + "  (this PC only)"
                                      if engine.app[0] == "ok" else ""))
        running = engine.app[0] == "ok"
        self.power["text"] = "Stop" if engine.wanted else "Start"
        self.share["text"] = "Stop sharing" if engine.link else "Share online"
        self.enable(self.power, not self.busy)
        self.enable(self.open, running)
        self.enable(self.share, not self.busy and (running or engine.link))
        self.enable(self.copy, engine.link)
        self.enable(self.address, not self.busy and not engine.link)
        self.enable(self.save, not self.backing_up)
        self.root.after(300, self.refresh)

    @staticmethod
    def enable(button, yes):
        button.state(["!disabled" if yes else "disabled"])

    def show(self, name, state, text):
        dot, label = self.rows[name]
        dot.config(text=SYMBOLS[state], fg=COLOURS[state])
        label.config(text=text, fg=COLOURS["bad"] if state == "bad" else "SystemWindowText")

    def online_status(self):
        count = self.engine.online
        if self.engine.app[0] != "ok" or count is None:
            return "off", "Not known yet" if self.engine.wanted else "–"
        if not count:
            return "off", "Nobody"
        return "ok", "1 person" if count == 1 else f"{count} people"

    def backup_status(self):
        if self.backing_up:
            return "busy", "Backing up…"
        last = backup.last_backup()
        if not last:
            return "bad", self.backup_note or "No backup yet"
        late = datetime.now() - last > timedelta(days=2)
        note = self.backup_note
        if not note and not common.load_config().get("second_backup_folder"):
            note = "Only on this PC: choose a second folder"
        text = f"{last:%d %b %Y, %H:%M}" + (f". {note}" if note else "")
        return ("bad" if late or note.startswith("The backup") else "busy" if note else "ok"), text

    # ---- buttons
    def toggle_app(self):
        if not self.engine.wanted:
            self.do("start", self.engine.start)
        elif messagebox.askyesno(TITLE, "Stop the app? Nobody will be able to use it.", icon="warning"):
            self.do("stop", self.engine.stop)

    def toggle_share(self):
        if self.engine.link:
            self.do("share", self.engine.stop_sharing)
        elif messagebox.askokcancel(
                TITLE, "Anyone with the link can reach the login page.\n\n"
                "Send it only to people who have an account."):
            self.do("share", self.engine.start_sharing)

    def choose_domain(self):
        """Use our own domain instead of a temporary link."""
        form = tk.Toplevel(self.root, padx=20, pady=16)
        form.title("Web address")
        form.resizable(False, False)
        form.transient(self.root)
        config = common.load_config()
        fields = []
        for text, value, hide in (
                ("Web address, for example members.example.org", config.get("domain", ""), ""),
                ("Tunnel key from Cloudflare (starts with eyJ)", config.get("tunnel_key", ""), "•")):
            tk.Label(form, text=text, font=("Segoe UI", 10)).pack(anchor="w")
            field = ttk.Entry(form, width=52, show=hide, font=("Segoe UI", 11))
            field.insert(0, value)
            field.pack(pady=(2, 12))
            fields.append(field)

        def save():
            try:
                domain, key = common.read_domain(fields[0].get(), fields[1].get())
            except common.SetupError as exc:
                messagebox.showerror(TITLE, str(exc), parent=form)
                return
            common.save_config(domain=domain, tunnel_key=key, share_on_start=False)
            form.destroy()

        def remove():
            common.save_config(domain="", tunnel_key="", share_on_start=False)
            form.destroy()

        ttk.Button(form, text="Save", command=save).pack(side="right")
        ttk.Button(form, text="Use temporary links", command=remove).pack(side="right", padx=6)
        form.grab_set()
        fields[0].focus()

    def copy_link(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.engine.link)
        self.copy["text"] = "Copied"
        self.root.after(1500, lambda: self.copy.config(text="Copy link"))

    def start_backup(self):
        self.backing_up = True
        threading.Thread(target=self.run_backup, daemon=True).start()

    def run_backup(self):
        try:
            _, warning = backup.make_backup()
            chosen = common.load_config().get("second_backup_folder")
            self.backup_note = warning if chosen else ""
        except Exception as exc:
            self.backup_note = str(exc) if isinstance(exc, common.SetupError) else f"The backup failed: {exc}"
        self.backing_up = False

    def choose_folder(self):
        folder = filedialog.askdirectory(title="Choose a USB drive or cloud folder for a second copy")
        if folder:
            common.save_config(second_backup_folder=folder)
            self.start_backup()

    def close(self):
        if self.engine.wanted and not messagebox.askyesno(
                TITLE, "Close and stop the app? Nobody will be able to use it.\n\n"
                "To keep it running, choose No and minimise the window.", icon="warning"):
            return
        self.root.destroy()  # Windows then ends the app and the link: see engine.Job


def main():
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    main.mutex = api.CreateMutexW(None, False, "Local\\GCOP-Launcher")
    if ctypes.get_last_error() == 183:  # already open: bring it to the front
        user32 = ctypes.windll.user32
        found = user32.FindWindowW(None, TITLE)
        if found:
            user32.ShowWindow(found, 9)
            user32.SetForegroundWindow(found)
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GCOP.Launcher")
    except OSError:
        pass
    root = tk.Tk()
    Window(root)
    if "--minimised" in sys.argv:
        root.iconify()
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # there is no console, so say it in a message box
        common.LOGS.mkdir(parents=True, exist_ok=True)
        (common.LOGS / "launcher.log").write_text(traceback.format_exc(), encoding="utf-8")
        ctypes.windll.user32.MessageBoxW(
            None, f"The launcher could not open.\n\n{exc}\n\nDetails: {common.LOGS}", TITLE, 0x10)
