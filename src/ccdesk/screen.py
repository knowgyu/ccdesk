"""목록 칸에 줄을 그리고 마우스와 키를 받는다."""
import curses
import sys
from collections import namedtuple

from . import text

BUTTON_WIDTH = 3
MOUSE_GAP = 0.05  # 마우스 신호 하나가 나뉘어 올 때 기다릴 시간
NOTICE_WIDTH = 10  # 이보다 좁으면 안내를 읽을 수 없어 그리지 않는다.
MIN_TEXT = 4  # 제목 자리가 이보다 좁으면 단추를 숨긴다
MIN_NOTED = 12  # 제목 자리가 이보다 좁으면 제목을 자르는 대신 흐린 글자를 숨긴다

# 줄과 표시에 같이 쓰는 이름: 256색 글자색, 적은 색일 때 (글자색, 효과)
STYLES = {
    "": (-1, (-1, 0)),  # 바탕의 글자색 그대로
    "dim": (102, (-1, curses.A_DIM)),
    "folder": (146, (-1, curses.A_BOLD)),
    "rule": (102, (-1, curses.A_DIM)),
    "input": (-1, (-1, 0)),
    "accent": (110, (curses.COLOR_CYAN, 0)),
    "busy": (110, (curses.COLOR_CYAN, 0)),
    "waiting": (222, (curses.COLOR_YELLOW, 0)),
    "finished": (114, (curses.COLOR_GREEN, 0)),
    "current": (252, (-1, curses.A_REVERSE)),
    "cursor": (255, (curses.COLOR_CYAN, curses.A_REVERSE)),
    "hover": (255, (-1, curses.A_UNDERLINE)),
    "current hover": (255, (-1, curses.A_REVERSE | curses.A_UNDERLINE)),
    "menu": (252, (-1, curses.A_REVERSE)),
    "menu hover": (255, (curses.COLOR_CYAN, curses.A_REVERSE)),
}
# 줄 전체를 칠하는 배경색
FILLS = {"current": 237, "cursor": 60, "hover": 236, "current hover": 238, "menu": 240, "menu hover": 60}
BACKGROUND = "fg=colour252,bg=colour235"
BAR = "▌"  # 보고 있는 대화의 왼쪽 끝
# 원하는 색을 그대로 내는 터미널에서는 목록 칸에서만 이 번호들의 색을 바꿔 쓴다.
TINTS = {102: "#8087a0", 146: "#aab0c8", 235: "#1f2029", 236: "#282a36", 237: "#30323f", 238: "#383b4a",
         240: "#3d4052", 60: "#46507a"}


# 마우스 신호의 종류. MOVE는 누르지 않고 움직인 것, OTHER는 끌기처럼 하는 일이 없는 것이다.
PRESS, RIGHT_PRESS, RELEASE, MOVE, WHEEL_UP, WHEEL_DOWN, OTHER = range(7)
Mouse = namedtuple("Mouse", "x y kind")

# 우클릭 메뉴. (x, y)는 누른 자리, name은 누른 줄의 이름이다.
Menu = namedtuple("Menu", "x y items name")


def row_name(row):
    return row.key or row.text


class Screen:
    def __init__(self, scr):
        self.scr = scr
        self.targets = []  # 마지막으로 그린 누를 수 있는 자리: (y, x 시작, x 끝, 동작)
        self.lines = {}  # 마지막으로 그린 y -> 줄
        curses.raw()  # Ctrl+C, Ctrl+S 같은 키가 목록을 끄거나 멈추지 않고 글자로 온다.
        curses.curs_set(0)
        curses.use_default_colors()
        # curses는 빠르게 이어진 신호를 합치면서 누른 것을 잃어버린다. 그래서 직접 켜고 직접 읽는다.
        sys.stdout.write("\033[?1003h\033[?1006h")
        sys.stdout.flush()
        self.on_button = False
        self.later = []  # 마우스 신호를 읽는 사이에 끼어든 키
        self.top = 0  # 맨 위에 보이는 줄
        self.reveal = False  # 다음에 그릴 때 고른 줄이 보이게 넘긴다
        self.rich = None
        self.tinted = None
        self.pairs = {}

    def paint(self, rich):
        """256색을 쓸지 정하고, 목록 칸에 줄 tmux 바탕 모양을 돌려준다."""
        self.rich = rich
        return BACKGROUND if rich and curses.COLORS >= 256 else "default"

    def tint(self, wanted):
        """푸른 색조를 쓸지 정하고, 목록 칸에 줄 tmux 설정을 돌려준다. 빈 글자는 지울 설정이다."""
        self.tinted = wanted
        return {"pane-colours[%d]" % i: colour if wanted else "" for i, colour in TINTS.items()}

    def _style(self, name, row=""):
        """row 모양의 줄 위에 name 모양으로 쓸 때의 속성."""
        if row == "cursor" and name == "dim" or row in FILLS and row != "hover" and not self.rich:
            name = row  # 이 바탕에서는 다른 색이 잘 안 보인다.
        colour, (basic, effect) = STYLES[name]
        if self.rich and curses.COLORS >= 256:
            return self._pair(colour, FILLS.get(row, -1)) | (curses.A_BOLD if name == "folder" else 0)
        return self._pair(basic, -1) | effect

    def _pair(self, fg, bg):
        if fg == bg == -1:
            return 0
        if (fg, bg) not in self.pairs:
            self.pairs[fg, bg] = len(self.pairs) + 1
            curses.init_pair(self.pairs[fg, bg], fg, bg)
        return curses.color_pair(self.pairs[fg, bg])

    def width(self):
        return self.scr.getmaxyx()[1]

    def height(self):
        return self.scr.getmaxyx()[0]

    def scroll(self, lines):
        self.top += lines

    def draw(self, header, rows, notice, cursor=None, pointer=None, buttons=True, menu=None, footer=()):
        """cursor는 키보드로 고른 줄의 이름, pointer는 마우스가 있는 (x, y). buttons면 단추를 모든 줄에 보인다."""
        self.scr.erase()
        self.lines = {}
        self.halves = {}  # 두 칸짜리 글자의 뒤 칸: (y, x) -> 속성
        self.on_button = False  # 마우스가 단추 위에 있는지
        self.targets = []
        self.caret = None  # 글자를 치는 자리 (y, x)
        height, width = self.scr.getmaxyx()
        lines = text.wrap(text.clean(notice), width - 3) if width >= NOTICE_WIDTH else []
        bottom = height - len(lines)
        fixed = [*header, *([None] if header else [])]
        footer = footer[:max(0, bottom - len(fixed) - 3)]
        room = max(0, bottom - len(fixed) - len(footer))
        if self.reveal and cursor in map(row_name, rows):
            names = [row_name(r) for r in rows]
            at = names.index(cursor)
            self.top = min(at, max(self.top, at + names.count(cursor) - room))
        self.reveal = False
        self.top = max(0, min(self.top, len(rows) - room))
        seen = [*fixed, *rows[self.top:]][:max(0, bottom - len(footer))]
        if footer:
            seen += [None] * (bottom - len(footer) - len(seen)) + list(footer)
        pointed = menu.name if menu else None
        if pointer and not menu and pointer[0] < width and pointer[1] < len(seen) and seen[pointer[1]]:
            pointed = row_name(seen[pointer[1]])
        for y, row in enumerate(seen):
            if row:
                self.lines[y] = row
                is_cursor = cursor is not None and row_name(row) == cursor
                pointer_x = pointer[0] if pointer and pointer[1] == y and pointer[0] < width and not menu else -1
                hovered = bool(row.action) and row_name(row) == pointed
                self._row(y, row._replace(style="cursor") if is_cursor else row, width, hovered, pointer_x, buttons)
        for y, line in enumerate(lines, max(0, bottom)):
            self._put(y, 2, line, curses.A_BOLD)
        if menu:
            self.targets = []  # 메뉴 밖을 누르면 아무 일도 하지 않는다.
            self._menu(menu, pointer, height, width)
        curses.curs_set(1 if self.caret else 0)
        if self.caret:
            self.scr.move(*self.caret)  # 한글 조합도 이 자리에 보인다.
        self.scr.refresh()

    def _menu(self, menu, pointer, height, width):
        """누른 줄 아래에 그린다. 자리가 모자라면 위나 왼쪽으로 옮긴다."""
        widest = max(text.width(i.label) for i in menu.items)
        pad = max(0, min(2, (width - widest) // 2))
        box = min(width, widest + 2 * pad)
        lines = [(line, i) for i, item in enumerate(menu.items) for line in text.wrap(item.label, box - 2 * pad)]
        left = min(menu.x, width - box)
        top = menu.y + 1 if menu.y + 1 + len(lines) <= height else max(0, menu.y - len(lines))
        at = lines[pointer[1] - top][1] if (
            pointer and left <= pointer[0] < left + box and top <= pointer[1] < top + len(lines)) else None
        for y, (line, i) in enumerate(lines, top):
            for x in (left, left + box):
                if (y, x) in self.halves:  # 한글을 반만 덮으면 화면이 깨진다.
                    self._put(y, x - 1, "  ", self.halves[y, x])
            style = "menu hover" if i == at else "menu"
            self._put(y, left, " " * pad + text.pad(line, box - pad), self._style(style, style))
            self._target(y, left, left + box, menu.items[i].action)

    def _row(self, y, row, width, hovered, pointer_x, buttons):
        """pointer_x는 이 줄에 마우스가 없으면 -1."""
        fill = row.style if row.style in FILLS else ""
        if hovered and fill != "cursor":
            fill = "current hover" if fill else "hover"
        style = self._style(row.style if row.style == "accent" else fill or row.style, fill)
        if row.style == "rule":
            self._put(y, 0, "─" * width, self._style("dim", fill))
            row = row._replace(text=" " + row.text + " ", note=" " + row.note)
        x = 4 if row.under or row.mark and row.mark_at == 2 else 2
        right = width - BUTTON_WIDTH * len(row.buttons)
        if row.text and right - x < MIN_TEXT:
            row, right = row._replace(buttons=()), width
        shown = [b for b in row.buttons if buttons or hovered or b.always]
        # 단추가 숨어 있으면 시간을 오른쪽 끝에 맞춘다. 올려서 단추가 나오면 시간이 비켜 준다.
        edge = right if buttons or len(shown) == len(row.buttons) and not hovered else width
        if row.note and edge - text.width(row.note) - x < min(MIN_NOTED, text.width(text.clean(row.text)) + 2):
            row = row._replace(note="")
        if fill:
            self._put(y, 0, " " * width, style & ~curses.A_UNDERLINE)
        if row.style == "current" and width >= MIN_NOTED:
            self._put(y, 0, BAR, self._style("accent", fill))
        for i, button in enumerate(row.buttons):
            left = right + BUTTON_WIDTH * i
            if button in shown:
                on = left <= pointer_x < left + BUTTON_WIDTH
                self.on_button |= on
                self._put(y, left, " " + button.label, self._style(fill if on else "dim", fill))
                self._target(y, left, left + BUTTON_WIDTH, button.action)
        self._target(y, 0, width, row.action)  # 보이는 단추가 먼저 눌린다.
        if row.note:
            left = edge - text.width(row.note) - 1
            if edge == right or not shown:
                self._put(y, left, row.note, self._style("dim", fill))
            right = min(right, left)
        if row.mark and width > 2:
            self._put(y, row.mark_at, row.mark, self._style(row.mark_style, fill))
        lead = text.cut(row.lead, right - x - 1)
        self._put(y, x, lead, self._style(row.mark_style or "dim", fill))
        x += text.width(lead)
        said = text.cut(text.clean(row.text), right - x - 1)
        self._put(y, x, said, self._style("dim", fill) if row.under else style)
        if row.style == "input":
            self.caret = y, min(x + text.width(said), width - 1)

    def _target(self, y, x0, x1, action):
        if action:
            self.targets.append((y, x0, x1, action))

    def _put(self, y, x, s, attr):
        end = x
        for char in s:
            end += text.width(char)
            if text.width(char) == 2:
                self.halves[y, end - 1] = attr
        try:
            self.scr.addstr(y, x, s, attr)
        except curses.error:
            pass  # 오른쪽 아래 끝 글자를 쓰면 curses가 늘 오류를 낸다.

    def action_at(self, x, y):
        return next((a for ty, x0, x1, a in self.targets if ty == y and x0 <= x < x1), None)

    def read(self, seconds):
        """글자, 키 번호, Mouse 중 하나. 시간이 다 되면 None."""
        if self.later:
            return self.later.pop(0)
        key = self._key(seconds)
        if key == "\x1b":
            rest = [self._key(MOUSE_GAP)]
            if rest[0] == "[":
                rest.append(self._key(MOUSE_GAP))
            if rest != ["[", "<"]:
                # 그냥 Esc였다. 뒤에 온 것은 되돌려 놓아야 마우스 신호면 다시 알아본다.
                for k in reversed(rest):
                    if isinstance(k, str):
                        curses.unget_wch(k)
                    elif k is not None:
                        self.later.append(k)
                return key
        elif key != curses.KEY_MOUSE:  # 터미널 이름에 따라 curses가 신호의 앞머리를 알아보기도 한다.
            return key
        return self._mouse()

    def _mouse(self):
        """앞머리 뒤에 오는 "단추;x;y" 와 M(누름) 또는 m(뗌)."""
        signal = ""
        while not signal.endswith(("M", "m")):
            key = self._key(MOUSE_GAP)
            if key is None:
                return None
            if isinstance(key, int):
                self.later.append(key)
            else:
                signal += key
        try:
            button, x, y = map(int, signal[:-1].split(";"))
        except ValueError:
            return None
        button &= ~(4 | 8 | 16)  # Shift, Alt, Ctrl
        if signal.endswith("m"):
            return Mouse(x - 1, y - 1, RELEASE)
        kinds = {0: PRESS, 2: RIGHT_PRESS, 35: MOVE, 64: WHEEL_UP, 65: WHEEL_DOWN}
        return Mouse(x - 1, y - 1, kinds.get(button, OTHER))

    def _key(self, seconds):
        self.scr.timeout(max(0, int(seconds * 1000)))
        try:
            return self.scr.get_wch()
        except curses.error:
            return None
