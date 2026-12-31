"""Starts, watches and stops the app and its public link. No window code here."""
import ctypes
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from urllib.parse import urlparse

import psycopg2

import common
import logs

LINK = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
OURSELVES = {"User-Agent": "GCOP-Launcher"}  # so these checks are not noted as visits: see GCOP_/visits.py
START_PROBLEMS = {
    2: "The app's settings are missing or wrong on this PC.",
    3: "The app could not reach the database.",
    4: "The database needs an update before this version can run.",
}


class Job:
    """Windows closes everything in the job if the launcher closes or crashes."""

    def __init__(self):
        class Basic(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", wintypes.DWORD),
                        ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                        ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateJobObjectW.restype = wintypes.HANDLE
        self.api.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        self.api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self.handle = self.api.CreateJobObjectW(None, None)
        limits = Extended()
        limits.basic.flags = 0x2000  # KILL_ON_JOB_CLOSE
        if not self.api.SetInformationJobObject(
                self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())

    def add(self, process):
        if not self.api.AssignProcessToJobObject(self.handle, int(process._handle)):
            process.kill()
            raise ctypes.WinError(ctypes.get_last_error())


def check_database():
    """Returns "" when the database answers, otherwise what is wrong."""
    try:
        db = common.database()
    except common.SetupError as exc:
        return str(exc)
    try:
        psycopg2.connect(host=db["host"], port=db["port"], user=db["user"],
                         password=db["password"], dbname=db["dbname"], connect_timeout=4).close()
    except psycopg2.OperationalError as exc:
        if "password authentication" in str(exc):
            return "The saved database password is wrong."
        if "does not exist" in str(exc):
            return "The database was not found on this PC."
        return "The database is not running. Restart this PC and try again."
    return ""


def app_answers(timeout=5):
    request = urllib.request.Request(common.LOCAL_URL, headers=OURSELVES)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as page:
            return page.status == 200
    except OSError:
        return False


def domain_opens(link):
    """Does our web address really reach this app?"""
    request = urllib.request.Request(link, headers=OURSELVES)
    try:
        with urllib.request.urlopen(request, timeout=8) as page:
            return page.status == 200
    except urllib.error.HTTPError as exc:
        return exc.code == 403  # Cloudflare is there but wants a real browser
    except OSError:
        return False


class Engine:
    """Every status is (state, text): state is ok, busy, off or bad."""

    def __init__(self):
        self.job = Job()
        self.lock = threading.RLock()
        self.server = self.tunnel = None
        self.wanted = False
        self.link = ""
        self.online = None  # people using the app, None until it reports
        self.database = ("busy", "Checking…")
        self.app = ("off", "Stopped")
        self.share = ("off", "Not shared")

    def _launch(self, command, **streams):
        process = subprocess.Popen([str(c) for c in command], cwd=common.PROJECT,
                                   creationflags=common.NO_WINDOW, **streams)
        self.job.add(process)
        return process

    def _listen(self, server):
        """Read the server's reports until it ends. Other lines are ordinary prints."""
        for line in server.stdout:
            found = re.fullmatch(rb"ONLINE (\d+)\s*", line)
            if found and server is self.server:
                self.online = int(found[1])
        if server is self.server:
            self.online = None

    @staticmethod
    def _end(process):
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()

    # ---- the app
    def start(self):
        with self.lock:
            self.wanted = True
            if self.server and self.server.poll() is None:
                return
            self.app = ("busy", "Starting…")
            problem = check_database()
            self.database = ("bad", problem) if problem else ("ok", "Connected")
            if problem:
                self.app = ("bad", "Waiting for the database")
                return
            if app_answers(2):
                self.wanted = False
                self.app = ("bad", "Another copy is already running on this PC")
                return
            with logs.open_log("start.log") as errors:
                self.server = self._launch(
                    [common.PYTHON, common.PROJECT / "launcher" / "serve.py"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors)
            self.online = None
            threading.Thread(target=self._listen, args=(self.server,), daemon=True).start()
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                code = self.server.poll()
                if code is not None:
                    self.app = ("bad", START_PROBLEMS.get(code, "The app could not start."))
                    # These need a person; anything else is retried by watch()
                    self.wanted = code not in (2, 4)
                    return
                if app_answers(2):
                    self._tell_server()
                    self.app = ("ok", "Running")
                    self._share_again()
                    return
                time.sleep(0.3)
            self._end(self.server)
            self.app = ("bad", "The app took too long to start")

    def stop(self):
        with self.lock:
            self._close_link()
            self.wanted = False
            self._end(self.server)
            self.server = None
            self.online = None
            self.app = ("off", "Stopped")

    def restart(self):
        """Stop and start the app, for example after an update. The public link stays the same."""
        with self.lock:
            self.app = ("busy", "Restarting…")
            self.online = None
            self._end(self.server)
            self.server = None
            deadline = time.monotonic() + 10  # Windows can take a moment to close it fully
            while app_answers(1) and time.monotonic() < deadline:
                time.sleep(0.2)
            self.start()

    def watch(self):
        """Called every few seconds: refresh the statuses, restart the app if it died."""
        with self.lock:
            problem = check_database()
            self.database = ("bad", problem) if problem else ("ok", "Connected")
            if self.wanted:
                if not self.server or self.server.poll() is not None:
                    self.start()
                elif problem:
                    self.app = ("bad", "Waiting for the database")
                elif app_answers():
                    self.app = ("ok", "Running")
                else:
                    self.app = ("bad", "The app is not answering")
            if self.tunnel and self.tunnel.poll() is not None:
                self._close_link()
                self.share = ("bad", "The link was lost. Click Share online again.")
            if self.app[0] == "ok":
                if not self.tunnel:
                    self._share_again()
                elif self.share[0] == "busy":
                    self._check_domain()

    # ---- the public link
    @staticmethod
    def _link_messages(begins):
        with open(common.LOGS / "link.log", "rb") as log:
            log.seek(begins)
            return log.read().decode("utf-8", "replace")

    def _tell_server(self):
        if self.server and self.server.poll() is None:
            self.server.stdin.write((urlparse(self.link).hostname or "").encode() + b"\n")
            self.server.stdin.flush()

    def _share_again(self):
        """With our own domain the address never changes, so sharing comes back by itself."""
        config = common.load_config()
        if config.get("domain") and config.get("share_on_start") and not self.tunnel:
            self.start_sharing()

    def _check_domain(self):
        self.share = (("ok", "Online") if domain_opens(self.link) else
                      ("busy", "Connected, but the address does not open yet"))

    def start_sharing(self):
        with self.lock:
            config = common.load_config()
            domain = config.get("domain")
            if self.app[0] != "ok":
                self.share = ("bad", "Start the app first")
                return
            if self.tunnel:
                return
            if not common.CLOUDFLARED.exists():
                self.share = ("bad", "The sharing tool is missing on this PC")
                return
            self.share = ("busy", "Creating the link…")
            command = [common.CLOUDFLARED, "tunnel", "--no-autoupdate"]
            env = dict(os.environ)
            if domain:
                command.append("run")
                env["TUNNEL_TOKEN"] = config.get("tunnel_key", "")
            else:
                command += ["--url", f"http://{common.HOST}:{common.PORT}"]
            with logs.open_log("link.log") as log:
                begins = log.tell()  # older messages must not be taken for this link
                self.tunnel = self._launch(command, env=env, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=log)
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline and self.tunnel.poll() is None:
                text = self._link_messages(begins)
                found = LINK.search(text)
                if (domain or found) and "Registered tunnel connection" in text:
                    self.link = f"https://{domain}" if domain else found.group()
                    self._tell_server()
                    if domain:
                        common.save_config(share_on_start=True)
                        self._check_domain()
                    else:
                        self.share = ("ok", "Online")
                    return
                time.sleep(0.3)
            refused = "token is not valid" in self._link_messages(begins)
            self._close_link()
            if refused:
                common.save_config(share_on_start=False)
            self.share = ("bad", "Cloudflare did not accept the tunnel key." if refused else
                          "Could not create the link. Check the internet connection.")

    def stop_sharing(self):
        """Someone chose to stop, so don't share again by itself."""
        with self.lock:
            if common.load_config().get("share_on_start"):
                common.save_config(share_on_start=False)
            self._close_link()

    def _close_link(self):
        with self.lock:
            self._end(self.tunnel)
            self.tunnel = None
            self.link = ""
            self._tell_server()
            self.share = ("off", "Not shared")
