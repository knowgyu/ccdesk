"""화면의 줄 하나를 이루는 것들. 여러 화면이 같이 쓴다."""
import os
from collections import namedtuple

# 동작은 app 하나를 받는 함수다. note는 오른쪽의 흐린 글자, buttons는 오른쪽 끝의 단추다.
# key는 키보드로 고른 줄을 다시 그릴 때 알아보는 이름이다. 없으면 글자로 알아본다.
# menu는 우클릭 메뉴에 나올 단추들이다. 없으면 화면의 menu가 나온다.
# mark_at은 표시를 쓰는 칸이다. 2면 글자가 그만큼 밀리고, 더 앞이면 글자는 제자리다.
Row = namedtuple("Row", "text action style mark mark_style note buttons key menu mark_at",
                 defaults=(None, "", "", "", "", (), None, (), 2))
# always가 아니면 마우스를 올린 줄에서만 보인다.
Button = namedtuple("Button", "label action always", defaults=(False,))


def folder_name(cwd):
    return os.path.basename(cwd.rstrip("/")) or cwd


def ago(seconds):
    for size, unit in ((365 * 86400, "년"), (30 * 86400, "달"), (7 * 86400, "주"),
                       (86400, "일"), (3600, "시간"), (60, "분")):
        if seconds >= size:
            return "%d%s" % (seconds // size, unit)
    return "방금"
