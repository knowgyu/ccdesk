import json
import os
import pathlib
import shutil
import uuid

import build
from harness import Case


def says(text, **more):
    return {"type": "user", "message": {"role": "user", "content": text}, **more}


def custom(title):
    return {"type": "custom-title", "customTitle": title}


def auto(title):
    return {"type": "ai-title", "aiTitle": title}


ANSWER = {"type": "assistant", "message": {"role": "assistant", "model": "m",
                                           "content": [{"type": "text", "text": "답"}]}}


class Reading(Case):
    def lines(self, w, last):
        """last가 나올 때까지 기다린 뒤 목록의 이름들."""
        w.ccdesk()
        w.wait_for(last)
        return w.list_items()

    def test_폴더도_대화도_최근_것이_위다(self):
        w = self.world()
        w.conversation(w.folder("old"), "오래된 대화", age=500)
        w.conversation(w.folder("shop"), "쇼핑 어제", age=300)
        w.conversation(w.folder("data"), "데이터", age=200)
        w.conversation(w.folder("shop"), "쇼핑 방금", age=100)
        self.assertEqual(self.lines(w, "오래된 대화"), [
            "shop", "쇼핑 방금", "쇼핑 어제", "data", "데이터", "old", "오래된 대화"])

    def test_제목은_붙인_이름_자동_제목_첫_질문_순이다(self):
        w = self.world()
        cwd = w.folder("a")
        w.conversation(cwd, "질문1", age=1, rows=[custom("옛 이름"), custom("붙인 이름"), auto("자동1")])
        w.conversation(cwd, "질문2", age=2, rows=[auto("자동 옛것"), auto("자동 제목")])
        w.conversation(cwd, "", age=3, rows=[
            says("<command-name>/x</command-name>"), says("알림", isMeta=True), says("곁가지", isSidechain=True),
            says([{"type": "text", "text": "[Request interrupted by user]"}]),
            says([{"type": "image"}, {"type": "text", "text": "첫\n질문"}]), says("둘째 질문")])
        self.assertEqual(self.lines(w, "첫 질문"), ["a", "붙인 이름", "자동 제목", "첫 질문"])

    def test_하위_에이전트와_내용_없는_기록은_빠진다(self):
        w = self.world()
        cwd = w.folder("a")
        w.conversation(cwd, "에이전트 일", sid="agent-abc")
        nested = w.transcript("x", cwd).parent / str(uuid.uuid4()) / "subagents"
        nested.mkdir(parents=True)
        (nested / "agent-1.jsonl").write_text(json.dumps(says("안쪽 일", cwd=cwd)))
        w.conversation(cwd, "", rows=[])
        # /rename 뒤 /clear 하면 새 기록이 이름만 물려받고 시작한다.
        w.conversation(cwd, "", rows=[custom("물려받은 이름"), says("알림", isMeta=True),
                                      says("<command-name>/clear</command-name>")])
        w.conversation(cwd, "진짜 대화", age=9)
        self.assertEqual(self.lines(w, "진짜 대화"), ["a", "진짜 대화"])

    def test_명령으로만_시작했어도_답이_있으면_나온다(self):
        w = self.world()
        w.conversation(w.folder("a"), "", rows=[says("<command-name>/review</command-name>"), ANSWER, auto("코드 검토")])
        w.conversation(w.folder("a"), "", age=5, rows=[
            says("<command-message>review</command-message>\n<command-name>/review</command-name>"), ANSWER])
        w.conversation(w.folder("a"), "다른 대화", age=9)
        self.assertEqual(self.lines(w, "다른 대화"), ["a", "코드 검토", "/review", "다른 대화"])

    def test_긴_기록은_앞뒤만_읽는다(self):
        w = self.world()
        cwd = w.folder("a")
        sid = w.conversation(cwd, "긴 질문", rows=[auto("앞 제목")])
        with open(w.transcript(sid), "r+b") as f:
            f.seek(500 << 20)
            f.write(b"\n" + json.dumps(custom("가운데 이름")).encode() + b"\n")
            f.truncate(2 << 30)  # 디스크를 쓰지 않는 빈 구멍
            f.seek(0, 2)
            f.write(b"\n")
        w.append(sid, auto("끝 제목"))
        self.assertEqual(self.lines(w, "끝 제목|이름|앞 제목"), ["a", "끝 제목"])

    def test_앞부분이_끝나는_자리에_걸친_이름도_읽는다(self):
        w = self.world()
        sid = w.conversation(w.folder("a"), "질문")
        path = w.transcript(sid)
        filler = 128 * 1024 - path.stat().st_size - 20
        with open(path, "a") as f:
            f.write("x" * (filler - 1) + "\n")
        w.append(sid, custom("Border name"), *[{"type": "filler", "x": "y" * 1000}] * 5)
        self.assertEqual(self.lines(w, "질문|Border"), ["a", "Border name"])

    def test_바뀐_파일만_다시_읽는다(self):
        w = self.world()
        same = w.conversation(w.folder("a"), "question AAA", age=50)
        grows = w.conversation(w.folder("a"), "자라는 대화", age=60)
        w.ccdesk()
        w.wait_for("question AAA")
        path = w.transcript(same)
        st = path.stat()
        path.write_text(path.read_text().replace("AAA", "BBB"))
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        w.append(grows, custom("새 이름"))
        w.wait_for("새 이름")
        self.assertIn("question AAA", w.screen())
        path.touch()
        w.wait_for("question BBB")
        path.unlink()
        w.wait_gone("question")

    def test_깨진_기록은_그_대화만_건너뛴다(self):
        w = self.world()
        cwd = w.folder("a")
        good = w.conversation(cwd, "멀쩡한 대화", age=9)
        home = w.transcript(good).parent
        deep = b"[" * 100000
        for i, data in enumerate([b"", b"\x00\xff\xfe", b"{\n", b"[]\n1\nnull\n", deep,
                                  b'{"cwd": 3, "type": "user", "message": "x"}',
                                  b'{"cwd": "/a", "type": "user", "message": {"content": [1, {"text": 2}]}}']):
            (home / ("broken-%d.jsonl" % i)).write_bytes(data)
        (home / "dir.jsonl").mkdir()
        (home / "gone.jsonl").symlink_to("/nowhere")
        half = w.conversation(cwd, "", age=5)
        with open(w.transcript(half), "ab") as f:
            f.write(b"\xff broken\n" + deep + b"\n" + json.dumps(says("일부 깨진 대화", cwd=cwd)).encode() + b'\n{"cut')
        os.utime(w.transcript(half), (1,) * 2)
        with open(w.transcript(good), "ab") as f:
            f.write(b'{"type":"custom-title","customTitle":"a\\ud800\\u001b[31mb"}\n')
        self.assertEqual(self.lines(w, "일부 깨진 대화"), ["a", "a  [31mb", "일부 깨진 대화"])


class Settings(Case):
    def width(self, content):
        w = self.world()
        w.settings.parent.mkdir(parents=True)
        w.settings.write_bytes(content)
        w.ccdesk()
        w.wait_for("아직 대화가 없어요")
        self.assertEqual(w.settings.read_bytes(), content)
        return w.panes(role="list")[0]["width"]

    def test_저장된_값으로_켜진다(self):
        self.assertEqual(self.width(b'{"width": 40}'), "40")

    def test_잘린_파일이면_기본값으로_켜진다(self):
        self.assertEqual(self.width(b'{"width": 4'), "34")

    def test_글자가_깨진_파일이면_기본값으로_켜진다(self):
        self.assertEqual(self.width(b'\xff\xfe\x00'), "34")

    def test_모양이_다른_파일이면_기본값으로_켜진다(self):
        self.assertEqual(self.width(b'[1, 2]'), "34")

    def test_BOM이_있어도_읽는다(self):
        self.assertEqual(self.width(b'\xef\xbb\xbf{"width": 40}'), "40")

    def test_잘못_적은_파일은_그대로_두고_이번에만_바꾼_대로_쓴다(self):
        w = self.world()
        w.conversation(w.folder("shop-api"), "로그인 고치기")
        w.settings.parent.mkdir(parents=True)
        typo = '{"command": "my-claude --x",}'
        w.settings.write_text(typo)
        w.ccdesk()
        w.wait_for("설정 파일을 읽지 못했어요")
        w.click("shop-api")
        w.wait_for("shop-api +▸ 1개")
        w.drag((34, 10), (44, 10))
        w.wait_until(lambda: w.panes(role="list")[0]["width"] == "44", "폭이 안 바뀌었어요")
        self.assertEqual(w.settings.read_text(), typo)
        # 고치면 안내가 사라지고, 다음에 바꿀 때 사용자가 적은 값에 더해서 저장한다.
        w.settings.write_text('{"command": "my-claude --x"}')
        w.wait_gone("설정 파일을 읽지 못했어요")
        w.click("shop-api")
        w.wait_for("로그인 고치기")
        w.wait_until(lambda: json.loads(w.settings.read_text()) == {
            "command": "my-claude --x", "folded_folders": [], "width": 44}, "저장된 값이 달라요")

    def test_링크로_연결한_파일이면_원래_파일에_저장한다(self):
        w = self.world()
        w.conversation(w.folder("shop-api"), "로그인 고치기")
        real = w.home / "dotfiles.json"
        real.write_text('{"command": "my-claude"}')
        w.settings.parent.mkdir(parents=True)
        w.settings.symlink_to(real)
        w.ccdesk()
        w.click("shop-api")
        w.wait_until(lambda: "folded_folders" in real.read_text(), "원래 파일에 저장되지 않았어요")
        self.assertTrue(w.settings.is_symlink())
        self.assertIn("my-claude", real.read_text())

    def test_값의_종류가_다르면_기본값으로_켜진다(self):
        self.assertEqual(self.width(b'{"width": "wide"}'), "34")


class Folders(Case):
    def test_공백_한글_특수문자_폴더에서_열린다(self):
        w = self.world(rows=40)
        names = ["내 문서", "a;", "it's \"q\" $HOME `x`", "#{pane_id} #S ##", "%H [x]*?", "-dash", "back\\slash", "끝 공백 "]
        for i, name in enumerate(names):
            w.conversation(w.folder("p/" + name), "대화 %d번" % i, age=i, talked=False)
        w.ccdesk()
        for i, name in enumerate(names):
            w.click("대화 %d번" % i)
            w.wait_until(lambda: len(w.launches()) == i + 1, "안 켜졌어요: " + name)
            self.assertEqual(w.launches()[i]["cwd"], str(w.home / "p" / name))
        want = [n.rstrip() for n in names]
        self.assertEqual([l for l in w.list_items() if "대화" not in l], want)


class OneFile(Case):
    def test_파일_하나만_빈_폴더에_두고_켠다(self):
        w = self.world()
        w.conversation(w.folder("a"), "질문 하나")
        alone = pathlib.Path(w.folder("새 폴더"))
        build.build(w.dir / "built")
        shutil.copy(w.dir / "built", alone / "ccdesk")
        w.type("cd '%s' && ./ccdesk" % alone)
        w.key("Enter")
        w.click("질문 하나")
        w.wait_for("가짜 Claude --resume")
        self.assertEqual([p.name for p in alone.iterdir()], ["ccdesk"])


class HiddenSession(Case):
    def test_안_붙은_세션을_없애는_설정에서도_숨은_대화가_산다(self):
        w = self.world()
        w.inner("set", "-g", "destroy-unattached", "on")
        w.user_state_before = w.user_state()
        w.conversation(w.folder("a"), "첫째 대화", age=1)
        w.conversation(w.folder("a"), "둘째 대화", age=2)
        w.ccdesk()
        w.click("첫째 대화")
        w.wait_for("가짜 Claude --resume")
        w.type("첫째에게")
        w.key("Enter")
        w.wait_for("받음: 첫째에게")
        w.click("둘째 대화")
        w.wait_gone("받음: 첫째에게")
        w.wait_for("가짜 Claude --resume")
        w.click("첫째 대화")
        w.wait_for("받음: 첫째에게")
        self.assertEqual(len(w.launches()), 2)
