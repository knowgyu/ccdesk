#!/usr/bin/env python3
"""색이 적은 터미널 흉내: 첫 인자를 TERM으로 쓴다. 바깥 tmux에 종류를 묻는 신호를 지우고 나머지 인자로 받은 명령을 돌린다.

그대로 두면 안쪽 tmux가 바깥 tmux를 알아보고 TERM과 상관없이 256색을 쓴다.
"""
import os
import pty
import re
import sys


def read(fd):
    # 빈 값을 돌려주면 끝난 것으로 알기 때문에 아무 일도 안 하는 신호로 바꾼다.
    return re.sub(rb"\033\[>(0?c|0?q)", b"\033[m", os.read(fd, 65536))


os.environ["TERM"], cols, rows, *command = sys.argv[1:]
pty.spawn(["sh", "-c", 'stty cols "$0" rows "$1"; shift; exec "$@"', cols, rows, *command], read)
