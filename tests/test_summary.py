"""목록 아래의 요약: 마지막으로 시킨 일, 할 일, 바뀐 파일, 대화 길이."""
import json

from harness import Case


def said(text, **more):
    return {"type": "user", "message": {"role": "user", "content": text}, **more}


def used(name, given, result, n=[0]):
    """도구를 하나 쓴 기록 두 줄."""
    n[0] += 1
    call = {"type": "tool_use", "id": "t%d" % n[0], "name": name, "input": given}
    back = {"type": "tool_result", "tool_use_id": "t%d" % n[0], "content": "ok"}
    return [{"type": "assistant", "message": {"role": "assistant", "model": "m", "content": [call]}},
            {"type": "user", "message": {"role": "user", "content": [back]}, "toolUseResult": result}]


def edited(path):
    return used("Edit", {"file_path": path}, {"filePath": path, "structuredPatch": []})


def created(n, subject, doing):
    return used("TaskCreate", {"subject": subject, "activeForm": doing}, {"task": {"id": str(n), "subject": subject}})


def updated(n, status):
    return used("TaskUpdate", {"taskId": str(n), "status": status}, {"success": True, "taskId": str(n)})


def answered(tokens):
    return {"type": "assistant", "message": {"role": "assistant", "model": "m", "content": [], "usage": {
        "input_tokens": 1000, "cache_read_input_tokens": tokens - 1500, "output_tokens": 500}}}


class Summary(Case):
    def desk(self, rows=(), rows_high=30, **options):
        w = self.world(rows=rows_high, **options)
        self.sid = w.conversation(w.folder("shop-api"), "로그인", rows=rows)
        self.other = w.conversation(w.folder("data-tools"), "엑셀", age=60)
        w.ccdesk()
        w.wait_for("로그인")
        return w

    def wait_summary(self, w, *lines):
        w.wait_until(lambda: w.summary() == list(lines), lambda: "요약이 달라요: %s" % w.summary())

    def test_네_가지를_보여주고_새_기록을_따라간다(self):
        w = self.desk([*created(1, "테스트", "테스트 쓰는 중"), *created(2, "문서", "문서 쓰는 중"),
                       *updated(1, "in_progress"), *edited("/x/auth.py"), *edited("/x/test_auth.py"),
                       *edited("/x/auth.py"), answered(48000), said("토큰 시험도 추가해 줘")])
        self.assertEqual(w.summary(), [], "아무것도 안 열었는데 요약이 있어요")
        w.start("로그인")
        self.wait_summary(w, "마지막으로 시킨 일", "토큰 시험도 추가해 줘", "할 일 0/2", "테스트 쓰는 중",
                          "바뀐 파일 2", "auth.py test_auth.py", "대화 길이 48k 토큰")
        w.append(self.sid, *updated(1, "completed"), *updated(2, "in_progress"), *edited("/x/README.md"),
                 answered(52000), said("README도 고쳐 줘"))
        self.wait_summary(w, "마지막으로 시킨 일", "README도 고쳐 줘", "할 일 1/2", "문서 쓰는 중",
                          "바뀐 파일 3", "README.md auth.py …", "대화 길이 52k 토큰")

    def test_내용이_없는_것과_다_끝난_할_일은_안_나온다(self):
        todo = {"content": "할 것", "status": "completed", "activeForm": "하는 중"}
        w = self.desk(used("TodoWrite", {}, {"oldTodos": [], "newTodos": [todo]}))
        w.start("로그인")
        self.wait_summary(w, "마지막으로 시킨 일", "로그인")
        w.append(self.sid, *used("TodoWrite", {}, {"oldTodos": [], "newTodos": [todo, {**todo, "status": "in_progress"}]}))
        self.wait_summary(w, "마지막으로 시킨 일", "로그인", "할 일 1/2", "하는 중")

    def test_내가_한_말이_아닌_것은_시킨_일이_아니다(self):
        w = self.desk([answered(90000), {"type": "system", "subtype": "compact_boundary"},
                       said("This session is being continued", isCompactSummary=True),
                       said("<command-name>/compact</command-name>"), said("하위 작업", isSidechain=True),
                       said("[Request interrupted by user]")])
        w.start("로그인")
        self.wait_summary(w, "마지막으로 시킨 일", "로그인")

    def test_누르면_접히고_다시_켜도_접혀_있다(self):
        w = self.desk()
        w.start("로그인")
        self.wait_summary(w, "마지막으로 시킨 일", "로그인")
        w.click("── 요약")
        self.wait_summary(w)
        w.wait_for("▸─")
        self.assertIs(json.loads(w.settings.read_text())["summary"], False)
        w.click("── 요약")
        self.wait_summary(w, "마지막으로 시킨 일", "로그인")

    def test_다른_대화를_열면_그_대화의_요약이_나온다(self):
        w = self.desk([answered(48000)])
        w.start("로그인")
        self.wait_summary(w, "마지막으로 시킨 일", "로그인", "대화 길이 48k 토큰")
        w.start("엑셀")
        self.wait_summary(w, "마지막으로 시킨 일", "엑셀")

    def test_낮은_창에서는_시킨_일만_남고_목록이_먼저다(self):
        rows = [*edited("/x/auth.py"), answered(48000)]
        w = self.desk(rows, rows_high=15)
        w.start("로그인")
        self.wait_summary(w, "마지막으로 시킨 일", "로그인")
        low = self.desk(rows, rows_high=11)
        low.start("로그인")
        low.wait_until(lambda: "×" in low.row("로그인"), "안 켜졌어요")
        self.assertEqual(low.summary(), [])

    def test_긴_말은_두_줄까지만_나온다(self):
        w = self.desk([said("아주 긴 부탁이에요 " * 30)])
        w.start("로그인")
        w.wait_until(lambda: len(w.summary()) == 3 and w.summary()[2].endswith("…"), lambda: str(w.summary()))

    def test_깨진_기록이_있어도_멈추지_않는다(self):
        w = self.desk([{"type": "user", "message": 3, "toolUseResult": {"filePath": 5, "structuredPatch": 1}},
                       {"type": "assistant", "message": {"model": "m", "usage": [], "content": [
                           3, {"type": "tool_use", "id": [], "name": "TaskCreate", "input": 1}]}},
                       *created(1, "할 것", "하는 중"),
                       {"type": "assistant", "message": {"model": "m", "content": [
                           {"type": "tool_use", "id": [], "name": "TaskCreate", "input": {"subject": {}}}]}},
                       {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": {}}]},
                        "toolUseResult": {"newTodos": [1, {"content": 3, "status": []}]}},
                       said("그다음 일")])
        w.start("로그인")
        w.wait_until(lambda: w.summary()[:2] == ["마지막으로 시킨 일", "그다음 일"], lambda: str(w.summary()))
