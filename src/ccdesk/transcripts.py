"""Claude Code의 대화 기록 읽기. 기록 형식을 아는 곳은 여기뿐이다."""
import glob
import json
import os
import re
import shutil
import threading
from collections import namedtuple
from datetime import datetime

from . import store, worktree

CHUNK = 128 * 1024
LONGEST = 200  # 제목의 글자 수. 첫 질문이 아주 길면 tmux에 넘길 수 없다.

# cwd는 대화를 시작한 폴더, folder는 목록에서 묶을 폴더, tree는 지금 있는 worktree의 이름이다.
# talked는 마지막으로 말이 오간 때이고, 기록이 없으면 0이다.
Conversation = namedtuple("Conversation", "sid cwd title time folder tree talked")


def unsaved(sid, cwd, title, time):
    """아직 기록이 없는 대화."""
    return Conversation(sid, cwd, title, time, *worktree.locate(cwd), 0)


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


class Transcripts:
    def __init__(self):
        self._seen = {}
        self.paths = {}  # 대화 -> 기록 파일

    def load(self):
        """대화 목록. 지난번 뒤로 바뀐 파일만 다시 읽는다."""
        seen = {}
        for path in glob.glob(os.path.join(glob.escape(config_dir()), "projects", "*", "*.jsonl")):
            if os.path.basename(path).startswith("agent-"):
                continue
            try:
                st = os.stat(path)
                stamp = (st.st_mtime_ns, st.st_size)
                old = self._seen.get(path)
                seen[path] = old if old and old[0] == stamp else (stamp, _read(path, st))
            except OSError:
                continue
        self._seen = seen
        # 폴더를 옮기는 사이에는 같은 대화가 두 곳에 있을 수 있다.
        latest = sorted(((stamp, path, c) for path, (stamp, c) in seen.items() if c), key=lambda found: found[0])
        newest = {c.sid: c for _, _, c in latest}
        self.paths = {c.sid: path for _, path, c in latest}
        return list(newest.values())


def delete(sid):
    """대화 기록과 거기 딸린 폴더를 지운다. 되돌릴 수 없다."""
    for path in glob.glob(os.path.join(glob.escape(config_dir()), "projects", "*", glob.escape(sid) + ".jsonl")):
        extra = path[:-len(".jsonl")]
        if os.path.isdir(extra) and not os.path.islink(extra):
            shutil.rmtree(extra)
        os.remove(path)


# asked는 마지막으로 시킨 일, doing은 지금 하는 할 일, files는 바꾼 파일로 최근 것부터, tokens는 대화 길이다.
Summary = namedtuple("Summary", "asked done tasks doing files tokens")


class Summaries:
    """보고 있는 대화의 요약. 기록이 아주 클 수 있어서 뒤에서 읽고, 다음부터는 늘어난 곳만 읽는다."""

    def __init__(self):
        self._readers = {}
        self._thread = None

    def get(self, sid, path):
        """지금까지 읽은 요약. 처음 읽는 중이면 None이다."""
        reader = self._readers.setdefault(sid, _Reader())
        if not (self._thread and self._thread.is_alive()):
            self._thread = threading.Thread(target=_carefully, args=(reader.read, path), daemon=True)
            self._thread.start()
            self._thread.join(0.05)  # 대부분은 이 안에 끝나서 바로 보여줄 수 있다.
        return reader.summary


def _carefully(read, path):
    """따로 도는 곳에서 난 오류는 파이썬이 화면에 바로 찍어서 목록을 망가뜨린다."""
    try:
        read(path)
    except Exception:
        store.log_error()


class _Reader:
    NEEDED = b'"user"', b'"assistant"', b"compact_boundary"

    def __init__(self):
        self.summary = None
        self._start()

    def _start(self):
        self.at = 0  # 여기까지 읽었다
        self.asked, self.tokens = "", 0
        self.files, self.tasks, self.calls = {}, {}, {}

    def read(self, path):
        try:
            with open(path, "rb") as f:
                size = os.fstat(f.fileno()).st_size
                if size == self.at and self.summary:
                    return
                if size < self.at:
                    self._start()
                f.seek(self.at)
                for line in f:
                    if not line.endswith(b"\n"):
                        break  # 아직 다 적지 않은 줄이다.
                    self.at += len(line)
                    if any(word in line for word in self.NEEDED):
                        self._add(line)
        except OSError:
            return
        done = sum(t["status"] == "completed" for t in self.tasks.values())
        doing = next((t["doing"] for t in self.tasks.values() if t["status"] == "in_progress"), "")
        left = len(self.tasks) if done < len(self.tasks) else 0  # 다 끝난 할 일은 보여주지 않는다.
        self.summary = Summary(self.asked, done, left, doing, tuple(reversed(self.files)), self.tokens)

    def _add(self, line):
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            return
        if not isinstance(row, dict) or row.get("isSidechain"):
            return
        if row.get("subtype") == "compact_boundary":
            self.tokens = 0  # 줄인 뒤의 길이는 다음 답에 나온다.
        message = row.get("message")
        blocks = message.get("content") if isinstance(message, dict) else None
        blocks = [b for b in blocks if isinstance(b, dict)] if isinstance(blocks, list) else []
        if row.get("type") == "assistant":
            if _answered(row):
                self.tokens = _tokens(message.get("usage")) or self.tokens
            for b in blocks:
                if b.get("name") in ("TaskCreate", "TaskUpdate") and isinstance(b.get("input"), dict):
                    self.calls[str(b.get("id"))] = b["input"]
        elif row.get("type") == "user":
            if not row.get("isCompactSummary"):
                self.asked = _question(row) or self.asked
            call = next((self.calls.pop(str(b.get("tool_use_id")), None) for b in blocks if b.get("type") == "tool_result"), None)
            result = row.get("toolUseResult")
            if isinstance(result, dict):
                self._result(result, call)

    def _result(self, result, call):
        path = _text(result.get("filePath"))
        if path and "structuredPatch" in result:
            self.files.pop(path, None)
            self.files[path] = True
        if isinstance(result.get("newTodos"), list):
            self.tasks = {i: _task(t, t.get("content"), t.get("status"))
                          for i, t in enumerate(result["newTodos"]) if isinstance(t, dict)}
        elif call and isinstance(result.get("task"), dict):
            if all(t["status"] == "completed" for t in self.tasks.values()):
                self.tasks = {}
            self.tasks[str(result["task"].get("id"))] = _task(call, call.get("subject"), "pending")
        elif call and result.get("success"):
            known = str(call.get("taskId"))
            if call.get("status") == "deleted":
                self.tasks.pop(known, None)
            elif known in self.tasks:
                old = self.tasks[known]
                self.tasks[known] = {"doing": _text(call.get("activeForm")) or _text(call.get("subject")) or old["doing"],
                                     "status": call.get("status") or old["status"]}


def _task(given, name, status):
    return {"doing": _text(given.get("activeForm")) or _text(name), "status": status}


def _tokens(usage):
    names = "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"
    found = [usage.get(n) for n in names] if isinstance(usage, dict) else []
    return sum(n for n in found if isinstance(n, int))


def _read(path, st):
    with open(path, "rb") as f:
        if st.st_size <= 2 * CHUNK:
            lines = f.read(2 * CHUNK).split(b"\n")
        else:
            lines = f.read(CHUNK).split(b"\n")
            f.seek(st.st_size - CHUNK)
            lines += f.read(CHUNK).split(b"\n")
    cwd = question = command = custom = auto = ""
    answered = False
    for line in lines:
        if cwd and question and b'-title"' not in line:
            continue
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(row, dict):
            continue
        cwd = cwd or _text(row.get("cwd"))
        question = question or _question(row)
        command = command or _command(row)
        answered = answered or _answered(row)
        custom = _text(row.get("customTitle")) or custom
        auto = _text(row.get("aiTitle")) or auto
    title = custom or auto or question or command or "제목 없는 대화"
    if cwd and (question or answered):
        last, talked = _latest(lines)
        return Conversation(os.path.basename(path)[:-len(".jsonl")], cwd, title[:LONGEST],
                            # 열어 보기만 해도 파일은 바뀐다. 그래서 말한 때를 먼저 본다.
                            min(talked or st.st_mtime, st.st_mtime), *_place(cwd, last), talked)
    return None


def _latest(lines):
    """(마지막 폴더, 마지막으로 말이 오간 때)"""
    cwd, talked = "", 0
    for line in reversed(lines):
        if cwd and talked:
            break
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict):
            cwd = cwd or _text(row.get("cwd"))
            said = _said(row)
            if not talked and (_answered(row) or said and not said.startswith("[Request interrupted")):
                talked = _when(row)
    return cwd, talked


def _place(first, last):
    """(묶을 폴더, worktree 이름). 도중에 worktree로 옮긴 대화는 시작한 폴더에 둔다."""
    folder, tree = worktree.locate(first)
    now, now_tree = worktree.locate(last or first)
    if now_tree and (folder + "/").startswith(now + "/"):
        tree = now_tree
    return folder, tree


def _when(row):
    try:
        return datetime.fromisoformat(_text(row.get("timestamp")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def _text(value):
    return value if isinstance(value, str) else ""


def _question(row):
    said = _said(row)
    return "" if said.startswith(("<", "[Request interrupted")) else said


def _command(row):
    """/review처럼 명령으로만 시작한 대화의 제목."""
    found = re.search("<command-name>([^<]+)</command-name>", _said(row))
    return found[1] if found else ""


def _answered(row):
    # <synthetic>은 모델이 아니라 Claude Code가 스스로 적은 줄이다.
    message = row.get("message")
    return row.get("type") == "assistant" and isinstance(message, dict) and message.get("model") != "<synthetic>"


def _said(row):
    if row.get("type") != "user" or row.get("isMeta") or row.get("isCompactSummary") or row.get("isSidechain"):
        return ""
    message = row.get("message")
    content = message.get("content") if isinstance(message, dict) else ""
    if isinstance(content, list):
        content = " ".join(_text(b.get("text")) for b in content if isinstance(b, dict))
    return " ".join(_text(content).split())
