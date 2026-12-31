"""목록 위에 있는 마우스의 자리.

마우스가 목록을 벗어나면 tmux는 옆 칸에 신호를 보내고 목록에는 아무것도 알리지 않는다.
그래서 두 가지로 알아챈다. tmux가 목록이 모르는 신호를 받았거나, 밖으로 향하던 중에 신호가 끊겼다.
"""
import time

from .screen import MOVE, PRESS, Mouse

STOPPED = 0.3
UNSURE = 1.5  # tmux는 마지막 신호의 시각을 초까지만 알려준다. 신호가 끊기고 이만큼은 자주 물어본다.


class Pointer:
    def __init__(self, size):
        self.size = size  # 목록의 (높이, 폭)을 돌려주는 함수
        self.hovers = False  # 올리기 신호가 온 적이 있는지
        self.at = None  # (x, y)
        self.held = False  # 목록에서 누른 단추를 아직 안 뗐는지. 밖에서 떼면 그 뒤에 움직여야 안다.
        self.last = 0  # 목록이 마지막으로 신호를 받은 시각
        self.leaving = False  # 같은 빠르기로 한 번 더 움직이면 목록 밖인지
        self.viewers = None

    def heard(self, event):
        """목록에 온 신호를 모두 알려준다."""
        self.last = time.time()
        if not isinstance(event, Mouse):
            return
        if event.kind in (PRESS, MOVE):
            self.held = event.kind == PRESS
        self.hovers = self.hovers or event.kind == MOVE
        if self.hovers:
            x, y, _ = event
            dx, dy = (x - self.at[0], y - self.at[1]) if self.at else (0, 0)
            height, width = self.size()
            self.leaving = not (0 <= x + dx < width and 0 <= y + dy < height)
            self.at = x, y

    def unsure(self):
        return bool(self.at) and time.time() - self.last < UNSURE

    def check(self, clients, on_button):
        """마우스가 나갔으면 자리를 잊는다."""
        viewers = {c.pid for c in clients}
        if viewers != self.viewers:
            # 다른 터미널로 다시 붙었다. 올리기가 되는지 새로 지켜본다.
            self.viewers, self.hovers, self.at = viewers, False, None
        elsewhere = any(int(c.activity) > int(self.last) for c in clients)
        # 단추는 목록 끝에 있다. 단추 위에서 멈췄으면 나간 게 아니라 누르러 온 것으로 본다.
        left = self.leaving and not on_button
        if elsewhere or left and time.time() - self.last > STOPPED:
            self.at, self.leaving = None, False
