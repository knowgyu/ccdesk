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
STATES = {live.WAITING: "답을 기다려요", live.FINISHED: "끝났어요", live.BUSY: "작업 중", live.IDLE: "봤어요",
          live.UNKNOWN: "켜져 있어요"}
FEW = 5  # 폴더마다 처음에 보여줄 대화 수


class ListPage:
    """평소의 대화 목록. 다른 화면은 이 값과 다섯 함수를 똑같이 갖춘 객체를 app.page에 넣는다."""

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
                rows += [*(rows and gap), Row(name, style="folder", note=str(len(conversations)))]
                for c in conversations:
                    rows += conversation_rows(app, c)
        above = {c.sid for c in pinned + working}
        shown = [(cwd, [c for c in all_ if c.sid in found]) for cwd, all_ in self._folders(app.conversations)]
        rest = [(cwd, [c for c in all_ if c.sid not in above]) for cwd, all_ in shown if all_]
        for cwd, conversations in sorted(rest, key=lambda f: not f[1]):  # 다 위로 올라간 폴더는 끝에 둔다.
            count = str(len(conversations) or "")
            rows += rows and gap
            if cwd in folded:
                self.unfolded.discard(cwd)
                rows.append(folder_row(cwd, "펴기")._replace(note="▸ " + count))
                continue
            rows.append(folder_row(cwd, "접기")._replace(note=count))
            some = [c for i, c in enumerate(conversations)
                    if i < FEW or cwd in self.unfolded or c.sid in self.kept]
            rows += [conversation_row(app, c) for c in some]
            if len(some) < len(conversations):
                rows.append(Row("… %d개 더" % (len(conversations) - len(some)),
                                lambda app, cwd=cwd: self.unfolded.add(cwd), style="dim", mark=" ", key=("more", cwd)))
        if archived:
            rows += [*(rows and gap), Row("보관함", open_archive, style="dim", note=str(len(archived)), key="archive")]
        return rows

    def menu(self, app):
        """제 메뉴가 없는 자리를 우클릭했을 때."""
        if store.get("spacing") == "compact":
            spacing = Button("넓게 보기", partial(actions.set_spacing, spacing="wide"))
        else:
            spacing = Button("촘촘하게 보기", partial(actions.set_spacing, spacing="compact"))
        return [spacing, Button("크기 기본값으로", actions.reset_sizes)]

    def footer(self, app, room):
        """아래에 고정되는 요약. room은 목록과 요약이 함께 쓰는 줄 수다."""
        if not app.summary:
            return []
        shown = store.get("summary")
        rows = [Row("요약", toggle_summary, style="rule", note="▾" if shown else "▸", key="summary")]
        if not shown:
            return rows
        parts = summary_parts(app)
        while len(parts) > 1 and 1 + sum(map(len, parts)) + len(parts) - 1 > room // 2:
            parts.pop()
        if room < 10 or not parts:
            return []
        for i, part in enumerate(parts):
            rows += [*([Row("")] if i else []), *part]
        return rows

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

    def footer(self, app, room):
        return []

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


def toggle_summary(app):
    store.put("summary", not store.get("summary"))


def summary_parts(app):
    """요약의 묶음들. 앞의 것이 중요하고, 내용이 없는 것은 뺀다."""
    s, room = app.summary, app.screen.width() - 5
    parts = []
    if s.asked:
        lines = text.wrap(text.clean(s.asked)[:200], room)
        if len(lines) > 2:
            lines = [lines[0], text.cut(lines[1] + " " + lines[2], room - 1).rstrip("…") + "…"]
        parts.append([Row("마지막으로 시킨 일", style="dim"), *(Row(line, mark=" ") for line in lines)])
    if s.tasks:
        parts.append([Row("할 일", style="dim", note="%d/%d" % (s.done, s.tasks)),
                      *([Row(s.doing, style="accent", mark=" ")] if s.doing else [])])
    if s.files:
        parts.append([Row("바뀐 파일", style="dim", note=str(len(s.files))), Row(names_in(s.files, room), mark=" ")])
    if s.tokens:
        parts.append([Row("대화 길이", style="dim", note="%s 토큰" % thousands(s.tokens))])
    return parts


def names_in(paths, room):
    """폭에 들어가는 만큼의 파일 이름."""
    names = [text.clean(folder_name(p)) for p in paths]
    for count in range(len(names), 0, -1):
        line = "  ".join(names[:count] + (["…"] if count < len(names) else []))
        if text.width(line) <= room or count == 1:
            return line


def thousands(n):
    return "%dk" % round(n / 1000) if n >= 1000 else str(n)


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


def conversation_rows(app, c):
    """작업 중인 대화는 아랫줄에 상태와 폴더를 적는다. 촘촘하게 볼 때는 한 줄이다."""
    row = conversation_row(app, c)
    running = app.live.get(c.sid)
    if not running or c.sid not in app.working or store.get("spacing") == "compact":
        return [row]
    said = STATES[running.status] if c.talked or running.status != live.IDLE else "쉬는 중"
    passed = elapsed(app, c, running.status)
    if passed >= 60:
        said += " " + ago(passed)
    where = folder_name(c.folder) + (" ⎇ " + c.tree if c.tree else "")
    return [row._replace(note=""),
            Row(" · " + where, row.action, row.style, mark_style=row.mark_style, menu=row.menu, key=row.key,
                lead=said, under=True)]


def elapsed(app, c, status):
    """그 상태로 몇 초 지났는지. 모르면 0이다."""
    changed = app.live[c.sid].changed
    if status in (live.BUSY, live.WAITING) and changed:
        return time.time() - changed
    # 끝났거나 답을 기다리면 마지막 말 뒤로 바뀐 것이 없다. 열어 봐도, ccdesk를 껐다 켜도 이어서 센다.
    return time.time() - c.talked if c.talked and status in (live.WAITING, live.FINISHED, live.IDLE) else 0


def window_name(app):
    """ccdesk 창의 이름. 다른 창에 있어도 보이게 답을 기다리는 대화와 안 본 사이에 끝난 대화의 수를 붙인다."""
    # 이 tmux 밖의 것은 여기서 열어 볼 수 없어서, 세면 수가 줄지 않는다.
    statuses = [r.status for r in app.live.values() if r.pane]
    counts = [(MARKS[s], statuses.count(s)) for s in (live.WAITING, live.FINISHED)]
    return " ".join(["ccdesk", *(mark + str(n) for mark, n in counts if n)])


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
