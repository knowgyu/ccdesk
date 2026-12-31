"""켜진 대화 읽기. Claude Code의 세션 기록 형식을 아는 곳은 여기뿐이다."""
import contextlib
import glob
import json
import os
import signal
import time
from collections import namedtuple
from urllib.parse import unquote

from . import desk, tmux
from .transcripts import LONGEST, config_dir

BUSY, WAITING, IDLE, FINISHED, UNKNOWN = "busy", "waiting", "idle", "finished", ""

# pane은 이 tmux 안에 없으면 "". name은 사용자가 붙인 이름이고 없으면 "". time은 이 대화를 켠 때,
# changed는 지금 상태가 된 때다. 옛 버전이라 모르면 0이다.
Live = namedtuple("Live", "sid pane status pid cwd name time changed")


def read(panes):
    """sid -> Live"""
    records, jobs, parked = _records()
    by_pid = {p.pid: p for p in panes.values()}
    pids = {r.pid for r in records}
    found = []
    for r in records:
        parents = _parents(r.pid)
        # 대화가 도구로 돌린 Claude는 그 대화의 일부다.
        if pids.isdisjoint(parents):
            # 기록 속 칸 번호는 다른 tmux 서버의 것일 수 있어서 부모를 따라 찾는다.
            pane = next((by_pid[p].id for p in [r.pid, *parents] if p in by_pid), "")
            # 뒤로 보낸 대화는 다른 프로세스에서 이어진다. 칸에는 그 대화가 보인다.
            r = jobs.pop(parked.get(r.pid), r)
            found.append(r._replace(pane=pane))
    found += jobs.values()
    known = {r.pane for r in found}
    # 옛 Claude Code는 세션 기록이 없고, 막 켠 것도 아직 없다. ccdesk가 연 것은 칸의 표시로 안다.
    found += [Live(p.sid, p.id, UNKNOWN, p.pid, unquote(p.cwd), "", p.since, 0)
              for p in panes.values() if p.role == desk.CLAUDE and p.id not in known]
    # 같은 대화가 여러 곳에 켜져 있으면 ccdesk 칸, 다른 칸, 칸 없음 순으로 고른다.
    found.sort(key=lambda r: (r.pane != "", r.pane in panes and panes[r.pane].role == desk.CLAUDE))
    return {r.sid: r for r in found}


def started(pid):
    """프로세스가 시작한 시각. 죽었으면 None. 번호가 재사용됐는지는 이것으로 가린다."""
    stat = _stat(pid)
    return stat[19] if stat and stat[0] != "Z" else None


def elsewhere(sid):
    """홈 폴더를 같이 쓰는 다른 컴퓨터에서 켠 기록이 있는지. 거기서 아직 돌고 있는지는 여기서 알 수 없다."""
    try:
        with open("/etc/machine-id", encoding="ascii") as f:
            machine = f.read().strip()
    except (OSError, ValueError):
        return False
    if not machine:
        return False  # 컨테이너에서는 비어 있기도 하다.
    here = "linux:%s:" % machine
    for path in glob.glob(os.path.join(glob.escape(config_dir()), "sessions", "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("sessionId") == sid and not str(data.get("pidDomain") or here).startswith(here):
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def stop(pid):
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass


@contextlib.contextmanager
def ending(pid):
    """안에서 끈 프로세스가 정말 끝날 때까지 기다린다. 덜 끝난 대화를 또 열면 두 번 켜진다."""
    before = started(pid)
    yield
    end = time.monotonic() + 3
    while before and started(pid) == before:
        if time.monotonic() > end:
            raise tmux.Problem("아직 안 꺼졌어요. 잠시 뒤에 다시 눌러 주세요.")
        time.sleep(0.02)


def _records():
    """사용자가 켠 것들, 뒤로 보낸 것들(작업 번호 -> Live), 뒤로 보낸 쪽의 pid -> 작업 번호"""
    out, jobs, parked = [], {}, {}
    for path in glob.glob(os.path.join(glob.escape(config_dir()), "sessions", "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            # spare는 Claude Code가 미리 띄워 둔 빈 프로세스다.
            if _alive(data) and not data.get("spare"):
                since = data.get("sessionSince") or data.get("startedAt") or _began(data["pid"]) * 1000
                name = data.get("name") if data.get("nameSource") == "user" else ""
                status, changed = data.get("status"), data.get("statusUpdatedAt")
                r = Live(str(data["sessionId"]), "", status if status in (BUSY, WAITING, IDLE) else UNKNOWN,
                         int(data["pid"]), str(data["cwd"]), str(name or "")[:LONGEST], since / 1000,
                         changed / 1000 if isinstance(changed, (int, float)) else 0)
                if data.get("kind") == "bg":
                    job = str(data.get("jobId") or r.sid)
                    # 옮기기 전의 제목이 이름으로 온다. 없으면 작업 번호가 온다.
                    jobs[job] = r if data.get("name") == job else r._replace(name=str(data.get("name") or "")[:LONGEST])
                else:
                    out.append(r)
                    parked[r.pid] = str(data.get("parkedJobId"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return out, jobs, parked


def _alive(data):
    """기록을 남긴 그 프로세스가 아직 살아 있는지. 확인할 수 없으면 아니라고 본다. 끌 때 남의 프로세스를 끄면 안 된다."""
    now = started(data["pid"])
    if not now or "procStart" in data:
        return now and str(data["procStart"]) == now
    # 시작 시각을 남기지 않는 옛 버전이다. 기록보다 먼저 시작했으면 번호를 물려받은 다른 프로세스일 수 없다.
    return _began(data["pid"]) <= max(data.get("updatedAt") or 0, data.get("startedAt") or 0) / 1000


def _began(pid):
    """프로세스가 시작한 때(초)."""
    with open("/proc/uptime", encoding="ascii") as f:
        booted = time.time() - float(f.read().split()[0])
    return booted + int(started(pid) or 0) / os.sysconf("SC_CLK_TCK")


def _parents(pid):
    out = []
    while pid > 1:
        stat = _stat(pid)
        pid = int(stat[1]) if stat else 0
        out.append(pid)
    return out


def _stat(pid):
    """/proc/<pid>/stat에서 이름 뒤의 값들: 상태, 부모, ..."""
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as f:
            return f.read().rsplit(")", 1)[1].split()
    except OSError:
        return None


class Watch:
    """안 보는 사이에 끝난 대화를 기억한다. 목록이 꺼졌다 켜져도 이어지게 ccdesk 칸에도 적어 둔다."""

    def __init__(self):
        self._last = None

    def update(self, live, layout):
        """live의 idle 가운데 안 보는 사이에 끝난 것을 finished로 바꾼다."""
        if self._last is None:
            self._last = {p.sid: p.status for p in layout.panes.values() if p.role == desk.CLAUDE}
        out = {}
        for sid, r in live.items():
            before = self._last.get(sid)
            if r.status == IDLE and not layout.seen(r.pane) and before in (BUSY, WAITING, FINISHED):
                r = r._replace(status=FINISHED)
            out[sid] = r
            if r.status and layout.owns(r.pane) and layout.panes[r.pane].status != r.status:
                tmux.tag(r.pane, status=r.status)
        # 기록을 잠깐 못 읽어도 앞의 상태를 잃지 않는다.
        self._last = {sid: r.status or self._last.get(sid) for sid, r in out.items()}
        return out
