"""칸 배치: 어느 칸에 무엇이 보이는지, 안 보이는 대화를 어디에 두는지.

배치는 따로 기억하지 않고 매번 tmux에서 읽는다.
"""
import contextlib
import math
import time
from urllib.parse import quote

from . import text, tmux

PARK = "ccdesk-bg"
BODY = 40
LIST, EMPTY, CLAUDE = "list", "empty", "claude"
ENDED = "ended"  # Claude Code는 끝났고, 이유를 사용자가 아직 못 봤다.
GUEST = "guest"  # 사용자가 다른 창에서 켠 대화. 보는 동안만 가져온다.
HOME = "home"  # GUEST가 원래 있던 자리를 지키는 칸
SLOTS = EMPTY, CLAUDE, ENDED, GUEST
NARROWEST = 20  # 나눈 칸 하나의 가장 좁은 폭

# 입력이 다른 데 있어도 다음 대화가 열릴 칸은 굵게 보인다.
_NEXT = ("#{?#{@ccdesk_next},#{==:#{@ccdesk_next},#{pane_id}},"
         "#{&&:#{pane_last},#{P:,#{==:#{@ccdesk_role},list}}}}")
_COLOR = ("#{?pane_active,#[fg=colour235#,bg=colour110#,bold],"
          "#{?" + _NEXT + ",#[fg=colour252#,bold],#[fg=colour245]}}")
_WIDE = "#{e|>=:#{pane_width},40}"
# tmux는 줄인 표시 …를 이 폭에 더해서 붙인다.
_ROOM = "#{?" + _WIDE + ",#{e|-|:#{e|-|:#{pane_width},8},#{w:@ccdesk_folder}},#{e|-|:#{pane_width},7}}"
WINDOW = {
    "@ccdesk": "1",
    "pane-border-status": "top",
    "pane-border-style": "fg=colour240",
    "pane-active-border-style": "fg=colour240",
    "pane-border-format": ("#{?#{==:#{@ccdesk_role},list},," + _COLOR + " #{=/" + _ROOM + "/…:#{@ccdesk_title}}"
                           "#[nobold]#{?#{&&:" + _WIDE + ",#{@ccdesk_folder}}, #{@ccdesk_folder},} }"),
}


class Layout:
    def __init__(self):
        self.panes = tmux.panes()
        inside = [p for p in self.panes.values() if p.desk]
        self.window = inside[0].window if inside else ""
        self.list = next((p for p in inside if p.role == LIST), None)
        self.slots = sorted((p for p in inside if p.role in SLOTS), key=lambda p: p.left)

    @property
    def used(self):
        """마지막으로 쓴 칸."""
        return max(self.slots, key=lambda p: (p.active, p.last), default=None)

    @property
    def target(self):
        """대화를 열 칸. 막 나눠서 생긴 빈 칸이 있으면 그 칸, 없으면 마지막으로 쓴 칸이다."""
        return next((p for p in self.slots if p.id == p.next), self.used)

    def shows(self, pane):
        return any(p.id == pane for p in self.slots)

    def owns(self, pane):
        """ccdesk가 연 대화 칸이고 아직 제자리(보이는 칸이나 숨은 세션)에 있는지."""
        p = self.panes.get(pane)
        return bool(p) and p.role == CLAUDE and (p.desk or p.session == PARK)

    def seen(self, pane):
        """사용자가 지금 볼 수 있는 칸인지. ccdesk 밖의 창도 본다."""
        p = self.panes.get(pane)
        return bool(p) and (self.shows(pane) or p.window_active and p.attached)


def open_window(width):
    """ccdesk 창으로 간다. 없으면 만들고, 빠진 칸이 있으면 채운다."""
    layout = Layout()
    if not layout.window:
        pane = _new_pane("new-window", "-n", "ccdesk", command=("_empty",), role=EMPTY)
        _dress(pane)
        _count_resizes(pane)
    elif layout.list and layout.list.version != tmux.VERSION:
        # 새 파일을 받고 다시 쳤다. 목록만 새것으로 바꾸고 대화는 그대로 둔다.
        _dress(layout.list.id)
        tmux.run("respawn-pane", "-k", "-t", layout.list.id, *tmux.program("_list"))
    layout = repair(width)
    tmux.run("switch-client", "-t", layout.window)


def _dress(pane):
    for name, value in WINDOW.items():
        tmux.run("set-option", "-w", "-t", pane, name, value)


def _count_resizes(pane):
    """창 크기가 바뀐 횟수를 센다. 금방 원래 크기로 돌아오면 크기만 봐서는 바뀐 줄 모른다."""
    # 창에 건 hook은 사용자의 전역 hook을 가린다. 사용자가 쓰고 있으면 걸지 않는다.
    if not tmux.run("show-options", "-gwqv", "window-resized"):
        with contextlib.suppress(tmux.Problem):  # 이 hook이 없는 tmux에서는 세지 않고 쓴다.
            tmux.run("set-hook", "-w", "-t", pane, "window-resized",
                     "set-option -wF @ccdesk_resized '#{e|+|:#{@ccdesk_resized},1}'")


def repair(width):
    """목록 칸이나 대화 칸이 없어졌으면 다시 만든다."""
    layout = Layout()
    if layout.list and layout.slots:
        return layout
    if not layout.slots:
        _new_pane("split-window", "-h", "-f", "-t", layout.window, command=("_empty",), role=EMPTY)
    if not layout.list:
        any_slot = Layout().slots[0]
        # tmux는 폭이 바뀐 것을 늦게 알린다. 처음부터 제 폭으로 만들어야 첫 화면이 깨지지 않는다.
        pane = _new_pane("split-window", "-h", "-b", "-f", "-l", _usable(any_slot, width), "-t", layout.window,
                         command=("_list",), role=LIST)
        tmux.run("select-pane", "-t", pane)
    set_width(Layout(), width)
    return Layout()


def set_width(layout, width):
    """목록 폭을 맞춘다. 바꿨으면 True."""
    width = _usable(layout.list, width)
    if layout.list.width == width:
        return False
    tmux.run("resize-pane", "-t", layout.list.id, "-x", width)
    return True


def tidy(layout, me, width):
    """tmux 단축키로 흐트러진 목록을 왼쪽 제자리로 돌린다. 손댔으면 새 배치, 아니면 None. me는 이 목록의 칸 번호다."""
    mine, others = layout.panes.get(me), [p for p in layout.panes.values() if p.window == layout.window and p.id != me]
    if not mine or not others or mine.zoomed and mine.desk:
        return None
    if not mine.desk:
        if layout.list:
            raise SystemExit  # 떼어 낸 사이에 ccdesk를 다시 켜서 새 목록이 생겼다.
        _to_left(me, others[0], width)
        if mine.window_active:
            tmux.run("select-window", "-t", layout.window)
        return Layout()
    lefts = [p.left for p in layout.slots]
    if min(p.left for p in others) < mine.left + mine.width or len(set(lefts)) < len(lefts):
        tmux.run("select-layout", "-t", layout.window, "even-horizontal")
        if any(p.left < tmux.panes()[me].left for p in Layout().panes.values() if p.window == layout.window):
            _to_left(me, others[0], width)
        return Layout()
    if mine.width == _usable(mine, width):
        return None
    # 단축키는 칸을 똑같이 나누거나 첫 칸을 정해진 폭으로 만든다. 끌어서 바꾼 폭으로 저장하면 안 된다.
    widths = [p.width for p in [mine, *others]]
    even = max(widths) - min(widths) < len(widths)  # 나누고 남은 폭은 마지막 칸이 갖는다.
    return layout if even or str(mine.width) == tmux.run("show-options", "-gwv", "main-pane-width") else None


def _to_left(me, other, width):
    tmux.run("join-pane", "-d", "-h", "-b", "-f", "-l", _usable(other, width), "-s", me, "-t", other.id)


def _usable(pane, width):
    # 본문에 BODY칸을 남긴다. 그만큼도 안 되는 창에서는 목록이 3분의 1까지만 쓴다.
    return max(1, min(width, max(pane.window_width - 1 - BODY, pane.window_width // 3)))


def split(layout, ratio):
    """대화 칸을 좌우로 나눈다. 다음에 고른 대화는 새로 생긴 오른쪽에 열린다."""
    if len(layout.slots) > 1:
        return
    slot = layout.target
    if slot.width <= 2 * NARROWEST:
        raise tmux.Problem("창이 좁아서 둘로 나눌 수 없어요. 창을 넓혀 주세요.")
    right = slot.width - 1 - left_width(slot.width - 1, ratio)
    pane = _new_pane("split-window", "-h", "-l", right, "-t", slot.id, command=("_empty",), role=EMPTY)
    _set_next(pane, pane)


def aim(layout, side, ratio):
    """다음 대화가 열릴 칸을 고른다. side는 왼쪽 0, 오른쪽 1. 오른쪽 칸이 없으면 나눈다."""
    if side < len(layout.slots):
        focus(layout.slots[side])
        _set_next(layout.slots[side].id, "")
    else:
        split(layout, ratio)


def _set_next(pane, value):
    """입력은 그대로 두고 다음 대화가 열릴 칸만 정한다. 빈 글자면 마지막으로 쓴 칸이다."""
    tmux.run("set-option", "-w", "-t", pane, "@ccdesk_next", value)


def merge(layout):
    """마지막으로 쓴 칸만 남긴다. 그 칸이 비었으면 대화가 있는 칸을 남긴다. 다른 대화는 숨은 세션으로 옮긴다."""
    keep = layout.used
    if keep.role == EMPTY:
        keep = next((s for s in layout.slots if s.role != EMPTY), keep)
    for slot in layout.slots:
        if slot is keep:
            continue
        if slot.role == CLAUDE:
            hidden = _new_hidden_pane(layout.panes, command=("_empty",), role=EMPTY)
            _fit(hidden, slot)
            tmux.run("swap-pane", "-d", "-s", hidden, "-t", slot.id)
            tmux.run("kill-pane", "-t", hidden)
        elif slot.role == GUEST:
            _send_home(slot.id)
        else:
            tmux.run("kill-pane", "-t", slot.id)
    _set_next(keep.id, "")
    if keep.role != EMPTY:
        focus(keep)


def set_title(pane, title, folder):
    """칸 위의 제목 줄을 바꾼다."""
    tmux.tag(pane, title=tmux.literal(text.clean(title)), folder=tmux.literal(text.cut(text.clean(folder), 16)))


def divider(layout):
    """두 칸으로 나뉘었을 때 (왼쪽 폭, 두 칸의 폭의 합). 아니면 (0, 0)."""
    widths = [p.width for p in layout.slots]
    return (widths[0], sum(widths)) if len(widths) == 2 else (0, 0)


def move_divider(layout, left):
    tmux.run("resize-pane", "-t", layout.slots[0].id, "-x", left)


def usable_ratio(ratio):
    return max(0.1, min(0.9, ratio))


def left_width(total, ratio):
    return round(total * usable_ratio(ratio))


def park(cwd, sid, command):
    """숨은 세션의 새 칸에서 ccdesk 명령을 돌린다. 보이게 하려면 show를 부른다."""
    # tmux는 $x 같은 글자를 출력할 때 앞에 \를 붙인다. 그래서 폴더는 바꿔 적고 읽는 쪽이 unquote로 푼다.
    pane = _new_hidden_pane(tmux.panes(), "-c", tmux.literal(cwd), command=command, role=CLAUDE, sid=sid,
                            cwd=quote(cwd), since=math.ceil(time.time()))  # 내리면 켜기 직전에 한 말을 켠 뒤의 것으로 본다
    _fit(pane, Layout().target)
    return pane


def show(pane, move=False):
    """대화 칸을 마지막으로 쓴 자리에 놓고 입력을 옮긴다. 이미 보이면 move일 때만 자리를 맞바꾼다."""
    layout = Layout()
    slot = layout.target
    if layout.shows(pane):
        if move and slot.id != pane:
            tmux.run("swap-pane", "-d", "-s", pane, "-t", slot.id)
    else:
        _fit(pane, slot)
        tmux.run("swap-pane", "-d", "-s", pane, "-t", slot.id)
        if slot.role == EMPTY:
            tmux.run("kill-pane", "-t", slot.id)
        elif slot.role == GUEST:
            _send_home(slot.id)
    if slot.next:
        _set_next(pane, "")
    tmux.run("select-pane", "-t", pane)


def bring(pane, sid, cwd):
    """사용자가 다른 창에서 켠 칸을 가져온다. 그 자리에는 돌아올 때까지 자리를 지키는 칸을 둔다. 보이게 하려면 show를 부른다."""
    panes = tmux.panes()
    home = _new_hidden_pane(panes, "-c", tmux.literal(cwd), command=("_home", pane), role=HOME)
    _fit(home, panes[pane])
    tmux.tag(pane, sid=sid, home=home, role=GUEST)
    tmux.run("swap-pane", "-d", "-s", home, "-t", pane)


def give_back(pane, *note):
    """가져온 칸을 원래 자리로 돌려보내고, 보이던 자리에는 빈 칸을 둔다."""
    layout = Layout()
    if layout.shows(pane):
        empty = _new_hidden_pane(layout.panes, command=("_empty", *note), role=EMPTY)
        _fit(empty, layout.panes[pane])
        tmux.run("swap-pane", "-d", "-s", empty, "-t", pane)
    _send_home(pane)


def _send_home(pane):
    layout = Layout()
    home = layout.panes.get(layout.panes[pane].home)
    tmux.untag(pane, "role", "sid", "home", "title", "folder")
    if home and home.role == HOME:
        tmux.run("swap-pane", "-d", "-s", pane, "-t", home.id)
        tmux.run("kill-pane", "-t", home.id)  # 이 칸이 스스로 부르기도 하므로 맨 마지막에 한다.
    else:  # 원래 자리를 닫았다. 새 창으로 내보낸다.
        session = next(p.session for p in layout.panes.values() if p.window == layout.window)
        tmux.run("break-pane", "-d", "-s", pane, "-t", "=" + session + ":")


def focus(slot):
    if slot:
        tmux.run("select-pane", "-t", slot.id)


def go(pane):
    """사용자가 직접 켠 칸으로 간다. 배치는 건드리지 않는다."""
    tmux.run("switch-client", "-t", pane)


def close(pane, note):
    """대화를 끈다. 보이던 칸이면 자리는 남기고 안내를 띄운다."""
    if Layout().shows(pane):
        tmux.tag(pane, role=EMPTY, sid="")
        tmux.run("respawn-pane", "-k", "-t", pane, *tmux.program("_empty", note))
    else:
        tmux.run("kill-pane", "-t", pane)


def _new_hidden_pane(panes, *where, command, **tags):
    then = []
    if any(p.session == PARK for p in panes.values()):
        args = ["new-window", "-t", "=" + PARK + ":", *where]
    else:
        args = ["new-session", "-s", PARK, *where]
        # 사용자가 전역으로 켜 두었으면 숨은 세션이 만들자마자 없어진다. 그래서 한 번에 끈다.
        then = [tmux.THEN, "set-option", "-t", "=" + PARK + ":", "destroy-unattached", "off"]
    return _new_pane(*args, command=command, then=then, **tags)


def _new_pane(*args, command, then=(), **tags):
    pane = tmux.run(*args, "-d", "-P", "-F", "#{pane_id}", *tmux.program(*command), *then)
    # 사용자가 전역으로 켜 두었으면 끝난 칸이 남아서 그 대화를 다시 열 수 없다.
    tmux.run("set-option", "-p", "-t", pane, "remain-on-exit", "off")
    tmux.tag(pane, **tags)
    return pane


def _fit(pane, slot):
    # 미리 같은 크기로 맞춰 두면 자리를 바꿀 때 화면이 다시 접히지 않는다.
    tmux.run("resize-window", "-t", pane, "-x", slot.width, "-y", slot.height)
