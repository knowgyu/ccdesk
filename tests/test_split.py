import json
import re
import time

from harness import Case

SPLIT, MERGE = "◫ 둘로 보기", "◫ 하나로 보기"


class Split(Case):
    def desk(self, titles=("로그인 고치기", "배포 정리"), talked=True, **options):
        """대화가 든 폴더 하나로 ccdesk를 켠다."""
        w = self.world(**options)
        self.sids = [w.conversation(w.folder("shop-api"), t, age=i + 1, talked=talked) for i, t in enumerate(titles)]
        w.ccdesk()
        w.wait_for(SPLIT)
        return w

    def wait_shown(self, w, *sids):
        w.wait_until(lambda: w.slot_sids() == list(sids), "칸이 달라요: %s" % (sids,))

    def split(self, w):
        w.click(SPLIT)
        w.wait_for(MERGE)

    def merge(self, w):
        w.click(MERGE)
        w.wait_for(SPLIT)

    def test_나누면_새_칸에_안내가_나오고_고른_대화가_거기_열린다(self):
        w = self.desk()
        a, b = self.sids
        w.click("로그인 고치기")
        self.wait_shown(w, a)
        self.split(w)
        self.wait_shown(w, a, "")
        w.wait_for("왼쪽에서 대화를 골라 주세요")
        w.click("배포 정리")
        self.wait_shown(w, a, b)
        w.wait_for("가짜 Claude --resume " + b[:8])
        left, right = w.slots()
        self.assertLessEqual(abs(int(left["width"]) - int(right["width"])), 1)
        self.assertEqual(right["active"], "1")

    def test_대화를_두_번_눌러도_입력은_그_대화로_간다(self):
        w = self.desk(talked=False)
        w.wait_for("배포 정리")
        at = w.find("배포 정리")
        w.click(at)
        w.click(at)
        self.wait_shown(w, self.sids[1])
        w.wait_for("가짜 Claude --resume")
        # tmux는 두 번째로 누르고 0.3초 뒤에야 두 번 누른 것으로 보고 목록으로 입력을 옮긴다.
        end = time.monotonic() + 1
        w.wait_until(lambda: time.monotonic() > end, "")
        w.type("안녕")
        w.key("Enter")
        w.wait_for("받음: 안녕")

    def test_두_번_누른_뒤에_바로_연_메뉴가_닫히지_않는다(self):
        w = self.desk(talked=False)
        w.wait_for("배포 정리")
        at = w.find("배포 정리")
        w.click(at)
        self.wait_shown(w, self.sids[1])
        time.sleep(0.4)  # tmux는 따로 누른 것으로, ccdesk는 잇달아 누른 것으로 볼 간격
        w.click(at)
        w.click(at, button=2)
        w.wait_for("왼쪽에 열기")
        end = time.monotonic() + 1
        w.wait_until(lambda: time.monotonic() > end, "")
        self.assertIn("왼쪽에 열기", w.screen())

    def two(self, **options):
        """왼쪽에 첫 대화, 오른쪽에 둘째 대화를 연 화면."""
        w = self.desk(**options)
        w.click("로그인 고치기")
        self.wait_shown(w, self.sids[0])
        self.split(w)
        w.click("배포 정리")
        self.wait_shown(w, *self.sids)
        return w

    def press(self, w, i):
        """i번째 칸의 가운데를 누른다."""
        pane = w.slots()[i]
        w.click((int(pane["left"]) + int(pane["width"]) // 2, 15))
        w.wait_until(lambda: w.slots()[i]["active"] == "1", "칸이 안 눌렸어요")

    def types(self, w, text):
        """글자를 치면 보던 대화로 들어간다."""
        w.type(text)
        w.key("Enter")
        w.wait_for("받음: " + text)

    def test_나눈_뒤에_친_글자는_보던_대화로_가고_고른_대화는_새_칸에_열린다(self):
        w = self.desk()
        a, b = self.sids
        w.start("로그인 고치기")
        self.split(w)
        w.wait_until(lambda: w.panes(sid=a, active=1), "입력이 안 돌아왔어요")
        self.types(w, "보던 대화에게")
        w.click("배포 정리")
        self.wait_shown(w, a, b)

    def test_나눈_뒤에_왼쪽을_고르면_왼쪽에_열린다(self):
        w = self.desk(titles=("로그인 고치기", "배포 정리", "테스트 추가"))
        a, b, c = self.sids
        w.start("로그인 고치기")
        self.split(w)
        w.click("배포 정리", button=2)
        w.click("왼쪽에 열기")
        self.wait_shown(w, b, "")
        w.click("테스트 추가")
        self.wait_shown(w, c, "")

    def test_나누자마자_합치면_보던_대화가_남는다(self):
        w = self.desk()
        w.start("로그인 고치기")
        self.split(w)
        self.merge(w)
        self.wait_shown(w, self.sids[0])
        self.types(w, "그대로")

    def test_보던_대화를_끄면_그_칸에_다음_대화가_열린다(self):
        w = self.two()
        c = w.conversation(w.folder("shop-api"), "테스트 추가")
        w.wait_for("테스트 추가")
        w.wait_mark("배포 정리", "○")
        w.press_close("배포 정리")
        self.wait_shown(w, self.sids[0], "")
        w.click("테스트 추가")
        self.wait_shown(w, self.sids[0], c)

    def test_합치면_마지막으로_누른_칸이_남고_다른_대화는_뒤에서_돈다(self):
        for i in (0, 1):
            with self.subTest(칸=i):
                w = self.two()
                a, b = self.sids[i], self.sids[1 - i]
                self.press(w, 1 - i)
                w.type("뒤에서 도는 중")
                w.key("Enter")
                w.wait_for("받음: 뒤에서")
                self.press(w, i)
                self.merge(w)
                self.wait_shown(w, a)
                pane = w.slots()[0]
                self.assertEqual((pane["width"], pane["active"]), ("85", "1"))
                self.assertEqual(w.panes(role="list")[0]["width"], "34")
                w.click("로그인 고치기" if i else "배포 정리")
                self.wait_shown(w, b)
                w.wait_for("받음: 뒤에서 도는 중")
                self.assertEqual(len(w.launches()), 2)
                self.assertEqual(len([p for p in w.panes() if p["role"]]), 3)

    def test_고른_대화는_마지막으로_누른_칸에_열리고_보이는_대화면_입력만_옮긴다(self):
        w = self.two()
        c = w.conversation(w.folder("shop-api"), "테스트 추가")
        w.wait_for("테스트 추가")  # 새 줄이 들어오면 아래 줄이 밀린다.
        a, b = self.sids
        w.click("로그인 고치기")
        w.wait_until(lambda: w.slots()[0]["active"] == "1", "입력이 안 옮겨 갔어요")
        self.assertEqual(w.slot_sids(), [a, b])
        w.type("왼쪽에게")
        w.key("Enter")
        w.wait_for("받음: 왼쪽에게")
        w.click("테스트 추가")
        self.wait_shown(w, c, b)
        w.wait_until(lambda: w.slots()[0]["active"] == "1", "입력이 안 옮겨 갔어요")
        self.press(w, 1)
        w.click("로그인 고치기")
        self.wait_shown(w, c, a)
        self.assertEqual(len(w.launches()), 3)

    def titles(self, w):
        """대화 칸 위 제목 줄의 글자."""
        return re.sub("^─*[┬┐]?", "", w.screen().splitlines()[0][34:])

    def wait_titles(self, w, *names):
        want = "─+ " + " ─+[┬│]?─* ".join(map(re.escape, names)) + " ─+$"
        w.wait_until(lambda: re.search(want, w.screen().splitlines()[0]), "제목 줄이 달라요: %s" % (names,))

    def test_칸마다_제목_줄이_있고_대화나_이름을_바꾸면_따라_바뀐다(self):
        w = self.desk(titles=("#1 #[red] ##$H 고치기", "배포 정리"))
        a, b = self.sids
        self.wait_titles(w, "빈 칸")
        w.click("#1")
        self.wait_titles(w, "#1 #[red] ##$H 고치기 shop-api")
        self.split(w)
        self.wait_titles(w, "#1 #[red] ##$H 고치기 shop-api", "빈 칸")
        w.click("배포 정리")
        self.wait_titles(w, "#1 #[red] ##$H 고치기 shop-api", "배포 정리 shop-api")
        w.append(b, {"type": "custom-title", "customTitle": "새 이름", "sessionId": b})
        self.wait_titles(w, "#1 #[red] ##$H 고치기 shop-api", "새 이름 shop-api")
        self.press(w, 1)
        w.type("/exit")
        w.key("Enter")
        self.wait_titles(w, "#1 #[red] ##$H 고치기 shop-api", "빈 칸")

    def test_새_세션도_제목_줄에_폴더가_나온다(self):
        w = self.desk()
        w.click("+ 새 세션")
        w.wait_for("어느 폴더에서")
        w.click("shop-api")
        self.wait_titles(w, "새 세션 shop-api")
        self.split(w)
        self.wait_titles(w, "새 세션 shop-api", "빈 칸")

    def test_입력_중인_칸의_제목이_구분된다(self):
        w = self.two()
        self.wait_titles(w, "로그인 고치기 shop-api", "배포 정리 shop-api")

        def marked(title):
            """제목 바로 앞의 색 신호."""
            line = w.screen(styled=True).splitlines()[0]
            return re.search(r"((?:\033\[[\d;]*m)*) " + title, line)[1]
        for i in (0, 1):
            self.press(w, i)
            on, off = ("로그인", "배포")[::-1 if i else 1]
            w.wait_until(lambda: "48;5;110m" in marked(on), "입력 중인 칸 표시가 없어요")
            self.assertNotIn("48;5;", marked(off))
        # 목록의 빈 곳을 눌러도 다음 대화가 열릴 칸은 굵게 남는다.
        w.click((5, 20))
        w.wait_until(lambda: "48;5;" not in marked("배포"), "입력 표시가 남았어요")
        self.assertIn("\033[1m", marked("배포"))
        self.assertNotIn("\033[1m", marked("로그인"))

    def test_긴_제목은_칸에_맞게_줄고_폴더는_남는다(self):
        w = self.desk(titles=("로그인 오류를 고치는 아주 긴 한글 제목이에요 정말로 길어요", "배포 정리"))
        w.click("로그인 오류")
        self.split(w)
        w.wait_until(lambda: re.search(r"로그인 오류를 [^─]*… shop-api ─", w.screen().splitlines()[0]),
                     "제목이 안 줄었어요")
        w.resize(80, 30)
        w.wait_until(lambda: re.search(r"로그인 [^─]*… ─", w.screen().splitlines()[0]), "좁은 칸의 제목이 안 줄었어요")

    def test_사용자의_다른_창에는_제목_줄이_없다(self):
        w = self.two()
        w.key("C-b", "0")
        w.wait_gone("배포 정리")
        self.assertTrue(w.screen().startswith("$"), w.screen())
        w.key("C-b", "c")
        w.wait_for("2:bash")
        self.assertNotIn("─", w.screen())

    def drag_divider(self, w, by):
        left = w.slots()[0]
        x = int(left["left"]) + int(left["width"])
        w.drag((x, 15), (x + by, 15))
        self.wait_left(w, int(left["width"]) + by)

    def wait_left(self, w, width):
        w.wait_until(lambda: abs(int(w.slots()[0]["width"]) - width) <= 1, "왼쪽 폭이 %d이 아니에요" % width)

    def test_끌어서_바꾼_비율이_다시_나눌_때와_다시_켤_때_유지된다(self):
        w = self.two()
        self.drag_divider(w, 15)
        # 저장되기 전에 바로 합쳐도 기억한다.
        self.merge(w)
        self.split(w)
        self.wait_left(w, 57)
        self.drag_divider(w, -25)
        w.wait_until(lambda: w.settings.exists() and 0.35 < json.loads(w.settings.read_text())["ratio"] < 0.4,
                     "비율이 저장되지 않았어요")
        w.reopen()
        self.split(w)
        self.wait_left(w, 32)

    def sizes(self, w):
        return [int(p["width"]) for p in [*w.panes(role="list"), *w.slots()]]

    def with_mouse(self):
        """두 대화가 마우스 신호를 받는 화면."""
        w = self.two()
        for sid in self.sids:
            w.inner("send-keys", "-t", w.panes(sid=sid)[0]["id"], "/mouse", "Enter")
        w.wait_until(lambda: w.inner("list-panes", "-t", w.panes(role="list")[0]["window_id"], "-F",
                                     "#{mouse_any_flag}").split() == ["1"] * 3, "마우스를 안 받아요")
        w.wait_until(lambda: self.sizes(w) == [34, 42, 42], "처음 크기가 달라요")
        return w

    def test_목록이나_대화에서_끌다_경계선을_넘어도_크기가_그대로다(self):
        w = self.with_mouse()
        for name, start, end, pause in (
                ("목록에서 왼쪽 칸", (10, 20), (60, 20), None), ("목록에서 오른쪽 칸", (10, 20), (110, 20), None),
                ("경계선 앞에서 멈췄다가", (10, 20), (60, 20), 33), ("목록의 대화를", (10, 6), (60, 6), None),
                ("왼쪽 칸에서 목록", (60, 20), (10, 20), None), ("왼쪽 칸에서 오른쪽 칸", (60, 20), (100, 20), None),
                ("오른쪽 칸에서 목록", (100, 20), (5, 20), None),
                ("왼쪽 칸 왼쪽 끝에서 멈췄다가", (60, 20), (30, 20), 35),
                ("왼쪽 칸 오른쪽 끝에서 멈췄다가", (60, 20), (82, 20), 76),
                ("오른쪽 칸 왼쪽 끝에서 멈췄다가", (100, 20), (70, 20), 78)):
            with self.subTest(name):
                w.drag_through(start, end, pause)
                time.sleep(1.2)  # 목록이 다시 읽을 때까지
                self.assertEqual(self.sizes(w), [34, 42, 42])
                self.assertFalse(w.settings.exists(), "끌지 않은 크기를 저장했어요")
        # 바로 이어서 경계선을 끌면 평소대로 바뀌고 저장된다.
        w.drag_through((34, 20), (44, 20))
        w.wait_until(lambda: self.sizes(w)[0] == 44, "폭이 안 바뀌었어요")
        # 대화 안에서 글자를 고르고 몇 초 뒤에 끌어도 마찬가지다.
        w.drag_through((50, 10), (60, 12))
        time.sleep(4)
        x = sum(self.sizes(w)[:2]) + 1
        w.drag_through((x, 20), (x + 10, 20))
        w.wait_until(lambda: w.settings.exists() and json.loads(w.settings.read_text()).get("ratio", 0) > 0.6,
                     "비율이 저장되지 않았어요")
        w.wait_until(lambda: json.loads(w.settings.read_text())["width"] == 44, "폭이 저장되지 않았어요")

    def test_한쪽_끝까지_끌면_한계까지만_저장하고_다시_쓰지_않는다(self):
        w = self.two(cols=200)
        x = sum(self.sizes(w)[:2]) + 1
        w.drag((x, 15), (194, 15))
        w.wait_until(lambda: w.settings.exists() and json.loads(w.settings.read_text()).get("ratio") == 0.9,
                     lambda: "비율이 달라요: " + (w.settings.exists() and w.settings.read_text() or "없음"))
        w.wait_until(lambda: self.sizes(w) == [34, 148, 16], lambda: "크기가 달라요: %s" % self.sizes(w))
        saved = w.settings.stat().st_mtime_ns
        time.sleep(2.5)
        self.assertEqual(w.settings.stat().st_mtime_ns, saved, "그대로인 설정을 다시 썼어요")

    def test_키보드로_바꾼_크기도_기억한다(self):
        w = self.with_mouse()
        w.drag_through((60, 20), (100, 20))  # 잘못 끈 뒤에도
        w.wait_until(lambda: self.sizes(w)[1] != 42, "경계선이 안 끌렸어요")
        w.wait_until(lambda: self.sizes(w)[1] == 42, "크기가 안 돌아왔어요")
        w.key("C-b", "C-Right")
        w.wait_until(w.settings.exists, "비율이 저장되지 않았어요")
        self.wait_left(w, 43)

    def test_크기를_기본값으로_되돌린다(self):
        w = self.two()
        w.drag((34, 15), (50, 15))
        w.wait_until(w.settings.exists, "폭이 저장되지 않았어요")
        self.drag_divider(w, 10)
        w.wait_until(lambda: "ratio" in w.settings.read_text(), "비율이 저장되지 않았어요")
        w.click((5, 25), button=2)
        w.click("크기 기본값으로")
        w.wait_until(lambda: self.sizes(w) == [34, 42, 42], lambda: "크기가 달라요: %s" % self.sizes(w))
        w.reopen()
        self.split(w)
        w.wait_until(lambda: self.sizes(w) == [34, 42, 42], lambda: "크기가 달라요: %s" % self.sizes(w))

    def test_창_크기가_바뀌어도_비율이_유지된다(self):
        w = self.two()
        self.drag_divider(w, 15)
        w.wait_until(w.settings.exists, "비율이 저장되지 않았어요")

        def ratio():
            left, right = (int(p["width"]) for p in w.slots())
            return left / (left + right)
        for cols in (180, 100, 120):
            w.resize(cols, 30)
            w.wait_until(lambda: w.slots()[0]["window_width"] == str(cols), "크기가 안 바뀌었어요")
            w.wait_until(lambda: abs(ratio() - 57 / 84) < 0.02, "비율이 달라졌어요")
        self.assertAlmostEqual(json.loads(w.settings.read_text())["ratio"], 57 / 84, delta=0.02)

    def test_칸_하나를_닫으면_남은_칸으로_이어진다(self):
        for i in (0, 1):
            with self.subTest(칸=i):
                w = self.two()
                closed, left = self.sids[i], self.sids[1 - i]
                self.press(w, i)
                w.key("C-b", "x")
                w.wait_for(r"\(y/n\)")
                w.key("y")
                self.wait_shown(w, left)
                w.wait_for(SPLIT)
                w.wait_until(lambda: w.slots()[0]["width"] == "85", "남은 칸이 안 넓어졌어요")
                self.assertEqual(w.panes(role="list")[0]["width"], "34")
                w.click(["로그인 고치기", "배포 정리"][i])
                self.wait_shown(w, closed)
                self.split(w)
                self.wait_shown(w, closed, "")

    def test_둘_다_닫아도_빈_칸이_다시_나온다(self):
        w = self.two()
        for pane in w.slots():
            w.inner("kill-pane", "-t", pane["id"])
        self.wait_shown(w, "")
        w.wait_for(SPLIT)
        self.wait_titles(w, "빈 칸")
        self.assertEqual(w.panes(role="list")[0]["width"], "34")

    def test_좁으면_나누지_않고_이유를_안내한다(self):
        w = self.desk(cols=70)
        w.click(SPLIT)
        w.wait_for("창이 좁아서")
        self.assertEqual(w.slot_sids(), [""])

    def test_한_칸을_크게_봤다가_돌아와도_비율이_그대로다(self):
        w = self.two()
        self.drag_divider(w, 15)
        w.wait_until(w.settings.exists, "비율이 저장되지 않았어요")
        saved = w.settings.read_text()
        self.press(w, 1)
        w.key("C-b", "z")
        w.wait_gone(MERGE)
        time.sleep(1.5)  # 목록이 한 번 넘게 다시 읽어도 크게 본 채로 있어야 한다.
        self.assertNotIn(MERGE, w.screen())
        w.key("C-b", "z")
        w.wait_for(MERGE)
        self.wait_left(w, 57)
        self.assertEqual(w.settings.read_text(), saved)
