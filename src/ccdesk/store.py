"""설정과 화면 상태를 저장하는 한 곳. 목록 프로세스와 `ccdesk set`이 쓴다."""
import json
import os
import sys
import traceback

# 새 설정은 여기에 기본값을 더한다. 저장된 값의 종류가 기본값과 다르면 기본값을 쓴다.
DEFAULTS = {
    "width": 34,
    "spacing": "wide",  # compact면 폴더 사이를 띄우지 않는다
    "folded_folders": [],  # 접은 폴더의 경로
    "folded": False,  # 목록을 가느다란 줄로 접었는지
    "summary": True,  # 목록 아래에 보고 있는 대화의 요약을 펴 둘지
    "ratio": 0.5,
    "pinned": [],  # 맨 위에 고정한 대화의 번호. 앞에 있는 것이 위에 나온다
    "archived": [],  # 보관한 대화의 번호
    "command": "claude",
}


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "ccdesk", "settings.json")


def log_path():
    return os.path.join(os.path.dirname(path()), "error.log")


def log_error():
    """마지막 오류 하나의 종류와 위치만 남긴다. 오류 문구에는 대화 내용이 섞일 수 있어서 적지 않는다."""
    kind, _, where = sys.exc_info()
    try:
        os.makedirs(os.path.dirname(log_path()), exist_ok=True)
        with open(log_path(), "w", encoding="utf-8") as f:
            f.write("".join(traceback.format_tb(where)) + kind.__name__ + "\n")
    except OSError:
        pass


_kept = {}  # 저장하지 못한 값. 이번 실행 동안만 쓴다.
_failure = ""


def get(name):
    value = {**(_read() or {}), **_kept}.get(name)
    default = DEFAULTS[name]
    return value if type(value) is type(default) else default


def put(name, value):
    global _failure
    _kept[name] = value
    data = _read()
    if data is None:
        return  # 사용자가 적은 것을 지우지 않는다.
    real = os.path.realpath(path())
    try:
        os.makedirs(os.path.dirname(real), exist_ok=True)
        with open(real + ".tmp", "w", encoding="utf-8") as f:
            json.dump({**data, **_kept}, f, ensure_ascii=False, indent=2)
        os.replace(real + ".tmp", real)
    except OSError as e:
        _failure = "설정을 저장하지 못했어요: " + (e.strerror or "")
    else:
        _kept.clear()
        _failure = ""


def trouble():
    """설정 파일에 문제가 있으면 그 안내. 없으면 빈 글자."""
    if _read() is None:
        return "설정 파일을 읽지 못했어요. 고칠 때까지 바꾼 것은 저장하지 않아요."
    return _failure


def _read():
    """파일에 있는 값들. 파일이 있는데 읽을 수 없으면 None."""
    try:
        with open(path(), encoding="utf-8-sig") as f:
            data = json.load(f)
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None
