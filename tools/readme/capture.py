"""진짜 ccdesk와 진짜 Claude Code를 켜고 조작하면서 화면을 시간과 함께 적는다. Linux에서 돈다.

    python3 capture.py ccdesk폴더 기록.json

모델만 가짜라서 로그인과 사용량이 필요 없다. 홈과 tmux 소켓은 임시로 만들고 끝나면 지운다.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import uuid

sys.dont_write_bytecode = True
CHECKOUT = pathlib.Path(sys.argv[1]).resolve()
sys.path[:0] = [str(CHECKOUT), str(CHECKOUT / "tests"), str(CHECKOUT / "tests" / "real")]
import build
import fakemodel
import harness
from rig import Rig, missing

COLS, ROWS = 104, 31
STILL = 96, 32  # 설명 그림은 이름표 자리가 있어서 화면을 조금 줄인다
TMUX = """
set -g status-left "[work] "
set -g status-right ""
set -g status-style "bg=colour237,fg=colour250"
setw -g pane-border-style default
set -g focus-events on
"""
SPINNER = "[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]"

LOGIN, DEPLOY, EXCEL = "로그인 오류 고쳐 줘", "배포 스크립트 정리해 줘", "엑셀을 CSV로 바꿔 줘"
COUPON, MERGE = "쿠폰 테스트 추가해 줘", "중복 고객 합쳐 줘"
MORE, RUN = "만료된 토큰 테스트도 추가해 줘", "9월 파일로 돌려 봐"

# (폴더, 첫 질문, 답, 몇 초 전). 모두 지어낸 내용이다.
PAST = [
    ("shop-api", LOGIN, "원인을 찾아서 고쳤어요.\n\n- 토큰이 만료되면 빈 화면이 떴어요.\n"
                        "- 이제 로그인 화면으로 보내요.\n\n고친 파일은 `auth.py`예요.", 2 * 3600),
    ("shop-api", DEPLOY, "스크립트 세 개를 하나로 합쳤어요.\n\n- `./deploy.sh test`\n- `./deploy.sh live`\n\n"
                         "실패하면 이전 버전으로 돌아가요.", 5 * 3600),
    ("shop-api", COUPON, "할인 한도와 만료일 테스트를 추가했어요.", 86400),
    ("shop-api", "결제 모듈 구조 설명해 줘", "주문, 결제, 환불 순서로 볼게요.", 3 * 86400),
    ("data-tools", EXCEL, "`convert.py`를 만들었어요.\n\n- 시트마다 CSV로 저장해요.\n- 빈 줄은 건너뛰어요.",
     3 * 3600 + 60),
    ("data-tools", MERGE, "이메일이 같은 고객을 합쳤어요.", 2 * 86400),
    ("blog", "글 목록에 검색 넣어 줘", "제목으로 찾는 검색 칸을 넣었어요.", 6 * 86400),
    ("blog", "다크 모드 색 골라 줘", "배경은 짙은 남색을 추천해요.", 9 * 86400),
]
# 요약에 나올 바뀐 파일. 도구를 정말 돌리지 않고 기록에만 적는다.
FILES = {LOGIN: ["auth.py"], DEPLOY: ["deploy.sh", "README.md"], EXCEL: ["README.md", "convert.py"]}
ANSWERS = {question: answer for _, question, answer, _ in PAST}
ANSWERS[MORE] = ("만료된 토큰으로 요청하는 테스트부터 쓸게요.\n\n- 만료 직전에는 그대로 통과해요.\n"
                 "- 만료 뒤에는 로그인 화면으로 가요.\n- 새 토큰을 받으면 다시 열려요.\n\n"
                 "테스트 세 개를 `test_auth.py`에 추가했어요.")
GATED = {MORE, RUN, COUPON + " 하나 더", MERGE + " 다시"}  # 신호를 줄 때까지 작업 중인 질문
DONE = "승인한 뒤의 답"
TOOLS = {RUN: ("./convert.py 9월.xlsx", "9월 파일 변환"), MERGE + " 다시": ("./merge.py", "고객 합치기")}


class Model(fakemodel.Handler):
    """질문마다 정해 둔 답을 조금씩 보낸다."""

    def stream(self, body, **_):
        prompt = fakemodel.latest_prompt(body["messages"]).strip()
        known = next((q for q in sorted([*ANSWERS, *GATED], key=len, reverse=True) if q in prompt), None)
        gate = self.server.model.gates.get(known) if body.get("tools") else None
        text = ANSWERS.get(known, "잠시만요." if known else "다 됐어요. CSV 세 개를 저장했어요.")
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        self.event("message_start", message={
            "id": "msg_" + uuid.uuid4().hex, "type": "message", "role": "assistant", "model": body.get("model"),
            "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 36000 + 2900 * len(body["messages"]), "output_tokens": 1}})
        tool = TOOLS.get(known) if gate else None
        if not prompt and body.get("tools"):
            self.server.model.gates[DONE].wait(60)
        if tool:
            gate.wait(60)
            self.block({"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex, "name": "Bash", "input": {}},
                       [{"type": "input_json_delta",
                         "partial_json": json.dumps({"command": tool[0], "description": tool[1]})}])
        else:
            size = 3 if gate else len(text)
            self.block({"type": "text", "text": ""},
                       ({"type": "text_delta", "text": text[i:i + size]} for i in range(0, len(text), size)), gate)
        self.event("message_delta", usage={"output_tokens": 5},
                   delta={"stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None})
        self.event("message_stop")

    def block(self, start, deltas, gate=None):
        self.event("content_block_start", index=0, content_block=start)
        for delta in deltas:
            self.event("content_block_delta", index=0, delta=delta)
            if gate:
                time.sleep(0.06)
        if gate:
            gate.wait(60)
        self.event("content_block_stop", index=0)


class Desk(harness.World):
    """Claude Code를 켜는 임시 홈."""

    def __init__(self, rig):
        self.rig = rig
        (rig.home / ".bashrc").write_text("PS1='$ '\n")
        (rig.home / ".sudo_as_admin_successful").touch()
        super().__init__(COLS, ROWS, conf=TMUX, env={**rig.env, "CCDESK_CLAUDE": ""})
        self.home, self.config = rig.home, rig.config
        self.began = time.monotonic()
        self.pointer = 60.0, 17.0
        self.film = {"cols": COLS, "rows": ROWS, "frames": [], "moves": [], "clicks": [], "enters": [], "beats": [], "stills": {}}

    def no_agents(self):
        """질문 밑에 끼어드는 도우미 안내가 안 나오게, 이 임시 홈에서는 도우미를 끈다."""
        path = self.config / "settings.json"
        settings = json.loads(path.read_text())
        settings["permissions"]["deny"] = ["Agent"]
        path.write_text(json.dumps(settings))

    def past(self):
        """예전 대화를 진짜 Claude Code로 만든다."""
        running = []
        for folder, question, _, age in PAST:
            path = self.folder(folder)
            self.rig.trust(path)
            sid = str(uuid.uuid4())
            running.append((sid, question, age, subprocess.Popen(
                [str(self.home / ".local/bin/claude"), "-p", "--session-id", sid, question], env=self.rig.env,
                cwd=path, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)))
        for sid, question, age, process in running:
            if process.wait(60):
                raise SystemExit("예전 대화를 만들지 못했어요")
            when = time.time() - age
            path = self.transcript(sid)
            stamp = time.strftime('"timestamp":"%Y-%m-%dT%H:%M:%S.000Z"', time.gmtime(when))
            text = re.sub(r'"timestamp":"[^"]+"', stamp, path.read_text("utf-8"))
            edits = [{"type": "user", "isMeta": True, "toolUseResult": {"filePath": file, "structuredPatch": []}}
                     for file in FILES.get(question, [])]
            path.write_text("".join(json.dumps(e) + "\n" for e in edits) + text, "utf-8")
            os.utime(path, (when, when))
        for name in ("convert.py", "merge.py"):
            script = self.home / "data-tools" / name
            script.write_text("#!/bin/sh\necho '매출.csv 재고.csv 반품.csv'\n")
            script.chmod(0o755)

    def aged(self, question, seconds):
        """그 대화의 마지막 말을 seconds초 전에 한 것으로 바꾼다."""
        path = next(p for p in self.config.glob("projects/*/*.jsonl") if question in p.read_text("utf-8"))
        stamp = time.strftime('"timestamp":"%Y-%m-%dT%H:%M:%S.000Z"', time.gmtime(time.time() - seconds))
        path.write_text(re.sub(r'"timestamp":"[^"]+"', stamp, path.read_text("utf-8")), "utf-8")

    # ---- 적기

    def now(self):
        return time.monotonic() - self.began

    def look(self):
        """화면과 커서를 한 번에 읽는다."""
        out = self.outer("capture-pane", "-p", "-e", "-N", "-t", "o", ";", "display-message", "-p", "-t", "o",
                         "#{cursor_x} #{cursor_y} #{cursor_flag}")
        *lines, cursor = out.split("\n")
        return {"t": self.now(), "lines": lines, "cursor": list(map(int, cursor.split()))}

    def record(self):
        def loop():
            last = None
            while not self.done.is_set():
                frame = self.look()
                if last is None or (frame["lines"], frame["cursor"]) != (last["lines"], last["cursor"]):
                    self.film["frames"].append(frame)
                    last = frame
                time.sleep(0.015)
        self.done = threading.Event()
        self.thread = threading.Thread(target=loop)
        self.thread.start()

    def beat(self, name, seconds, *steps, until=None):
        """한 장면. 영상에서는 seconds 길이로 맞춘다. until은 이 장면이 끝나려면 나와야 하는 것이다."""
        start = self.now()
        for step in steps:
            step()
        if until:
            until()
        time.sleep(max(0, start + seconds - self.now()))
        self.film["beats"].append({"name": name, "from": start, "to": self.now(), "seconds": seconds})

    # ---- 손

    def glide(self, target, seconds, dx=0):
        """포인터를 옮긴다. ccdesk에도 진짜 움직임 신호가 간다."""
        x, y = self.find(target) if isinstance(target, str) else target
        x += dx
        (x0, y0), start, cell = self.pointer, self.now(), None
        self.film["moves"].append({"from": start, "to": start + seconds, "a": [x0, y0], "b": [x, y]})
        while True:
            p = min(1, (self.now() - start) / seconds)
            p = p * p * (3 - 2 * p)
            at = round(x0 + (x - x0) * p), round(y0 + (y - y0) * p)
            if at != cell:
                self.move(*at)
                cell = at
            if p == 1:
                break
            time.sleep(0.02)
        self.pointer = x, y

    def press(self):
        self.film["clicks"].append(self.now())
        self.click(tuple(map(round, self.pointer)))

    def enter(self):
        self.film["enters"].append(self.now())
        self.key("Enter")

    def write(self, text):
        for char in text:
            self.type(char)
            time.sleep(0.035)

    # ---- 보기

    def mark(self, title, mark):
        """목록의 title 앞에 표시가 나올 때까지 기다린다."""
        self.wait_for("%s %s" % (mark, title[:6]))

    def main(self, text):
        def shown():
            return any(text in self.inner("capture-pane", "-p", "-t", p["id"])
                       for p in self.panes(role="claude", session_name="work"))
        self.wait_until(shown, "대화 칸에 안 나와요: " + text)

    def ask(self, text):
        self.type(text)
        self.wait_for(text)
        self.key("Enter")

    def open_and_ask(self, title, text, mark):
        self.click(title)
        self.main(ANSWERS[title].split("\n")[0][:8].strip("`"))
        self.ask(text)
        self.mark(title, mark)


def play(w, gates):
    """데모 하나. 시간은 영상에서의 초다."""
    w.ccdesk()
    w.wait_for("다크 모드")
    # 엑셀 대화는 먼저 켜서 일을 시켜 둔다. 나눴다가 합치면 빈 칸만 남고, 엑셀 대화는 뒤에서 돈다.
    w.open_and_ask(EXCEL, RUN, SPINNER)
    w.click("둘로 보기")
    w.wait_for("하나로 보기")
    w.click("하나로 보기")
    w.wait_for("둘로 보기")
    # 마우스가 한 번 움직여야 +와 ×가 가리킨 줄에만 나온다.
    w.move(10, 20)
    w.move(60, 17)
    w.wait_until(lambda: not any(b in l for l in w.list_lines()[2:] for b in "+×"), "+와 ×가 안 사라져요")

    w.record()
    w.beat("오기", 0.9, lambda: w.glide(LOGIN, 0.8, dx=21))
    w.beat("이어 열기", 0.5, w.press, until=lambda: w.main("원인을 찾아서"))
    w.beat("읽기", 0.8)
    w.beat("묻기", 0.9, lambda: w.write(MORE))
    w.beat("일하기", 0.9, w.enter, until=lambda: w.mark(LOGIN, SPINNER))
    w.beat("옮기러 가기", 0.5, lambda: w.glide(DEPLOY, 0.45, dx=24))
    w.beat("옮기기", 0.4, w.press, until=lambda: w.main("스크립트 세 개를"))
    w.beat("뒤에서 돌기", 0.6)
    w.beat("끝남", 0.5, gates[MORE].set, until=lambda: w.mark(LOGIN, "●"))
    w.beat("끝남 보기", 0.7)
    w.beat("답 기다림", 0.3, gates[RUN].set, until=lambda: w.mark(EXCEL, "!"))
    w.beat("답 기다림 보기", 1.7)
    w.beat("나누러 가기", 0.5, lambda: w.glide("둘로 보기", 0.45, dx=11))
    w.beat("나누기", 0.6, w.press, until=lambda: w.wait_for("하나로 보기"))
    w.beat("고르러 가기", 0.5, lambda: w.glide(EXCEL, 0.45, dx=21))
    w.beat("답할 대화 열기", 0.4, w.press, until=lambda: w.main("Do you want"))
    w.beat("확인 창 보기", 1.5)
    w.beat("답하기", 0.7, w.enter, until=lambda: w.mark(EXCEL, SPINNER))
    w.beat("다시 일하기", 0.9)
    w.beat("다 됨", 0.3, gates[DONE].set, until=lambda: w.mark(EXCEL, "○"))
    w.beat("마무리", 1.9)
    w.done.set()
    w.thread.join()


def still(w, gates):
    """설명 그림에 쓸, 표시 네 가지가 모두 보이는 화면."""
    w.resize(*STILL)
    w.click("하나로 보기")
    w.wait_for("둘로 보기")
    w.open_and_ask(COUPON, COUPON + " 하나 더", SPINNER)
    w.open_and_ask(MERGE, MERGE + " 다시", SPINNER)
    w.click(DEPLOY)
    w.main("스크립트 세 개를")
    gates[MERGE + " 다시"].set()
    w.mark(MERGE, "!")
    w.click("둘로 보기")
    w.wait_for("하나로 보기")
    w.click(EXCEL)
    w.main("다 됐어요")
    w.aged(LOGIN, 40 * 60 + 5)
    w.wait_for("끝났어요 40분")

    def pointed():
        """마우스를 올린 화면. 화면이 바뀐 직후에는 올린 표시가 풀리기도 해서 그대로인지 본다."""
        w.glide(MERGE, 0.2, dx=22)
        time.sleep(0.3)
        shot = w.look()
        return any(MERGE[:5] in l and "×" in l for l in shot["lines"]) and shot
    w.film["stills"]["screen"] = {**w.wait_until(pointed, "×가 안 보여요"), "size": STILL, "pointer": w.pointer}


def main():
    if missing():
        raise SystemExit(missing())
    with Rig() as rig:
        gates = rig.model.gates = {q: threading.Event() for q in [*GATED, DONE]}
        rig.model.server.RequestHandlerClass = Model
        harness.PROGRAM = build.build(rig.root / "ccdesk")
        w = Desk(rig)
        try:
            w.no_agents()
            w.past()
            play(w, gates)
            still(w, gates)
        finally:
            if hasattr(w, "done"):
                w.done.set()
            for gate in gates.values():
                gate.set()
            w.close()
    pathlib.Path(sys.argv[2]).write_text(json.dumps(w.film, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
