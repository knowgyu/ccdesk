"""보관한 대화를 보는 화면."""
import curses
import time
from functools import partial

from . import actions
from .rows import Button, Row, ago


class ArchivePage:
    typing = False

    def __init__(self, back):
        self.back = back

    def header(self, app):
        return [Row("← 돌아가기", self.close), Row(""), Row("보관함", style="folder")]

    def rows(self, app):
        archived = actions.archived(app)
        return [self._row(app, c) for c in archived] or [Row("보관한 대화가 없어요", style="dim")]

    def footer(self, app, room):
        return []

    def menu(self, app):
        return []

    def _row(self, app, c):
        open_it = partial(self.open, conversation=c)
        return Row(c.title, open_it, note=ago(time.time() - c.time), key=c.sid, menu=(
            Button("꺼내서 열기", open_it),
            Button("꺼내기", partial(actions.unarchive, sid=c.sid)),
            actions.delete_button(app, c.sid)))

    def key(self, app, key):
        if key == "\x1b":
            app.do(self.close)
        elif key in (curses.KEY_UP, curses.KEY_DOWN):
            app.move_cursor(1 if key == curses.KEY_DOWN else -1)
        elif key in ("\n", "\r", curses.KEY_ENTER):
            app.press_cursor()

    def open(self, app, conversation):
        actions.open_conversation(app, conversation)
        if app.asking:
            return  # 아직 열지 않았다.
        actions.unarchive(app, conversation.sid)
        self.close(app)

    def close(self, app):
        app.page = self.back
