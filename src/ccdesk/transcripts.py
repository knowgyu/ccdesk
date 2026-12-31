"""Claude Code의 대화 기록 읽기. 기록 형식을 아는 곳은 여기뿐이다."""
import glob
import json
import os
import re
from collections import namedtuple

CHUNK = 128 * 1024
LONGEST = 200  # 제목의 글자 수. 첫 질문이 아주 길면 tmux에 넘길 수 없다.

Conversation = namedtuple("Conversation", "sid cwd title time")


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


class Transcripts:
    def __init__(self):
        self._seen = {}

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
        return [c for _, c in seen.values() if c]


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
        return Conversation(os.path.basename(path)[:-len(".jsonl")], cwd, title[:LONGEST], st.st_mtime)
    return None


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
    if row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
        return ""
    message = row.get("message")
    content = message.get("content") if isinstance(message, dict) else ""
    if isinstance(content, list):
        content = " ".join(_text(b.get("text")) for b in content if isinstance(b, dict))
    return " ".join(_text(content).split())
