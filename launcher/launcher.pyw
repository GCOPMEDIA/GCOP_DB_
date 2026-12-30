"""The window people see. Double-click the desktop icon to open it."""
import ctypes
import queue
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
import winreg
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup
import common
from engine import Engine

TITLE = "GCOP Membership System"
SYMBOLS = {"ok": "●", "busy": "◌", "off": "○", "bad": "▲"}
FONT = "Segoe UI"

# The window follows Windows: light, dark or a contrast theme. Text is at least 4.5:1 on its background.
LOOKS = {
    "light": dict(back="#f5f3f9", text="#211a2b", quiet="#5d5469", line="#857b93", field="#ffffff",
                  button="#ffffff", hover="#efe8f8", link="#663399", main="#663399", main_hover="#4f2579",
                  main_text="#ffffff", ok="#17653a", busy="#8a4b00", off="#5d5469", bad="#a61b2b"),
    "dark": dict(back="#17121f", text="#f1ecf7", quiet="#bdb2cb", line="#8f82a1", field="#1b1524",
                 button="#231c2e", hover="#35274b", link="#cdaef3", main="#8553be", main_hover="#7343ab",
                 main_text="#ffffff", ok="#8fdeb0", busy="#ffc46b", off="#bdb2cb", bad="#ffa3ae"),
    "contrast": dict(back="SystemWindow", text="SystemWindowText", quiet="SystemWindowText",
                     line="SystemWindowText", field="SystemWindow", button="SystemButtonFace",
                     hover="SystemButtonFace", link="SystemButtonText", main="SystemHighlight",
                     main_hover="SystemHighlight", main_text="SystemHighlightText", ok="SystemWindowText",
                     busy="SystemWindowText", off="SystemWindowText", bad="SystemWindowText"),
}


def setting(path, name, otherwise):
    """One of the user's Windows settings."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return otherwise


def windows_look():
    try:
        contrast = int(setting(r"Control Panel\Accessibility\HighContrast", "Flags", 0)) & 1
    except ValueError:
        contrast = 0
    if contrast:
        return "contrast"
    light = setting(r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1)
    return "light" if light else "dark"


class Window:
    def __init__(self, root):
        self.root = root
        self.engine = Engine()
        self.jobs = queue.Queue()
        self.backing_up = False
        self.backup_note = ""
        self.busy = ""
        self.look = None

        root.title(TITLE)
        icon = common.DATA / "gcop.ico"
        if icon.exists():
            root.iconbitmap(str(icon))
        # Text size from Windows Settings > Accessibility
        larger = max(100, min(225, setting(r"Software\Microsoft\Accessibility", "TextScaleFactor", 100))) / 100
        root.tk.call("tk", "scaling", root.tk.call("tk", "scaling") * larger)
        root.bind_class("TButton", "<Return>", lambda event: event.widget.invoke())

        box = tk.Frame(root, padx=24, pady=20)
        box.pack(fill="both", expand=True)
        box.columnconfigure(2, weight=1)
        self.text(box, TITLE, 16, bold=True).grid(row=0, column=0, columnspan=3, sticky="w")
        self.text(box, "Keep this window open and this PC on while people use the app.", 10, "quiet").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(2, 12))
        self.rows = {}
        for number, name in enumerate(("Database", "App", "Online now", "Public link", "Last backup"), 2):
            dot = tk.Label(box, font=("Segoe UI Symbol", 12), width=2)
            dot.grid(row=number, column=0, sticky="w", pady=3)
            self.text(box, name, 11, "quiet", width=12).grid(row=number, column=1, sticky="w")
            text = self.text(box, "", 11, width=44, wraplength="278p")
            text.grid(row=number, column=2, sticky="we")
            self.rows[name] = (dot, text)

        self.link = tk.StringVar()
        ttk.Entry(box, textvariable=self.link, state="readonly", font=(FONT, 11), width=58).grid(
            row=7, column=0, columnspan=3, sticky="we", pady=(14, 4))

        main = tk.Frame(box)
        main.grid(row=8, column=0, columnspan=3, sticky="we", pady=(6, 0))
        extra = tk.Frame(box)
        extra.grid(row=9, column=0, columnspan=3, sticky="we")
        self.open = ttk.Button(main, text="Open the app", style="Main.TButton",
                               command=lambda: webbrowser.open(common.LOCAL_URL))
        self.share = ttk.Button(main, text="Share online", command=self.toggle_share)
        self.copy = ttk.Button(main, text="Copy link", command=self.copy_link)
        self.again = ttk.Button(main, text="Restart", command=self.restart_app)
        self.power = ttk.Button(main, text="Start", command=self.toggle_app)
        self.save = ttk.Button(extra, text="Back up now", command=self.start_backup)
        self.folder = ttk.Button(extra, text="Second backup folder…", command=self.choose_folder)
        self.address = ttk.Button(extra, text="Web address…", command=self.choose_domain)
        for row in ((self.open, self.share, self.copy, self.again, self.power),
                    (self.save, self.folder, self.address)):
            for button in row:
                button.pack(side="left", expand=True, fill="x", padx=3, pady=4)

        # Every button is also in the menus: (button, keys shown, keys to listen for)
        self.entries = []
        bar = tk.Menu(root)
        for title, items in (
                ("App", ((self.open, "Ctrl+O", "<Control-o>"), (self.again, "Ctrl+R", "<Control-r>"),
                         (self.power, "", ""))),
                ("Sharing", ((self.share, "", ""), (self.copy, "Ctrl+L", "<Control-l>"),
                             (self.address, "", ""))),
                ("Backup", ((self.save, "Ctrl+B", "<Control-b>"), (self.folder, "", "")))):
            menu = tk.Menu(bar, tearoff=False)
            for button, shown, keys in items:
                menu.add_command(label=button["text"], accelerator=shown, command=button.invoke)
                self.entries.append((menu, menu.index("end"), button))
                if keys:
                    root.bind(keys, lambda event, b=button: b.invoke())
            if title == "App":
                menu.add_separator()
                menu.add_command(label="Close", accelerator="Alt+F4", command=self.close)
            bar.add_cascade(label=title, menu=menu, underline=0)
        root.config(menu=bar)

        self.dress()
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
        root.resizable(True, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self.work, daemon=True).start()
        self.do("start", self.engine.start)
        self.refresh()

    # ---- how it looks
    @staticmethod
    def text(parent, words, size, colour="text", bold=False, **options):
        label = tk.Label(parent, text=words, font=(FONT + " Semibold" if bold else FONT, size),
                         anchor="w", justify="left", **options)
        label.colour = colour
        return label

    def dress(self):
        """Use the colours Windows is set to."""
        look = windows_look()
        if look == self.look:
            return
        self.look, c = look, LOOKS[look]
        style = ttk.Style()
        style.theme_use("clam")
        for name, back, hover, front, line in (
                ("TButton", c["button"], c["hover"], c["link"], c["line"]),
                ("Main.TButton", c["main"], c["main_hover"], c["main_text"], c["main"])):
            style.configure(name, font=(FONT, 10), padding=(10, 7), background=back, foreground=front,
                            bordercolor=line, lightcolor=back, darkcolor=back, focuscolor=front)
            style.map(name, background=[("disabled", c["back"]), ("active", hover)],
                      foreground=[("disabled", c["quiet"])], bordercolor=[("focus", c["text"])],
                      lightcolor=[("disabled", c["back"]), ("focus", c["text"]), ("active", hover)],
                      darkcolor=[("disabled", c["back"]), ("focus", c["text"]), ("active", hover)])
        style.configure("TEntry", padding=6, fieldbackground=c["field"], foreground=c["text"],
                        insertcolor=c["text"], bordercolor=c["line"], lightcolor=c["field"], darkcolor=c["field"],
                        selectbackground=c["main"], selectforeground=c["main_text"])
        style.map("TEntry", fieldbackground=[("readonly", c["field"])], foreground=[("readonly", c["text"])],
                  bordercolor=[("focus", c["link"])], lightcolor=[("focus", c["link"])])
        self.paint(self.root)

    def paint(self, widget):
        c = LOOKS[self.look]
        if isinstance(widget, (tk.Tk, tk.Toplevel)):
            widget.configure(bg=c["back"])
            widget.update_idletasks()
            dark = ctypes.c_int(self.look == "dark")  # the title bar too
            try:
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.windll.user32.GetParent(widget.winfo_id()), 20, ctypes.byref(dark), 4)
            except OSError:
                pass
        elif isinstance(widget, tk.Label):
            widget.configure(bg=c["back"], fg=c[getattr(widget, "colour", "text")])
        elif isinstance(widget, tk.Frame):
            widget.configure(bg=c["back"])
        for child in widget.winfo_children():
            if not isinstance(child, tk.Menu):
                self.paint(child)

    def dialog(self, title):
        form = tk.Toplevel(self.root, padx=24, pady=20)
        form.withdraw()
        form.title(title)
        form.resizable(False, False)
        if self.root.state() == "normal":
            form.transient(self.root)
        form.bind("<Escape>", lambda event: form.destroy())
        return form

    def present(self, form, first):
        self.paint(form)
        form.geometry(f"+{max(0, self.root.winfo_rootx() + 40)}+{max(0, self.root.winfo_rooty() + 40)}")
        form.deiconify()
        form.grab_set()
        first.focus()

    def ask(self, question, details, action):
        """True if they choose the action. Cancel is the default, so Enter or Esc changes nothing."""
        form, chosen = self.dialog(TITLE), []
        self.text(form, question, 13, bold=True).pack(anchor="w")
        self.text(form, details, 11, "quiet", wraplength="300p").pack(anchor="w", pady=(6, 18))

        def choose():
            chosen.append(True)
            form.destroy()

        ttk.Button(form, text=action, command=choose).pack(side="right")
        cancel = ttk.Button(form, text="Cancel", command=form.destroy)
        cancel.pack(side="right", padx=8)
        self.present(form, cancel)
        form.wait_window()
        return bool(chosen)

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
        self.enable(self.again, not self.busy and engine.wanted)
        self.enable(self.open, running)
        self.enable(self.share, not self.busy and (running or engine.link))
        self.enable(self.copy, engine.link)
        self.enable(self.address, not self.busy and not engine.link)
        self.enable(self.save, not self.backing_up)
        for menu, number, button in self.entries:
            menu.entryconfig(number, label=button["text"], state="disabled" if button.instate(["disabled"]) else "normal")
        self.dress()
        self.root.after(300, self.refresh)

    @staticmethod
    def enable(button, yes):
        button.state(["!disabled" if yes else "disabled"])

    def show(self, name, state, text):
        dot, label = self.rows[name]
        dot.colour, label.colour = state, "bad" if state == "bad" else "text"
        dot.config(text=SYMBOLS[state], fg=LOOKS[self.look][dot.colour])
        label.config(text=text, fg=LOOKS[self.look][label.colour])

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
        elif self.ask("Stop the app?", "Nobody will be able to use it until you start it again.", "Stop the app"):
            self.do("stop", self.engine.stop)

    def restart_app(self):
        if self.ask("Restart the app?", "People using it will have to wait about half a minute. "
                    "The public link stays the same.", "Restart"):
            self.do("restart", self.engine.restart)

    def toggle_share(self):
        if self.engine.link:
            self.do("share", self.engine.stop_sharing)
        elif self.ask("Share the app online?", "Anyone with the link can reach the login page. "
                      "Send it only to people who have an account.", "Share online"):
            self.do("share", self.engine.start_sharing)

    def choose_domain(self):
        """Use our own domain instead of a temporary link."""
        form = self.dialog("Web address")
        config = common.load_config()
        fields = []
        for text, value, hide in (
                ("Web address, for example members.example.org", config.get("domain", ""), ""),
                ("Tunnel key from Cloudflare (starts with eyJ)", config.get("tunnel_key", ""), "•")):
            self.text(form, text, 11).pack(anchor="w")
            field = ttk.Entry(form, width=52, show=hide, font=(FONT, 11))
            field.insert(0, value)
            field.pack(pady=(2, 12))
            fields.append(field)
        problem = self.text(form, "", 11, "bad", wraplength="330p")

        def save():
            try:
                domain, key = common.read_domain(fields[0].get(), fields[1].get())
            except common.SetupError as exc:
                problem.config(text=f"▲ {exc}")
                problem.pack(anchor="w", pady=(0, 12), after=fields[1])
                return
            common.save_config(domain=domain, tunnel_key=key, share_on_start=False)
            form.destroy()

        def remove():
            common.save_config(domain="", tunnel_key="", share_on_start=False)
            form.destroy()

        ttk.Button(form, text="Save", style="Main.TButton", command=save).pack(side="right")
        ttk.Button(form, text="Cancel", command=form.destroy).pack(side="right", padx=8)
        ttk.Button(form, text="Use temporary links", command=remove).pack(side="left")
        self.present(form, fields[0])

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
        if self.engine.wanted and not self.ask(
                "Close and stop the app?", "Nobody will be able to use it. "
                "To keep it running, choose Cancel and minimise this window.", "Close and stop"):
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
