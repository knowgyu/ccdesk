import json
import os
import pathlib
import shutil
import tempfile

from harness import Case, cells


class OpenAndClose(Case):
    def test_새_창이_생기고_원래_창은_그대로다(self):
        w = self.world()
        w.type("echo 하던 작업")
        w.key("Enter")
        before = w.panes()
        w.ccdesk()
        w.wait_for("아직 대화가 없어요")
        w.wait_for("왼쪽에서 대화를 골라 주세요")
        now = w.panes(window_id=before[0]["window_id"])
        self.assertEqual([p["pid"] for p in now], [before[0]["pid"]])
        self.assertEqual(now[0]["width"], "120")

    def test_다시_치면_같은_창으로_간다(self):
        w = self.world()
        w.ccdesk()
        w.wait_for("아직 대화가 없어요")
        before = {p["id"] for p in w.panes()}
        w.key("C-b", "0")
        w.wait_gone("아직 대화가 없어요")
        w.ccdesk()
        w.wait_for("아직 대화가 없어요")
        self.assertEqual({p["id"] for p in w.panes()}, before)

    def test_목록_칸만_닫혔으면_되살린다(self):
        w = self.world()
        w.conversation(w.folder("shop-api"), "로그인 고치기")
        w.ccdesk()
        w.click("로그인 고치기")
        w.wait_for("가짜 Claude --resume")
        w.inner("kill-pane", "-t", w.panes(role="list")[0]["id"])
        w.key("C-b", "0")
        w.wait_gone("가짜 Claude")
        w.ccdesk()
        w.wait_for("shop-api")
        w.wait_for("가짜 Claude --resume")
        self.assertEqual(len(w.launches()), 1)
        self.assertEqual(w.panes(role="list")[0]["width"], "34")

    def test_tmux_밖에서는_할_일을_안내한다(self):
        w = self.world()
        w.type("clear; env -u TMUX " + w.command())
        w.key("Enter")
        w.wait_for("tmux 안에서 켜야 해요")

    def test_마우스가_꺼져_있으면_켜는_방법을_안내한다(self):
        w = self.world(conf="set -g mouse off\n")
        w.ccdesk()
        w.wait_for("tmux set -g mouse on|mouse on")
        self.assertEqual(w.inner("show-options", "-gv", "mouse"), "off")


class OldTmux(Case):
    def world_with(self, script):
        """tmux 앞에 끼어드는 셸 줄을 둔 세상. 나머지는 진짜 tmux가 한다."""
        folder = tempfile.mkdtemp(prefix="ccd-old-")
        self.addCleanup(shutil.rmtree, folder)
        fake = pathlib.Path(folder, "tmux")
        fake.write_text("#!/bin/sh\n%s\nexec %s \"$@\"\n" % (script, shutil.which("tmux")))
        fake.chmod(0o755)
        return self.world(env={"PATH": folder + ":" + os.environ["PATH"]})

    def test_너무_옛_tmux면_버전을_알려주고_창을_만들지_않는다(self):
        w = self.world_with('case "$*" in *-V) echo "tmux 3.0a"; exit;; esac')
        before = w.panes()
        w.type("clear; " + w.command())
        w.key("Enter")
        w.wait_for("tmux 3.2 이상이 필요해요. 지금은 3.0a 버전이에요")
        self.assertEqual(w.panes(), before)

    def test_버전을_알_수_없으면_그냥_켠다(self):
        w = self.world_with('case "$*" in *-V) echo "tmux master"; exit;; esac')
        w.ccdesk()
        w.wait_for("아직 대화가 없어요")

    def test_창_크기_hook이_없는_tmux에서도_켜진다(self):
        w = self.world_with('for a; do [ "$2$a" = set-hookwindow-resized ] && '
                            'echo "invalid option: window-resized" >&2 && exit 1; done')
        w.ccdesk()
        w.wait_for("아직 대화가 없어요")


class Conversations(Case):
    def test_누르면_이어서_열리고_켜둔_대화는_뒤에서_돈다(self):
        w = self.world()
        cwd = w.folder("shop-api")
        first = w.conversation(cwd, "로그인 고치기", age=60)
        w.conversation(cwd, "배포 정리", age=120)
        w.ccdesk()
        w.click("로그인 고치기")
        w.wait_for("가짜 Claude --resume " + first)
        w.type("첫째에게")
        w.key("Enter")
        w.wait_for("받음: 첫째에게")
        w.click("배포 정리")
        w.wait_gone("받음: 첫째에게")
        w.wait_for("가짜 Claude --resume")
        w.click("로그인 고치기")
        w.wait_for("받음: 첫째에게")
        self.assertEqual(len(w.launches()), 2)
        self.assertEqual(w.launches()[0]["cwd"], cwd)

    def test_켠_직후에도_긴_한글_제목이_깨지지_않는다(self):
        w = self.world()
        cwd = w.folder("내 문서/쇼핑 api")
        w.conversation(cwd, "로그인 오류를 고치는 아주 긴 한글 제목이에요 정말로", age=1)
        w.conversation(cwd, "짧은 제목", age=2)
        w.conversation("/없는 폴더", "사라진 폴더 대화", age=3)
        w.ccdesk()
        w.click("사라진 폴더 대화")
        w.wait_for("폴더가 없어요: /없는 폴더")
        want = ["쇼핑 api", "로그인 오류를 고치는 아…", "짧은 제목", "없는 폴더", "사라진 폴더 대화"]
        self.assertEqual(w.list_items(), [*want, "폴더가 없어요: /없는 폴더"])
        self.assertEqual({cells(l.rstrip()) for l in w.list_lines() if "방금" in l}, {33})


class FakeClaude(Case):
    def test_세션_기록의_상태를_시험에서_바꿀_수_있다(self):
        w = self.world()
        sid = w.conversation(w.folder("a"), "질문 하나")
        w.ccdesk()
        w.click("질문 하나")
        w.wait_for("가짜 Claude")
        self.assertEqual(json.loads(w.record(sid).read_text())["status"], "idle")
        w.set_status(sid, "waiting", waitingFor="permission")
        self.assertEqual(json.loads(w.record(sid).read_text())["status"], "waiting")
