"""새 세션을 열 폴더를 고르는 화면."""
import curses
import os
from functools import partial

from . import actions, text
from .rows import Row, folder_name


class FolderPage:
    typing = True

    def __init__(self, back):
        self.back = back
        self.typed = ""

    def header(self, app):
        room = app.screen.width() - 6
        return [Row("← 돌아가기", self.close),
                Row(""),
                Row("어느 폴더에서 열까요?"),
                Row(text.tail(text.clean(self.typed), room), style="input", mark=">", mark_style="dim",
                    note="" if self.typed else "경로 직접 적기")]

    def rows(self, app):
        recent = dict.fromkeys(c.folder for c in sorted(app.conversations, key=lambda c: -c.time))
        return [self._folder(app, cwd) for cwd in recent if os.path.isdir(cwd)]

    def footer(self, app, room):
        return []

    def menu(self, app):
        return []

    def _folder(self, app, cwd):
        name = folder_name(cwd)
        room = app.screen.width() - text.width(text.clean(name)) - 6
        where = text.short(os.path.dirname(cwd.rstrip("/")))
        return Row(name, partial(self.open, cwd=cwd), note=text.tail(text.clean(where), room))

    def key(self, app, key):
        if key == "\x1b":
            app.do(self.close)
        elif key in ("\n", "\r", curses.KEY_ENTER):
            if self.typed.strip():
                # 상대 경로는 홈에서 시작한다. Claude Code도 링크를 푼 경로로 기록한다.
                path = os.path.join(os.path.expanduser("~"), os.path.expanduser(self.typed.strip()))
                app.do(partial(self.open, cwd=os.path.realpath(path)))
        elif key in ("\x7f", "\b", curses.KEY_BACKSPACE):
            self.typed = self.typed[:-1]
            app.notice = ""
        elif key == "\x15":  # Ctrl+U
            self.typed = ""
            app.notice = ""
        elif isinstance(key, str) and key.isprintable():
            self.typed += key
            app.notice = ""

    def open(self, app, cwd):
        actions.new_session(app, cwd)
        self.close(app)

    def close(self, app):
        app.page = self.back
