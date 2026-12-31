import json
import time

from harness import Case

FOLDED = 3


class Width(Case):
    def open(self, **size):
        w = self.world(**size)
        self.sid = w.conversation(w.folder("shop-api"), "로그인 고치기")
        w.ccdesk()
        w.wait_for("로그인 고치기")
        return w

    def width(self, w):
        return int(w.panes(role="list")[0]["width"])

    def wait_width(self, w, n):
        w.wait_until(lambda: self.width(w) == n, lambda: "목록 폭이 %d이 아니에요: %s" % (n, self.sizes(w)))

    def sizes(self, w):
        return [(p["role"], p["width"], p["window_width"]) for p in w.panes()]

    def wait_saved(self, w, name, value):
        w.wait_until(lambda: w.settings.exists() and json.loads(w.settings.read_text()).get(name) == value,
                     "저장되지 않았어요: %s=%s" % (name, value))

    def stays(self, w, n):
        """목록이 두 번 더 읽는 동안에도 폭이 그대로다."""
        self.wait_width(w, n)
        for i in range(2):
            title = "새 대화 %d" % i
            w.conversation(w.folder("shop-api"), title)
            w.wait_until(lambda: any(title in l for l in w.list_lines()) or n <= FOLDED, "목록이 멈췄어요")
        self.assertEqual(self.width(w), n)

    def test_경계선을_끌면_폭이_바뀌고_다시_켜도_그_폭이다(self):
        w = self.open()
        w.drag((34, 10), (50, 10))
        self.wait_width(w, 50)
        self.wait_saved(w, "width", 50)
        w.reopen()
        self.wait_width(w, 50)
        w.wait_for("로그인 고치기")

    def test_창_크기를_바꿔도_정한_폭이_유지된다(self):
        w = self.open()
        w.drag((34, 10), (44, 10))
        self.wait_saved(w, "width", 44)
        for cols in (200, 90, 160):
            w.resize(cols, 30)
            w.wait_until(lambda: w.panes(role="list")[0]["window_width"] == str(cols), "창 크기가 안 바뀌었어요")
            self.stays(w, 44)
        w.reopen()
        self.wait_width(w, 44)

    def test_빠르게_늘렸다_줄여도_끈_것으로_보지_않는다(self):
        w = self.open()
        for i in range(8):
            for cols in (20, 40):
                w.resize(cols, 30)
                time.sleep(0.02 * i)  # 목록이 읽는 때와 어긋나게 여러 간격으로 해 본다
                w.resize(120, 30)
                time.sleep(0.05)
        self.stays(w, 34)
        self.assertFalse(w.settings.exists(), "끌지 않았는데 폭을 저장했어요")

    def test_좁은_창에서는_본문을_남기고_넓히면_돌아온다(self):
        w = self.open()
        w.resize(60, 30)
        w.wait_until(lambda: self.body(w) >= 38 and self.width(w) >= 16, "좁은 창에서 폭이 안 맞아요")
        w.resize(120, 30)
        self.stays(w, 34)

    def body(self, w):
        window = w.panes(role="list")[0]["window_id"]
        return min(int(p["width"]) for p in w.panes(window_id=window) if p["role"] != "list")

    def test_너무_넓게_끌어도_본문이_남고_너무_좁게_끌어도_목록이_남는다(self):
        w = self.open()
        w.drag((34, 10), (110, 10))
        self.wait_width(w, 79)
        self.wait_saved(w, "width", 110)
        w.drag((79, 10), (4, 10))
        self.wait_width(w, 16)
        w.wait_for("◂")

    def test_칸을_크게_봤다_돌아와도_폭이_그대로다(self):
        w = self.open()
        w.key("C-b", "z")
        w.wait_until(lambda: self.width(w) == 120, "칸이 안 커졌어요")
        w.conversation(w.folder("shop-api"), "그사이 대화")
        w.wait_for("그사이 대화")
        self.assertEqual(self.width(w), 120)
        w.key("C-b", "z")
        self.stays(w, 34)

    def test_본문_칸이_닫혀도_폭이_그대로다(self):
        w = self.open()
        w.inner("kill-pane", "-t", w.panes(role="empty")[0]["id"])
        w.wait_until(lambda: w.panes(role="empty"), "본문 칸이 안 생겼어요")
        self.stays(w, 34)

    def test_접고_펴도_대화가_이어지고_접은_채로_다시_켜진다(self):
        w = self.open()
        w.drag((34, 10), (44, 10))
        self.wait_saved(w, "width", 44)
        w.click("로그인 고치기")
        w.wait_for("가짜 Claude --resume")
        w.click("◂")
        self.wait_width(w, FOLDED)
        w.wait_gone("새 세션|◂")
        w.wait_until(lambda: [l.strip() for l in w.list_lines() if l.strip()] == ["▸"], "가느다란 줄이 아니에요")
        w.type("접은 동안")
        w.key("Enter")
        w.wait_for("받음: 접은 동안")
        w.click("▸")
        self.wait_width(w, 44)
        w.wait_for("로그인 고치기")
        w.wait_for("받음: 접은 동안")
        self.assertEqual(len(w.launches()), 1)
        w.click("◂")
        self.wait_width(w, FOLDED)
        w.reopen()
        self.wait_width(w, FOLDED)
        w.click("▸")
        self.wait_width(w, 44)

    def test_접은_동안_끌거나_창_크기를_바꿔도_펴진_폭을_잃지_않는다(self):
        w = self.open()
        w.click("◂")
        self.wait_width(w, FOLDED)
        w.wait_gone("로그인 고치기|◂")
        w.drag((FOLDED, 10), (40, 10))
        self.wait_width(w, FOLDED)
        for cols in (200, 60, 120):
            w.resize(cols, 30)
            w.wait_until(lambda: w.panes(role="list")[0]["window_width"] == str(cols), "창 크기가 안 바뀌었어요")
            self.wait_width(w, FOLDED)
        w.click("▸")
        self.stays(w, 34)

    def test_접은_목록은_키보드로도_펴진다(self):
        w = self.open()
        w.click("◂")
        w.wait_gone("로그인 고치기|◂")
        w.inner("select-pane", "-t", w.panes(role="list")[0]["id"])
        w.key("Enter")
        self.wait_width(w, 34)
        w.wait_for("로그인 고치기")
