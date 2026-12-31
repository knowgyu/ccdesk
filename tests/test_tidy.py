"""목록 정리: 작업 중, 고정, 보관, 삭제, worktree."""
import subprocess
import time

from harness import SPINNER, Case, gone


class Tidy(Case):
    def desk(self, titles=("로그인", "배포", "엑셀"), talked=False, **options):
        w = self.world(**options)
        self.cwd = w.folder("shop-api")
        self.sids = [w.conversation(self.cwd, t, age=60 * (i + 1), talked=talked) for i, t in enumerate(titles)]
        w.ccdesk()
        w.wait_for(titles[0])
        return w

    def menu(self, w, title, label):
        w.click(title, button=2)
        if label == "보관":  # 목록의 보관함과 헷갈리지 않게 메뉴의 윗줄에서 찾는다.
            x, y = w.find("맨 위에 고정")
            w.click((x, y + 1))
        else:
            w.click(label)

    def wait_items(self, w, *items):
        w.wait_until(lambda: w.list_items() == list(items), lambda: "목록이 달라요: %s" % w.list_items())

    def talk(self, w, title, sid):
        w.set_status(sid, "busy")
        w.wait_mark(title, SPINNER)
        w.set_status(sid, "idle")


class Working(Tidy):
    def test_구경만_한_대화는_표시가_없고_떠나면_꺼진다(self):
        w = self.desk()
        pid = w.start("로그인")["pid"]
        w.wait_until(lambda: "×" in w.row("로그인"), "안 켜졌어요")
        w.wait_mark("로그인", "")
        self.wait_items(w, "shop-api", "로그인", "배포", "엑셀")
        w.start("배포")
        w.wait_until(lambda: gone(pid), "안 꺼졌어요")
        w.wait_until(lambda: "×" not in w.row("로그인"), "켜진 것으로 나와요")
        self.assertEqual(w.slot_sids(), [self.sids[1]])
        w.start("로그인")
        w.wait_for("가짜 Claude --resume " + self.sids[0])

    def test_말을_건_대화는_위에_모이고_떠나도_돌고_끄면_돌아간다(self):
        w = self.desk()
        for i, title in ((1, "배포"), (0, "로그인")):
            w.start(title)
            w.wait_until(lambda: "×" in w.row(title), "안 켜졌어요")
            self.talk(w, title, self.sids[i])
            w.wait_mark(title, "○")
        w.start("엑셀")
        self.wait_items(w, "작업 중", "배포", "로그인", "shop-api", "엑셀")
        time.sleep(5)  # 구경만 한 대화가 꺼질 만큼
        self.assertFalse(any(gone(l["pid"]) for l in w.launches()))
        w.press_close("배포")
        self.wait_items(w, "작업 중", "로그인", "shop-api", "배포", "엑셀")

    def test_열어_보기만_한_대화는_다시_켜도_위로_올라오지_않는다(self):
        w = self.desk()
        w.start("엑셀")
        w.append(self.sids[2], {"type": "permission-mode"})  # Claude Code는 열기만 해도 기록에 줄을 더한다.
        w.reopen()
        self.wait_items(w, "shop-api", "로그인", "배포", "엑셀")
        w.wait_for("엑셀 +3분")

    def test_기록에_남은_말로도_작업_중인_것을_안다(self):
        w = self.desk()
        w.start("로그인")
        w.wait_mark("로그인", "")
        w.append(self.sids[0], {"type": "user", "timestamp": "2099-01-01T00:00:00Z",
                                "message": {"role": "user", "content": "짧은 질문"}})
        w.wait_mark("로그인", "○")

    def test_말을_걸지_않은_새_세션도_떠나면_목록에서_없어진다(self):
        w = self.desk()
        w.click("shop-api", button=2)
        y = w.wait_until(lambda: next((y for y, l in enumerate(w.list_lines()) if l.strip().startswith("새 세션")), None),
                         "메뉴가 안 떴어요")
        w.click((6, y))
        w.wait_until(lambda: "새 세션" in w.list_items(), "새 세션이 없어요")
        w.start("배포")
        self.wait_items(w, "shop-api", "로그인", "배포", "엑셀")


class TwoLines(Tidy):
    def under(self, w, title):
        """제목 바로 아랫줄."""
        lines = w.list_lines()
        return next((b.strip() for a, b in zip(lines, lines[1:]) if title in a), "")

    def wait_under(self, w, title, text):
        w.wait_until(lambda: w.row(title) and self.under(w, title) == text, lambda: "아랫줄이 달라요: " + self.under(w, title))

    def test_작업_중인_대화는_아랫줄에_상태와_폴더가_나온다(self):
        w = self.desk(talked=True)
        w.start("로그인")
        self.wait_under(w, "로그인", "봤어요 · shop-api")
        self.assertRegex("\n".join(w.list_lines()), r"작업 중 +1 *\n")
        for status, text in (("busy", "작업 중 · shop-api"), ("waiting", "답을 기다려요 · shop-api")):
            w.set_status(self.sids[0], status)
            self.wait_under(w, "로그인", text)
        w.start("배포")
        w.set_status(self.sids[0], "idle")
        self.wait_under(w, "로그인", "끝났어요 · shop-api")
        # 순서는 상태가 바뀌어도 그대로다.
        self.wait_items(w, "작업 중", "로그인", "배포", "shop-api", "엑셀")

    def tab(self, w):
        return w.panes(role="list")[0]["window_name"]

    def wait_tab(self, w, name):
        w.wait_until(lambda: self.tab(w) == name, lambda: "창 이름이 달라요: " + self.tab(w))

    def test_끝난_뒤_지난_시간은_열어_봐도_이어진다(self):
        w = self.world()
        sid = w.conversation(w.folder("shop-api"), "로그인", age=40 * 60 + 5, talked=False)
        w.conversation(w.folder("data-tools"), "엑셀", age=9000, talked=False)
        w.ccdesk()
        w.start("로그인")
        self.talk(w, "로그인", sid)
        self.wait_under(w, "로그인", "봤어요 40분 · shop-api")
        w.set_status(sid, "busy")
        self.wait_under(w, "로그인", "작업 중 · shop-api")
        w.start("엑셀")
        w.set_status(sid, "idle")
        self.wait_under(w, "로그인", "끝났어요 40분 · shop-api")
        w.click("로그인")
        self.wait_under(w, "로그인", "봤어요 40분 · shop-api")

    def test_기다린_시간은_ccdesk를_나중에_켜도_맞다(self):
        w = self.world()
        sid = w.conversation(w.folder("shop-api"), "로그인")
        w.type("%s --resume %s" % (w.fake, sid))
        w.key("Enter")
        w.wait_until(w.launches, "안 켜졌어요")
        w.set_status(sid, "waiting", statusUpdatedAt=int(time.time() - 25 * 60 - 5) * 1000)
        w.key("C-b", "c")
        w.wait_until(lambda: len(w.panes()) == 2, "새 창이 없어요")
        w.ccdesk()
        self.wait_under(w, "로그인", "답을 기다려요 25분 · shop-api")
        w.set_status(sid, "busy", statusUpdatedAt=int(time.time() - 3 * 60 - 5) * 1000)
        self.wait_under(w, "로그인", "작업 중 3분 · shop-api")

    def test_창_이름에_기다리는_것과_끝난_것의_수가_붙는다(self):
        w = self.desk(talked=True)
        for title in ("로그인", "배포", "엑셀"):
            w.start(title)
        self.assertEqual(self.tab(w), "ccdesk")
        for sid in self.sids[:2]:
            w.set_status(sid, "busy")
        for title in ("로그인", "배포"):
            w.wait_mark(title, SPINNER)
        w.set_status(self.sids[0], "waiting")
        self.wait_tab(w, "ccdesk !1")
        w.key("C-b", "0")  # 다른 창에 있어도 바뀐다.
        w.set_status(self.sids[1], "idle")
        self.wait_tab(w, "ccdesk !1 ●1")
        self.assertIn("ccdesk !1 ●1", w.screen().splitlines()[-1])
        w.key("C-b", "1")
        w.click("배포")
        self.wait_tab(w, "ccdesk !1")
        w.inner("rename-window", "-t", w.panes(role="list")[0]["window_id"], "내 이름")
        w.set_status(self.sids[0], "idle")
        w.wait_mark("로그인", "●")
        time.sleep(1.2)
        self.assertEqual(self.tab(w), "내 이름")

    def test_두_줄이_한_줄처럼_눌리고_밝아지고_방향키로는_한_번에_넘어간다(self):
        w = self.desk(talked=True)
        for title in ("로그인", "배포"):
            w.start(title)
            w.wait_until(lambda: self.under(w, title).startswith("봤어요"), "두 줄이 아니에요")
        y = w.list_lines().index(w.row("로그인"))
        w.move(12, y + 1)
        for row in (y, y + 1):
            w.wait_until(lambda: {c[2] for c in w.styles()[row][:34]} == {"236"}, "같이 안 밝아져요")
        w.wait_until(lambda: "×" in w.list_lines()[y], "×가 없어요")
        w.click((12, y + 1))
        w.wait_for("가짜 Claude --resume " + self.sids[0])
        w.click((12, y + 1), button=2)
        w.wait_for("맨 위에 고정")
        w.key("Escape")
        w.wait_gone("맨 위에 고정")
        w.inner("select-pane", "-t", w.panes(role="list")[0]["id"])
        w.key("Down", "Enter")
        w.wait_for("가짜 Claude --resume " + self.sids[1])

    def test_촘촘하게_보면_한_줄이다(self):
        w = self.world()
        w.save(spacing="compact")
        w.conversation(w.folder("shop-api"), "로그인")
        w.ccdesk()
        w.start("로그인")
        w.wait_mark("로그인", "○")
        self.assertNotIn("봤어요", w.screen())

    def test_다_작업_중인_폴더는_맨_아래로_간다(self):
        w = self.world()
        w.conversation(w.folder("shop-api"), "로그인")
        w.conversation(w.folder("data-tools"), "엑셀", age=60)
        w.ccdesk()
        w.start("로그인")
        self.wait_items(w, "작업 중", "로그인", "data-tools", "엑셀", "shop-api")


class Colours(Tidy):
    def look(self, w):
        w.start("로그인")
        w.wait_mark("로그인", "○")
        y = w.list_lines().index(w.row("로그인"))
        w.wait_until(lambda: w.styles(raw=True)[y][0][0] == "▌", "막대가 없어요")
        styles = w.styles(raw=True)
        return styles[y][0][2], styles[25][3][2]

    def test_색을_그대로_내는_터미널에서는_푸른_색조를_쓴다(self):
        self.assertEqual(self.look(self.desk(talked=True)), ("48;50;63", "31;32;41"))

    def test_256색_터미널에서는_가까운_회색을_쓴다(self):
        self.assertEqual(self.look(self.desk(talked=True, term="xterm-256color")), ("237", "235"))


class Pin(Tidy):
    def test_고정하면_맨_위에_있고_다시_켜도_그대로다(self):
        w = self.desk()
        self.menu(w, "배포", "맨 위에 고정")
        self.wait_items(w, "고정", "배포", "shop-api", "로그인", "엑셀")
        self.menu(w, "엑셀", "맨 위에 고정")
        self.wait_items(w, "고정", "엑셀", "배포", "shop-api", "로그인")
        w.reopen()
        self.wait_items(w, "고정", "엑셀", "배포", "shop-api", "로그인")
        w.start("엑셀")
        w.wait_until(lambda: "×" in w.row("엑셀"), "안 켜졌어요")
        w.set_status(self.sids[2], "busy")
        w.wait_mark("엑셀", SPINNER)  # 작업 중이어도 고정한 자리에 하나만 나온다.
        self.wait_items(w, "고정", "엑셀", "배포", "shop-api", "로그인")
        self.menu(w, "배포", "고정 풀기")
        self.wait_items(w, "고정", "엑셀", "shop-api", "로그인", "배포")


class Archive(Tidy):
    def test_보관하면_숨고_보관함에서_꺼낸다(self):
        w = self.desk()
        for title in ("배포", "엑셀"):
            self.menu(w, title, "보관")
            w.wait_until(lambda: title not in w.list_items(), "안 숨었어요")
        self.wait_items(w, "shop-api", "로그인", "보관함")
        w.reopen()
        w.click("보관함")
        w.wait_for("돌아가기")
        self.wait_items(w, "← 돌아가기", "보관함", "엑셀", "배포")
        self.menu(w, "배포", "꺼내기")
        self.wait_items(w, "← 돌아가기", "보관함", "엑셀")
        w.click("엑셀")
        w.wait_for("가짜 Claude --resume " + self.sids[2])
        self.wait_items(w, "shop-api", "로그인", "배포", "엑셀")

    def test_켜진_대화를_보관하면_꺼지고_작업_중이면_한_번_더_골라야_한다(self):
        w = self.desk(talked=True)
        pid = w.start("로그인")["pid"]
        w.set_status(self.sids[0], "busy")
        w.wait_mark("로그인", SPINNER)
        self.menu(w, "로그인", "보관")
        w.wait_for("한 번 더")
        self.assertFalse(gone(pid))
        self.menu(w, "로그인", "보관")
        self.wait_items(w, "shop-api", "배포", "엑셀", "보관함")
        self.assertTrue(gone(pid))


class Delete(Tidy):
    def test_한_번_더_골라야_지워지고_다른_대화는_남는다(self):
        w = self.desk(talked=True)
        path = w.transcript(self.sids[0])
        extra = path.with_suffix("") / "subagents"
        extra.mkdir(parents=True)
        (extra / "agent-1.jsonl").write_text("{}\n")
        pid = w.start("로그인")["pid"]
        w.wait_mark("로그인", "○")
        self.menu(w, "로그인", "삭제")
        w.wait_for("되돌릴 수 없어요")
        self.assertTrue(path.exists())
        # 다른 일을 하면 처음부터 다시 물어본다.
        w.click("◫ 둘로 보기")
        w.wait_gone("되돌릴 수 없어요")
        w.click("로그인", button=2)
        w.wait_for("보관")
        self.assertNotIn("정말 삭제", w.screen())
        w.click("삭제")
        w.wait_for("되돌릴 수 없어요")
        self.menu(w, "로그인", "정말 삭제")
        w.wait_for("대화를 지웠어요")
        self.wait_items(w, "shop-api", "배포", "엑셀", "대화를 지웠어요.")
        self.assertTrue(gone(pid))
        self.assertFalse(path.exists() or path.with_suffix("").exists())
        self.assertTrue(all(w.transcript(s).exists() for s in self.sids[1:]))

    def test_보관함에서도_지운다(self):
        w = self.desk()
        self.menu(w, "배포", "보관")
        w.click("보관함")
        path = w.transcript(self.sids[1])
        self.menu(w, "배포", "삭제")
        w.wait_for("되돌릴 수 없어요")
        self.menu(w, "배포", "정말 삭제")
        w.wait_for("보관한 대화가 없어요")
        self.assertFalse(path.exists())


class Worktree(Tidy):
    def test_worktree의_대화도_원래_폴더에_나오고_지워졌으면_거기서_열린다(self):
        w = self.world()
        repo = w.folder("workspace")
        git = lambda *a: subprocess.run(["git", "-C", repo, "-c", "user.name=a", "-c", "user.email=a@a", *a],
                                        check=True, capture_output=True)
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "a")
        inside, outside = repo + "/.claude/worktrees/pay-fix", str(w.home / "옆 폴더")
        git("worktree", "add", "-q", inside)
        git("worktree", "add", "-q", "-b", "side", outside)
        w.conversation(repo, "평소", age=10)
        w.conversation(inside, "안쪽", age=20)
        w.conversation(outside, "바깥", age=30)
        w.conversation(repo, "옮겨 감", age=40, rows=[{"type": "system", "cwd": inside}])
        w.conversation(repo + "/.claude/worktrees/old-one", "지워진 곳", age=50)
        w.conversation(repo, "cd만 함", age=60, rows=[{"type": "system", "cwd": repo + "/src"}])
        w.ccdesk()
        w.wait_for("지워진 곳")
        items = w.list_items()
        self.assertEqual([i for i in items if i in ("workspace", "pay-fix", "old-one", "옆 폴더")], ["workspace"])
        for title, tree in (("안쪽", "pay-fix"), ("바깥", "옆 폴더"), ("옮겨 감", "pay-fix"), ("지워진 곳", "old-one")):
            self.assertIn("⎇ " + tree, w.row(title))
        w.click("… 1개 더")
        w.wait_for("cd만 함")
        self.assertNotIn("⎇", w.row("cd만 함") + w.row("평소"))
        self.assertEqual(w.start("안쪽")["cwd"], inside)
        self.assertEqual(w.start("지워진 곳")["cwd"], repo)

    def test_폴더를_옮기는_사이에_두_곳에_있어도_한_줄이다(self):
        w = self.world()
        repo = w.folder("workspace")
        sid = w.conversation(repo, "로그인", age=20)
        new = w.transcript(sid, repo + "/.claude/worktrees/x")
        new.parent.mkdir(parents=True)
        new.write_text(w.transcript(sid, repo).read_text())
        w.ccdesk()
        w.wait_for("로그인")
        self.assertEqual(w.list_items(), ["workspace", "로그인"])
