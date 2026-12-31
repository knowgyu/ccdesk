"""줄이나 단추를 눌렀을 때 하는 일. 안 되면 tmux.Problem으로 이유를 알린다.

app.layout과 app.live는 부르기 직전에 읽은 것이다.
"""
import os
import uuid
from functools import partial

from . import desk, launch, live, store, text, tmux, transcripts
from .rows import Button

RISKY = {live.BUSY: "작업 중이에요.", live.WAITING: "확인을 기다리고 있어요.", live.UNKNOWN: "작업 중일 수 있어요."}
LEFT, RIGHT = 0, 1


def confirm(app, question, notice):
    """되물은 뒤에 다시 고른 것이면 True. 아니면 되묻는다. 습관처럼 빠르게 두 번 누른 것은 답으로 치지 않는다."""
    if app.asked == question and not app.quick:
        return True
    app.asked, app.asking, app.notice = question, True, notice
    return False


def open_conversation(app, conversation, side=None):
    """side를 주면 그쪽 칸에, 없으면 마지막으로 쓴 칸에 연다."""
    layout = app.layout
    running = app.live.get(conversation.sid)
    if running:
        if not running.pane:
            raise tmux.Problem("이 tmux 밖에 이미 켜져 있어요. ×로 끄면 여기서 열 수 있어요.")
        here = layout.owns(running.pane) or layout.shows(running.pane)
        if not here and layout.panes[running.pane].desk:
            desk.go(running.pane)  # 사용자가 ccdesk 창을 직접 나눠서 켠 것이다.
            return
        _aim(layout, side)
        if not here:
            desk.bring(running.pane, running.sid, running.cwd)
            app.titles.pop(running.pane, None)  # 돌아갈 때 지운 제목을 다시 단다.
        desk.show(running.pane, move=side is not None)
        return
    ended = next((p for p in layout.panes.values() if p.role == desk.ENDED and p.sid == conversation.sid), None)
    if ended:
        _aim(layout, side)
        desk.show(ended.id, move=side is not None)  # 안 보는 사이에 오류로 끝났으면 이유부터 보여준다.
        return
    # 두 곳에서 이어 가면 대화 기록이 섞인다.
    if live.elsewhere(conversation.sid) and not confirm(
            app, ("open", conversation.sid), "다른 컴퓨터에서 켜져 있을 수 있어요. 거기서 껐다면 한 번 더 눌러서 여세요."):
        return
    # worktree는 일이 끝나면 지워진다. 그러면 원래 폴더에서 연다.
    cwd = conversation.cwd if os.path.isdir(conversation.cwd) else conversation.folder
    _start(layout, cwd, conversation.sid, "--resume", side)


def go_to_window(app, pane):
    """사용자가 직접 켠 대화를 원래 창에서 본다."""
    if app.layout.shows(pane):
        desk.give_back(pane)
    desk.go(pane)


def close_conversation(app, sid, sure=False):
    """작업 중이면 한 번 더 누르게 한다. sure면 바로 끈다."""
    layout = app.layout
    running = app.live.get(sid)
    if not running:
        return
    if running.status in RISKY and not sure and not confirm(
            app, sid, RISKY[running.status] + " 그래도 끄려면 ×를 한 번 더 누르세요."):
        return
    with live.ending(running.pid):
        if layout.owns(running.pane):
            desk.close(running.pane, "대화를 껐어요.")
        elif layout.shows(running.pane):
            desk.give_back(running.pane, "대화를 껐어요.")  # 사용자의 셸은 남긴다.
        live.stop(running.pid)  # 뒤로 보낸 대화는 칸을 닫아도 남는다.


def close_unused(app, sid):
    """말을 걸지 않고 떠난 대화를 끈다. 뒤에 있는 칸이라 화면은 그대로다."""
    running = app.live[sid]
    with live.ending(running.pid):
        desk.close(running.pane, "")


def pin(app, sid):
    store.put("pinned", [sid, *_without("pinned", sid)])


def unpin(app, sid):
    store.put("pinned", _without("pinned", sid))


def archived(app):
    """보관한 대화들. 최근에 보관한 것부터다."""
    found = {c.sid: c for c in app.conversations}
    return [found[sid] for sid in store.get("archived") if sid in found and sid not in app.working]


def archive(app, sid):
    close_conversation(app, sid)
    if not app.asking:
        unpin(app, sid)
        store.put("archived", [sid, *_without("archived", sid)])


def unarchive(app, sid):
    store.put("archived", _without("archived", sid))


def delete_button(app, sid):
    return Button("정말 삭제" if app.asked == ("delete", sid) else "삭제", partial(delete, sid=sid))


def delete(app, sid):
    """기록을 지운다. 되돌릴 수 없어서 한 번 더 고르게 한다."""
    if not confirm(app, ("delete", sid), "지우면 되돌릴 수 없어요. 지우려면 다시 우클릭해서 정말 삭제를 고르세요."):
        return
    close_conversation(app, sid, sure=True)
    for p in app.layout.panes.values():
        if p.role == desk.ENDED and p.sid == sid:
            desk.close(p.id, "대화를 지웠어요.")
    try:
        transcripts.delete(sid)
    except OSError as e:
        raise tmux.Problem("지우지 못했어요: " + (e.strerror or ""))
    unpin(app, sid)
    unarchive(app, sid)
    app.notice = "대화를 지웠어요."


def _without(name, sid):
    return [s for s in store.get(name) if s != sid]


def new_session(app, cwd):
    _start(app.layout, cwd, str(uuid.uuid4()), "--session-id")


def _start(layout, cwd, sid, flag, side=None):
    if not os.path.isdir(cwd):
        raise tmux.Problem("폴더가 없어요: " + text.short(cwd))
    _aim(layout, side)
    desk.show(launch.start(cwd, sid, flag))


def _aim(layout, side):
    if side is not None:
        desk.aim(layout, side, store.get("ratio"))


def split(app):
    desk.split(app.layout, store.get("ratio"))


def merge(app):
    desk.merge(app.layout)


def set_spacing(app, spacing):
    store.put("spacing", spacing)


def reset_sizes(app):
    for name in ("width", "ratio"):
        store.put(name, store.DEFAULTS[name])


def toggle_folder(app, cwd):
    """접힌 폴더는 펴고, 펴진 폴더는 접는다."""
    folded = store.get("folded_folders")
    others = [f for f in folded if f != cwd]
    store.put("folded_folders", others if cwd in folded else [*others, cwd])
