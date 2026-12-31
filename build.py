#!/usr/bin/env python3
"""소스를 실행 파일 하나로 묶는다: python3 build.py [만들 파일]"""
import pathlib
import sys
import zipapp

HERE = pathlib.Path(__file__).resolve().parent


def build(target):
    target = pathlib.Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    zipapp.create_archive(HERE / "src", target, interpreter="/usr/bin/env python3",
                          filter=lambda p: "__pycache__" not in p.parts, compressed=True)
    return target


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else HERE / "dist" / "ccdesk"))
