#!/usr/bin/env python3
"""README의 그림을 모두 다시 만든다: python tools/readme/make.py [ccdesk 폴더]

폴더를 안 적으면 이 저장소의 ccdesk를 쓴다. Pillow가 필요하다.
화면을 적는 일은 Linux에서만 된다. Windows에서는 그 부분만 WSL에서 돈다.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.dont_write_bytecode = True


def linux(path):
    path = pathlib.Path(path).resolve()
    return "/mnt/%s%s" % (path.drive[0].lower(), path.as_posix()[2:]) if os.name == "nt" else str(path)


def main():
    import pictures
    checkout = sys.argv[1] if len(sys.argv) > 1 else ROOT
    images = ROOT / "docs" / "images"
    images.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ccdesk-readme-") as temp:
        record = pathlib.Path(temp) / "film.json"
        python = ["wsl.exe", "-e", "python3"] if os.name == "nt" else [sys.executable]
        subprocess.run([*python, linux(HERE / "capture.py"), linux(checkout), linux(record)], check=True)
        data = json.loads(record.read_text("utf-8"))
    pictures.still(data, images / "screen.png")
    pictures.Film(data).save(images / "demo.webp")
    for path in sorted(images.iterdir()):
        print("%s  %.2f MB" % (path, path.stat().st_size / 1e6))


if __name__ == "__main__":
    main()
