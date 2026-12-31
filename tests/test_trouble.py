"""목록이 꺼지거나 멈추기 쉬운 상황."""
import os
import time

from harness import Case


class Trouble(Case):
    def open(self, *titles, **options):
        w = self.world(**options)
        for i, title in enumerate(titles or ["로그인 고치기"]):
            w.conversation(w.folder("shop-api"), title, age=60 * (i + 1))
        w.ccdesk()
        w.wait_for("shop-api")
        return w

    def alive(self, w, pid):
        """목록이 처음 그 프로세스 그대로이고 눌러도 반응한다."""
        w.click("shop-api")
        w.wait_for("shop-api +▸")
        w.click("shop-api")
        w.wait_gone("▸")
        self.assertEqual([p["pid"] for p in w.panes(role="list")], [pid])

    def test_제어_키를_눌러도_목록이_꺼지거나_멈추지_않는다(self):
        w = self.open()
        pid = w.panes(role="list")[0]["pid"]
        for key in ("C-c", "C-s", "C-q", "C-z", "C-\\"):
            with self.subTest(key):
                w.click((5, 20))
                w.key(key)
                self.alive(w, pid)

    def test_Ctrl_C로_폴더_화면과_메뉴를_취소한다(self):
        w = self.open()
        w.click("+ 새 세션")
        w.wait_for("어느 폴더에서")
        w.type("~/shop")
        w.key("C-c")
        w.wait_gone("어느 폴더에서")
        w.click("로그인 고치기", button=2)
        w.wait_for("왼쪽에 열기")
        w.key("C-c")
        w.wait_gone("왼쪽에 열기")
        w.wait_for("로그인 고치기")
        self.assertEqual(w.launches(), [])

    def test_아주_긴_첫_질문도_열린다(self):
        w = self.open("긴 질문 " + "x" * 200000, "다른 대화")
        w.start("긴 질문")
        w.wait_until(lambda: "긴 질문 xxx" in w.screen().splitlines()[0], "제목 줄이 안 바뀌었어요")
        w.start("다른 대화")
        self.assertEqual(len(w.panes(role="list")), 1)

    def test_저장하지_못해도_경계선을_끈_뒤에_멈추지_않는다(self):
        w = self.world()
        w.conversation(w.folder("shop-api"), "로그인 고치기")
        w.settings.parent.mkdir(parents=True)
        w.settings.parent.chmod(0o555)
        self.addCleanup(w.settings.parent.chmod, 0o755)
        w.ccdesk()
        w.wait_for("로그인 고치기")
        w.drag((34, 10), (44, 10))
        w.wait_for("설정을 저장하지 못했어요")
        pid = w.panes(role="list")[0]["pid"]
        before = cpu(pid)
        time.sleep(1.5)
        self.assertLess(cpu(pid) - before, 0.5)
        w.start("로그인 고치기")
        self.assertEqual(w.panes(role="list")[0]["width"], "44")  # 저장은 못 해도 이번에는 바꾼 대로 쓴다.

    def test_끝난_칸을_남기는_설정에서도_끝난_대화를_다시_연다(self):
        w = self.open("로그인 고치기", "배포 정리", conf="set -g remain-on-exit on\n")
        w.start("로그인 고치기")
        w.wait_mark("로그인 고치기", "○")
        pane = w.panes(role="claude")[0]["id"]
        w.start("배포 정리")
        w.wait_until(lambda: w.panes(id=pane)[0]["session_name"] == "ccdesk-bg", "뒤로 안 갔어요")
        w.inner("send-keys", "-t", pane, "/exit", "Enter")
        w.wait_until(lambda: not w.panes(id=pane), "끝난 칸이 남아 있어요")
        w.start("로그인 고치기")

    def test_tmux_환경에_COLUMNS가_있어도_목록이_나온다(self):
        w = self.open(conf="set-environment -g COLUMNS 200\nset-environment -g LINES 50\n")
        w.start("로그인 고치기")

    def test_목록_칸을_다른_창으로_떼어내도_꺼지지_않는다(self):
        w = self.open()
        pid = w.panes(role="list")[0]["pid"]
        w.click((5, 20))
        w.key("C-b", "!")
        w.wait_until(lambda: w.panes(role="list")[0]["width"] == "120", "안 떼어졌어요")
        w.wait_until(lambda: w.find("◂")[0] > 100, "넓어진 폭으로 다시 안 그렸어요")  # 그 전에 누르면 옛 자리다.
        for button in ("+ 새 세션", "돌아가기", "둘로 보기", "◂", "▸"):
            w.click(button)
        self.alive(w, pid)
        # 남은 빈 칸까지 닫으면 대화를 열 자리가 없다.
        for pane in w.panes(role="empty"):
            w.inner("kill-pane", "-t", pane["id"])
        for button in ("로그인 고치기", "둘로 보기"):
            w.click(button)
            w.wait_for("ccdesk 창이 없어요")
            w.click((5, 20))  # 빈 곳을 누르면 안내가 지워진다.
            w.wait_gone("ccdesk 창이 없어요")
        self.assertEqual(w.launches(), [])
        self.assertEqual([p["pid"] for p in w.panes(role="list")], [pid])


def cpu(pid):
    with open("/proc/%s/stat" % pid) as f:
        stat = f.read().rsplit(")", 1)[1].split()
    return (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK")
