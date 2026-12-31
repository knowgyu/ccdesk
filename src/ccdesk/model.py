"""목록에 무엇이 나오고 누르면 무엇을 하는지, 어느 화면으로 바뀌는지. 그리는 방법은 screen이 안다."""
import curses
import time
from functools import partial

from . import actions, archive, folders, live, store, text
from .rows import Button, Row, ago, folder_name

SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SPIN = 0.15
# 색이 없어도 모양으로 구분된다. UNKNOWN은 켜져 있지만 상태를 모르는 것이다.
MARKS = {live.WAITING: "!", live.FINISHED: "●", live.IDLE: "○", live.UNKNOWN: "·", "off": " "}
URGENT = live.WAITING, live.FINISHED, live.BUSY  # 색을 넣어 알리는 상태. 급한 것부터다.
STARTING = 5  # Claude Code가 켜져서 기록을 남길 때까지 넉넉히 잡은 시간
FEW = 5  # 폴더마다 처음에 보여줄 대화 수


class ListPage:
    """평소의 대화 목록. 다른 화면은 이 값과 네 함수를 똑같이 갖춘 객체를 app.page에 넣는다."""

    typing = False  # 글자를 치는 화면이라 입력이 목록에 있어야 하는지

    def __init__(self):
        # 켜둔 동안의 순서. 처음 본 것만 앞에 넣고 다시 섞지 않는다.
        self.sids, self.cwds = [], []
        self.working = []  # 작업 중에 나오는 순서. 새것을 끝에 넣는다.
        self.unfolded = set()  # "… N개 더"를 누른 폴더
        self.kept = set()  # 켜져 있던 대화. 꺼도 줄이 사라지지 않게 한다.

    def header(self, app):
        """위에 고정되는 줄."""
        return [Row("+ 새 세션", choose_folder, style="accent", buttons=(Button("◂", fold, True),)),
                split_row(app)]

    def rows(self, app):
        if not app.conversations:
            return [Row("아직 대화가 없어요", style="dim")]
        self.kept.update(app.live)
        folded, gap = store.get("folded_folders"), [Row("")] if store.get("spacing") != "compact" else []
        found = {c.sid: c for c in sorted(app.conversations, key=lambda c: -c.time)}
        archived = actions.archived(app)
        for c in archived:
            del found[c.sid]
        pinned = [found[sid] for sid in store.get("pinned") if sid in found]
        self.working = [sid for sid in self.working if sid in app.working]
        self.working += [sid for sid in found if sid in app.working and sid not in self.working]
        working = [found[sid] for sid in self.working if sid in found and found[sid] not in pinned]
        rows = []
        for name, conversations in (("고정", pinned), ("작업 중", working)):
            if conversations:
                rows += [*(rows and gap), Row(name, style="folder"), *(conversation_row(app, c) for c in conversations)]
        above = {c.sid for c in pinned + working}
        for cwd, conversations in self._folders(app.conversations):
            conversations = [c for c in conversations if c.sid in found]
            if not conversations:
                continue
            conversations = [c for c in conversations if c.sid not in above]
            rows += rows and gap
            if cwd in folded:
                self.unfolded.discard(cwd)
                rows.append(folder_row(cwd, "펴기")._replace(note="▸ %d개" % len(conversations)))
                continue
            rows.append(folder_row(cwd, "접기"))
            some = [c for i, c in enumerate(conversations)
                    if i < FEW or cwd in self.unfolded or c.sid in self.kept]
            rows += [conversation_row(app, c) for c in some]
            if len(some) < len(conversations):
                rows.append(Row("… %d개 더" % (len(conversations) - len(some)),
                                lambda app, cwd=cwd: self.unfolded.add(cwd), style="dim", mark=" ", key=("more", cwd)))
        if archived:
            rows += [*(rows and gap), Row("보관함 %d개" % len(archived), open_archive, style="dim", key="archive")]
        return rows

    def menu(self, app):
        """제 메뉴가 없는 자리를 우클릭했을 때."""
        if store.get("spacing") == "compact":
            spacing = Button("넓게 보기", partial(actions.set_spacing, spacing="wide"))
        else:
            spacing = Button("촘촘하게 보기", partial(actions.set_spacing, spacing="compact"))
        return [spacing, Button("크기 기본값으로", actions.reset_sizes)]

    def _folders(self, conversations):
        newest = sorted(conversations, key=lambda c: -c.time)
        _add_new(self.sids, [c.sid for c in newest])
        _add_new(self.cwds, [c.folder for c in newest])
        place = {sid: i for i, sid in enumerate(self.sids)}
        found = {}
        for c in sorted(conversations, key=lambda c: place[c.sid]):
            found.setdefault(c.folder, []).append(c)
        return [(cwd, found[cwd]) for cwd in self.cwds if cwd in found]

    def key(self, app, key):
        """key는 글자(str) 또는 curses 키 번호(int)다."""
        if key in (curses.KEY_UP, curses.KEY_DOWN):
            app.move_cursor(1 if key == curses.KEY_DOWN else -1)
        elif key in ("\n", "\r", curses.KEY_ENTER):
            app.press_cursor()


def _add_new(known, names):
    seen = set(known)
    known[:0] = [n for n in dict.fromkeys(names) if n not in seen]


def folder_row(cwd, toggle_label):
    new, toggle = partial(actions.new_session, cwd=cwd), partial(actions.toggle_folder, cwd=cwd)
    return Row(folder_name(cwd), toggle, style="folder", key=cwd, buttons=(Button("+", new),),
               menu=(Button("새 세션", new), Button(toggle_label, toggle)))


def split_row(app):
    if len(app.layout.slots) > 1:
        return Row("하나로 보기", actions.merge, mark="◫", key="split")
    return Row("둘로 보기", actions.split, mark="◫", key="split")


class Strip:
    """접은 목록. 펴면 접기 전 화면으로 돌아간다."""

    typing = False

    def __init__(self, page):
        self.page = page

    def header(self, app):
        mark, style = most_urgent(app, app.conversations)
        return [Row("", unfold, buttons=(Button("▸", unfold, True),)),
                Row("", unfold, mark=mark, mark_style=style, mark_at=1)]

    def rows(self, app):
        return []

    def menu(self, app):
        return []

    def key(self, app, key):
        if key in ("\n", "\r", curses.KEY_ENTER, curses.KEY_RIGHT):
            app.do(unfold)


def choose_folder(app):
    app.page = folders.FolderPage(app.page)


def open_archive(app):
    app.page = archive.ArchivePage(app.page)


def fold(app):
    store.put("folded", True)
    app.page = Strip(app.page)


def unfold(app):
    store.put("folded", False)
    app.page = app.page.page


def most_urgent(app, conversations):
    """접혀서 안 보이는 대화들의 표시 가운데 가장 급한 것. (글자, 모양)"""
    found = {app.live[c.sid].status for c in conversations if c.sid in app.live}
    status = next((s for s in URGENT if s in found), None)
    return (mark_of(status), status) if status else ("", "")


def mark_of(status):
    return SPINNER[int(time.monotonic() / SPIN) % len(SPINNER)] if status == live.BUSY else MARKS[status]


def conversation_row(app, c):
    running = app.live.get(c.sid)
    here = running and app.layout.shows(running.pane)
    # 구경만 하는 대화는 켜져 있어도 표시하지 않는다.
    # 막 켠 것은 상태를 아직 모를 뿐이다.
    strange = running and not running.status and time.time() - running.time > STARTING
    status = running.status if running and c.sid in app.working or strange else "off"
    open_it, close = partial(actions.open_conversation, conversation=c), partial(actions.close_conversation, sid=c.sid)
    menu = [Button("왼쪽에 열기", partial(open_it, side=actions.LEFT)),
            Button("오른쪽에 열기", partial(open_it, side=actions.RIGHT))]
    if running:
        if running.pane and not app.layout.owns(running.pane):
            menu.append(Button("원래 창으로 가기", partial(actions.go_to_window, pane=running.pane)))
        menu.append(Button("끄기", close))
    if c.sid in app.saved:
        pinned = c.sid in store.get("pinned")
        menu += [Button("고정 풀기", partial(actions.unpin, sid=c.sid)) if pinned
                 else Button("맨 위에 고정", partial(actions.pin, sid=c.sid)),
                 Button("보관", partial(actions.archive, sid=c.sid)), actions.delete_button(app, c.sid)]
    if c.tree:
        note = "⎇ " + text.cut(text.clean(c.tree), 14)
    else:
        note = "" if status != "off" else ago(time.time() - c.time)
    return Row(c.title, open_it,
               style="current" if here else "", mark=mark_of(status), mark_style=status if status in URGENT else "",
               buttons=[Button("×", close, app.asked == c.sid)] if running else (),
               menu=menu,
               note=note, key=c.sid)
