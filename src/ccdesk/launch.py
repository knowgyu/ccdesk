"""Claude Code를 켜는 곳과, 대화가 없는 칸의 안내."""
import os
import select
import signal
import subprocess
import termios
import time
import tty

from . import desk, store, text, tmux

NOT_FOUND = 127
# Claude Code가 갑자기 죽으면 마우스 신호, 글자 색, 스크롤 범위가 바뀐 채로 남는다.
RESET = "\033[0m\033[?1000l\033[?1002l\033[?1003l\033[?1006l\033[?2004l\033[r"

# 여기에는 돌아갈 셸이 없으므로 Ctrl+Z로 멈추면 바로 다시 잇는다.
# bash는 안에서 돌던 것이 멈추면 while을 그만두므로 함수가 자신을 다시 부른다.
# 멈춘 동안 친 Enter는 줄바꿈으로 바뀐다. 새 프로세스를 띄우지 않는 명령만 써서 바로 잇는다.
RESUME = """ccdesk_code=$?
ccdesk_resume() {
  builtin compgen -A stopped >/dev/null || return "$ccdesk_code"
  builtin fg >/dev/null
  ccdesk_code=$?
  ccdesk_resume
}
ccdesk_resume"""


def start(cwd, sid, flag):
    """flag는 --resume 또는 --session-id. 아직 안 보이는 새 칸을 돌려준다."""
    return desk.park(cwd, sid, ("_run", flag, sid))


def command():
    return os.environ.get("CCDESK_CLAUDE", "").strip() or store.get("command").strip() or store.DEFAULTS["command"]


def run(args):
    """칸 안에서 Claude Code를 돌리고, 끝나면 안내로 바꾼다."""
    # SIG_IGN은 자식에게 물려지므로 빈 함수로 막는다.
    signal.signal(signal.SIGINT, lambda *_: None)
    name = command()
    # alias는 대화형 셸에서만 풀린다. 셸 설정이 폴더를 옮길 수 있어 다시 돌아온다.
    script = 'builtin cd -- "$1"; shift\n' + name + ' "$@"\n' + RESUME
    code = subprocess.call(["bash", "-ic", script, "ccdesk", os.getcwd(), *args])
    # 대화형 셸이 터미널을 가져갔으므로 되찾는다.
    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    os.tcsetpgrp(0, os.getpgrp())
    me = os.environ["TMUX_PANE"]
    tmux.tag(me, role=desk.ENDED)
    _say(_ending(code, name), clear=code == 0)
    if _seen(code):
        tmux.tag(me, role=desk.EMPTY, sid="")
        _stay()


def home(guest):
    """가져간 대화의 자리를 지킨다. Enter를 누르면 돌아오고, 대화 칸이 없어지면 그 자리에서 셸을 켠다."""
    before = termios.tcgetattr(0)
    _say(["이 대화는 ccdesk에서 보고 있어요.", "Enter를 누르면 여기로 돌아와요."], clear=True, hint=False)
    while guest in tmux.panes():
        if select.select([0], [], [], 1)[0]:
            typed = os.read(0, 1024)
            if not typed:
                return
            if b"\r" in typed:
                desk.give_back(guest)
    termios.tcsetattr(0, termios.TCSANOW, before)
    tmux.untag(os.environ["TMUX_PANE"], "role")
    print(RESET + "\033[2J\033[H\033[?25hccdesk에서 이 대화를 닫았어요. ccdesk 목록에서 다시 열 수 있어요.", flush=True)
    shell = tmux.run("show-options", "-gv", "default-shell") or "/bin/sh"
    os.execv(shell, ["-" + os.path.basename(shell)])


def empty(*lines):
    _say(lines, clear=True)
    _stay()


def _ending(code, name):
    if code == 0:
        return ["Claude Code가 끝났어요."]
    if code != NOT_FOUND:
        return ["Claude Code가 오류로 끝났어요. 위 내용을 확인해 주세요."]
    if os.environ.get("CCDESK_CLAUDE", "").strip():
        how = ["환경 변수 CCDESK_CLAUDE의 값을 바꾼 뒤, ccdesk 창을 닫고 다시 켜 주세요."]
    else:
        how = ["켜는 명령은 셸에서 이렇게 바꿔요.", "ccdesk set 명령", "예: ccdesk set claude-deepseek"]
    return [name + " 명령을 찾지 못했어요.", "", *how, ""]


def _seen(code):
    """안 보이는 칸이면 사용자가 볼 때까지 이유를 남겨 둔다. 정상 종료는 남길 것이 없다."""
    end = time.monotonic() + 2  # 켜자마자 끝나면 아직 자리를 바꾸는 중일 수 있다.
    while not desk.Layout().shows(os.environ["TMUX_PANE"]):
        if code == 0 and time.monotonic() > end:
            return False
        time.sleep(0.3)
    return True


def _say(lines, clear, hint=True):
    tty.setraw(0, termios.TCSANOW)
    if clear:
        start = "\033[2J\033[3J\033[H"  # 지난 글자도 지워야 칸이 커질 때 다시 나오지 않는다.
    else:
        start = "\033[%d;1H" % _last_line()
    room = max(10, os.get_terminal_size().columns - 4)
    shown = [part for line in [*lines, *(["왼쪽에서 대화를 골라 주세요."] if hint else [])] for part in text.wrap(line, room) or [""]]
    print(RESET + start + "\r\n" + "".join("\r\n   " + s for s in shown) + "\033[?25l", end="", flush=True)


def _last_line():
    """글자가 있는 마지막 줄. 커서는 화면 가운데에 남아 있을 수 있다."""
    # 커서 위치를 물어 답이 오면 앞서 나온 글자도 모두 그려진 것이다.
    print("\033[6n", end="", flush=True)
    while select.select([0], [], [], 1)[0] and b"R" not in os.read(0, 1024):
        pass
    return tmux.run("capture-pane", "-p", "-t", os.environ["TMUX_PANE"]).count("\n") + 1


def _stay():
    while os.read(0, 1024):
        pass
