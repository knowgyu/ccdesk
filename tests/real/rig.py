"""Runs the installed Claude Code against FakeModel in a throwaway home.

    with Rig() as rig:
        rig.start("--session-id", sid)   # Claude Code in a private tmux
        rig.prompt("SLOW please")
        rig.wait_status("busy")

`rig.env` is the whole environment to use for any other program under test.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from fakemodel import FakeModel


def find_claude():
    return shutil.which("claude") or shutil.which(str(Path.home() / ".local/bin/claude"))


def missing():
    """Why the real Claude Code cannot be tested here, or None."""
    if not find_claude():
        return "Claude Code(claude)가 설치되어 있지 않아요"
    if not shutil.which("tmux"):
        return "tmux가 설치되어 있지 않아요"
    return None


def wait_for(check, what, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


class Rig:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="ccdesk-real-"))
        self.home = self.root / "home"
        self.config = self.home / ".claude"
        self.work = self.home / "work"
        self.work.mkdir(parents=True)
        self.config.mkdir()
        bin_dir = self.home / ".local/bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "claude").symlink_to(Path(find_claude()).resolve())
        self.trust(self.work)
        # Auto mode, the default, does not ask for permission; "disable" also stops the offer to use it.
        (self.config / "settings.json").write_text(json.dumps(
            {"permissions": {"defaultMode": "default", "disableAutoMode": "disable"}}))
        self.model = FakeModel().start()
        # Built from nothing, so the user's own settings, tokens and Windows PATH stay out.
        self.env = {
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.config),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_DATA_HOME": str(self.home / ".local/share"),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "XDG_STATE_HOME": str(self.home / ".local/state"),
            "TMUX_TMPDIR": str(self.root),
            "TMPDIR": str(self.root),
            "PATH": f"{bin_dir}:/usr/local/bin:/usr/bin:/bin",
            "SHELL": "/bin/bash",
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "ANTHROPIC_BASE_URL": self.model.url,
            "ANTHROPIC_AUTH_TOKEN": "test",
            "HTTPS_PROXY": self.model.url,
            "NO_PROXY": "127.0.0.1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL": "1",
            "DISABLE_AUTOUPDATER": "1",
            "DISABLE_TELEMETRY": "1",
            "DISABLE_ERROR_REPORTING": "1",
        }

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.tmux("kill-server", check=False)
        self.model.stop()
        self.stop_background()
        # Claude Code may still be writing while it goes down.
        for _ in range(20):
            shutil.rmtree(self.root, ignore_errors=True)
            if not self.root.exists():
                break
            time.sleep(0.1)

    def stop_background(self):
        """Ends the daemon Claude Code leaves behind for background sessions, known by our HOME."""
        ours = f"HOME={self.home}".encode()
        for proc in Path("/proc").glob("[0-9]*"):
            try:
                if ours in (proc / "environ").read_bytes().split(b"\0"):
                    sockets = re.search(rb"/tmp/cc-daemon-\d+/\w+", (proc / "cmdline").read_bytes())
                    os.kill(int(proc.name), signal.SIGKILL)
                    if sockets:
                        shutil.rmtree(sockets[0].decode(), ignore_errors=True)
            except OSError:
                pass

    def trust(self, folder):
        """Lets Claude Code start in `folder` without its first-run questions."""
        path = self.config / ".claude.json"
        state = json.loads(path.read_text()) if path.exists() else {
            "hasCompletedOnboarding": True, "theme": "dark", "projects": {}}
        state["projects"][str(folder)] = {"hasTrustDialogAccepted": True}
        path.write_text(json.dumps(state))

    def tmux(self, *args, check=True):
        return subprocess.run(["tmux", "-L", "real", "-f", "/dev/null", *args], env=self.env,
                              check=check, capture_output=True, text=True).stdout

    def start(self, *args):
        """Runs `claude *args` in a new tmux session and waits for its prompt."""
        self.pane, pid = self.tmux(
            "new-session", "-d", "-P", "-F", "#{pane_id} #{pane_pid}", "-x", "110", "-y", "40",
            "-c", str(self.work), "claude", *args).split()
        self.pid = int(pid)
        self.wait_status("idle")
        self.wait_screen("❯")

    def screen(self):
        return self.tmux("capture-pane", "-p", "-t", self.pane)

    def wait_screen(self, text):
        try:
            wait_for(lambda: text in self.screen(), repr(text))
        except AssertionError as error:
            raise AssertionError(f"{error}\n{self.screen()}") from None

    def key(self, name):
        self.tmux("send-keys", "-t", self.pane, name)

    def prompt(self, text):
        self.tmux("send-keys", "-t", self.pane, "-l", text)
        self.wait_screen(text)
        self.key("Enter")

    def approve(self):
        """Says yes to the permission dialog, which ignores keys for a moment after it appears."""
        def answered():
            self.key("Enter")
            time.sleep(0.3)
            return self.record().get("status") != "waiting"
        self.wait_screen("Do you want")
        wait_for(answered, "the permission dialog to close")

    def record_path(self):
        return self.config / "sessions" / f"{self.pid}.json"

    def record(self):
        try:
            return json.loads(self.record_path().read_text())
        except (FileNotFoundError, ValueError):
            return {}

    def wait_status(self, status):
        try:
            wait_for(lambda: self.record().get("status") == status, status)
        except AssertionError as error:
            raise AssertionError(f"{error}; record {self.record()}\n{self.screen()}") from None
        return self.record()

    def rows(self, session_id):
        """Transcript rows of a conversation, [] when it has no file yet."""
        found = list(self.config.glob(f"projects/*/{session_id}.jsonl"))
        text = found[0].read_text(errors="replace") if found else ""
        return [json.loads(line) for line in text[:text.rfind("\n") + 1].split("\n")[:-1]]  # the last row may be half written
