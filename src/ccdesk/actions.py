"""줄이나 단추를 눌렀을 때 하는 일. 안 되면 tmux.Problem으로 이유를 알린다.

app.layout과 app.live는 부르기 직전에 읽은 것이다.
"""
import os
import uuid

from . import desk, launch, live, store, text, tmux

RISKY = {live.BUSY: "작업 중이에요.", live.WAITING: "확인을 기다리고 있어요.", live.UNKNOWN: "작업 중일 수 있어요."}
LEFT, RIGHT = 0, 1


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
    _start(layout, conversation.cwd, conversation.sid, "--resume", side)


def go_to_window(app, pane):
    """사용자가 직접 켠 대화를 원래 창에서 본다."""
    if app.layout.shows(pane):
        desk.give_back(pane)
    desk.go(pane)


def close_conversation(app, sid):
    layout = app.layout
    running = app.live.get(sid)
    if not running:
        return
    if running.status in RISKY and app.asked != sid:
        app.asked = sid
        app.notice = RISKY[running.status] + " 그래도 끄려면 ×를 한 번 더 누르세요."
        return
    with live.ending(running.pid):
        if layout.owns(running.pane):
            desk.close(running.pane, "대화를 껐어요.")
        elif layout.shows(running.pane):
            desk.give_back(running.pane, "대화를 껐어요.")  # 사용자의 셸은 남긴다.
        live.stop(running.pid)  # 뒤로 보낸 대화는 칸을 닫아도 남는다.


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
