"""tmux가 준 화면 글자와 색 신호를 그림으로 그린다. 글자는 칸에 정확히 맞춘다."""
import functools
import os
import pathlib
import re
import unicodedata

from PIL import Image, ImageDraw, ImageFont

HOME = pathlib.Path.home()
# 앞에서부터 있는 것을 쓴다. 다른 글꼴은 환경 변수로 준다.
MONO = [os.environ.get("CCDESK_README_MONO", ""),
        *map(str, HOME.glob("AppData/Local/Microsoft/Windows/Fonts/D2Coding*.tt?")),
        *map(str, HOME.glob(".local/share/fonts/**/D2Coding*.tt?")),
        "C:/Windows/Fonts/D2Coding.ttf", "/usr/share/fonts/truetype/nanum/NanumGothicCoding.ttf",
        str(HOME / ".local/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
SYMBOL = ["C:/Windows/Fonts/seguisym.ttf", "C:/Windows/Fonts/CascadiaMono.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]
SANS = [os.environ.get("CCDESK_README_SANS", ""), "C:/Windows/Fonts/Pretendard-Medium.otf",
        *map(str, HOME.glob(".local/share/fonts/**/Pretendard-Medium.otf")), "C:/Windows/Fonts/malgun.ttf",
        str(HOME / ".local/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]

BACK, TEXT = (24, 25, 33), (205, 209, 220)
BASIC = [(30, 31, 40), (224, 108, 117), (143, 214, 148), (242, 207, 122), (108, 160, 235), (198, 140, 220),
         (110, 200, 205), (200, 204, 216), (110, 115, 135), (240, 130, 140), (165, 230, 170), (250, 220, 150),
         (140, 185, 250), (215, 165, 235), (140, 220, 225), (240, 242, 248)]


@functools.lru_cache(None)
def font(kind, size):
    paths = {"mono": MONO, "symbol": SYMBOL, "sans": SANS}[kind]
    path = next((p for p in paths if p and os.path.exists(p)), None)
    if not path:
        raise SystemExit("한글이 있는 글꼴이 없어요. CCDESK_README_MONO와 CCDESK_README_SANS에 파일 경로를 적어 주세요.")
    return ImageFont.truetype(path, size)


@functools.lru_cache(None)
def has(kind, char):
    f = font(kind, 40)
    return bytes(f.getmask(char)) != bytes(f.getmask("\U0010fffe"))


def colour256(n):
    if n < 16:
        return BASIC[n]
    if n > 231:
        return (8 + 10 * (n - 232),) * 3
    n -= 16
    return tuple(0 if v == 0 else 55 + 40 * v for v in (n // 36, n // 6 % 6, n % 6))


def width(char):
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


PLAIN = None, None, False, False, False


@functools.lru_cache(4000)
def cells(line, style=PLAIN):
    """(칸, 글자, 글자색, 배경색, 굵게)의 목록과, 줄이 끝났을 때의 색 상태."""
    fg, bg, bold, dim, reverse = style
    x, found = 0, []
    for codes, char in re.findall(r"\x1b\[([\d;:]*)m|(.)", re.sub(r"\x1b\].*?(\x1b\\|\a)|[\x0e\x0f]", "", line)):
        if char:
            a, b = fg or TEXT, bg or BACK
            if reverse:
                a, b = b, a
            if dim:
                a = tuple((p * 3 + q * 2) // 5 for p, q in zip(a, b))
            found.append((x, char, a, b, bold))
            x += width(char)
            continue
        numbers = [int(c or 0) for c in codes.replace(":", ";").split(";")]
        while numbers:
            n = numbers.pop(0)
            if n == 0:
                fg = bg = None
                bold = dim = reverse = False
            elif n in (1, 2, 7):
                bold, dim, reverse = bold or n == 1, dim or n == 2, reverse or n == 7
            elif n == 22:
                bold = dim = False
            elif n == 27:
                reverse = False
            elif n in (38, 48):
                kind = numbers.pop(0)
                value = colour256(numbers.pop(0)) if kind == 5 else tuple(numbers.pop(0) for _ in range(3))
                fg, bg = (value, bg) if n == 38 else (fg, value)
            elif n in (39, 49):
                fg, bg = (None, bg) if n == 39 else (fg, None)
            elif 30 <= n <= 37 or 90 <= n <= 97:
                fg = BASIC[n - 30 if n < 90 else n - 82]
            elif 40 <= n <= 47 or 100 <= n <= 107:
                bg = BASIC[n - 40 if n < 100 else n - 92]
    return found, (fg, bg, bold, dim, reverse)


def styles(lines):
    """줄마다 시작할 때의 색 상태. tmux는 앞줄과 같은 색이면 색 신호를 다시 보내지 않는다."""
    out = [PLAIN]
    for line in lines:
        out.append(cells(line, out[-1])[1])
    return out


class Grid:
    """cell 폭으로 화면을 그린다. 바뀐 줄만 다시 그린다."""

    def __init__(self, cols, rows, cell):
        self.w, self.h, self.cols, self.rows = cell, round(cell * 2.3), cols, rows
        self.size = cols * self.w, rows * self.h
        self.line = functools.lru_cache(4000)(self._line)

    def draw(self, frame):
        image = Image.new("RGB", self.size, BACK)
        lines = frame["lines"][:self.rows]
        for y, row in enumerate(zip(lines, styles(lines))):
            image.paste(self.line(*row), (0, y * self.h))
        x, y, shown = frame["cursor"]
        if shown:
            ImageDraw.Draw(image).rectangle((x * self.w, y * self.h + 4, (x + 1) * self.w - 1, (y + 1) * self.h - 5),
                                            fill=(200, 204, 216))
        return image

    def _line(self, line, style):
        image = Image.new("RGB", (self.size[0], self.h), BACK)
        d = ImageDraw.Draw(image)
        found, _ = cells(line, style)
        for x, char, _, bg, _ in found:
            if bg != BACK:
                d.rectangle((x * self.w, 0, (x + width(char)) * self.w - 1, self.h), fill=bg)
        for x, char, fg, _, bold in found:
            if char != " ":
                self._char(d, x * self.w, char, fg, bold)
        return image

    def _char(self, d, x, char, fg, bold):
        w, h = self.w, self.h
        if self._shape(d, x, char, fg):
            return
        kind = "mono" if has("mono", char) else "symbol"
        size, room = 2 * w, w * max(1, width(char))
        f = font(kind, size)
        # 두 칸 폭으로 만든 기호는 한 칸에 맞춰 줄인다.
        while f.getlength(char) > room * 1.02 and size > 6:
            size -= 1
            f = font(kind, size)
        d.text((x + (room - f.getlength(char)) / 2, h * 0.735), char, font=f, fill=fg, anchor="ls",
               stroke_width=w / 28 if bold else 0, stroke_fill=fg)

    def _shape(self, d, x, char, fg):
        """선과 네모는 옆 칸과 이어지게 직접 그린다."""
        w, h = self.w, self.h
        line = max(1, round(w / 9))
        cx, cy = x + w // 2, h // 2
        lines = {"─": "lr", "│": "ud", "┬": "lrd", "┴": "lru", "├": "udr", "┤": "udl", "┼": "lrud",
                 "╭": "rd", "╮": "ld", "╰": "ru", "╯": "lu", "┌": "rd", "┐": "ld", "└": "ru", "┘": "lu"}
        if char in lines:
            for side in lines[char]:
                box = {"l": (x, cy, cx, cy), "r": (cx, cy, x + w, cy), "u": (cx, 0, cx, cy),
                       "d": (cx, cy, cx, h)}[side]
                d.rectangle((box[0] - (side in "ud") * (line // 2), box[1] - (side in "lr") * (line // 2),
                             box[2] + (side in "ud") * (line // 2), box[3] + (side in "lr") * (line // 2)), fill=fg)
            return True
        # 왼위 1, 오른위 2, 왼아래 4, 오른아래 8
        quarters = {"█": 15, "▀": 3, "▄": 12, "▌": 5, "▐": 10, "▘": 1, "▝": 2, "▖": 4, "▗": 8,
                    "▛": 7, "▜": 11, "▙": 13, "▟": 14, "▚": 9, "▞": 6}
        if char in quarters:
            for i in range(4):
                if quarters[char] >> i & 1:
                    left, top = x + (i % 2) * w // 2, (i // 2) * h // 2
                    d.rectangle((left, top, left + (w + 1) // 2 - 1, top + (h + 1) // 2 - 1), fill=fg)
            return True
        if "\u2800" <= char <= "\u28ff":  # 돌아가는 표시. 점을 세로 네 칸, 가로 두 칸에 찍는다.
            for bit, (i, j) in enumerate([(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3)]):
                if ord(char) >> bit & 1:
                    px, py, r = x + w * (0.27 + 0.46 * i), h * (0.27 + 0.155 * j), w * 0.14
                    d.ellipse((px - r, py - r, px + r, py + r), fill=fg)
            return True
        if char in "◂▸":
            a, b = (x + w * 0.9, x + w * 0.1) if char == "◂" else (x + w * 0.1, x + w * 0.9)
            d.polygon([(a, h * 0.32), (a, h * 0.68), (b, h * 0.5)], fill=fg)
            return True
        if char == "⏸":
            for left in (0.12, 0.6):
                d.rectangle((x + w * left, h * 0.34, x + w * (left + 0.26), h * 0.68), fill=fg)
            return True
        if char == "⎿":
            d.rectangle((x + w * 0.3, 0, x + w * 0.3 + line - 1, cy), fill=fg)
            d.rectangle((x + w * 0.3, cy, x + w, cy + line - 1), fill=fg)
            return True
        return False
