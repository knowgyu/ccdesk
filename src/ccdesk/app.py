"""목록 칸의 프로세스: 읽고, 그리고, 입력을 동작으로 잇는다."""
import contextlib
import curses
import os
import re
import time
from urllib.parse import unquote

from . import actions, desk, live, model, store, text, tmux, width
from .pointer import Pointer
from .rows import folder_name
from .screen import MOVE, PRESS, RELEASE, RIGHT_PRESS, WHEEL_DOWN, WHEEL_UP, Menu, Mouse, Screen, row_name
from .transcripts import Summaries, Transcripts, unsaved

REFRESH = 1.0
UNUSED = 3  # 말을 걸지 않고 떠난 대화를 끌 때까지 기다리는 시간. 막 보낸 말이 기록되기 전일 수 있다.
DOUBLE = 0.3  # tmux는 이 안에 또 누르면 두 번 누른 것으로 보고, 이만큼 더 지난 뒤에 처리한다
QUICK = 0.5  # 두 번 누르기로 볼 간격
LOOK_OUTSIDE = 0.2  # 메뉴가 열렸거나 마우스가 막 멈췄을 때 목록 밖을 살피는 간격
WHEEL = 3  # 휠 한 칸에 넘길 줄 수
MOUSE_OFF = "마우스가 꺼져 있어요. 켜려면 tmux 안에서 이렇게 치세요: tmux set -g mouse on"


class App:
    def __init__(self, scr):
        self.screen = Screen(scr)
        self.transcripts, self.summaries = Transcripts(), Summaries()
        self.summary = None  # 보고 있는 대화의 요약
        self.page = model.ListPage()
        if store.get("folded"):
            self.page = model.Strip(self.page)
        self.drawn_page, self.tops = self.page, {}  # 화면마다 넘긴 자리를 따로 기억한다
        self.width, self.ratio = width.ListWidth(), width.Ratio()
        self.notice = ""
        self.cursor = None  # 키보드로 고른 줄
        self.by_key = False  # 목록을 키보드로 쓰는 중인지
        self.pointer = Pointer(scr.getmaxyx)
        self.menu = None  # 열린 우클릭 메뉴
        self.conversations, self.live, self.layout = [], {}, None
        self.titles = {}  # 칸 번호 -> 지금 달아 둔 (제목, 폴더 이름)
        self.quiet = {}  # 대화가 끝난 가져온 칸 -> 그것을 처음 본 때
        self.asked = ""  # 되물은 것. 끌 대화의 번호이거나 ("delete", 대화), ("open", 대화)
        self.asking = False  # 이번에 누른 것이 되물음으로 끝났는지
        self.saved = set()  # 기록이 있는 대화
        self.working = set()  # 켠 뒤로 말을 건 대화
        self.unused = {}  # 말을 걸지 않고 떠난 대화 -> 떠난 것을 처음 본 때
        self.watch = live.Watch()
        self.pressed, self.double = 0, False  # 마지막으로 누른 시각과, 잇달아 두 번 눌렀는지
        self.handled = 0  # 마지막으로 누른 것을 다 처리한 때
        self.quick = False  # 습관처럼 빠르게 두 번 누른 것인지
        self.guard = None  # 입력을 지킬 대화 칸과 언제까지 지킬지
        self.failures = []  # 예상하지 못한 오류가 난 때
        self.match_colours()

    def match_colours(self):
        """다른 터미널에서 다시 붙을 수 있으므로 그때그때 맞춘다."""
        me = os.environ["TMUX_PANE"]
        clients = tmux.clients(me)
        if not clients:
            return
        self.pointer.check(clients, self.screen.on_button)
        rich = tmux.colours_256(clients)
        if rich != self.screen.rich:
            background = self.screen.paint(rich)
            for option in ("window-style", "window-active-style"):
                tmux.run("set-option", "-p", "-t", me, option, background)
        tinted = rich and tmux.colours_all(clients)
        if tinted != self.screen.tinted:
            with contextlib.suppress(tmux.Problem):  # 칸의 색을 바꾸는 기능이 없는 tmux다.
                for option, colour in self.screen.tint(tinted).items():
                    tmux.run("set-option", "-p", *([] if colour else ["-u"]), "-t", me, option, *([colour] if colour else []))

    def refresh(self):
        self.match_colours()
        self.look()
        if store.get("folded") != isinstance(self.page, model.Strip):  # 단추를 눌렀거나 설정 파일을 직접 고쳤다.
            self.page = model.Strip(self.page) if store.get("folded") else self.page.page
        found = self.transcripts.load()
        self.saved = known = {c.sid for c in found}
        # 말을 걸기 전이거나 /clear 직후인 대화는 기록이 없어도 보여준다.
        new = [unsaved(r.sid, r.cwd, r.name or "새 세션", r.time) for r in self.live.values()]
        new += [unsaved(p.sid, unquote(p.cwd), "새 세션", p.since)
                for p in self.layout.panes.values() if p.role == desk.ENDED]
        self.conversations = found + [c for c in new if c.sid not in known]
        self.find_working()
        self.close_unused()
        self.set_titles()
        self.name_window()
        self.summarize()

    def name_window(self):
        """사용자가 창 이름을 직접 바꿨거나 목록을 다른 창으로 옮겼으면 그대로 둔다."""
        me, name = self.layout.list, model.window_name(self)
        if me and me.window_name != name and re.fullmatch("ccdesk( [!●][0-9]+)*", me.window_name):
            tmux.run("rename-window", "-t", me.window, name)

    def summarize(self):
        """입력이 있는 쪽, 목록에 있으면 마지막으로 쓴 쪽의 대화를 요약한다."""
        used = self.layout.used
        sid = used and next((r.sid for r in self.live.values() if r.pane == used.id), used.sid)
        path = self.transcripts.paths.get(sid)
        self.summary = self.summaries.get(sid, path) if path else None

    def find_working(self):
        talked = {c.sid: c.talked for c in self.conversations}
        self.working = {sid for sid, r in self.live.items()
                        if sid in self.working or r.status in model.URGENT or talked.get(sid, 0) > r.time}

    def close_unused(self):
        """구경만 하고 다른 대화로 넘어간 것은 끈다. 상태를 모르거나 사용자가 다른 창에서 켠 것은 두고 본다."""
        now = time.monotonic()
        self.unused = {sid: self.unused.get(sid, now) for sid, r in self.live.items()
                       if sid not in self.working and r.status == live.IDLE
                       and self.layout.owns(r.pane) and not self.layout.shows(r.pane)}
        left = [sid for sid, since in self.unused.items() if now - since > UNUSED]
        for sid in left:
            actions.close_unused(self, sid)
            del self.unused[sid], self.live[sid]
            self.conversations = [c for c in self.conversations if c.sid != sid or sid in self.saved]
        if left:
            self.layout = desk.Layout()

    def look(self):
        self.layout = desk.Layout()
        if self.layout.list and not self.layout.slots:
            self.layout = desk.repair(width.wanted())
        tidied = desk.tidy(self.layout, os.environ["TMUX_PANE"], width.wanted())
        if tidied:
            self.layout, self.width.window, self.ratio.before = tidied, None, None  # 끌어서 바꾼 것이 아니다.
        self.layout = self.width.keep(self.layout, self.pointer.held)
        self.ratio.keep(self.layout, self.pointer.held)
        self.live = self.watch.update(live.read(self.layout.panes), self.layout)
        for r in self.live.values():
            # /clear로 번호가 바뀌면 칸의 표시도 따라간다.
            if self.layout.owns(r.pane) and self.layout.panes[r.pane].sid != r.sid:
                tmux.tag(r.pane, sid=r.sid)
        self.return_ended()

    def return_ended(self):
        """가져온 칸에서 대화가 끝나 셸만 남았으면 원래 자리로 돌려보낸다. 기록을 잠깐 못 읽은 것일 수 있어 기다려 본다."""
        running = {r.pane for r in self.live.values()}
        now = time.monotonic()
        self.quiet = {p.id: self.quiet.get(p.id, now) for p in self.layout.slots
                      if p.role == desk.GUEST and p.id not in running}
        ended = [pane for pane, since in self.quiet.items() if now - since > 0.8]
        for pane in ended:
            desk.give_back(pane, "Claude Code가 끝났어요.")
        if ended:
            self.layout = desk.Layout()

    def set_titles(self):
        """칸 위의 제목 줄을 목록에 나오는 제목과 맞춘다. 바뀐 것만 다시 단다."""
        shown = {c.sid: (c.title, folder_name(c.folder)) for c in self.conversations}
        sids = {l.pane: l.sid for l in self.live.values()}
        before, self.titles = self.titles, {}
        for p in self.layout.panes.values():
            if p.role == desk.EMPTY:
                self.titles[p.id] = "빈 칸", ""
            elif p.role in (desk.CLAUDE, desk.ENDED) or p.role == desk.GUEST and self.layout.shows(p.id):
                self.titles[p.id] = shown.get(sids.get(p.id, p.sid), ("새 세션", ""))
        for pane, title in self.titles.items():
            if before.get(pane) != title:
                desk.set_title(pane, *title)

    def draw(self):
        me = self.layout.list
        if me and me.width != self.screen.width():
            return  # 칸 크기는 바뀌었는데 신호가 아직 안 왔다. 옛 폭으로 그리면 깨지므로 곧 올 신호를 기다린다.
        notice = self.notice or (MOUSE_OFF if me and not me.mouse else "") or store.trouble()
        if self.page is not self.drawn_page:
            self.tops[self.drawn_page] = self.screen.top
            self.drawn_page, self.cursor, self.screen.top = self.page, None, self.tops.pop(self.page, 0)
        # 입력이 대화 칸에 있을 때는 고른 줄을 보여주지 않는다.
        cursor = self.cursor if me and me.active else None
        header = self.page.header(self)
        footer = self.page.footer(self, self.screen.height() - len(header) - 1)
        self.screen.draw(header, self.page.rows(self), notice, cursor,
                         self.pointer.at, not self.pointer.hovers, self.menu, footer)

    def handle(self, event):
        if isinstance(event, Mouse):
            x, y, kind = event
            if kind in (PRESS, RIGHT_PRESS):
                self.guard = None
                self.by_key = False
            if kind == RELEASE:
                if self.pointer.held:
                    self.look()  # 끌면서 바뀐 크기는 뗀 것으로 치기 전에 가려야 한다.
                    self.pointer.held = False
            elif self.menu:
                if kind in (PRESS, RIGHT_PRESS):
                    self.menu, self.quick = None, False
                    self.do(self.screen.action_at(x, y) if kind == PRESS else None)
                    self.give_back()
            elif kind == RIGHT_PRESS:
                self.open_menu(x, y)
            elif kind == WHEEL_UP:
                self.screen.scroll(-WHEEL)
            elif kind == WHEEL_DOWN:
                self.screen.scroll(WHEEL)
            elif kind == PRESS:
                self.cursor = None
                # 첫 번째를 처리하는 동안 두 번째가 밀렸을 수 있어 넉넉히 본다.
                self.double = time.monotonic() - self.pressed < 1
                # 느린 서버에서는 두 번째가 밀렸다가 온다. 되물은 것을 볼 수 있게 된 때부터 잰다.
                self.quick = time.monotonic() - max(self.pressed, self.handled) < QUICK
                self.pressed = time.monotonic()
                self.do(self.screen.action_at(x, y))
        elif event == curses.KEY_RESIZE:
            self.refresh()
        elif event == "\x03":  # Ctrl+C
            self.handle("\x1b")
        elif not self.menu:
            self.by_key = not self.page.typing
            self.page.key(self, event)
        elif event == "\x1b":
            self.menu = None
            self.give_back()

    def give_back(self):
        """마우스로 목록을 누르느라 옮겨 온 입력을 마지막으로 쓴 대화로 돌려준다."""
        if self.by_key or self.menu:
            return
        layout = desk.Layout()
        if self.page.typing:
            desk.focus(layout.list)  # 앞서 누른 것 때문에 막 돌려준 뒤일 수 있다.
        elif layout.list and layout.list.active and layout.used and layout.used.role != desk.EMPTY:
            desk.focus(layout.used)

    def open_menu(self, x, y):
        row = self.screen.lines.get(y)
        own = row.menu if row else ()
        items = own or self.page.menu(self)
        if items:
            self.menu = Menu(x, y, items, row_name(row) if own else None)
            self.cursor = None
            if not self.active():
                desk.focus(self.layout.list)  # Esc를 받으려면 입력이 목록에 있어야 한다.

    def keep_focus(self):
        """두 번 누르면 tmux가 대화로 옮긴 입력을 뒤늦게 목록으로 되돌린다. 다시 대화로 보낸다."""
        pane, end = self.guard
        now = tmux.run("display-message", "-p", "-t", self.layout.window, "#{pane_id}")  # 입력이 있는 칸
        if now == os.environ["TMUX_PANE"]:
            tmux.run("select-pane", "-t", pane)
        elif now == pane and time.monotonic() < end:
            return
        self.guard = None

    def active(self):
        return tmux.run("display-message", "-p", "-t", os.environ["TMUX_PANE"], "#{pane_active}") == "1"

    def check_outside(self):
        """목록 밖에서 일어난 일은 신호로 오지 않아서 tmux에 물어본다."""
        self.pointer.check(tmux.clients(os.environ["TMUX_PANE"]), self.screen.on_button)
        if self.menu and not self.active():
            self.menu = None  # 다른 칸을 눌렀다.

    def do(self, action):
        self.notice = ""
        self.asking = False
        try:
            if action:
                self.look()  # 화면을 바꾸기 전에 보던 상태를 기억해야 끝남을 잘못 띄우지 않는다.
                try:
                    if not self.layout.slots:
                        raise tmux.Problem("ccdesk 창이 없어요. ccdesk를 다시 치세요.")
                    action(self)
                except tmux.Problem as e:
                    self.notice = str(e)
                self.give_back()
                self.refresh()
                chosen = next((p.id for p in self.layout.slots if p.active), None)
                if chosen and self.double:
                    self.guard = chosen, self.pressed + 2 * DOUBLE
        finally:
            if not self.asking:
                self.asked = ""
            self.handled = time.monotonic()

    def move_cursor(self, step):
        if not self.layout.list or not self.layout.list.active:
            self.refresh()  # 방금 목록으로 입력이 옮겨 왔다.
        rows = [r for r in self.page.rows(self) if r.action]
        stops = [r for r in self.page.header(self) if r.action] + rows
        names = list(dict.fromkeys(row_name(r) for r in stops))
        if self.cursor not in names:
            # 보고 있는 대화에서 출발한다. 없으면 목록의 첫 줄을 고른다.
            here = next((r for r in rows if r.style == "current"), None)
            if not here:
                self.cursor = row_name(rows[0]) if rows else None
                self.screen.reveal = True
                return
            self.cursor = row_name(here)
        at = names.index(self.cursor) + step
        self.cursor = names[max(0, min(at, len(names) - 1))]
        self.screen.reveal = True

    def press_cursor(self):
        rows = [*self.page.header(self), *self.page.rows(self)]
        self.quick = False
        self.do(next((r.action for r in rows if self.cursor and row_name(r) == self.cursor), None))

    def survive(self):
        """예상하지 못한 오류가 나도 목록을 끄지 않는다. 쉬지 않고 나면 멈춘다. except 안에서 부른다."""
        now = time.monotonic()
        self.failures = [t for t in self.failures if now - t < 10] + [now]
        store.log_error()
        if not self.layout or len(self.failures) > 20:
            raise
        self.menu = None
        self.notice = "문제가 생겨서 화면을 다시 그렸어요. 계속되면 %s 파일을 확인해 주세요." % text.short(store.log_path())

    def loop(self):
        self.screen.draw([], [], "대화를 읽고 있어요…")
        due = 0
        while True:
            try:
                if time.monotonic() >= due:
                    due = time.monotonic() + REFRESH  # 읽다가 문제가 생겨도 쉬지 않고 되풀이하지 않는다.
                    self.refresh()
                self.draw()
                wait = due - time.monotonic()
                if any(r.status == live.BUSY for r in self.live.values()):
                    wait = min(wait, model.SPIN)
                if self.menu or self.pointer.unsure():
                    wait = min(wait, LOOK_OUTSIDE)
                if self.guard:
                    wait = min(wait, 0.05)
                event = self.screen.read(wait)
                if event is None and self.guard:
                    self.keep_focus()
                if event is None and (self.menu or self.pointer.unsure()):
                    self.check_outside()
                # 빠르게 움직이면 밀린 신호를 모두 읽고 마지막 자리만 그린다.
                moved = False
                while isinstance(event, Mouse) and event.kind == MOVE:
                    self.pointer.heard(event)
                    moved, event = True, self.screen.read(0)
                if event is not None:
                    if moved:
                        self.draw()  # 단추는 올린 줄에만 있으므로 누르기 전에 그려 둔다.
                    self.pointer.heard(event)
                    self.handle(event)
            except tmux.Problem as e:
                self.notice = str(e)
                if not self.layout:
                    raise
            except Exception:
                self.survive()


def run():
    for name in ("COLUMNS", "LINES"):
        os.environ.pop(name, None)  # 있으면 curses가 칸의 크기 대신 쓴다.
    tmux.tag(os.environ["TMUX_PANE"], role=desk.LIST, version=tmux.VERSION)
    # 처음 TERM이 screen이면 curses가 8색만 쓴다. tmux 안에서는 이 이름이 늘 맞다.
    if tmux.terminfo_256("screen-256color"):
        os.environ["TERM"] = "screen-256color"
    curses.wrapper(lambda scr: App(scr).loop())
