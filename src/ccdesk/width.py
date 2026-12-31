"""목록 폭과 두 칸의 비율: 사용자가 경계선을 끌었을 때만 저장하고, 그 밖의 변화는 되돌린다."""
from . import desk, store, tmux

FOLDED = 3
LEAST = 16


def wanted():
    return FOLDED if store.get("folded") else max(LEAST, store.get("width"))


class ListWidth:
    def __init__(self):
        self.window = self.width = None

    def keep(self, layout, held):
        """폭을 바로잡고 지금 배치를 돌려준다. held는 tmux.strayed에 넘긴다."""
        for _ in range(3):
            if not _visible(layout):
                break
            width = layout.list.width
            window = _window(layout), sum(p.window == layout.window for p in layout.panes.values())
            # 창 크기나 칸 수가 바뀌면 tmux가 폭을 스스로 나눈다. 둘 다 그대로인데 폭만 다르면 끈 것이다.
            dragged = window == self.window and width != self.width and not store.get("folded")
            if dragged and not tmux.strayed(held):
                store.put("width", width)
            if desk.set_width(layout, wanted()):
                layout = desk.Layout()
                if not layout.list or _window(layout) != window[0]:
                    self.window = None  # 맞추는 사이에 창이 또 바뀌었다
                    continue
            self.window, self.width = window, layout.list.width
            break
        return layout


class Ratio:
    def __init__(self):
        self.before = None

    def keep(self, layout, held):
        left, total = desk.divider(layout)
        if not _visible(layout):
            return
        now = total, _window(layout), store.get("ratio")
        want = desk.left_width(total, store.get("ratio"))
        if left != want and now == self.before and not tmux.strayed(held):
            store.put("ratio", desk.usable_ratio(left / total))
            want = desk.left_width(total, store.get("ratio"))
        if left != want:
            desk.move_divider(layout, want)
        self.before = total, _window(layout), store.get("ratio")


def _visible(layout):
    """목록이 있고 한 칸을 크게 보는 중이 아닌지."""
    return layout.list and not layout.list.zoomed


def _window(layout):
    return layout.list.window_width, layout.list.resized
