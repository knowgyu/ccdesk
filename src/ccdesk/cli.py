"""명령줄. 밑줄로 시작하는 명령은 ccdesk가 자기 칸에서 쓴다."""
import locale
import os
import shlex
import sys

from . import app, desk, launch, store, tmux, width

USAGE = """ccdesk                      tmux 안에서 치면 열려요.
ccdesk set                  Claude Code를 켜는 명령을 보여줘요.
ccdesk set claude-deepseek  켜는 명령을 claude-deepseek로 바꿔요."""
OUTSIDE = """ccdesk는 tmux 안에서 켜야 해요.
먼저 tmux 를 치고, 그 안에서 다시 ccdesk 를 치세요."""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    command, *args = sys.argv[1:] or [""]
    try:
        if command == "":
            start()
        elif command == "set":
            set_command(args)
        elif command == "_list":
            _use_utf8()
            app.run()
        elif command == "_run":
            launch.run(args)
        elif command == "_empty":
            launch.empty(*args)
        elif command == "_home":
            launch.home(*args)
        else:
            sys.exit(USAGE)
    except tmux.Problem as e:
        sys.exit(str(e))


def start():
    if not os.environ.get("TMUX"):
        sys.exit(OUTSIDE)
    tmux.check_version()
    desk.open_window(width.wanted())


def set_command(words):
    """켜는 명령을 저장한다. words가 없으면 지금 명령만 보여준다."""
    if words:
        store.put("command", words[0] if len(words) == 1 else shlex.join(words))
        if store.trouble():
            sys.exit(store.trouble())
        print("이제 여는 대화부터 이 명령으로 켜요: " + store.get("command"))
    else:
        print("켜는 명령: " + launch.command())
    if os.environ.get("CCDESK_CLAUDE", "").strip():
        print("환경 변수 CCDESK_CLAUDE가 있어서 그 값을 먼저 써요.")


def _use_utf8():
    # Claude Code에는 사용자의 언어 설정을 그대로 넘겨야 하므로 목록에서만 바꾼다.
    os.environ.setdefault("ESCDELAY", "25")
    try:
        name = locale.setlocale(locale.LC_CTYPE, "")
    except locale.Error:
        name = ""
    if "utf" not in name.lower():
        locale.setlocale(locale.LC_CTYPE, "C.UTF-8")
