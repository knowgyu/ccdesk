"""목록이 꺼지거나 멈추기 쉬운 상황."""
import os
import shutil
import sys
import time
import zipapp

from harness import HERE, SPINNER, Case, gone

SOURCE = HERE.parent / "src"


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

    def places(self, w):
        """ccdesk 창의 칸마다 (역할, 왼쪽, 위, 폭)."""
        window = next((p["window_id"] for p in w.panes() if p["ccdesk"]), "")
        return [(p["role"], p["left"], p["top"], p["width"]) for p in w.panes(window_id=window)]

    def test_tmux_단축키로_배치를_흐트러뜨려도_제자리로_돌아온다(self):
        for two, cols in ((False, 150), (True, 130)):
            w = self.open("로그인 고치기", "배포 정리", cols=cols)
            w.start("로그인 고치기")
            if two:
                w.click("둘로 보기")
                w.wait_for("하나로 보기")
                w.start("배포 정리")
            time.sleep(1.2)
            before = self.places(w)
            for key in ("Space", "Space", "M-2", "M-3", "M-4", "{", "C-o", "!"):
                w.key("C-b", *(["Left"] if key == "!" else []))  # 목록을 골라서 떼어 낸다.
                if key == "!":
                    while not w.panes(role="list", active=1):
                        w.key("C-b", "Left")
                        time.sleep(0.2)
                    w.key("C-b")
                w.key(key)
                time.sleep(0.2)
                w.wait_until(lambda: self.places(w) == before, lambda: "%s 뒤에 안 돌아왔어요: %s" % (key, self.places(w)))
            self.assertEqual(len(w.panes(role="list")), 1)
            self.assertFalse(w.settings.exists(), "끌지 않았는데 폭을 저장했어요")
            w.click("둘로 보기" if not two else "하나로 보기")
            w.wait_for("하나로 보기" if not two else "둘로 보기")

    def test_지난_글자가_빈_칸에_다시_나오지_않는다(self):
        w = self.open(rows=20)
        w.start("로그인 고치기")
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        w.resize(120, 45)
        time.sleep(1)
        self.assertNotIn("가짜 Claude", w.screen())

    def test_ccdesk_창이_없어져도_떼어_낸_목록이_꺼지지_않는다(self):
        w = self.open()
        me = w.panes(role="list")[0]
        w.inner("break-pane", "-s", me["id"], ";", "kill-window", "-t", me["window_id"])
        w.wait_until(lambda: w.find("◂")[0] > 100, "넓어진 폭으로 다시 안 그렸어요")
        pid = me["pid"]
        for button in ("로그인 고치기", "둘로 보기"):
            w.click(button)
            w.wait_for("ccdesk 창이 없어요")
            w.click((5, 20))  # 빈 곳을 누르면 안내가 지워진다.
            w.wait_gone("ccdesk 창이 없어요")
        self.assertEqual(w.launches(), [])
        self.assertEqual([p["pid"] for p in w.panes(role="list")], [pid])


class Program(Case):
    """받은 파일을 바꾸거나, 그 안에 문제가 있을 때."""

    def copy(self, w, old="", new="", name="model.py"):
        """이 World에서만 쓰는 ccdesk. old를 new로 바꿔서 일부러 고장 낸다."""
        place = w.dir / "copy"
        shutil.copytree(SOURCE, place, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
        path = place / "ccdesk" / name
        text = path.read_text("utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), "utf-8")
        zipapp.create_archive(place, w.dir / "program")
        w.command = lambda *args: "%s %s" % (sys.executable, w.dir / "program")

    def test_새_파일로_바꾸고_다시_치면_목록만_바뀌고_대화는_계속_돈다(self):
        w = self.world()
        self.copy(w)
        cwd = w.folder("shop-api")
        login, deploy = w.conversation(cwd, "로그인"), w.conversation(cwd, "배포", age=60)
        w.ccdesk()
        pids = [w.start(title)["pid"] for title in ("로그인", "배포")]
        w.set_status(deploy, "busy")
        w.wait_mark("배포", SPINNER)
        w.set_status(login, "busy")
        w.wait_mark("로그인", SPINNER)
        w.set_status(login, "idle")
        w.wait_mark("로그인", "●")
        before = w.panes(role="list")[0]
        self.copy(w, "둘로 보기", "새 버전")
        w.key("C-b", "0")
        w.ccdesk()
        w.wait_for("새 버전")
        w.wait_mark("로그인", "●")
        w.wait_mark("배포", SPINNER)
        after = w.panes(role="list")[0]
        self.assertNotEqual(after["pid"], before["pid"])
        self.assertEqual((after["id"], after["width"]), (before["id"], before["width"]))
        self.assertFalse(any(map(gone, pids)))
        self.assertEqual(len(w.launches()), 2)
        w.key("C-b", "0")
        w.ccdesk()
        self.assertEqual(w.panes(role="list")[0]["pid"], after["pid"], "바뀐 것이 없는데 다시 켰어요")

    def test_켜지는_사이에_Ctrl_S를_눌러도_목록이_나온다(self):
        w = self.world()
        self.copy(w, "import sys\n", "import sys, time\ntime.sleep(0.6)\n", "../__main__.py")
        w.conversation(w.folder("shop-api"), "로그인")
        w.ccdesk()
        w.inner("send-keys", "-t", w.panes(role="list")[0]["id"], "C-s")
        w.wait_for("shop-api")

    def test_설정_파일에서_접기를_바꾸면_목록도_따라간다(self):
        w = self.world()
        w.conversation(w.folder("shop-api"), "로그인")
        w.ccdesk()
        w.wait_for("shop-api")
        w.save(folded=True)
        w.wait_for("▸")
        w.wait_gone("shop-api")
        w.save()
        w.wait_for("shop-api")

    def test_느린_서버에서_빠르게_두_번_눌러도_작업_중인_대화가_안_꺼진다(self):
        w = self.world()
        self.copy(w, "                chosen = next(", "                time.sleep(0.9)\n                chosen = next(", "app.py")
        sid = w.conversation(w.folder("shop-api"), "로그인")
        w.ccdesk()
        pid = w.start("로그인")["pid"]
        w.set_status(sid, "busy")
        w.wait_mark("로그인", SPINNER)
        at = w.find("×")[0], w.list_lines().index(w.row("로그인"))
        w.click(at)
        w.click(at)
        w.wait_for("한 번 더")
        time.sleep(2.5)
        self.assertFalse(gone(pid))

    def test_예상_못_한_오류가_나도_목록이_꺼지지_않고_기록이_남는다(self):
        w = self.world()
        self.copy(w, "def toggle_summary(app):", "def toggle_summary(app):\n    raise KeyError('대화 ' + '내용')")
        w.conversation(w.folder("shop-api"), "로그인")
        w.ccdesk()
        w.start("로그인")
        w.click("── 요약")
        w.wait_for("문제가 생겨서")
        log = w.settings.parent / "error.log"
        self.assertIn("KeyError", log.read_text("utf-8"))
        self.assertIn("toggle_summary", log.read_text("utf-8"))
        self.assertNotIn("대화 내용", log.read_text("utf-8"))
        log.unlink()
        w.click("둘로 보기")
        w.wait_for("하나로 보기")
        w.wait_gone("문제가 생겨서")


def cpu(pid):
    with open("/proc/%s/stat" % pid) as f:
        stat = f.read().rsplit(")", 1)[1].split()
    return (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK")
