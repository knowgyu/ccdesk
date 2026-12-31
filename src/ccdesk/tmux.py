"""tmux 명령을 부르고 칸 상태를 읽는 곳. 사용자의 전역 설정은 바꾸지 않는다."""
import functools
import os
import re
import subprocess
import sys
from collections import namedtuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "%d-%d" % (os.stat(ROOT).st_mtime_ns, os.stat(ROOT).st_size)  # 새 파일로 바뀌었는지만 가린다
OLDEST = 3, 2  # 새 세션에 환경 변수를 넘기는 기능 등이 이때 생겼다.
SEPARATE = 3  # 칸을 이만큼 읽을 동안 멈췄다가 끈 경계선은 따로 끈 것으로 본다.
PASS_ON = ("CCDESK_CLAUDE", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "PATH")

def number(value):
    return int(value or 0)


def yes(value):
    return value not in ("", "0")


# 이름을 하나 더하면 모든 칸에서 그 값을 읽는다: tmux에 묻는 말, 받은 글자를 바꾸는 함수.
FIELDS = {
    "id": ("#{pane_id}", str),
    "window": ("#{window_id}", str),
    "window_name": ("#{window_name}", str),
    "session": ("#{session_name}", str),
    "pid": ("#{pane_pid}", number),
    "active": ("#{pane_active}", yes),
    "last": ("#{pane_last}", yes),
    "left": ("#{pane_left}", number),
    "width": ("#{pane_width}", number),
    "height": ("#{pane_height}", number),
    "window_width": ("#{window_width}", number),
    "resized": ("#{@ccdesk_resized}", str),
    "zoomed": ("#{window_zoomed_flag}", yes),
    "window_active": ("#{window_active}", yes),
    "attached": ("#{session_attached}", yes),
    "mouse": ("#{mouse}", yes),
    "next": ("#{@ccdesk_next}", str),
    "desk": ("#{@ccdesk}", yes),
    "role": ("#{@ccdesk_role}", str),
    "sid": ("#{@ccdesk_sid}", str),
    "status": ("#{@ccdesk_status}", str),
    "version": ("#{@ccdesk_version}", str),
    "home": ("#{@ccdesk_home}", str),
    "cwd": ("#{@ccdesk_cwd}", str),
    "since": ("#{@ccdesk_since}", number),
}
Pane = namedtuple("Pane", FIELDS)
Client = namedtuple("Client", "pid term features activity")


THEN = object()  # run의 인자 사이에 넣으면 tmux가 두 명령을 한 번에 이어서 한다.


class Problem(Exception):
    """사용자에게 그대로 보여줄 안내."""


def run(*args):
    # tmux는 ;로 끝나는 인자를 명령 구분으로 읽는다.
    args = [";" if a is THEN else re.sub(r";\Z", r"\\;", str(a)) for a in args]
    try:
        r = subprocess.run(["tmux", "-u", *args], stdin=subprocess.DEVNULL,
                           capture_output=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise Problem("tmux를 찾지 못했어요.")
    except OSError as e:
        raise Problem("tmux를 부르지 못했어요: " + (e.strerror or ""))
    if r.returncode:
        raise Problem("tmux 오류: " + r.stderr.strip())
    return r.stdout.rstrip("\n")


def check_version():
    found = re.fullmatch(r"tmux (?:next-)?((\d+)\.(\d+)\S*)", run("-V"))
    if found and (int(found[2]), int(found[3])) < OLDEST:
        raise Problem("tmux %d.%d 이상이 필요해요. 지금은 %s 버전이에요." % (*OLDEST, found[1]))


def literal(text):
    """tmux가 # 표시를 풀어 쓰는 자리에 넣을 글자."""
    return text.replace("#", "##")


def panes():
    out = {}
    asks, converters = zip(*FIELDS.values())
    for line in run("list-panes", "-a", "-F", "\t".join(asks)).split("\n"):
        values = line.split("\t")
        if len(values) == len(FIELDS):
            out.setdefault(values[0], Pane(*(convert(v) for convert, v in zip(converters, values))))
    return out


def strayed(held):
    """방금 바뀐 칸 크기가, 칸 안에서 시작한 끌기가 경계선을 지나가서 생긴 것인지.

    tmux는 지나가던 끌기도 경계선 끌기로 이어받는다. 단축키 기록에서 바로 앞이 칸 안의 끌기면 그것이다.
    단추를 떼거나 경계선을 누른 것은 기록에 남지 않는다. 그래서 끌다가 잠깐 멈춘 것인지 앞의 끌기를 끝내고
    따로 끈 것인지는 그사이에 ccdesk가 칸을 읽은 횟수(1초에 한 번)로 가린다.
    held는 목록에서 누른 단추가 아직 안 떼어졌는지다.
    """
    found, reads = False, 0
    for line in run("show-messages").split("\n"):  # 최근 것부터 나온다.
        pressed = re.search(r" key (.+?): (\S+)", line)
        if found:
            if pressed:
                return pressed[1] == "MouseDrag1Pane" and (held or reads < SEPARATE)
            reads += "command: list-panes -a" in line
        elif pressed and pressed[2] == "resize-pane":
            if pressed[1] != "MouseDrag1Border":
                return False
            found = True
    return False


def clients(pane):
    """이 칸의 세션을 보는 터미널들. activity는 tmux가 마지막 키나 마우스 신호를 받은 시각(초)이다."""
    lines = run("list-clients", "-t", pane, "-F",
                "#{client_pid}\t#{client_termname}\t#{client_termfeatures}\t#{client_activity}")
    return [Client(*line.split("\t")) for line in lines.split("\n") if line]


def colours_all(clients):
    """터미널이 모두 원하는 색을 그대로 내는지."""
    return all("RGB" in c.features.split(",") for c in clients)


def colours_256(clients):
    """터미널이 모두 256색을 내는지."""
    return all({"256", "RGB"} & set(c.features.split(",")) or terminfo_256(c.term) for c in clients)


@functools.lru_cache(None)
def terminfo_256(name):
    try:
        out = subprocess.run(["tput", "-T", name, "colors"], stdin=subprocess.DEVNULL, capture_output=True).stdout
    except OSError:
        return False
    return out.strip().isdigit() and int(out) >= 256


def tag(pane, **values):
    """칸에 ccdesk 표시를 남긴다: tag(pane, role=..., sid=...)."""
    for name, value in values.items():
        run("set-option", "-p", "-t", pane, "@ccdesk_" + name, value)


def untag(pane, *names):
    for name in names:
        run("set-option", "-p", "-u", "-t", pane, "@ccdesk_" + name)


def program(*args):
    """새 칸에서 ccdesk 자신을 돌리는 인자. 칸은 이 프로세스의 환경을 물려받지 않는다."""
    env = [x for k in PASS_ON if k in os.environ for x in ("-e", k + "=" + os.environ[k])]
    return [*env, sys.executable, ROOT, *args]
