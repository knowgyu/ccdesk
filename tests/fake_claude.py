#!/usr/bin/env python3
"""시험용 가짜 Claude Code.

인자와 폴더를 화면에 찍고 sessions/<pid>.json을 남긴다. 상태 값은 시험이 World.set_status로 바꾼다.
/exit 정상 종료, /crash 오류 종료, /clear 새 세션 번호, /mouse 마우스 신호 받기. 그 밖의 글자는 "받음: ..."으로 되돌려준다.
"""
import json
import os
import subprocess
import sys
import time
import uuid

config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
record = os.path.join(config, "sessions", "%d.json" % os.getpid())
args = sys.argv[1:]


def write_record(sid):
    if os.environ.get("FAKE_NO_RECORD"):  # 세션 기록이 없는 옛 버전
        return
    os.makedirs(os.path.dirname(record), exist_ok=True)
    with open("/proc/self/stat") as f:
        started = f.read().rsplit(")", 1)[1].split()[19]
    now = int(time.time() * 1000)
    with open(record + ".tmp", "w") as f:
        json.dump({"pid": os.getpid(), "sessionId": sid, "cwd": os.getcwd(), "status": "idle",
                   "procStart": started, "updatedAt": now, "name": "fake-a7"}, f)
    os.replace(record + ".tmp", record)


sid = next((b for a, b in zip(args, args[1:]) if a in ("--resume", "--session-id")), str(uuid.uuid4()))
write_record(sid)
with open(os.path.join(os.path.expanduser("~"), "launches.jsonl"), "a") as f:
    f.write(json.dumps({"pid": os.getpid(), "args": args, "cwd": os.getcwd()}) + "\n")
print("가짜 Claude", " ".join(args), flush=True)
print("폴더:", os.getcwd(), flush=True)
for line in sys.stdin:
    line = line.strip()
    if line == "/exit":
        os.path.exists(record) and os.remove(record)
        sys.exit(0)
    if line == "/crash":
        print("가짜 오류: 연결하지 못했어요", file=sys.stderr)
        sys.exit(3)
    if line == "/clear":
        write_record(str(uuid.uuid4()))
    if line == "/mouse":  # 진짜 Claude Code처럼 끌기를 스스로 받는다.
        print("\033[?1003h\033[?1006h", end="")
    if line.startswith("/run "):  # 도구로 다른 명령을 돌리는 흉내
        subprocess.Popen(line[5:].split(), stdin=subprocess.PIPE)
    print("받음:", line, flush=True)
