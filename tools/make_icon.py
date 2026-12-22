"""生成窗口/exe 图标 assets/icon.ico:与网页左上角的蓝色品牌图标(templates/index.html)同款。

蓝底 #2563eb + 白色"图片"线稿,用 Pillow 超采样绘制。需要重新生成时运行:python tools/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"
BLUE = (37, 99, 235, 255)  # --color-primary
WHITE = (255, 255, 255, 255)
SIZES = [16, 24, 32, 48, 64, 128, 256]
BASE = 1024  # 超采样画布
GLYPH = 0.62  # 线稿占图标边长的比例(网页上是 18/32,图标里放大一点更清楚)


def render() -> Image.Image:
    img = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, BASE - 1, BASE - 1), radius=int(BASE * 0.22), fill=BLUE)

    s = BASE * GLYPH / 24  # 24x24 的 SVG 坐标 -> 像素
    ox = oy = BASE * (1 - GLYPH) / 2
    w = max(1, round(2 * s))

    def p(x, y):
        return ox + x * s, oy + y * s

    def line(points):
        pts = [p(*q) for q in points]
        d.line(pts, fill=WHITE, width=w, joint="curve")
        r = w / 2
        for x, y in (pts[0], pts[-1]):  # 圆头端点
            d.ellipse((x - r, y - r, x + r, y + r), fill=WHITE)

    # <rect x=3 y=4 width=18 height=16 rx=2>
    d.rounded_rectangle((*p(3, 4), *p(21, 20)), radius=2 * s, outline=WHITE, width=w)
    # <circle cx=9 cy=10 r=1.6>
    cx, cy = p(9, 10)
    r = 1.6 * s + w / 2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=WHITE, width=w)
    # <path d="M4 18l5-5 4 4 3-3 4 4">
    line([(4, 18), (9, 13), (13, 17), (16, 14), (20, 18)])
    return img


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    render().save(OUT, format="ICO", sizes=[(n, n) for n in SIZES])
    print("written", OUT)


if __name__ == "__main__":
    main()
