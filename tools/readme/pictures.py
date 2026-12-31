"""적어 둔 화면으로 데모와 설명 그림을 그린다."""
import bisect
import functools

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import term

FPS = 25
CELL = 24  # 두 배 크기로 그린 뒤 줄여서 글자를 또렷하게 한다
W, SIDE, BAND = 1280, 16, 100
CARD, INK = (17, 18, 25), (238, 240, 246)
BLUE, YELLOW, GREEN = (133, 183, 235), (242, 207, 122), (143, 214, 148)
FADE = 0.4  # 끝 화면이 첫 화면으로 넘어가는 시간
# 카메라: (배율, 가로 위치, 세로 위치). 위치는 0이 왼쪽과 위, 1이 오른쪽과 아래다.
WHOLE, LIST, RIGHT = (1.0, 0.0, 0.0), (1.75, 0.0, 0.0), (1.85, 1.0, 1.0)

# (이 장면부터, 문구). 문구 조각마다 색을 준다.
CAPTIONS = [
    ("오기", [("지난 대화를 누르면 이어서 열려요", INK)]),
    ("일하기", [("대화를 옮겨도 하던 일은 계속돼요", INK)]),
    ("끝남", [("끝나면 ", INK), ("●", GREEN), (", 답이 필요하면 ", INK), ("!", YELLOW), ("가 떠요", INK)]),
    ("나누러 가기", [("둘로 나눠 나란히 볼 수 있어요", INK)]),
    ("답할 대화 열기", [("!", YELLOW), (" 대화를 열어 바로 답해요", INK)]),
    ("다시 일하기", [("답하면 하던 일을 이어서 해요", INK)]),
]
SHOTS = [("오기", LIST), ("이어 열기", WHOLE), ("끝남", LIST), ("나누러 가기", WHOLE),
         ("답할 대화 열기", RIGHT), ("다시 일하기", LIST)]


def ease(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def rounded(size, radius=20):
    big = Image.new("L", (size[0] * 4, size[1] * 4), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * 4, fill=255)
    return big.resize(size, Image.LANCZOS)


@functools.lru_cache(None)
def arrow(size):
    """마우스 포인터. 끝이 왼쪽 위 (pad, pad)에 온다."""
    k, pad = 4, 6
    points = [(0, 0), (0, 17), (4, 13.3), (6.7, 19.5), (9.4, 18.3), (6.8, 12.3), (12.2, 12)]
    points = [((x * size / 20 + pad) * k, (y * size / 20 + pad) * k) for x, y in points]
    image = Image.new("RGBA", ((size + 2 * pad) * k,) * 2)
    d = ImageDraw.Draw(image)
    d.line([*points, points[0], points[1]], fill=(12, 13, 18, 255), width=int(size / 20 * 3 * k), joint="curve")
    d.polygon(points, fill=(255, 255, 255, 255))
    return image.resize((size + 2 * pad,) * 2, Image.LANCZOS), pad


def put_pointer(image, x, y, size=36):
    pointer, pad = arrow(size)
    image.paste(pointer, (round(x) - pad, round(y) - pad), pointer)


def words(parts, size):
    """여러 색 조각을 한 줄로."""
    f = term.font("sans", size)
    image = Image.new("RGBA", (round(sum(f.getlength(t) for t, _ in parts)) + 4, round(size * 1.5)))
    d, x = ImageDraw.Draw(image), 2
    for text, colour in parts:
        d.text((x, size * 1.1), text, font=f, fill=colour, anchor="ls")
        x += f.getlength(text)
    return image


class Film:
    def __init__(self, data):
        self.data = data
        self.grid = term.Grid(data["cols"], data["rows"], CELL)
        self.starts, at = {}, 0.0
        for beat in data["beats"]:
            self.starts[beat["name"]] = at
            at += beat["seconds"]
        self.seconds = at
        self.times = [f["t"] for f in data["frames"]]
        self.view = W - 2 * SIDE, round((W - 2 * SIDE) * self.grid.size[1] / self.grid.size[0])
        self.size = W, BAND + self.view[1] + SIDE
        self.captions = [(self.starts[n], words(parts, 54)) for n, parts in CAPTIONS]

    def real(self, t):
        """영상의 시각을 기록한 시각으로. 기다린 시간이 길었던 장면만 빨라진다."""
        for beat in self.data["beats"]:
            if t < beat["seconds"]:
                return beat["from"] + t / beat["seconds"] * (beat["to"] - beat["from"])
            t -= beat["seconds"]
        return self.data["beats"][-1]["to"]

    def filmed(self, real):
        """기록한 시각을 영상의 시각으로."""
        beat = next(b for b in self.data["beats"] if real < b["to"])
        return self.starts[beat["name"]] + (real - beat["from"]) / (beat["to"] - beat["from"]) * beat["seconds"]

    def camera(self, t):
        now = SHOTS[0][1]
        for name, goal in SHOTS[1:]:
            p = ease((t - self.starts[name]) / 0.44)
            now = [a + (b - a) * p for a, b in zip(now, goal)]
        return now

    def pointer(self, real):
        x, y = self.data["moves"][0]["a"]
        for m in self.data["moves"]:
            if real >= m["from"]:
                p = ease((real - m["from"]) / (m["to"] - m["from"]))
                x, y = (a + (b - a) * p for a, b in zip(m["a"], m["b"]))
        return x, y

    @functools.lru_cache(8)
    def screen(self, i):
        return self.grid.draw(self.data["frames"][i])

    def draw(self, t):
        real, (zoom, across, down) = self.real(t), self.camera(t)
        image = Image.new("RGB", self.size, CARD)
        self.caption(image, t)
        screen = self.screen(max(0, bisect.bisect_right(self.times, real) - 1))
        wide, high = self.grid.size[0] / zoom, self.grid.size[1] / zoom
        left, top = (self.grid.size[0] - wide) * across, (self.grid.size[1] - high) * down
        box = left, top, left + wide, top + high
        stage = screen.resize(self.view, Image.LANCZOS, box=box)
        scale = self.view[0] / self.grid.size[0] * zoom
        x, y = self.pointer(real)
        x, y = ((x + 0.5) * self.grid.w - left) * scale, ((y + 0.5) * self.grid.h - top) * scale
        for click in self.data["clicks"]:
            p = (t - self.filmed(click)) / 0.36
            if 0 <= p < 1:
                ring, r = Image.new("RGBA", self.view), 10 + 30 * ease(p)
                ImageDraw.Draw(ring).ellipse((x - r, y - r, x + r, y + r), outline=(*BLUE, round(255 * (1 - p))), width=5)
                stage.paste(ring, (0, 0), ring)
        if any(0 <= t - self.filmed(e) < 0.6 for e in self.data["enters"]):
            self.enter(stage, across)
        put_pointer(stage, x, y)
        image.paste(stage, (SIDE, BAND), rounded(self.view, 10))
        return image

    def enter(self, stage, across):
        """누른 키를 잠깐 보인다. 오른쪽을 가까이 볼 때는 글자를 가리지 않게 왼쪽에 둔다."""
        d, x, y = ImageDraw.Draw(stage), 24 + (self.view[0] - 174) * (1 - across), self.view[1] - 240 + 68 * across
        d.rounded_rectangle((x, y, x + 126, y + 56), 10, fill=(58, 62, 82), outline=(110, 116, 145), width=2)
        d.text((x + 63, y + 28), "Enter", font=term.font("sans", 32), fill=INK, anchor="mm")

    def caption(self, image, t):
        start, text = next(c for c in reversed(self.captions) if c[0] <= t + 1e-6)
        p = 1 if start == 0 else ease((t - start) / 0.24)
        if p < 1:
            text = text.filter(ImageFilter.GaussianBlur(5 * (1 - p)))
            text.putalpha(text.getchannel("A").point(lambda a: round(a * p)))
        image.paste(text, ((W - text.width) // 2, round((BAND - text.height) / 2 + 8 * (1 - p))), text)

    def frames(self):
        first = self.draw(0)
        for i in range(round(self.seconds * FPS)):
            t = i / FPS
            yield Image.blend(self.draw(t), first, ease((t - self.seconds + FADE) / FADE))

    def save(self, path):
        """같은 그림이 이어지면 한 장으로 합친다."""
        mask, kept, last = rounded(self.size), [], None
        for image in self.frames():
            if last and not ImageChops.difference(last, image).getbbox():
                kept[-1][1] += 1000 // FPS
                continue
            last = image
            shown = image.convert("RGBA")
            shown.putalpha(mask)
            kept.append([shown, 1000 // FPS])
        first, *rest = [k[0] for k in kept]
        first.save(path, save_all=True, append_images=rest, duration=[k[1] for k in kept], loop=0,
                   quality=80, method=4, allow_mixed=True, kmin=60, kmax=200)


def spread(wanted, gap):
    """이름표가 겹치지 않게 세로 자리를 벌린다. 붙은 것끼리는 가운데를 맞춘다."""
    groups = []
    for y in wanted:
        groups.append([y])
        while len(groups) > 1 and _first(groups[-1], gap) - _last(groups[-2], gap) < gap:
            groups[-2:] = [groups[-2] + groups[-1]]
    return [_first(g, gap) + i * gap for g in groups for i in range(len(g))]


def _first(group, gap):
    return sum(group) / len(group) - (len(group) - 1) * gap / 2


def _last(group, gap):
    return _first(group, gap) + (len(group) - 1) * gap


def still(data, path):
    """화면의 부분마다 이름을 붙인 그림."""
    shot = data["stills"]["screen"]
    grid = term.Grid(*shot["size"], CELL)
    wide, left, top, bottom = 1600, 384, 112, 112
    view = wide - SIDE - left, round((wide - SIDE - left) * grid.size[1] / grid.size[0])
    k = view[0] / grid.size[0]
    stage = grid.draw(shot).resize(view, Image.LANCZOS)
    put_pointer(stage, (shot["pointer"][0] + 0.5) * grid.w * k, (shot["pointer"][1] + 0.5) * grid.h * k, 38)
    below = top + view[1]
    image = Image.new("RGB", (wide, below + bottom), CARD)
    image.paste(stage, (left, top), rounded(view, 10))
    d, f = ImageDraw.Draw(image), term.font("sans", 42)
    lines = [term.cells(*row)[0] for row in zip(shot["lines"], term.styles(shot["lines"]))]
    texts = ["".join(c[1] for c in line) for line in lines]
    borders = [x for x, char, *_ in lines[1] if char == "│"]

    def at(column, row):
        return left + column * grid.w * k, top + row * grid.h * k

    def row(text):
        """목록에서 text가 있는 줄."""
        return next(i for i, line in enumerate(texts) if text in line.split("│")[0])

    def leader(*points):
        d.line(points, fill=BLUE, width=3, joint="curve")

    # 왼쪽: 목록의 단추와 표시. 표시의 뜻은 화면에서 읽은 표시를 보고 고른다.
    named = [(row("+ 새 세션"), "새 대화 시작", INK), (row("◫"), "하나로/둘로 보기", INK),
             (next(i for i, line in enumerate(texts) if line[2:].startswith("shop-api")), "폴더", INK),
             (row("요약"), "대화 요약", INK)]
    meanings = {"●": ("안 볼 때 끝났어요", GREEN), "○": ("쉬고 있어요", INK), "!": ("내 답을 기다려요", YELLOW)}
    seen = set()
    for i, line in enumerate(texts):
        mark = line[2:3]
        meaning = ("작업 중이에요", BLUE) if "\u2801" <= mark <= "\u28ff" else meanings.get(mark)
        if meaning and meaning not in seen:
            seen.add(meaning)
            named.append((i, *meaning))
    if len(seen) < 4:
        raise SystemExit("설명 그림에 표시 네 가지가 다 있지 않아요")
    named.sort()
    places = spread([at(0, i + 0.5)[1] for i, *_ in named], 60)
    for (i, text, colour), y in zip(named, places):
        d.text((left - 62, y), text, font=f, fill=colour, anchor="rm")
        leader((left - 52, y), (left - 38, y), (left - 14, at(0, i + 0.5)[1]), (at(1.6, 0)[0], at(0, i + 0.5)[1]))

    # 위: 목록 접기와 입력되는 칸의 제목. 제목은 배경이 칠해진 글자다.
    x, y = at(next(c[0] for c in lines[1] if c[1] == "◂") + 0.5, 1.15)
    leader((x, y), (x, top - 28))
    d.text((x, top - 60), "목록 접기", font=f, fill=INK, anchor="mm")
    painted = [c for c in lines[0] if c[3] != term.BACK]
    x0, x1 = at(painted[0][0], 0)[0], at(painted[-1][0] + 1, 0)[0]
    leader((x0, top - 4), (x0, top - 18), (x1, top - 18), (x1, top - 4))
    leader(((x0 + x1) / 2, top - 18), ((x0 + x1) / 2, top - 30))
    d.text(((x0 + x1) / 2, top - 60), "제목이 파란 칸에 입력돼요", font=f, fill=INK, anchor="mm")

    # 아래: 끄기 단추와 Claude Code
    i = next(i for i, line in enumerate(texts) if "×" in line)
    column = next(c[0] for c in lines[i] if c[1] == "×")
    x, y = at(borders[0] - 0.35, i + 0.5)
    leader((at(column + 1.15, 0)[0], y), (x, y), (x, below + 28))
    d.text((x, below + 58), "대화 끄기", font=f, fill=INK, anchor="mm")
    x0, x1, y = at(borders[0] + 1, 0)[0], at(shot["size"][0], 0)[0] - 8, below + 20
    leader((x0, y - 12), (x0, y), (x1, y), (x1, y - 12))
    d.text(((x0 + x1) / 2, below + 58), "진짜 Claude Code 화면이에요", font=f, fill=INK, anchor="mm")
    shown = image.convert("RGBA")
    shown.putalpha(rounded(image.size))
    shown.save(path, optimize=True)
