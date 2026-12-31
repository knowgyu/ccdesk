"""켜둔 대화의 상태와 끄기."""
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from unittest import mock

from harness import HERE, SPINNER, Case, gone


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
    def test_접은_목록에_가장_급한_표시가_나온다(self):
        w = self.world()
        cwd = w.folder("shop-api")
        titles = ["로그인 고치기", "배포 정리", "테스트 추가", "보는 대화"]
        w.conversation(cwd, "꺼진 대화", age=90)
        sids = [w.conversation(cwd, t, age=i) for i, t in enumerate(titles)]
        w.conversation(w.folder("data-tools"), "엑셀", age=60)
        w.ccdesk()
        for title in titles:
            w.start(title)
            w.wait_mark(title, "○")
        w.click((4, w.list_lines().index(w.row("shop-api"))))
        w.wait_for("  shop-api +▸ 1")  # 켜둔 대화는 작업 중에 따로 나온다.

        w.set_status(sids[2], "waiting")
        w.wait_mark("테스트 추가", "!")

        w.click("◂")
        w.wait_until(lambda: [l.strip() for l in w.list_lines() if l.strip()] == ["▸", "!"], "! 표시가 없어요")
        w.set_status(sids[2], "idle")
        w.set_status(sids[1], "busy")
        w.wait_until(lambda: [l.strip() for l in w.list_lines() if l.strip()] == ["▸", "●"], "● 표시가 없어요")
        w.click("●")
        w.wait_for("shop-api")


class Elsewhere(Case):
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
        # 여기서 열어 볼 수 없으니 창 이름에는 세지 않는다.
        w.set_status(sid, "busy")
        w.wait_mark("로그인 고치기", SPINNER)
        w.set_status(sid, "idle")
        w.wait_mark("로그인 고치기", "●")
        time.sleep(1.2)
        self.assertEqual(w.panes(role="list")[0]["window_name"], "ccdesk")

    def test_시각의_형식이_달라도_켜진_대화를_놓치지_않는다(self):
        w = self.world()
        sid = w.conversation(w.folder("shop-api"), "로그인 고치기")
        w.ccdesk()
        w.start("로그인 고치기")
        w.set_status(sid, "waiting", statusUpdatedAt="2027-01-01T00:00:00Z")
        w.wait_mark("로그인 고치기", "!")

    def test_컴퓨터_번호가_비어_있으면_다른_컴퓨터로_보지_않는다(self):
        sys.path.insert(0, str(HERE.parent / "src"))
        self.addCleanup(sys.path.pop, 0)
        from ccdesk import live
        with tempfile.TemporaryDirectory() as place:
            os.mkdir(place + "/sessions")
            with open(place + "/sessions/1.json", "w") as f:
                json.dump({"sessionId": "a", "pidDomain": "linux:123:pid:[1]"}, f)
            real = open
            for machine, answer in (("", False), ("123\n", False), ("456\n", True)):
                fake = lambda path, *a, **k: io.StringIO(machine) if path == "/etc/machine-id" else real(path, *a, **k)
                with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=place), mock.patch("builtins.open", fake):
                    self.assertEqual(live.elsewhere("a"), answer, repr(machine))

    def test_다른_컴퓨터에서_켠_기록이_있으면_한_번_더_눌러야_열린다(self):
        w = self.world()
        sid = w.conversation(w.folder("shop-api"), "로그인 고치기")
        path = w.config / "sessions" / "1.json"
        path.parent.mkdir()
        path.write_text(json.dumps({"pid": 1, "sessionId": sid, "cwd": "/", "status": "busy", "procStart": "0",
                                    "pidDomain": "linux:%s:pid:[1]" % ("0" * 32)}))
        w.ccdesk()
        w.click("로그인 고치기")
        w.wait_for("다른 컴퓨터에서")
        self.assertEqual(w.launches(), [])
        w.unhurried()
        w.start("로그인 고치기")
        w.wait_gone("다른 컴퓨터에서")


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
        w.wait_until(lambda: "×" in w.row("새 세션"), "새 대화가 안 나와요")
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
        before = {(p["left"], p["width"]) for p in w.panes(session_name="work")}
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        w.wait_gone("가짜 Claude")
        self.assertTrue(gone(pid))
        self.assertEqual({(p["left"], p["width"]) for p in w.panes(session_name="work")}, before)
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

    def test_작업_중인_대화의_단추를_빠르게_두_번_눌러도_안_꺼진다(self):
        w, login, pid = self.one()
        w.set_status(login, "busy")
        w.wait_mark("로그인 고치기", SPINNER)
        y = w.list_lines().index(w.row("로그인 고치기"))
        at = w.find("×")[0], y
        w.click(at)
        w.click(at)
        w.wait_for("한 번 더")
        time.sleep(1.2)
        self.assertFalse(gone(pid))
        w.click(at)
        w.wait_until(lambda: gone(pid), "안 꺼졌어요")

    def test_상태를_모르는_옛_버전도_한_번_더_눌러서_끈다(self):
        w, login, pid = self.one(env={"FAKE_NO_RECORD": "1"})
        w.press_close("로그인 고치기")
        w.wait_for("작업 중일 수 있어요")
        w.press_close("로그인 고치기")
        w.wait_for("대화를 껐어요")
        self.assertTrue(gone(pid))
        w.wait_mark("로그인 고치기", "")
