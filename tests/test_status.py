"""켜둔 대화의 상태와 끄기."""
import json
import os
import re
import signal
import subprocess
import time

from harness import SPINNER, Case, gone


class Status(Case):
    def two(self, **options):
        """로그인은 뒤에서 돌고 배포가 보이는 상태."""
        w = self.world(**options)
        cwd = w.folder("shop-api")
        login = w.conversation(cwd, "로그인 고치기", age=60)
        deploy = w.conversation(cwd, "배포 정리", age=120)
        w.conversation(cwd, "꺼진 대화", age=180)
        w.ccdesk()
        w.start("로그인 고치기")
        w.wait_for("가짜 Claude --resume " + login)
        w.start("배포 정리")
        w.wait_for("가짜 Claude --resume " + deploy[:8])
        return w, login, deploy

    def test_상태마다_다른_모양이_나온다(self):
        w, login, deploy = self.two()
        w.wait_mark("꺼진 대화", "")
        w.wait_mark("로그인 고치기", "○")
        w.set_status(login, "busy")
        w.wait_mark("로그인 고치기", SPINNER)
        first = w.row("로그인 고치기")
        w.wait_until(lambda: w.row("로그인 고치기") != first, "작업 중 표시가 안 돌아요", timeout=1)
        w.set_status(login, "waiting", waitingFor="permission prompt")
        w.wait_mark("로그인 고치기", "!")

    def test_안_보는_사이에_끝나면_끝남이고_열어보면_쉬는_중이다(self):
        w, login, deploy = self.two()
        for status, mark in (("busy", SPINNER), ("waiting", "!")):
            w.set_status(login, status)
            w.wait_mark("로그인 고치기", mark)
            w.set_status(login, "idle")
            w.wait_mark("로그인 고치기", "●")
            w.click("로그인 고치기")
            w.wait_mark("로그인 고치기", "○")
            w.click("배포 정리")
            w.wait_for("가짜 Claude --resume " + deploy[:8])
            w.wait_mark("로그인 고치기", "○")

    def test_보는_동안_끝나면_쉬는_중이다(self):
        w, login, deploy = self.two()
        w.set_status(deploy, "busy")
        w.wait_mark("배포 정리", SPINNER)
        w.set_status(deploy, "idle")
        w.wait_mark("배포 정리", "○")

    def test_끝남_표시는_창이나_목록을_닫았다_켜도_남는다(self):
        w, login, deploy = self.two()
        w.set_status(login, "busy")
        w.wait_mark("로그인 고치기", SPINNER)
        # 창을 닫은 사이에 끝났다.
        w.inner("kill-window", "-t", w.panes(role="list")[0]["window_id"])
        w.wait_for(r"\$")
        w.set_status(login, "idle")
        w.ccdesk()
        w.wait_mark("로그인 고치기", "●")
        # 이미 나온 표시도 목록 칸을 되살린 뒤까지 남고, 열어보면 없어진다.
        w.inner("kill-pane", "-t", w.panes(role="list")[0]["id"])
        w.key("C-b", "0")
        w.ccdesk()
        w.wait_mark("로그인 고치기", "●")
        w.click("로그인 고치기")
        w.wait_mark("로그인 고치기", "○")
        w.start("배포 정리")
        w.reopen()
        w.wait_mark("로그인 고치기", "○")

    def test_기록이_남았어도_죽은_대화는_꺼진_것이다(self):
        w, login, deploy = self.two()
        w.wait_mark("로그인 고치기", "○")
        path = w.record(login)
        left = path.read_text()
        os.kill(w.launches()[0]["pid"], signal.SIGKILL)
        w.wait_mark("로그인 고치기", "")
        self.assertTrue(path.exists())
        # 같은 번호를 다른 프로세스가 물려받은 경우: 번호는 살아 있지만 시작 시각이 다르다.
        path.with_name("%d.json" % os.getpid()).write_text(
            left.replace('"pid": %d' % w.launches()[0]["pid"], '"pid": %d' % os.getpid()))
        w.click("로그인 고치기")
        w.wait_for("오류로 끝났어요")  # 처음 누르면 왜 끝났는지 먼저 보인다.
        w.wait_until(lambda: w.panes(role="empty"), "안내 칸이 아니에요")
        w.start("로그인 고치기")
        w.wait_for("가짜 Claude --resume " + login)
        self.assertEqual(len(w.launches()), 3)

    def test_주인을_확인할_수_없는_기록은_꺼진_것이고_남의_프로세스를_끄지_않는다(self):
        w = self.world()
        cwd = w.folder("shop-api")
        other = subprocess.Popen(["sleep", "300"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        (w.config / "sessions").mkdir(parents=True)
        yesterday = int((time.time() - 86400) * 1000)
        for i, times in enumerate(({"startedAt": yesterday, "updatedAt": yesterday}, {})):
            sid = w.conversation(cwd, "옛 대화 %d" % i, age=60 + i)
            # 번호를 다른 프로세스가 물려받았는데 옛 버전이 시작 시각을 남기지 않은 경우다.
            (w.config / "sessions" / ("%d.json" % i)).write_text(json.dumps(
                {"pid": other.pid, "sessionId": sid, "cwd": cwd, "status": "idle", **times}))
        w.ccdesk()
        w.wait_for("옛 대화 1")
        w.wait_mark("옛 대화 0", "")
        w.wait_mark("옛 대화 1", "")
        self.assertNotIn("×", w.screen())
        w.start("옛 대화 0")
        self.assertIsNone(other.poll())

    def test_시작_시각이_없는_기록도_그보다_먼저_켜진_프로세스면_켜진_것이다(self):
        w, login, deploy = self.two()
        path = w.record(login)
        data = json.loads(path.read_text())
        del data["procStart"]
        path.write_text(json.dumps(dict(data, updatedAt=int(time.time() * 1000), status="waiting")))
        w.wait_mark("로그인 고치기", "!")

    def test_세션_기록이_없는_옛_버전도_켜짐으로_나온다(self):
        w, login, deploy = self.two(env={"FAKE_NO_RECORD": "1"})
        w.wait_mark("로그인 고치기", "·")
        w.wait_mark("배포 정리", "·")
        w.wait_mark("꺼진 대화", "")
        w.click("로그인 고치기")
        w.wait_for("가짜 Claude --resume " + login)
        self.assertEqual(len(w.launches()), 2)


class Folded(Case):
    def test_접은_폴더와_접은_목록에_가장_급한_표시가_나온다(self):
        w = self.world()
        cwd = w.folder("shop-api")
        titles = ["로그인 고치기", "배포 정리", "테스트 추가", "보는 대화"]
        sids = [w.conversation(cwd, t, age=i) for i, t in enumerate(titles)]
        w.conversation(w.folder("data-tools"), "엑셀", age=60)
        w.ccdesk()
        for title in titles:
            w.start(title)
            w.wait_mark(title, "○")
        w.click((4, w.list_lines().index(w.row("shop-api"))))
        w.wait_for("  shop-api +▸ 4개")  # 쉬는 중은 알릴 것이 없다.

        def wait_first(mark):
            w.wait_until(lambda: re.fullmatch(mark + " shop-api .*", w.row("shop-api").rstrip()),
                         "폴더 앞 표시가 %s가 아니에요" % mark)
        w.set_status(sids[0], "busy")
        wait_first(SPINNER)
        w.set_status(sids[1], "busy")
        time.sleep(1.5)  # 목록이 작업 중인 것을 본 뒤에 끝나야 끝남이다.
        w.set_status(sids[1], "idle")
        wait_first("●")
        w.set_status(sids[2], "waiting")
        wait_first("!")
        self.assertRegex(w.row("data-tools"), "^  data-tools")

        w.click("◂")
        w.wait_until(lambda: [l.strip() for l in w.list_lines() if l.strip()] == ["▸", "!"], "! 표시가 없어요")
        w.set_status(sids[2], "idle")
        w.set_status(sids[1], "busy")
        w.wait_until(lambda: [l.strip() for l in w.list_lines() if l.strip()] == ["▸", "●"], "● 표시가 없어요")
        w.click("●")
        w.wait_for("shop-api")


class Elsewhere(Case):
    def test_다른_창에_켜둔_대화를_누르면_그_창으로_간다(self):
        w = self.world()
        sid = w.conversation(w.folder("shop-api"), "로그인 고치기")
        w.inner("split-window", "-t", "work:0")
        w.type("clear; %s --resume %s" % (w.fake, sid))
        w.key("Enter")
        w.wait_for("가짜 Claude --resume " + sid)
        w.inner("select-pane", "-t", "work:0.0")
        w.ccdesk()
        w.wait_mark("로그인 고치기", "○")
        before = w.panes()
        w.click("로그인 고치기")
        w.wait_for("가짜 Claude --resume " + sid)
        w.type("왔어요")
        w.key("Enter")
        w.wait_for("받음: 왔어요")
        self.assertEqual([(p["id"], p["window_id"], p["left"], p["width"]) for p in w.panes()],
                         [(p["id"], p["window_id"], p["left"], p["width"]) for p in before])
        self.assertEqual(len(w.launches()), 1)
        # 다른 창의 대화도 보는 중에 끝났으면 끝남이 아니고, 안 보는 사이에 끝났으면 끝남이다.
        w.key("C-b", "1")
        w.wait_mark("로그인 고치기", "○")
        w.set_status(sid, "busy")
        w.wait_mark("로그인 고치기", SPINNER)
        w.set_status(sid, "idle")
        w.wait_mark("로그인 고치기", "●")

        # 끄면 Claude Code만 끝나고 사용자의 셸과 칸은 남는다.
        pid = w.launches()[0]["pid"]
        w.press_close("로그인 고치기")
        w.wait_until(lambda: gone(pid), "안 꺼졌어요")
        w.wait_mark("로그인 고치기", "")
        self.assertEqual(len(w.panes()), len(before))

    def test_이_tmux_밖에_켜져_있으면_안내만_한다(self):
        w = self.world()
        sid = w.conversation(w.folder("shop-api"), "로그인 고치기")
        # 바깥 tmux에서 켜면 안쪽 tmux와 같은 칸 번호를 갖는다.
        w.outer("new-window", "-d", "-t", "o", "%s --resume %s" % (w.fake, sid))
        w.wait_until(w.launches, "가짜 Claude가 안 켜졌어요")
        w.ccdesk()
        w.wait_mark("로그인 고치기", "○")
        w.click("로그인 고치기")
        w.wait_for("이 tmux 밖에 이미 켜져 있어요")
        self.assertEqual(len(w.launches()), 1)
        self.assertEqual(len(w.panes(role="claude")), 0)


class Nested(Case):
    def test_대화_안에서_돌린_Claude는_따로_나오지_않는다(self):
        w = self.world()
        sid = w.conversation(w.folder("shop-api"), "로그인 고치기")
        w.ccdesk()
        w.start("로그인 고치기")
        w.wait_for("가짜 Claude --resume " + sid)
        w.type("/run %s" % w.fake)
        w.key("Enter")
        w.wait_until(lambda: len(w.launches()) == 2, "안쪽 Claude가 안 켜졌어요")
        w.set_status(sid, "busy")
        w.wait_mark("로그인 고치기", SPINNER)
        self.assertEqual(w.row("새 세션"), "")


class Clear(Case):
    def test_clear로_번호가_바뀌면_목록도_따라간다(self):
        w = self.world()
        sid = w.conversation(w.folder("shop-api"), "로그인 고치기")
        w.ccdesk()
        pid = w.start("로그인 고치기")["pid"]
        w.wait_for("가짜 Claude --resume " + sid)
        w.type("/clear")
        w.key("Enter")
        w.wait_for("받음: /clear")
        w.wait_mark("새 세션", "○")
        w.wait_mark("로그인 고치기", "")
        self.assertEqual("".join(w.list_lines()).count("새 세션"), 2)  # 단추와 대화
        w.wait_until(lambda: "새 세션" in w.screen().splitlines()[0], "제목 줄이 안 따라갔어요")
        # 새 대화에 기록이 생기면 제목이 그것으로 바뀐다. 줄은 그대로 하나다.
        new = json.loads((w.config / "sessions" / ("%d.json" % pid)).read_text())["sessionId"]
        w.conversation(w.folder("shop-api"), "두 번째 질문", sid=new)
        w.wait_mark("두 번째 질문", "○")
        self.assertEqual(w.row("새 세션"), "")
        # 옛 대화는 따로 켜지고, 새 대화는 뒤에서 돌다가 그대로 돌아온다.
        w.start("로그인 고치기")
        w.wait_gone("받음: /clear")
        w.click("두 번째 질문")
        w.wait_for("받음: /clear")
        self.assertEqual(len(w.launches()), 2)


class Close(Case):
    def one(self, **options):
        w = self.world(**options)
        cwd = w.folder("shop-api")
        login = w.conversation(cwd, "로그인 고치기", age=60)
        w.conversation(cwd, "배포 정리", age=120)
        w.ccdesk()
        pid = w.start("로그인 고치기")["pid"]
        w.wait_for("가짜 Claude --resume " + login)
        return w, login, pid

    def test_보이던_대화를_끄면_칸은_남고_다시_열_수_있다(self):
        w, login, pid = self.one()
        before = {(p["left"], p["width"]) for p in w.panes(window_name="ccdesk")}
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        w.wait_gone("가짜 Claude")
        self.assertTrue(gone(pid))
        self.assertEqual({(p["left"], p["width"]) for p in w.panes(window_name="ccdesk")}, before)
        w.wait_mark("로그인 고치기", "")
        w.start("로그인 고치기")
        w.wait_for("가짜 Claude --resume " + login)
        self.assertEqual(w.panes(role="empty"), [])

    def test_뒤에서_돌던_대화를_끄면_보던_화면은_그대로다(self):
        w, login, pid = self.one()
        w.start("배포 정리")
        w.wait_gone(login)
        w.press_close("로그인 고치기")
        w.wait_until(lambda: gone(pid), "안 꺼졌어요")
        w.wait_mark("로그인 고치기", "")
        w.wait_for("가짜 Claude --resume")
        self.assertEqual([p["session_name"] for p in w.panes(role="claude")], ["work"])

    def test_작업_중이거나_확인_필요면_한_번_더_눌러야_꺼진다(self):
        w, login, pid = self.one()
        for status, mark, notice in (("busy", SPINNER, "작업 중이에요"), ("waiting", "!", "확인을 기다리고 있어요")):
            w.set_status(login, status)
            w.wait_mark("로그인 고치기", mark)
            w.press_close("로그인 고치기")
            w.wait_for(notice)
            self.assertFalse(gone(pid))
            # 다른 곳을 누르면 없던 일이 되고, 다시 한 번만 눌러서는 꺼지지 않는다.
            w.click((5, 20))
            w.wait_gone(notice)
            w.press_close("로그인 고치기")
            w.wait_for(notice)
            self.assertFalse(gone(pid))
            w.click((5, 20))
            w.wait_gone(notice)
        w.press_close("로그인 고치기")
        w.wait_for("한 번 더")
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        self.assertTrue(gone(pid))

    def test_상태를_모르는_옛_버전도_한_번_더_눌러서_끈다(self):
        w, login, pid = self.one(env={"FAKE_NO_RECORD": "1"})
        w.press_close("로그인 고치기")
        w.wait_for("작업 중일 수 있어요")
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        self.assertTrue(gone(pid))
        w.wait_mark("로그인 고치기", "")
