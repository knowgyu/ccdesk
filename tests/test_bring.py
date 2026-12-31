from harness import SPINNER, Case, gone


class Bring(Case):
    """사용자가 다른 창에 켜둔 대화를 ccdesk로 가져왔다가 돌려보내기."""

    def desk(self, direct=False):
        """0번 창의 아래 칸에 대화를 켜 두고 ccdesk를 켠다. direct면 셸 없이 켠다."""
        w = self.world()
        self.cwd = w.folder("shop-api")
        self.sid = w.conversation(self.cwd, "로그인 고치기", age=1)
        self.other = w.conversation(self.cwd, "배포 정리", age=2)
        claude = "%s --resume %s" % (w.fake, self.sid)
        w.inner("split-window", "-t", "work:0", "-c", self.cwd, *([claude] if direct else []))
        if not direct:
            w.type("clear; " + claude)
            w.key("Enter")
        w.wait_for("가짜 Claude --resume " + self.sid)
        w.inner("select-pane", "-t", "work:0.0")
        self.window = w.panes()[0]["window_id"]
        self.before = self.places(w)
        w.ccdesk()
        w.wait_mark("로그인 고치기", "○")
        return w

    def places(self, w):
        return [(p["id"], p["left"], p["top"], p["width"], p["height"]) for p in w.panes(window_id=self.window)]

    def bring(self, w, title="로그인 고치기"):
        w.click(title)
        w.wait_until(lambda: w.slot_sids()[-1:] == [self.sid], "안 가져왔어요")
        w.wait_for("가짜 Claude --resume " + self.sid)

    def wait_title(self, w):
        w.wait_until(lambda: "로그인 고치기 shop-api" in w.screen().splitlines()[0], "제목 줄이 없어요")

    def wait_home(self, w):
        w.wait_until(lambda: self.places(w) == self.before, lambda: "원래대로가 아니에요: %s" % self.places(w))
        self.assertEqual(w.panes(role="home") + w.panes(role="guest"), [])

    def test_누르면_끊기지_않고_가져오고_다른_대화를_열면_돌아간다(self):
        w = self.desk()
        w.set_status(self.sid, "busy")
        self.bring(w)
        self.wait_title(w)
        self.assertEqual([p[1:] for p in self.places(w)], [p[1:] for p in self.before])
        w.type("왔어요")
        w.key("Enter")
        w.wait_for("받음: 왔어요")
        w.wait_mark("로그인 고치기", SPINNER)
        w.click("배포 정리")
        w.wait_for("가짜 Claude --resume " + self.other)
        self.wait_home(w)
        w.set_status(self.sid, "idle")
        w.wait_mark("로그인 고치기", "●")
        self.bring(w)
        w.wait_for("받음: 왔어요")
        self.wait_title(w)
        self.assertEqual(len(w.launches()), 2)
        self.assertEqual(len(w.panes(role="claude")), 1)

    def test_원래_자리에서_Enter를_누르면_돌아온다(self):
        w = self.desk()
        self.bring(w)
        w.key("C-b", "0")
        w.wait_for("이 대화는 ccdesk에서 보고 있어요")
        w.key("C-b", "Down")
        w.key("Enter")
        w.wait_for("가짜 Claude --resume " + self.sid)
        self.wait_home(w)
        w.type("돌아왔어요")
        w.key("Enter")
        w.wait_for("받음: 돌아왔어요")
        w.key("C-b", "1")
        w.wait_for("왼쪽에서 대화를 골라 주세요")

    def test_원래_창으로_가기(self):
        w = self.desk()
        for brought in (False, True):
            if brought:
                w.key("C-b", "1")
                w.wait_for("새 세션")
                self.bring(w)
            w.click("로그인 고치기", button=2)
            w.click("원래 창으로 가기")
            w.wait_gone("새 세션")
            w.wait_for("가짜 Claude --resume " + self.sid)
            self.wait_home(w)

    def test_끄면_셸은_원래_자리로_돌아간다(self):
        w = self.desk()
        self.bring(w)
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        self.wait_home(w)
        self.assertTrue(gone(w.launches()[0]["pid"]))

    def test_셸_없이_켠_대화를_꺼도_자리가_남는다(self):
        w = self.desk(direct=True)
        self.bring(w)
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        w.wait_until(lambda: len(self.places(w)) == 1, "끝난 칸이 남았어요")
        self.assertEqual([p["role"] for p in w.slots()], ["empty"])

    def test_대화를_스스로_끝내면_돌아간다(self):
        w = self.desk()
        self.bring(w)
        w.wait_until(lambda: w.panes(role="guest", active=1), "입력이 안 옮겨 갔어요")
        w.type("/exit")
        w.key("Enter")
        w.wait_for("Claude Code가 끝났어요")
        self.wait_home(w)

    def test_원래_자리를_닫았으면_새_창으로_내보낸다(self):
        w = self.desk()
        self.bring(w)
        w.inner("kill-pane", "-t", w.panes(role="home")[0]["id"])
        w.click("배포 정리")
        w.wait_for("가짜 Claude --resume " + self.other)
        guest = w.wait_until(lambda: [p for p in w.panes(id=self.before[1][0]) if not p["role"]], "안 내보냈어요")[0]
        self.assertEqual((guest["session_name"], len(w.panes(window_id=guest["window_id"]))), ("work", 1))
        self.assertFalse(gone(w.launches()[0]["pid"]))
        self.bring(w)

    def test_ccdesk_창을_닫으면_원래_자리에_셸이_남고_다시_열_수_있다(self):
        w = self.desk()
        self.bring(w)
        w.inner("kill-window", "-t", w.panes(role="list")[0]["window_id"])
        w.wait_for("ccdesk에서 이 대화를 닫았어요")
        self.assertEqual([p[1:] for p in self.places(w)], [p[1:] for p in self.before])
        w.key("C-b", "Down")
        w.type("clear; pwd")
        w.key("Enter")
        w.wait_for(self.cwd)
        w.key("C-b", "Up")
        w.ccdesk()
        w.wait_mark("로그인 고치기", "")
        w.click("로그인 고치기")
        w.wait_for("가짜 Claude --resume " + self.sid)

    def test_둘로_볼_때_고른_쪽에_가져오고_합치면_돌아간다(self):
        w = self.desk()
        w.start("배포 정리")
        w.click("로그인 고치기", button=2)
        w.click("오른쪽에 열기")
        w.wait_until(lambda: w.slot_sids() == [self.other, self.sid], "오른쪽에 없어요")
        w.click("로그인 고치기", button=2)
        w.click("왼쪽에 열기")
        w.wait_until(lambda: w.slot_sids() == [self.sid, self.other], "왼쪽에 없어요")
        w.click("배포 정리")
        w.click("하나로 보기")
        w.wait_until(lambda: w.slot_sids() == [self.other], "안 합쳐졌어요")
        self.wait_home(w)

    def test_대화가_하나뿐인_창에서_가져와도_창이_남는다(self):
        w = self.desk()
        w.inner("kill-pane", "-t", "work:0.0")
        self.before = self.places(w)
        self.bring(w)
        self.assertEqual(len(self.places(w)), 1)
        w.click("배포 정리")
        self.wait_home(w)
