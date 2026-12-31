"""진짜 tmux 안에서 ccdesk를 켜고 바깥 tmux로 조작하는 시험 도구.

World마다 임시 홈과 tmux 소켓이 따로라서 동시에 돌려도 섞이지 않는다.
좌표는 화면에서 0부터 센 칸이다.
"""
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
import uuid

HERE = pathlib.Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "src"))
from ccdesk.screen import TINTS
PROGRAM = None  # run.py가 정한다: 시험할 ccdesk 파일이나 폴더
TIMEOUT = 20
SPINNER = "[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]"
SLOTS = "empty", "claude", "ended", "guest"  # 대화 자리에 놓이는 칸

# 사용자가 이미 쓰는 설정을 흉내 낸다. 시험이 끝나면 그대로인지 확인한다.
USER_CONF = """
set -g mouse on
set -g escape-time 10
set -g assume-paste-time 0
set -g history-limit 5000
set -g status-left "[내 상태 바] "
setw -g pane-border-style fg=red
bind-key g display-message hi
bind-key -n F9 display-message f9
set-hook -g session-renamed "display-message renamed"
"""
PANE_FIELDS = ("pane_id window_id window_name session_name pane_pid pane_active pane_left pane_top pane_width "
               "pane_height window_active window_width pane_current_path @ccdesk @ccdesk_role @ccdesk_sid").split()


class Case(unittest.TestCase):
    def world(self, **options):
        w = World(**options)
        self.addCleanup(w.close)
        self.addCleanup(self.check, w)
        return w

    def check(self, w):
        """어떤 시험이든 끝날 때 지켜져야 하는 것."""
        self.assertEqual(w.user_state(), w.user_state_before, "사용자의 tmux 설정이 바뀌었어요")
        log = w.settings.parent / "error.log"
        if log.is_file():
            self.fail("숨은 오류가 있어요\n" + log.read_text("utf-8"))


class World:
    def __init__(self, cols=120, rows=30, conf="", env=(), eight_colours=False, term=""):
        """conf는 사용자의 tmux 설정에 더할 줄, env는 사용자의 셸에 더할 환경 변수.

        eight_colours면 8색만 되는 터미널에서 붙는다. 이때는 resize를 쓸 수 없다. term을 주면 그 TERM으로 같은 흉내를 낸다."""
        term = "xterm" if eight_colours else term
        self.clicked = None, 0  # 마지막으로 누른 단추와 시각
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="ccd-"))
        self.home = self.dir / "home"
        self.config = self.home / ".claude"
        self.settings = self.home / ".config" / "ccdesk" / "settings.json"
        self.home.mkdir()
        (self.home / ".bashrc").write_text("PS1='$ '\n")
        (self.home / ".sudo_as_admin_successful").touch()  # sudo 안내를 끈다
        self.fake = self.dir / "fake-claude"
        self.fake.write_text("#!%s\n" % sys.executable + (HERE / "fake_claude.py").read_text("utf-8"), "utf-8")
        self.fake.chmod(0o755)
        (self.dir / "user.conf").write_text(USER_CONF + conf, "utf-8")
        (self.dir / "outer.conf").write_text("set -g status off\nset -g default-terminal tmux-256color\n")
        self.env = {
            "HOME": str(self.home), "PATH": os.environ["PATH"], "SHELL": "/bin/bash", "LANG": "C.UTF-8",
            "TERM": "xterm-256color", "TMUX_TMPDIR": str(self.dir), "CLAUDE_CONFIG_DIR": str(self.config),
            "XDG_CONFIG_HOME": str(self.home / ".config"), "CCDESK_CLAUDE": str(self.fake), **dict(env)}
        try:
            self.inner("-f", self.dir / "user.conf", "new-session", "-d", "-s", "work",
                       "-x", cols, "-y", rows, "bash")
            self.user_state_before = self.user_state()
            attach = "tmux -u -L inner attach -t work"
            if term:
                attach = shlex.join([sys.executable, str(HERE / "eight_colours.py"), term,
                                     str(cols), str(rows), *attach.split()])
            self.outer("-f", self.dir / "outer.conf", "new-session", "-d", "-s", "o",
                       "-x", cols, "-y", rows, "env -u TMUX " + attach)
            self.wait_for("$")
            if term:  # 붙은 직후에 친 글자는 사라질 수 있다.
                self.wait_until(lambda: self.type("x") or "$ x" in self.screen(), "글자가 안 쳐져요")
                self.key("C-u")
        except BaseException:
            self.close()
            raise

    def close(self):
        # 소켓은 이 World의 임시 폴더 안에만 있다.
        pids = []
        for name in ("outer", "inner"):
            pids += self._tmux(name, "list-panes", "-a", "-F", "#{pane_pid}", check=False).split()
            self._tmux(name, "kill-server", check=False)
        # 끝나는 중인 셸이 지운 폴더에 기록을 다시 쓰지 않게 기다린다.
        end = time.monotonic() + 5
        while any(os.path.exists("/proc/" + p) for p in pids) and time.monotonic() < end:
            time.sleep(0.01)
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---- tmux

    def inner(self, *args):
        """사용자의 tmux 서버(ccdesk가 도는 곳)에 직접 묻는다."""
        return self._tmux("inner", *args)

    def outer(self, *args):
        return self._tmux("outer", *args)

    def _tmux(self, name, *args, check=True):
        r = subprocess.run(["tmux", "-u", "-L", name, *map(str, args)], env=self.env, cwd=self.home,
                           stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8")
        if check and r.returncode:
            raise AssertionError("tmux %s: %s" % (args, r.stderr))
        return r.stdout.rstrip("\n")

    def user_state(self):
        asks = ("show-options -s", "show-options -g", "show-options -gw", "show-hooks -g", "show-hooks -gw",
                "show-environment -g", "show-options -t work", "list-keys")
        return {a: self.inner(*a.split()).splitlines() for a in asks}

    def panes(self, **match):
        """안쪽 칸들. panes(role="claude")처럼 고른다. @ccdesk_는 떼고 쓴다."""
        out = []
        fmt = "\t".join("#{%s}" % f for f in PANE_FIELDS)
        for line in self.inner("list-panes", "-a", "-F", fmt).splitlines():
            pane = {f.replace("@ccdesk_", "").replace("@", "").replace("pane_", ""): v
                    for f, v in zip(PANE_FIELDS, line.split("\t"))}
            if all(pane[k] == str(v) for k, v in match.items()):
                out.append(pane)
        return out

    def slots(self):
        """대화 자리의 칸들. 왼쪽부터."""
        window = self.panes(role="list")[0]["window_id"]
        return sorted((p for p in self.panes(window_id=window) if p["role"] in SLOTS), key=lambda p: int(p["left"]))

    def slot_sids(self):
        """대화 자리에 보이는 세션 번호. 빈 칸은 빈 글자."""
        return [p["sid"] for p in self.slots()]

    # ---- 설정과 대화 기록

    def save(self, **settings):
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps(settings), "utf-8")

    def folder(self, name):
        path = self.home / name
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    def conversation(self, folder, question="질문", age=0, rows=(), sid=None, talked=True):
        """예전 대화를 하나 만든다. age는 몇 초 전에 썼는지. talked면 켜자마자 말을 건 것으로 친다. 세션 번호를 돌려준다."""
        sid = sid or str(uuid.uuid4())
        path = self.transcript(sid, folder)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        first = [{"type": "user", "message": {"role": "user", "content": question}}] if question else []
        when = "2099-01-01T00:00:00.000Z" if talked else time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - age))
        self.append(sid, *[{"cwd": str(folder), "sessionId": sid, "timestamp": when, **r} for r in [*first, *rows]], age=age)
        return sid

    def transcript(self, sid, folder=None):
        if folder:
            return self.config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(folder)) / (sid + ".jsonl")
        return next(self.config.glob("projects/*/%s.jsonl" % sid))

    def append(self, sid, *rows, age=0):
        path = self.transcript(sid)
        with open(path, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        os.utime(path, (time.time() - age,) * 2)

    # ---- 가짜 Claude

    def launches(self):
        """가짜 Claude가 켜진 순서대로 pid, args, cwd."""
        path = self.home / "launches.jsonl"
        return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []

    def record(self, sid):
        """켜진 세션의 기록 파일 경로."""
        for path in (self.config / "sessions").glob("*.json"):
            if json.loads(path.read_text())["sessionId"] == sid:
                return path
        raise AssertionError("세션 기록이 없어요: " + sid)

    def set_status(self, sid, status, **more):
        """busy, waiting, idle. waitingFor 같은 값은 more로 준다."""
        path = self.record(sid)
        data = dict(json.loads(path.read_text()), status=status, updatedAt=int(time.time() * 1000), **more)
        temp = path.with_suffix(".test")
        temp.write_text(json.dumps(data))
        os.replace(temp, path)

    # ---- 조작

    def command(self, *args):
        return " ".join(map(shlex.quote, [sys.executable, str(PROGRAM), *args]))

    def ccdesk(self):
        """지금 보이는 셸에서 ccdesk를 친다."""
        self.type(self.command())
        self.key("Enter")
        self.wait_until(lambda: any(p["role"] == "list" and p["window_active"] == "1" for p in self.panes()),
                        "ccdesk 창이 안 열렸어요")

    def reopen(self):
        """ccdesk 창을 닫고 다시 켠다."""
        self.inner("kill-window", "-t", self.panes(role="list")[0]["window_id"])
        self.wait_for(r"\$")
        self.ccdesk()

    def start(self, title):
        """대화를 눌러 켜고 세션 기록이 생길 때까지 기다린다."""
        count = len(self.launches())
        self.click(title)
        self.wait_until(lambda: len(self.launches()) > count, "안 켜졌어요: " + title)
        return self.launches()[-1]

    def unhurried(self):
        """앞서 누른 것과 이어서 두 번 누른 것으로 치지 않을 만큼 기다린다."""
        time.sleep(max(0, self.clicked[1] + 1.1 - time.monotonic()))

    def press_close(self, title):
        """그 줄의 ×를 누른다."""
        line = self.wait_until(lambda: "×" in self.row(title) and self.row(title), "×가 없어요: " + title)
        y = self.list_lines().index(line)
        self.unhurried()
        self.click((self.find("×")[0], y))

    def type(self, text):
        self.outer("send-keys", "-t", "o", "-l", "--", text)

    def key(self, *names):
        """tmux 키 이름: Enter, Escape, Up, C-b ..."""
        self.outer("send-keys", "-t", "o", *names)

    def mouse(self, code, x, y, end="M"):
        self.type("\033[<%d;%d;%d%s" % (code, x + 1, y + 1, end))

    def click(self, target, dx=0, button=0):
        """글자나 (x, y)를 누른다. button=2는 우클릭."""
        x, y = self.find(target) if isinstance(target, str) else target
        # tmux는 0.3초 안에 다른 단추를 누르면 그 신호를 버린다.
        if self.clicked[0] != button:
            time.sleep(max(0, self.clicked[1] + 0.35 - time.monotonic()))
        self.clicked = button, time.monotonic()
        self.type("".join("\033[<%d;%d;%d%s" % (button, x + dx + 1, y + 1, e) for e in "Mm"))

    def move(self, x, y):
        self.mouse(35, x, y)

    def drag(self, start, end):
        time.sleep(max(0, self.clicked[1] + 0.35 - time.monotonic()))  # 잇달아 누른 것으로 보면 다음 누름을 버린다.
        self.mouse(0, *start)
        self.mouse(32, *start)
        self.mouse(32, *end)
        self.mouse(0, *end, end="m")
        self.clicked = 0, time.monotonic()

    def drag_through(self, start, end, pause_at=None):
        """터미널처럼 지나는 칸마다 신호를 보낸다. pause_at은 끌다가 잠깐 멈출 x."""
        time.sleep(max(0, self.clicked[1] + 0.35 - time.monotonic()))
        (x, y), last = start, end[0]
        step = 1 if last > x else -1
        signals = [(0, x, "M"), *((32, i, "M") for i in range(x + step, last + step, step)), (0, last, "m")]
        text = ""
        for code, at, kind in signals:
            text += "\033[<%d;%d;%d%s" % (code, at + 1, y + 1, kind)
            if at == pause_at:
                self.type(text)
                time.sleep(1.5)
                text = ""
        self.type(text)
        self.clicked = 0, time.monotonic()

    def wheel(self, x, y, down=True):
        self.mouse(65 if down else 64, x, y)

    def resize(self, cols, rows):
        self.outer("resize-window", "-t", "o", "-x", cols, "-y", rows)

    # ---- 화면

    def screen(self, styled=False):
        """바깥 화면 전체. styled면 색 신호까지."""
        return self.outer("capture-pane", "-p", "-t", "o", *(["-e"] if styled else []))

    def styles(self, raw=False):
        """화면의 줄마다 [(글자, 글자색, 배경색, 효과)]. 한글은 두 칸 가운데 앞 칸에만 있다.

        ccdesk가 색조를 바꾼 색은 원래 색 번호로 돌려 적는다. raw면 그대로 적는다."""
        tints = {} if raw else {";".join(str(int(c[i:i + 2], 16)) for i in (1, 3, 5)): str(n) for n, c in TINTS.items()}
        out = []
        fg = bg = ""
        effects = set()
        for line in self.screen(styled=True).splitlines():
            row = []
            for signal, char in re.findall(r"\033\[([\d;:]*)m|(.)", line.replace("\x0e", "").replace("\x0f", "")):
                if char:
                    row += [(char, fg, bg, frozenset(effects))] + [("", fg, bg, frozenset(effects))] * (cells(char) - 1)
                    continue
                codes = (signal or "0").split(";")
                while codes:
                    code = int(codes.pop(0).split(":")[0] or 0)
                    if code == 0:
                        fg, bg, effects = "", "", set()
                    elif code in (38, 48):
                        size = 2 if codes[0] == "5" else 4
                        colour, codes = ";".join(codes[1:size]), codes[size:]
                        colour = tints.get(colour, colour)
                        fg, bg = (colour, bg) if code == 38 else (fg, colour)
                    elif 30 <= code <= 37 or code == 39:
                        fg = "" if code == 39 else "basic%d" % (code - 30)
                    elif 40 <= code <= 47 or code == 49:
                        bg = "" if code == 49 else "basic%d" % (code - 40)
                    elif code < 10:
                        effects.add(code)
                    elif code in (22, 24, 27):
                        effects -= {22: {1, 2}, 24: {4}, 27: {7}}[code]
            out.append(row)
        return out

    def list_lines(self):
        """목록 칸의 줄들. 몇 번째인지가 화면의 y와 같다."""
        pane = self.panes(role="list")[0]
        return [""] * int(pane["top"]) + self.inner("capture-pane", "-p", "-t", pane["id"]).replace("▌", " ").splitlines()

    def list_body(self):
        """위에 고정된 줄을 뺀 목록. 뒤쪽 빈칸과 단추, 대화 수는 뗀다."""
        lines = [re.sub(r"( {2,}\d+)?( +[+×])? *$", "", line) for line in self.list_lines()]
        while lines and not lines[0]:
            lines.pop(0)
        return lines[lines.index("") + 1:] if "" in lines else []

    def row(self, title):
        return next((l for l in self.list_lines() if title in l and "+ " not in l and not re.search(r"\S · ", l)), "")

    def wait_mark(self, title, mark):
        """제목 앞 표시가 mark가 될 때까지 기다린다. 빈 글자는 꺼진 대화다."""
        self.wait_until(lambda: re.fullmatch(mark, self.row(title).split(title)[0].strip()) if self.row(title) else None,
                        "%s 앞 표시가 %r가 아니에요" % (title, mark))

    def list_items(self):
        """목록의 폴더와 대화 이름만. 위쪽 단추 줄, 상태 표시, 줄 끝의 단추와 시간, 아래 요약은 뺀다."""
        lines = self.list_lines()
        lines = lines[:next((i for i, l in enumerate(lines) if l.startswith("── 요약")), None)]
        lines = [re.sub(r"^  [!●○·⠀-⣿] |( +▸)?( +(방금|\d+(분|시간|일|주|달|년)?))?( +[+×])? *$", "", l).strip()
                 for l in lines]
        return [l for l in lines if l and " · " not in l and not l.startswith(("+ 새 세션", "◫"))]

    def summary(self):
        """목록 아래 요약의 줄들. 없으면 빈 목록이다."""
        lines = [" ".join(l.split()) for l in self.list_lines()]
        at = next((i for i, l in enumerate(lines) if l.startswith("── 요약")), len(lines))
        return [l for l in lines[at + 1:] if l]

    def find(self, text):
        """글자가 처음 나오는 칸의 (x, y). 나올 때까지 기다린다. 맨 윗줄은 제목 줄이라 나중에 본다."""
        def look():
            first, *rest = enumerate(self.screen().splitlines())
            for y, line in [*rest, first]:
                if text in line:
                    return cells(line[:line.index(text)]), y
        return self.wait_until(look, "화면에 없어요: " + text)

    def wait_for(self, pattern):
        """정규식이 화면에 나올 때까지 기다린다."""
        return self.wait_until(lambda: re.search(pattern, self.screen()), "안 나와요: " + pattern)

    def wait_gone(self, pattern):
        self.wait_until(lambda: not re.search(pattern, self.screen()), "안 없어져요: " + pattern)

    def wait_until(self, check, message, timeout=TIMEOUT):
        end = time.monotonic() + timeout
        while True:
            found = check()
            if found:
                return found
            if time.monotonic() > end:
                raise AssertionError((message() if callable(message) else message) + "\n" + self.screen())
            time.sleep(0.03)


def cells(s):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def gone(pid):
    return not os.path.exists("/proc/%d" % pid)
