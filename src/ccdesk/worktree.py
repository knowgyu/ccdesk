"""git worktree에서 한 대화가 원래 어느 폴더의 것인지."""
import functools
import os
import re


@functools.lru_cache(None)
def locate(cwd):
    """(목록에서 묶을 폴더, worktree 이름). worktree가 아니면 (cwd, "")."""
    root = cwd
    while root != os.path.dirname(root):
        git = os.path.join(root, ".git")
        if os.path.isdir(git):
            break
        main = _main(git, root)
        if main:
            return _join(main, cwd[len(root):]), os.path.basename(root)
        root = os.path.dirname(root)
    # Claude Code가 만든 worktree는 지워진 뒤에도 경로로 안다.
    found = re.fullmatch(r"(.+)/\.claude/worktrees/([^/]+)(/.*)?", cwd)
    return (_join(found[1], found[3] or ""), found[2]) if found else (cwd, "")


def _main(git, root):
    """worktree의 .git 파일이 가리키는 원래 저장소. 아니면 빈 글자."""
    try:
        with open(git, encoding="utf-8") as f:
            to = re.match(r"gitdir: (.+)", f.read(4096))
    except (OSError, ValueError):
        return ""
    found = to and re.fullmatch(r"(.+)/\.git/worktrees/[^/]+", os.path.normpath(os.path.join(root, to[1])))
    return found[1] if found else ""


def _join(main, rest):
    folder = main + rest
    return folder if os.path.isdir(folder) else main
