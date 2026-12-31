import json
import subprocess

from harness import Case

NO_ENV = {"CCDESK_CLAUDE": ""}


class Command(Case):
    def ready(self, bashrc="", settings=None, **options):
        """대화 하나가 있는 ccdesk를 켠다. {fake}는 가짜 Claude의 경로가 된다."""
        w = self.world(**options)
        self.cwd = w.folder("shop api")
        self.sid = w.conversation(self.cwd, "로그인 고치기")
        with open(w.home / ".bashrc", "a", encoding="utf-8") as f:
            f.write(bashrc.replace("{fake}", str(w.fake)) + "\n")
        if settings is not None:
            w.settings.parent.mkdir(parents=True)
            w.settings.write_text(json.dumps({"command": settings.replace("{fake}", str(w.fake))}), "utf-8")
        w.ccdesk()
        return w

    def open(self, w):
        w.click("로그인 고치기")
        w.wait_until(w.launches, "가짜 Claude가 안 켜졌어요")
        return w.launches()[0]["args"]

    def test_설정이_없으면_claude로_켠다(self):
        w = self.ready("alias claude='{fake} --settings \"내 설정.json\"'", env=NO_ENV)
        self.assertEqual(self.open(w), ["--settings", "내 설정.json", "--resume", self.sid])

    def test_설정_파일의_함수로_켜고_폴더도_지킨다(self):
        w = self.ready("my_claude() { {fake} \"$@\"; }\ncd /", "my_claude --name 'a  b'", env=NO_ENV)
        self.assertEqual(self.open(w), ["--name", "a  b", "--resume", self.sid])
        self.assertEqual(w.launches()[0]["cwd"], self.cwd)

    def test_환경_변수가_설정_파일보다_먼저다(self):
        w = self.ready(settings="{fake} --from-file")
        self.assertEqual(self.open(w), ["--resume", self.sid])

    def test_명령이_없으면_바꾸는_방법을_알려준다(self):
        w = self.ready(settings="no-such-claude", env=NO_ENV)
        w.click("로그인 고치기")
        w.wait_for("no-such-claude 명령을 찾지 못했어요")
        w.wait_for("ccdesk set 명령")
        self.set(w, str(w.fake))
        w.click("로그인 고치기")
        w.wait_for("가짜 Claude --resume")

    def set(self, w, *words):
        return subprocess.run(w.command("set", *words), shell=True, env=w.env, capture_output=True, encoding="utf-8")

    def test_명령을_바꾸면_켜져_있던_목록에서도_바로_쓴다(self):
        w = self.ready("alias my-claude='{fake} --from-alias'", settings="no-such-claude", env=NO_ENV)
        w.settings.write_text(json.dumps({"command": "no-such-claude", "width": 40}), "utf-8")
        self.assertIn("my-claude --name 'a b'", self.set(w, "my-claude", "--name", "a b").stdout)
        self.assertEqual(json.loads(w.settings.read_text("utf-8"))["width"], 40)
        self.assertIn("켜는 명령: my-claude", self.set(w).stdout)
        self.assertEqual(self.open(w), ["--from-alias", "--name", "a b", "--resume", self.sid])

    def test_깨진_설정_파일은_명령을_바꿔도_그대로_둔다(self):
        w = self.ready(env=NO_ENV)
        w.settings.parent.mkdir(parents=True, exist_ok=True)
        w.settings.write_text('{"command": "claude",}', "utf-8")
        result = self.set(w, "my-claude")
        self.assertEqual((result.returncode, w.settings.read_text("utf-8")), (1, '{"command": "claude",}'))
        self.assertIn("설정 파일을 읽지 못했어요", result.stderr)

    def test_환경_변수의_명령이_없으면_환경_변수를_알려준다(self):
        w = self.ready(env={"CCDESK_CLAUDE": "no-such-claude"})
        w.click("로그인 고치기")
        w.wait_for("no-such-claude 명령을 찾지 못했어요")
        w.wait_for("CCDESK_CLAUDE")


class End(Case):
    def opened(self):
        w = self.world()
        cwd = w.folder("a")
        w.conversation(cwd, "질문 하나", age=1)
        w.conversation(cwd, "질문 둘", age=2)
        w.ccdesk()
        w.click("질문 하나")
        w.wait_for("가짜 Claude --resume")
        return w

    def test_정상_종료하면_안내가_나온다(self):
        w = self.opened()
        w.type("/exit")
        w.key("Enter")
        w.wait_for("Claude Code가 끝났어요")
        w.wait_gone("가짜 Claude")
        w.click("질문 하나")
        w.wait_for("가짜 Claude --resume")

    def test_오류로_끝나면_내용이_남는다(self):
        w = self.opened()
        w.type("/crash")
        w.key("Enter")
        w.wait_for("오류로 끝났어요")
        w.wait_for("가짜 오류: 연결하지 못했어요")
        w.wait_for("가짜 Claude --resume")
        w.type("x")
        w.key("Enter")
        w.click("질문 둘")
        w.wait_gone("가짜 오류")
        w.wait_for("가짜 Claude --resume")
        self.assertEqual(len(w.panes(role="claude")), 1)

    def test_안_보는_사이_오류로_끝나도_누르면_이유가_보인다(self):
        w = self.opened()
        pane = w.panes(role="claude")[0]["id"]
        w.click("질문 둘")
        w.wait_until(lambda: len(w.launches()) == 2, "둘째가 안 켜졌어요")
        w.inner("send-keys", "-t", pane, "/crash", "Enter")
        w.wait_until(lambda: "오류로 끝났어요" in w.inner("capture-pane", "-p", "-t", pane), "안내가 없어요")
        w.click("질문 하나")
        w.wait_for("가짜 오류: 연결하지 못했어요")
        w.wait_until(lambda: w.panes(id=pane)[0]["role"] == "empty", "아직 켜진 대화로 보여요")
        w.click("질문 하나")
        w.wait_until(lambda: len(w.launches()) == 3, "다시 안 켜졌어요")

    def test_화면_모드를_켠_채_죽어도_내용과_안내가_모두_보인다(self):
        broken = r"printf '\033[?1003h\033[?25l첫 줄\n입력칸\n맨 아랫줄\033[2;1H'; exit 9"
        w = self.world(env={"CCDESK_CLAUDE": 'sh -c "%s"' % broken})
        w.conversation(w.folder("a"), "질문 하나")
        w.ccdesk()
        w.click("질문 하나")
        w.wait_for("오류로 끝났어요")
        for text in ("첫 줄", "입력칸", "맨 아랫줄"):
            w.wait_for(text)
        pane = w.panes(role="empty")[0]["id"]
        self.assertEqual(w.inner("display-message", "-p", "-t", pane, "#{mouse_any_flag}"), "0")
