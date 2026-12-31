"""진짜 Claude Code를 ccdesk로 켜고 조작한다. 모델만 가짜라서 로그인과 사용량이 필요 없다."""
import json
import os
import re
import shutil
import subprocess
import time
import unittest

import build
from harness import SPINNER, Case, World
from rig import Rig, missing

PROMPT = r"❯\s"


class RealWorld(World):
    """진짜 Claude Code를 켜는 임시 홈."""

    def __init__(self, rig, **options):
        self.rig = rig
        (rig.home / ".bashrc").write_text("PS1='$ '\n")
        (rig.home / ".sudo_as_admin_successful").touch()  # sudo 안내를 끈다
        super().__init__(env={**rig.env, "CCDESK_CLAUDE": ""}, **options)
        self.home, self.config = rig.home, rig.config

    def user_state(self):
        # 뒤로 보낸 대화를 다시 열 때 Claude Code가 스스로 더하는 줄이다. ccdesk가 바꾼 것이 아니다.
        return {k: [l for l in lines if not re.fullmatch(r"terminal-features\S* \*:RGB", l)]
                for k, lines in super().user_state().items()}

    def folder(self, name):
        path = super().folder(name)
        self.rig.trust(path)
        return path

    def main(self):
        """입력이 가 있는 대화 칸의 글자."""
        return "\n".join(self.inner("capture-pane", "-p", "-t", p["id"]) for p in self.panes(active=1)
                         if p["ccdesk"] and p["role"] in ("claude", "guest"))

    def wait_main(self, pattern):
        return self.wait_until(lambda: re.search(pattern, self.main()), "대화 칸에 안 나와요: " + pattern)

    def say(self, text):
        self.type(text)
        self.wait_main(re.escape(text))
        self.key("Enter")

    def ask(self, text):
        """물어보고 답이 기록될 때까지 기다린다."""
        count = self.answers()
        self.say(text)
        self.wait_until(lambda: self.answers() > count, "답이 없어요: " + text)

    def answers(self):
        return sum(p.read_text("utf-8").count('"fake answer"') for p in self.config.glob("projects/*/*.jsonl"))

    def answer(self, *keys):
        """처음 쓰는 폴더라서 나온 질문에 답한다. 막 뜬 질문은 키를 0.2초쯤 무시한다."""
        self.wait_main("Trust this folder")
        time.sleep(0.5)
        self.key(*keys)

    def open_folder(self, folder):
        """경로를 직접 적어 새 세션을 연다."""
        self.click("+ 새 세션")
        self.wait_for("어느 폴더에서 열까요")
        self.type(folder)
        self.key("Enter")
        self.wait_gone("어느 폴더에서 열까요")

    def new_session(self, folder):
        self.open_folder(folder)
        self.wait_main(PROMPT)


@unittest.skipIf(missing(), missing())
class Ccdesk(Case):
    def ready(self, **options):
        rig = Rig()
        self.addCleanup(rig.close)
        w = RealWorld(rig, **options)
        self.addCleanup(w.close)
        self.addCleanup(lambda: self.assertEqual(w.user_state(), w.user_state_before,
                                                 "사용자의 tmux 설정이 바뀌었어요"))
        w.shop = w.folder("shop-api")
        return w

    def test_새_세션에서_묻고_확인하고_중단하고_뒤에서_끝난다(self):
        w = self.ready()
        w.ccdesk()
        w.new_session(w.shop)
        w.wait_mark("새 세션", "")  # 말을 걸기 전에는 표시가 없다.
        w.ask("로그인 고치기")
        w.wait_mark("로그인 고치기", "○")

        w.say("SLOW one")
        w.wait_mark("로그인 고치기", SPINNER)
        w.wait_main("slow slow")
        w.key("Escape")
        w.wait_mark("로그인 고치기", "○")

        w.say("RUNTOOL one")
        w.wait_mark("로그인 고치기", "!")
        w.wait_main("Do you want")
        w.key("Escape")
        w.wait_mark("로그인 고치기", "○")

        w.say("SLOW two")
        w.wait_mark("로그인 고치기", SPINNER)
        w.new_session(w.shop)
        w.wait_mark("새 세션", "")
        w.wait_mark("로그인 고치기", SPINNER)
        w.rig.model.finish.set()
        w.wait_mark("로그인 고치기", "●")
        w.click("로그인 고치기")
        w.wait_main("SLOW two")
        w.wait_mark("로그인 고치기", "○")
        self.assertEqual(w.rig.model.blocked, [])

    def test_다른_창에서_작업_중인_대화를_가져왔다가_돌려보낸다(self):
        w = self.ready()
        w.inner("split-window", "-h", "-t", "work:0", "-c", w.shop)
        mine = w.panes()[1]
        text = lambda: w.inner("capture-pane", "-p", "-t", mine["id"])
        w.type("claude")
        w.key("Enter")
        w.wait_until(lambda: re.search(PROMPT, text()), "입력 칸이 없어요")
        w.type("로그인 고치기")
        w.wait_until(lambda: "로그인 고치기" in text(), "안 쳐졌어요")
        w.key("Enter")
        w.wait_until(lambda: w.answers(), "답이 없어요")
        w.type("SLOW one")
        w.wait_until(lambda: "SLOW one" in text(), "안 쳐졌어요")
        w.key("Enter")
        w.wait_until(lambda: "slow slow" in text(), "작업을 시작하지 않았어요")
        w.inner("select-pane", "-t", "work:0.0")
        w.ccdesk()
        w.wait_mark("로그인 고치기", SPINNER)
        w.click("로그인 고치기")
        w.wait_main("slow slow")
        w.wait_mark("로그인 고치기", SPINNER)
        self.assertEqual([p["id"] for p in w.slots()], [mine["id"]])
        w.new_session(w.shop)
        w.wait_until(lambda: w.panes(id=mine["id"])[0]["window_id"] == mine["window_id"], "안 돌아갔어요")
        w.wait_mark("로그인 고치기", SPINNER)
        w.rig.model.finish.set()
        w.wait_mark("로그인 고치기", "●")
        w.click("로그인 고치기")
        w.wait_main("slow slow")
        w.ask("둘째 질문")
        w.wait_mark("로그인 고치기", "○")
        self.assertEqual(w.rig.model.blocked, [])

    def test_이름을_바꾸고_clear하고_옛_대화를_이어_연다(self):
        w = self.ready()
        w.ccdesk()
        w.new_session(w.shop)
        w.ask("첫 질문")
        w.wait_mark("첫 질문", "○")
        w.say("/rename 배포 정리")
        w.wait_mark("배포 정리", "○")
        w.wait_until(lambda: "배포 정리" in w.screen().splitlines()[0], "제목 줄이 안 바뀌었어요")

        w.say("/clear")
        w.wait_until(lambda: sum("배포 정리" in l for l in w.list_lines()) == 2, "새 대화가 안 나와요")
        w.wait_until(lambda: "첫 질문" not in w.main(), "화면이 안 비워졌어요")
        w.ask("둘째 질문")
        w.wait_for("작업 중")
        asked = len(w.rig.model.requests)
        # 이름은 새 대화로도 따라간다. 꺼진 쪽이 옛 대화다.
        old = next(y for y, l in enumerate(w.list_lines()) if "배포 정리" in l and "○" not in l)  # 켜진 쪽은 작업 중에 있다.
        w.click((6, old))
        w.wait_main("첫 질문")
        self.assertNotIn("둘째 질문", w.main())
        self.assertEqual(len(w.panes(role="claude")), 2)
        self.assertEqual(len(w.rig.model.requests), asked)  # 이어 열기만 해서는 모델을 부르지 않는다.

    def test_worktree에서_시작한_대화도_원래_폴더에_나오고_지워진_뒤에도_열린다(self):
        w = self.ready()
        for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "a"]):
            subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@a", *args], cwd=w.shop, check=True)
        w.ccdesk()
        w.new_session(w.shop)
        w.ask("첫 질문")
        w.ask("WORKTREE")
        w.wait_until(lambda: w.row("첫 질문") and "쉬는 중 · shop-api ⎇ pay-fix" in w.screen(), "worktree 이름이 없어요")
        w.say("/clear")
        w.wait_until(lambda: "첫 질문" not in w.main(), "화면이 안 비워졌어요")
        w.ask("둘째 질문")
        w.wait_until(lambda: w.row("둘째 질문") and "쉬는 중 · shop-api ⎇ pay-fix" in w.screen(), "worktree 이름이 없어요")
        self.assertEqual(w.list_items().count("pay-fix"), 0)
        w.wait_mark("둘째 질문", "○")
        w.click("첫 질문")  # worktree가 살아 있을 때
        w.wait_main("첫 질문")
        w.press_close("첫 질문")
        w.wait_for("대화를 껐어요")
        w.press_close("둘째 질문")
        w.wait_until(lambda: "×" not in w.row("둘째 질문"), "안 꺼졌어요")
        tree = w.shop + "/.claude/worktrees/pay-fix"
        shutil.rmtree(tree)
        for title in ("둘째 질문", "첫 질문"):
            w.click(title)
            w.wait_main(title)
            w.wait_main(PROMPT)
        self.assertEqual([i for i in w.list_items() if i in ("shop-api", "pay-fix")], ["shop-api"])

    def test_진짜_기록으로_요약이_나온다(self):
        w = self.ready()
        path = w.config / "settings.json"
        settings = json.loads(path.read_text())
        settings["permissions"]["allow"] = ["Write"]
        settings.setdefault("env", {})["CLAUDE_CODE_ENABLE_TODO_TOOLS"] = "1"
        path.write_text(json.dumps(settings))
        folder = w.shop
        w.ccdesk()
        w.new_session(folder)
        for name, given in (("Write", {"file_path": folder + "/a.py", "content": "x"}),
                            ("TaskCreate", {"subject": "시험", "description": "d", "activeForm": "시험 중"}),
                            ("TaskUpdate", {"taskId": "1", "status": "in_progress"})):
            count = w.answers()
            w.type("CALL %s %s" % (name, json.dumps(given, ensure_ascii=False)))
            time.sleep(0.5)  # 길어서 줄이 나뉘므로 화면에서 찾지 않는다.
            w.key("Enter")
            w.wait_until(lambda: w.answers() > count, "답이 없어요: " + name)
        w.ask("마지막 부탁")
        want = ["마지막으로 시킨 일", "마지막 부탁", "할 일 0/1", "시험 중", "바뀐 파일 1", "a.py", "대화 길이 15 토큰"]
        w.wait_until(lambda: w.summary() == want, lambda: "요약이 달라요: %s" % w.summary())

    def test_exit로_끝내고_다시_열고_단추로_끈다(self):
        w = self.ready()
        w.ccdesk()
        w.new_session(w.shop)
        w.ask("로그인 고치기")
        w.say("/exit")
        w.wait_for("Claude Code가 끝났어요")
        w.wait_mark("로그인 고치기", "")
        w.click("로그인 고치기")
        w.wait_main("로그인 고치기")
        w.wait_mark("로그인 고치기", "")  # 이어 열기만 해서는 작업 중이 아니다.
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        w.wait_mark("로그인 고치기", "")
        self.assertEqual(list(w.config.glob("sessions/*.json")), [])

    def test_작업_중에_끄려면_한_번_더_누른다(self):
        w = self.ready()
        w.ccdesk()
        w.new_session(w.shop)
        w.ask("로그인 고치기")
        w.say("SLOW")
        w.wait_mark("로그인 고치기", SPINNER)
        w.press_close("로그인 고치기")
        w.wait_for("작업 중이에요")
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        self.assertEqual(list(w.config.glob("sessions/*.json")), [])
        w.click("로그인 고치기")
        w.wait_main("SLOW")
        w.wait_mark("로그인 고치기", "")

    def test_Ctrl_Z를_눌러도_멈추지_않는다(self):
        w = self.ready()
        w.ccdesk()
        w.new_session(w.shop)
        w.ask("첫 질문")
        for text in ("둘째 질문", "셋째 질문"):
            w.key("C-z")
            time.sleep(0.3)  # Claude Code는 Ctrl+Z와 한꺼번에 읽은 글자를 버린다. 손으로 칠 때만큼 사이를 둔다.
            w.ask(text)
        w.say("/exit")
        w.wait_for("Claude Code가 끝났어요")

    def test_왼쪽_화살표로_뒤로_보낸_대화도_따라간다(self):
        """빈 입력 칸에서 ←를 누르면 Claude Code가 대화를 새 번호로 바꿔 다른 프로세스로 옮긴다."""
        w = self.ready()
        w.ccdesk()
        w.new_session(w.shop)
        w.ask("로그인 고치기")
        w.key("Left")
        w.wait_main("moved to the background")
        # 새 번호의 기록이 아직 없어도 제목은 이어진다. 옛 번호의 대화는 꺼진 채로 남는다.
        w.wait_until(lambda: [l.count("×") for l in w.list_lines() if "로그인 고치기" in l] in ([1, 0], [0, 1]),
                     "옮긴 대화와 옛 대화가 한 줄씩 나와야 해요")
        w.key("Escape")
        w.wait_gone("moved to the background")
        w.ask("둘째 질문")
        w.say("/rename 옮긴 대화")
        w.wait_mark("옮긴 대화", "○")
        w.say("SLOW")
        w.wait_mark("옮긴 대화", SPINNER)
        self.assertEqual(sum("×" in l for l in w.list_lines()), 1)
        w.press_close("옮긴 대화")
        w.wait_for("작업 중이에요")
        w.press_close("옮긴 대화")
        w.wait_for("대화를 껐어요")
        w.wait_mark("옮긴 대화", "")
        w.click("옮긴 대화")
        w.wait_main("둘째 질문")
        w.wait_mark("옮긴 대화", "")

    def test_처음_쓰는_폴더의_확인_질문에_답하고_쓴다(self):
        w = self.ready()
        path = w.home / "처음 폴더"
        path.mkdir()
        w.ccdesk()
        w.open_folder(str(path))
        w.answer("Enter")
        w.wait_for("오류로 끝났어요")
        w.wait_for("isn't trusted")  # Claude Code가 적은 이유도 남아 있다.

        w.open_folder(str(path))
        w.answer("Down", "Enter")
        w.wait_main("manual mode")
        w.ask("로그인 고치기")
        w.wait_mark("로그인 고치기", "○")

    def test_파일_하나만_빈_폴더에_두고_쓴다(self):
        w = self.ready()
        place = w.home / "빈 폴더"
        place.mkdir()
        build.build(place / "ccdesk")
        w.type("cd '%s'" % place)
        w.key("Enter")
        w.command = lambda: "./ccdesk"
        w.ccdesk()
        w.new_session(w.shop)
        w.ask("로그인 고치기")
        w.click("둘로 보기")
        w.wait_for("하나로 보기")
        w.new_session(w.shop)
        w.wait_until(lambda: len(w.panes(role="claude", window_name="ccdesk")) == 2, "둘로 안 보여요")
        self.assertEqual(os.listdir(place), ["ccdesk"])


if __name__ == "__main__":
    unittest.main()
