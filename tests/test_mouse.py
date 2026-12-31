"""마우스 올리기와 우클릭 메뉴."""
import re
import time

from harness import Case, gone

HOVER, CURRENT_HOVER, MENU, MENU_HOVER = "236", "238", "240", "60"


class Mouse(Case):
    def desk(self, titles=("로그인 고치기", "배포 정리"), settings=None, old=None, **options):
        """폴더 하나에 titles를 넣고 켠다. old는 다른 폴더에 넣을 더 오래된 대화다."""
        w = self.world(**options)
        if old:
            w.conversation(w.folder("data-tools"), old, age=9000)
        self.sids = [w.conversation(w.folder("shop-api"), t, age=60 * (i + 1)) for i, t in enumerate(titles)]
        if settings:
            w.save(**settings)
        w.ccdesk()
        w.wait_for(titles[0])
        return w

    def wait_slots(self, w, *sids):
        w.wait_until(lambda: w.slot_sids() == list(sids), lambda: "칸이 달라요: %s" % w.slot_sids())

    def fill(self, w, y):
        """목록 칸의 그 줄에 칠한 배경색들."""
        return {c[2] for c in w.styles()[y][:int(w.panes(role="list")[0]["width"])]}

    def wait_fill(self, w, y, colour):
        w.wait_until(lambda: self.fill(w, y) == {colour}, lambda: "%d줄의 배경이 %s" % (y, self.fill(w, y)))

    def y(self, w, title):
        return w.wait_until(lambda: next((y for y, l in enumerate(w.list_lines()) if title in l and "+ " not in l and not re.search(r"\S · ", l)), None),
                            "줄이 없어요: " + title)

    def menu(self, w, title, *labels):
        """그 줄을 우클릭하고 메뉴에 나온 글자를 확인한다."""
        w.click((6, self.y(w, title)), button=2)
        self.wait_menu(w, *labels)

    def items(self, w):
        out = []
        for line in w.styles():
            text = "".join(c[0] for c in line[:60] if c[2] in (MENU, MENU_HOVER) and c[1] in ("252", "255")).strip()
            out += [text] if text else []
        return out

    def wait_menu(self, w, *labels):
        if labels[:1] == ("왼쪽에 열기",):
            labels += "맨 위에 고정", "보관", "삭제"
        w.wait_until(lambda: self.items(w) == list(labels), lambda: "메뉴가 달라요: %s" % self.items(w))


class Hover(Mouse):
    def test_올린_줄이_밝아지고_단추가_나타났다가_벗어나면_돌아온다(self):
        w = self.desk()
        w.start("로그인 고치기")
        w.wait_mark("로그인 고치기", "○")
        login, deploy, folder = (self.y(w, t) for t in ("로그인", "배포", "shop-api"))
        w.move(8, deploy)
        self.wait_fill(w, deploy, HOVER)
        self.assertNotRegex("\n".join(w.list_lines()[3:]), "[×+]")
        self.assertIn("◂", w.screen())
        w.move(8, login)
        self.wait_fill(w, login, CURRENT_HOVER)
        self.assertEqual(self.fill(w, deploy), {"235"})
        self.assertIn("×", w.row("로그인"))
        w.move(8, folder)
        self.wait_fill(w, folder, HOVER)
        self.assertRegex(w.list_lines()[folder], r"\+ *$")
        self.assertNotIn("×", w.screen())
        w.move(8, folder + 8)  # 빈 곳
        self.wait_fill(w, folder, "235")
        # 천천히 나가든 빠르게 나가든 바로 돌아온다.
        for path in (range(20, 45), (20, 27, 34, 41)):
            for x in path:
                w.move(x, deploy)
            self.wait_fill(w, deploy, "235")
        w.move(32, login)
        w.wait_for("×")
        time.sleep(1)
        w.move(70, login)
        self.wait_fill(w, login, "237")
        self.assertNotIn("×", w.screen())

    def test_멈춰_있으면_밝은_채로_남는다(self):
        w = self.desk()
        w.start("로그인 고치기")
        y = self.y(w, "로그인")
        for x in (28, 30, 31, 32):  # 단추로 다가가서 멈춘다.
            w.move(x, y)
        w.wait_for("×")
        time.sleep(2.5)
        self.assertEqual(self.fill(w, y), {CURRENT_HOVER})
        w.click((32, y))
        w.wait_for("대화를 껐어요")

    def test_단추로_단번에_옮기고_멈춰도_단추가_남는다(self):
        w = self.desk()
        w.start("로그인 고치기")
        y = self.y(w, "로그인")
        for x in (12, 22, 32):  # 이 빠르기로 한 번 더 가면 목록 밖이다.
            w.move(x, y)
        w.wait_for("×")
        time.sleep(1.5)
        self.assertEqual(self.fill(w, y), {CURRENT_HOVER})
        self.assertIn("×", w.row("로그인"))

    def test_올리기_신호가_없으면_단추가_늘_보인다(self):
        w = self.desk()
        w.start("로그인 고치기")
        w.wait_until(lambda: "×" in w.row("로그인"), "×가 없어요")
        self.assertRegex(w.list_lines()[self.y(w, "shop-api")], r"\+ *$")
        # 끌 때만 움직임을 알리는 터미널도 올리기가 안 되는 것이다.
        for code, x, end in ((0, 5, "M"), (32, 6, "M"), (32, 9, "M"), (0, 9, "m")):
            w.mouse(code, x, 20, end)
        w.conversation(w.folder("shop-api"), "그사이 대화")
        w.wait_for("그사이 대화")
        self.assertIn("×", w.row("로그인"))
        self.assertNotIn(HOVER, {c[2] for line in w.styles() for c in line})

    def test_다른_터미널로_다시_붙으면_단추가_다시_늘_보인다(self):
        w = self.desk()
        folder = self.y(w, "shop-api")
        w.move(8, 20)
        w.wait_until(lambda: "+" not in w.list_lines()[folder], "+가 남아 있어요")
        w.outer("respawn-pane", "-k", "-t", "o", "env -u TMUX tmux -u -L inner attach -t work")
        w.wait_until(lambda: "+" in w.list_lines()[folder], "+가 안 돌아왔어요")

    def test_안_보이는_단추_자리를_누르면_그_줄이_눌린다(self):
        w = self.desk()
        pid = w.start("로그인 고치기")["pid"]
        w.wait_until(lambda: "×" in w.row("로그인"), "×가 없어요")
        w.move(8, self.y(w, "배포"))
        w.wait_gone("×")
        w.click((32, self.y(w, "로그인")))  # 움직임 없이 바로 누르면 ×를 본 적이 없다.
        w.wait_for("가짜 Claude")
        w.wait_for("×")
        self.assertFalse(gone(pid))

    def test_올리자마자_눌러도_단추가_눌린다(self):
        w = self.desk()
        pid = w.start("로그인 고치기")["pid"]
        w.wait_until(lambda: "×" in w.row("로그인"), "×가 없어요")
        w.move(8, 20)
        w.wait_gone("×")
        y = self.y(w, "로그인")
        w.type("".join("\033[<%d;%d;%d%s" % (code, 32, y + 1, end) for code, end in ((35, "M"), (0, "M"), (0, "m"))))
        w.wait_for("대화를 껐어요")
        self.assertTrue(gone(pid))

    def test_작업_중인_대화를_끄려_하면_벗어나도_단추가_남는다(self):
        w = self.desk()
        w.start("로그인 고치기")
        w.set_status(self.sids[0], "busy")
        w.wait_mark("로그인 고치기", "[⠀-⣿]")
        y = self.y(w, "로그인")
        w.move(32, y)
        w.click((32, y))
        w.wait_for("한 번 더")
        w.move(8, 20)
        w.wait_until(lambda: self.fill(w, y) == {"237"}, "밝은 채로 남았어요")
        self.assertIn("×", w.row("로그인"))

    def test_Esc_뒤에_바로_온_움직임이_글자로_들어가지_않는다(self):
        w = self.desk()
        w.click("+ 새 세션")
        w.wait_for("어느 폴더에서")
        w.outer("send-keys", "-t", "o", "-l", "\033")
        w.move(8, 5)
        w.wait_gone("어느 폴더에서")
        w.click("+ 새 세션")
        w.type("abc")
        w.wait_for("> abc")

    def test_빠르게_움직여도_밀리지_않는다(self):
        w = self.world()
        for i in range(400):
            w.conversation(w.folder("폴더%d" % (i // 8)), "대화 %d" % i, age=i * 60)
        w.ccdesk()
        w.wait_for("대화 0")
        for _ in range(30):
            w.type("".join("\033[<35;%d;%dM" % (5 + i % 20, 4 + i % 20) for i in range(100)))
        began = time.monotonic()
        w.move(8, 5)
        self.wait_fill(w, 5, HOVER)
        self.assertLess(time.monotonic() - began, 1)
        self.assertEqual([y for y in range(3, 28) if HOVER in self.fill(w, y)], [5])


class Menu(Mouse):
    def test_꺼진_대화를_왼쪽과_오른쪽에_연다(self):
        w = self.desk()
        a, b = self.sids
        self.menu(w, "배포", "왼쪽에 열기", "오른쪽에 열기")
        w.click("왼쪽에 열기")
        self.wait_slots(w, b)
        w.wait_mark("배포", "○")
        self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기")
        w.click("오른쪽에 열기")
        self.wait_slots(w, b, a)
        w.wait_for("◫ 하나로 보기")
        w.wait_for("--resume " + a[:8])
        self.assertEqual(len(w.launches()), 2)
        # 반대쪽에 보이는 대화를 고르면 자리를 맞바꾸고, 그대로인 쪽이면 입력만 옮긴다.
        for side in ("왼쪽", "왼쪽"):
            w.wait_mark("로그인", "○")
            self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기", "끄기")
            w.click(side + "에 열기")
            self.wait_slots(w, a, b)
            w.wait_until(lambda: w.panes(sid=a, active=1), "입력이 안 옮겨 갔어요")
        w.type("왼쪽에게")
        w.key("Enter")
        w.wait_for("받음: 왼쪽에게")
        self.assertEqual(len(w.launches()), 2)

    def test_하나로_보던_대화를_오른쪽에_열면_나뉘어_오른쪽으로_간다(self):
        w = self.desk()
        w.start("로그인 고치기")
        w.wait_mark("로그인", "○")
        self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기", "끄기")
        w.click("오른쪽에 열기")
        self.wait_slots(w, "", self.sids[0])
        self.assertEqual(len(w.launches()), 1)

    def test_뒤에서_돌던_대화도_고른_쪽에_나온다(self):
        w = self.desk()
        a, b = self.sids
        w.start("로그인 고치기")
        w.wait_mark("로그인", "○")
        w.start("배포 정리")
        self.wait_slots(w, b)
        self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기", "끄기")
        w.click("오른쪽에 열기")
        self.wait_slots(w, b, a)
        self.assertEqual(len(w.launches()), 2)

    def test_열_수_없으면_나누지_않고_이유를_알려준다(self):
        w = self.desk(cols=70)
        self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기")
        w.click("오른쪽에 열기")
        w.wait_for("창이 좁아서")
        self.assertEqual((w.slot_sids(), w.launches()), ([""], []))
        w.resize(120, 30)
        w.wait_until(lambda: w.panes(role="list", window_width=120), "안 넓어졌어요")
        (w.home / "shop-api").rmdir()
        self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기")
        w.click("오른쪽에 열기")
        w.wait_for("폴더가 없어요")
        self.assertEqual(w.slot_sids(), [""])

    def test_끄기도_작업_중이면_한_번_더_골라야_한다(self):
        w = self.desk()
        pid = w.start("로그인 고치기")["pid"]
        w.set_status(self.sids[0], "busy")
        w.wait_mark("로그인", "[⠀-⣿]")
        for notice in ("한 번 더", "대화를 껐어요"):
            self.assertFalse(gone(pid))
            self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기", "끄기")
            w.click("끄기")
            w.wait_for(notice)
        self.assertTrue(gone(pid))

    def test_폴더_메뉴로_접고_펴고_새_세션을_연다(self):
        w = self.desk()
        self.menu(w, "shop-api", "새 세션", "접기")
        w.click("접기")
        w.wait_gone("로그인")
        self.menu(w, "shop-api", "새 세션", "펴기")
        w.click("펴기")
        w.wait_for("로그인")
        self.menu(w, "shop-api", "새 세션", "접기")
        w.click((8, self.y(w, "shop-api") + 1))
        w.wait_until(lambda: w.launches() and w.launches()[0]["args"][0] == "--session-id", "새 세션이 안 켜졌어요")
        self.assertEqual(w.launches()[0]["cwd"], str(w.home / "shop-api"))

    def test_빈_곳_메뉴로_바꾼_줄_간격이_유지된다(self):
        w = self.desk(old="엑셀")
        w.wait_for("엑셀")
        for label, other, gap in (("촘촘하게 보기", "넓게 보기", 1), ("넓게 보기", "촘촘하게 보기", 2)):
            w.click((6, 25), button=2)
            self.wait_menu(w, label, "크기 기본값으로")
            w.click(label)
            w.wait_until(lambda: self.y(w, "data-tools") - self.y(w, "배포") == gap, "간격이 안 바뀌었어요")
            w.reopen()
            w.wait_for("엑셀")
            self.assertEqual(self.y(w, "data-tools") - self.y(w, "배포"), gap)

    def test_밖을_누르거나_Esc면_닫히고_다른_일은_없다(self):
        w = self.desk()
        away = {"왼쪽 단추": lambda: w.click((6, self.y(w, "shop-api"))),
                "오른쪽 단추": lambda: w.click((6, self.y(w, "shop-api")), button=2),
                "Esc": lambda: w.key("Escape"),
                "다른 칸": lambda: w.click((80, 15))}
        before = w.list_body()
        for name, close in away.items():
            with self.subTest(name):
                self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기")
                close()
                self.wait_menu(w)
                self.assertEqual(w.list_body(), before)
        self.assertEqual(w.launches(), [])
        w.click("배포")  # 닫힌 뒤에는 평소대로 눌린다.
        self.wait_slots(w, self.sids[1])

    def test_메뉴가_한글을_반으로_잘라도_화면이_깨지지_않는다(self):
        w = self.desk(titles=("가나다라마바사아자차", "각낙닥락막박삭악작착"))
        before = w.list_body()
        y = self.y(w, "가나다")
        for x in (5, 6, 7):
            w.click((x, y), button=2)
            self.wait_menu(w, "왼쪽에 열기", "오른쪽에 열기")
            under = w.styles()[y + 1]
            self.assertEqual({c[2] for c in under[:x]}, {"235"})
            self.assertEqual({c[2] for c in under[x + 17:34]}, {"235"})
            w.key("Escape")
            self.wait_menu(w)
            self.assertEqual(w.list_body(), before)

    def test_메뉴가_아래쪽과_좁은_폭에서도_다_보인다(self):
        titles = ["대화 %02d" % i for i in range(30)]
        w = self.desk(titles=titles, settings={"width": 16})
        w.click("… 25개")
        w.wait_for("대화 20")
        bottom = max(y for y, l in enumerate(w.list_lines()) if "대화" in l)
        for x, y in ((14, bottom), (14, 6), (1, bottom - 1)):
            w.click((x, y), button=2)
            self.wait_menu(w, "왼쪽에 열기", "오른쪽에 열기")
            w.key("Escape")
            self.wait_menu(w)
        w.resize(30, 14)  # 목록은 10칸
        w.wait_until(lambda: w.panes(role="list", width=10), "안 좁아졌어요")
        w.click((5, 8), button=2)
        self.wait_menu(w, "왼쪽에", "열기", "오른쪽에", "열기", "맨 위에", "고정", "보관", "삭제")

    def test_올린_메뉴_항목과_누른_줄이_구분된다(self):
        w = self.desk()
        self.menu(w, "로그인", "왼쪽에 열기", "오른쪽에 열기")
        y = self.y(w, "로그인")
        self.assertIn(HOVER, self.fill(w, y))
        w.move(9, y + 2)
        w.wait_until(lambda: MENU_HOVER in self.fill(w, y + 2), "고른 항목이 안 밝아져요")
        self.assertNotIn(MENU_HOVER, self.fill(w, y + 1))

    def test_여덟_색_터미널에서도_메뉴와_올린_줄이_구분된다(self):
        w = self.desk(eight_colours=True)
        y = self.y(w, "배포")
        w.move(6, y)
        w.wait_until(lambda: 4 in w.styles()[y][4][3], "올린 줄이 구분되지 않아요")
        w.click((6, y), button=2)
        w.wait_for("오른쪽에 열기")
        self.assertIn(7, w.styles()[y + 1][8][3])
