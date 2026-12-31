import time
import re

from harness import Case, cells

MINUTE, HOUR, DAY = 60, 3600, 86400


class Order(Case):
    def test_켜둔_동안_순서가_그대로고_새_대화만_위로_온다(self):
        w = self.world()
        api, data = w.folder("shop-api"), w.folder("data-tools")
        w.conversation(api, "첫째", age=10)
        second = w.conversation(api, "둘째", age=20)
        third = w.conversation(data, "셋째", age=30)
        w.ccdesk()
        w.wait_for("셋째")
        w.append(second, {"type": "custom-title", "customTitle": "둘째 새 이름"})
        w.append(third, {"type": "custom-title", "customTitle": "셋째 새 이름"})
        w.wait_for("셋째 새 이름")
        w.conversation(data, "넷째")
        w.wait_for("넷째")
        w.conversation(w.folder("새 폴더"), "다섯째")
        w.wait_for("다섯째")
        names = re.findall("새 폴더|shop-api|data-tools|첫째|둘째|셋째|넷째|다섯째", "\n".join(w.list_body()))
        self.assertEqual(names, "새 폴더,다섯째,shop-api,첫째,둘째,data-tools,넷째,셋째".split(","))


class Rows(Case):
    def two_folders(self, w):
        w.conversation(w.folder("shop-api"), "로그인", age=10)
        w.conversation(w.folder("data-tools"), "엑셀", age=3 * DAY + 5)

    def test_폴더_사이를_한_줄_띄우고_저장된_값이면_촘촘하게_그린다(self):
        for settings, want in (({}, ["  shop-api", "    로그인", "", "  data-tools", "    엑셀"]),
                               ({"spacing": "compact"}, ["  shop-api", "    로그인", "  data-tools", "    엑셀"])):
            with self.subTest(settings):
                w = self.world()
                self.two_folders(w)
                w.save(**settings)
                w.ccdesk()
                w.wait_for("엑셀")
                lines = [re.sub(r"\s+\S+$", "", l) if l.startswith("    ") else l for l in w.list_body()]
                self.assertEqual(lines[:len(want)], want)

    def test_꺼진_대화에만_짧은_시간이_나온다(self):
        w = self.world()
        cwd = w.folder("shop-api")
        ages = [(5, "방금"), (5 * MINUTE, "5분"), (3 * HOUR, "3시간"), (2 * DAY, "2일"), (15 * DAY, "2주")]
        for i, (age, _) in enumerate(ages):
            w.conversation(cwd, "대화%d" % i, age=age + 5)
        w.conversation(w.folder("옛날"), "지난달", age=70 * DAY)
        w.conversation(w.folder("옛날"), "지난해", age=800 * DAY)
        w.ccdesk()
        w.wait_for("지난해")
        want = ["대화%d %s" % (i, note) for i, (_, note) in enumerate(ages)] + ["지난달 2달", "지난해 2년"]
        lines = w.list_body()
        self.assertEqual([" ".join(l.split()) for l in lines if re.search("대화|지난", l)], want)
        self.assertEqual({cells(l) for l in lines if re.search("대화|지난", l)}, {33})
        w.click("대화3")
        w.wait_for("가짜 Claude")
        w.wait_until(lambda: "  ○ 대화3" in w.list_body(), "켠 대화에 시간이 남아 있어요")

    def test_폴더마다_다섯_개만_나오고_눌러서_펼친다(self):
        w = self.world()
        cwd = w.folder("shop-api")
        for i in range(8):
            w.conversation(cwd, "대화%d" % i, age=i * HOUR)
        w.conversation(w.folder("data-tools"), "엑셀", age=DAY)
        w.ccdesk()
        w.wait_for("엑셀")
        names = lambda: re.findall(r"대화\d", "\n".join(w.list_body()))
        self.assertEqual(names(), ["대화%d" % i for i in range(5)])
        w.click("… 3개 더")
        w.wait_for("대화7")
        self.assertEqual(names(), ["대화%d" % i for i in range(8)])
        w.wait_gone("개 더")

    def test_켜둔_대화는_오래됐어도_다시_켤_때_보인다(self):
        w = self.world()
        cwd = w.folder("shop-api")
        for i in range(8):
            w.conversation(cwd, "대화%d" % i, age=i * HOUR)
        w.ccdesk()
        w.click("… 3개 더")
        w.click("대화6")
        w.wait_for("가짜 Claude")
        w.click("대화0")
        w.wait_gone(w.launches()[0]["args"][1])
        w.reopen()
        w.wait_for("… 2개 더")
        w.wait_for("대화6")

    def test_폴더를_눌러_접고_펴고_다시_켜도_접혀_있다(self):
        w = self.world()
        self.two_folders(w)
        w.ccdesk()
        w.wait_for("엑셀")
        w.click("shop-api")
        w.wait_gone("로그인")
        w.wait_for(r"shop-api +▸ 1개")
        w.wait_for("엑셀")
        w.reopen()
        w.wait_for("엑셀")
        self.assertNotIn("로그인", w.screen())
        w.click("shop-api")
        w.wait_for("로그인")
        w.reopen()
        w.wait_for("로그인")


class Look(Case):
    def open_two(self, **options):
        w = self.world(**options)
        cwd = w.folder("shop-api")
        w.conversation(cwd, "로그인", age=2 * DAY)
        w.conversation(cwd, "배포", age=3 * DAY)
        w.ccdesk()
        w.click("로그인")
        w.wait_for("가짜 Claude")
        w.wait_until(lambda: "  ○ 로그인" in w.list_body(), "안 켜졌어요")
        return w

    def test_목록_배경이_다르고_보는_대화는_줄_전체가_강조된다(self):
        w = self.open_two()
        look = w.wait_until(lambda: (lambda s: s[20][0][2] == "235" and s)(w.styles()), "배경색이 없어요")
        folder, current, other = (w.find(t)[1] for t in ("  shop-api", "로그인", "배포"))
        self.assertEqual({c[2] for c in look[current][:34]}, {"237"})
        for y in (folder, other, 20):
            self.assertEqual({c[2] for c in look[y][:34]}, {"235"})
        self.assertEqual({c[2] for c in look[20][35:]} | {""}, {""})
        self.assertEqual((look[folder][2][1], look[current][4][1], look[other][31][1]), ("103", "252", "103"))

    def test_상태_표시의_색이_다르다(self):
        w = self.open_two()
        sid = w.launches()[0]["args"][1]
        y = w.find("○ 로그인")[1]
        for status, colour in (("busy", "110"), ("waiting", "222")):
            w.set_status(sid, status)
            w.wait_until(lambda: w.styles()[y][2][1:3] == (colour, "237"), status + "의 색이 달라요")
        w.click("배포")
        w.wait_until(lambda: len(w.launches()) == 2, "안 켜졌어요")
        w.set_status(sid, "idle")
        w.wait_until(lambda: w.styles()[y][2][:3] == ("●", "114", "235"), "끝남의 색이 달라요")

    def test_여덟_색_터미널에서는_기본_색으로_그린다(self):
        w = self.open_two(eight_colours=True)
        current, other = (w.find(t)[1] for t in ("로그인", "배포"))
        look = w.wait_until(lambda: (lambda s: 7 in s[current][4][3] and s)(w.styles()), "강조가 없어요")
        self.assertTrue(all(7 in c[3] for c in look[current][:34]))
        for line in look:
            for char, fg, bg, effects in line:
                self.assertFalse(char.strip() and fg == bg != "", "글자색과 배경색이 같아요")
                self.assertNotIn(bg, ("235", "237", "basic0"))
        self.assertEqual(look[other][4][1:3], ("", ""))
        w.inner("select-pane", "-t", w.panes(role="list")[0]["id"])
        w.key("Down", "Down")  # 폴더 줄을 지나서
        w.wait_until(lambda: w.styles()[other][4][1] == "basic6" and 7 in w.styles()[other][4][3], "고른 줄이 구분되지 않아요")


class Browse(Case):
    def many(self, **options):
        """폴더 여섯에 대화가 넷씩. 30줄 화면을 넘는다."""
        w = self.world(**options)
        self.sids = [w.conversation(w.folder("폴더%d" % (i // 4)), "대화%02d" % i, age=i * HOUR, talked=False) for i in range(24)]
        w.ccdesk()
        w.wait_for("대화00")
        return w

    def test_휠로_넘기고_넘긴_자리에서_누른_대화가_열린다(self):
        w = self.many()
        self.assertNotIn("대화23", w.screen())
        for _ in range(20):
            w.wheel(5, 5)
        w.wait_for("대화23")
        self.assertIn("대화23", w.list_body()[-1])
        w.click("대화22")
        w.wait_for("가짜 Claude --resume " + self.sids[22])
        for _ in range(20):
            w.wheel(5, 5, down=False)
        w.wait_for("폴더0")
        self.assertEqual(w.list_body()[0], "  폴더0")

    def test_방향키로_고르고_Enter로_연다(self):
        w = self.many()
        w.key(*["Down"] * 3)
        w.wait_until(lambda: self.marked(w) == ["대화01"], "고른 줄이 안 보여요")
        w.key("Up", "Enter")
        w.wait_for("가짜 Claude --resume " + self.sids[0])
        w.wait_until(lambda: self.marked(w) == [], "입력이 옮겨 갔는데 고른 줄이 남아 있어요")

    def test_방향키로_화면_밖까지_가고_폴더도_접는다(self):
        w = self.many()
        w.key(*["Down"] * 40)
        w.wait_until(lambda: self.marked(w) == ["대화23"], "맨 아래까지 안 가요")
        w.key(*["Up"] * 4)
        w.wait_until(lambda: self.marked(w) == ["폴더5"], "폴더를 못 골라요")
        w.key("Enter")
        w.wait_gone("대화23")
        w.wait_until(lambda: self.marked(w) == ["폴더5"], "접은 뒤에 고른 줄을 잃었어요")
        w.key(*["Up"] * 25)
        w.wait_until(lambda: self.marked(w) == ["폴더0"], "맨 위까지 안 가요")

    def test_위쪽_단추도_방향키로_누르고_돌아오면_넘긴_자리가_그대로다(self):
        w = self.many()
        w.key(*["Down"] * 25)
        w.wait_until(lambda: self.marked(w) == ["대화19"], "아래로 안 가요")
        w.key(*["Up"] * 40)
        w.wait_until(lambda: self.marked(w) == ["+"], "위로 안 가요")
        for _ in range(9):
            w.wheel(5, 9)
        w.wait_for("대화23")
        before = w.list_body()
        w.click("+ 새 세션")
        w.wait_for("어느 폴더에서")
        w.wait_for("폴더0")
        w.key("Escape")
        w.wait_gone("어느 폴더에서")
        self.assertEqual(w.list_body(), before)

    def test_마우스로_누르면_키보드로_고른_줄은_사라진다(self):
        w = self.many()
        w.key("Down", "Down")
        w.wait_until(lambda: self.marked(w) == ["대화00"], "고른 줄이 안 보여요")
        w.click("폴더1")
        w.wait_gone("대화04")
        self.assertEqual(self.marked(w), [])

    def marked(self, w):
        lines = ["".join(c[0] for c in line[:34]) for line in w.styles() if line and line[0][2] == "60"]
        return [line.split()[0] for line in lines]


class Input(Case):
    """마우스로 목록을 누른 뒤에 친 글자가 어디로 가는지."""

    def opened(self):
        w = self.world()
        for i in range(7):
            w.conversation(w.folder("shop-api"), "대화 %d" % i, age=i * HOUR, talked=False)
        w.conversation(w.folder("data-tools"), "엑셀", age=DAY)
        w.ccdesk()
        w.start("대화 0")
        time.sleep(1.2)  # 바로 또 누르면 두 번 누른 것이 된다.
        return w

    def types(self, w, text):
        w.type(text)
        w.key("Enter")
        w.wait_for("받음: " + text)

    def test_키보드가_필요_없는_단추를_누르면_입력이_대화로_돌아간다(self):
        w = self.opened()

        def spacing():
            w.click((6, 25), button=2)
            w.click("촘촘하게 보기")

        def unfold():
            w.click("◂")
            w.wait_gone("◂")
            w.click("▸")
            w.wait_for("◂")

        def back():
            w.click("+ 새 세션")
            w.click("돌아가기")
            w.wait_gone("돌아가기")

        def cancel():
            w.click("+ 새 세션")
            w.wait_for("어느 폴더에서")
            w.key("Escape")
            w.wait_gone("돌아가기")

        def close_menu():
            w.click("대화 1", button=2)
            w.wait_for("왼쪽에 열기")
            w.key("Escape")
            w.wait_gone("왼쪽에 열기")

        def fold():
            w.click("data-tools")
            w.wait_gone("엑셀")

        for name, press in {"더": lambda: w.click("… 2개 더"), "접기": fold, "간격": spacing, "목록 펴기": unfold,
                            "화살표": back, "Esc": cancel, "메뉴 닫기": close_menu}.items():
            with self.subTest(name):
                press()
                w.wait_until(lambda: w.panes(role="claude", active=1), "입력이 안 돌아왔어요")
                self.types(w, name)

    def test_빈_곳을_누르면_방향키로_고르고_키보드로_누른_뒤에도_목록에_남는다(self):
        w = self.opened()
        w.click((5, 25))
        w.key(*["Down"] * 5, "Enter")  # … 2개 더
        w.wait_for("대화 6")
        w.key(*["Down"] * 7, "Enter")
        w.wait_gone("엑셀")
        w.key("Up", "Enter")
        w.wait_until(lambda: len(w.launches()) == 2, "안 켜졌어요")


class Narrow(Case):
    def open(self, width):
        w = self.world()
        cwd = w.folder("아주 긴 이름의 폴더")
        for i in range(7):
            w.conversation(cwd, "대화 %d 로그인 오류를 고치는 긴 제목" % i, age=i * DAY)
        w.save(width=width)
        w.ccdesk()
        w.wait_until(lambda: any(w.list_body()[:1]), "목록이 안 나와요")
        return w

    def shrink(self, w, cols, width):
        w.resize(cols, 30)
        w.wait_until(lambda: w.panes(role="list", width=width, window_width=cols), "폭이 %d이 아니에요" % width)

    def test_폭에_따라_시간을_먼저_버리고_제목을_줄인다(self):
        w = self.open(22)
        self.assertEqual(w.list_body()[:2], ["  아주 긴 이름의 …", "    대화 0 로그… 방금"])
        w = self.open(16)
        self.assertEqual(w.list_body()[:2], ["  아주 긴 …", "    대화 0 로…"])
        self.shrink(w, 30, 10)
        w.wait_until(lambda: w.list_body()[:2] == ["  아…", "    대화…"], "좁은 폭에서 줄이 달라요")
        self.assertRegex(w.list_body()[6], "^    … 2")
        self.assertEqual(w.list_body()[7:], [""] * len(w.list_body()[7:]))

    def test_아주_좁아도_꺼지거나_다음_줄로_넘치지_않는다(self):
        w = self.open(34)
        before = w.list_body()
        w.key("Down", "Down")
        for cols, width in ((22, 7), (16, 5), (9, 3), (6, 2), (3, 1)):
            self.shrink(w, cols, width)
            w.wait_until(lambda: any(l and l[0][2] == "60" for l in w.styles()), "안 그려졌어요")
            w.wait_until(lambda: not any(w.list_body()[7:]), "줄이 넘쳤어요")
        w.resize(120, 30)
        w.wait_until(lambda: w.list_body() == before, "넓힌 뒤에 줄이 달라졌어요")


class Trouble(Case):
    def test_설정을_저장할_수_없으면_알려주고_계속_돈다(self):
        w = self.world()
        w.conversation(w.folder("shop-api"), "로그인")
        w.settings.parent.parent.mkdir()
        w.settings.parent.write_text("폴더 자리에 파일이 있다")
        w.ccdesk()
        w.click("shop-api")
        w.wait_for("설정을 저장하지 못했어요")
        w.wait_gone("로그인")  # 저장은 못 해도 접히고 펴진다.
        w.click("shop-api")
        w.click("로그인")
        w.wait_for("가짜 Claude")
