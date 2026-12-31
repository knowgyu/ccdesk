"""터미널에서 차지하는 폭. 한글은 두 칸이다."""
import os
import unicodedata


def clean(s):
    s = unicodedata.normalize("NFC", s).replace("\ufe0f", "")
    return "".join(c if c.isprintable() else " " for c in s)


def short(path):
    """홈 폴더를 ~로 줄인 경로."""
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if (path + "/").startswith(home + "/") else path


def width(s):
    return sum(map(_cell, s))


def cut(s, n):
    """n칸에 맞춰 자르고 끝에 …를 붙인다."""
    if width(s) <= n:
        return s
    out = _take(s, n - 1)
    return out + "…" if n > 0 else ""


def tail(s, n):
    """n칸에 맞춰 앞을 자르고 …를 붙인다. 경로처럼 끝이 중요한 글자에 쓴다."""
    if width(s) <= n:
        return s
    while s and width(s) > n - 1:
        s = s[1:]
    return "…" + s if n > 0 else ""


def pad(s, n):
    s = cut(s, n)
    return s + " " * (n - width(s))


def wrap(s, n):
    lines = []
    while s:
        head = _take(s, n) or s[0]
        if len(head) < len(s) and " " in head:
            head = head[:head.rindex(" ") + 1]
        lines.append(head.rstrip())
        s = s[len(head):].lstrip()
    return lines


def _take(s, n):
    used = 0
    for i, c in enumerate(s):
        used += _cell(c)
        if used > n:
            return s[:i]
    return s


def _cell(c):
    if unicodedata.combining(c) or unicodedata.category(c) in ("Mn", "Me"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in "WF" else 1
