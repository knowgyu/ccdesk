import sys

if sys.version_info < (3, 8):
    sys.exit("ccdesk는 Python 3.8 이상이 필요해요. 지금은 %d.%d 버전이에요." % sys.version_info[:2])

if sys.argv[1:] == ["_list"]:
    # 켜지는 사이에 Ctrl+S를 누르면 터미널이 출력을 멈춰 목록이 빈 채로 남고, Ctrl+C를 누르면 꺼진다.
    import termios
    mode = termios.tcgetattr(0)
    mode[0] &= ~termios.IXON  # 끄면 멈춰 있던 출력도 다시 나온다.
    mode[3] &= ~termios.ISIG
    termios.tcsetattr(0, termios.TCSANOW, mode)

from ccdesk.cli import main

main()
