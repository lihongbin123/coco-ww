r"""coco-ww 启动图标 icons\icon.ico: 抱椰子的小人放进「协奏头像框」(战斗里队伍头像外那圈金色协奏能量环)。

    python\python.exe -X utf8 tools\make_launcher_icon.py [icons\icon.png] [icons\icon.ico]

桌面快捷方式用这个图标 (src/desktop_shortcut.py)。小人取 icons\icon.png (tools\make_icon.py 画的那张)。
画法: 拼 SVG, 用本机 Chrome / Edge 无头模式截透明底 1024 图, 再缩到各个尺寸。
- 40 及以上: 完整的头像框 (墨色外圈、金色协奏环和环头的菱形火花、两侧小菱形);
- 32 及以下: 外圈那些细东西缩下来就糊成一片, 只留一道金边, 人物放大占满圆。
"""
import base64
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BIG_SIZES = (256, 128, 64, 48, 40)
SMALL_SIZES = (32, 24, 20, 16)

GOLD, GOLD_L, INK = "#D9B56C", "#F3DFA6", "#0A0D13"
RING_GOLD = "#E3C27A"

# 图标原图 (300x300) 里: 大图露出以 (150,146) 为圆心、半径 146 的一圈 (差不多整张);
# 小图收紧一点: 帽檐的蓝、整张脸、椰子口都在里面, 圆心 (156,166)、半径 128
SMALL_VIEW = (156, 166, 128)
# 小尺寸外圈, 单位是最终像素: (墨色边, 金边)
SMALL_RING = {32: (0.6, 1.6), 24: (0.5, 1.3), 20: (0.5, 1.2), 16: (0.5, 1.0)}

BROWSERS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


def n(v):
    s = f"{v:.2f}".rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def point(cx, cy, r, deg):
    a = math.radians(deg)
    return cx + r * math.cos(a), cy + r * math.sin(a)


def poly(pts):
    return "M" + " L".join(f"{n(x)},{n(y)}" for x, y in pts) + " Z"


def arc_path(cx, cy, r, a0, a1):
    x0, y0 = point(cx, cy, r, a0)
    x1, y1 = point(cx, cy, r, a1)
    large = 1 if (a1 - a0) % 360 > 180 else 0
    return f"M{n(x0)},{n(y0)} A{n(r)},{n(r)} 0 {large} 1 {n(x1)},{n(y1)}"


def lerp_hex(c0, c1, t):
    a = [int(c0[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def diamond(x, y, s, fill, rot=0.0, ratio=0.6):
    pts = [(s, 0), (0, s * ratio), (-s, 0), (0, -s * ratio)]
    c, si = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return f'<path d="{poly([(x + px * c - py * si, y + px * si + py * c) for px, py in pts])}" fill="{fill}"/>'


DEFS = ('<filter id="ol" x="-15%" y="-15%" width="130%" height="130%" color-interpolation-filters="sRGB">'
        '<feMorphology in="SourceAlpha" operator="dilate" radius="9" result="d1"/>'
        '<feFlood flood-color="#E8C97F"/><feComposite in2="d1" operator="in" result="gold"/>'
        '<feMorphology in="SourceAlpha" operator="dilate" radius="17" result="d2"/>'
        f'<feFlood flood-color="{INK}"/><feComposite in2="d2" operator="in" result="dark"/>'
        '<feMerge><feMergeNode in="dark"/><feMergeNode in="gold"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
        '<radialGradient id="navy" gradientUnits="userSpaceOnUse" cx="512" cy="420" r="560">'
        '<stop offset="0" stop-color="#2A3650"/><stop offset="0.55" stop-color="#151C2A"/><stop offset="1" stop-color="#0A0D13"/>'
        '</radialGradient>')


def svg(body, clip):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">'
            f'<defs>{DEFS}{clip}</defs>\n{body}\n</svg>')


def big_svg(img):
    cx, cy = 512, 516
    clip = f'<clipPath id="c"><circle cx="{cx}" cy="{cy}" r="400"/></clipPath>'
    b = [f'<circle cx="{cx}" cy="{cy}" r="486" fill="{INK}"/>',
         f'<circle cx="{cx}" cy="{cy}" r="404" fill="url(#navy)"/>',
         f'<g clip-path="url(#c)"><g filter="url(#ol)"><image href="{img}" x="102" y="118" width="820" height="820"/></g></g>',
         f'<circle cx="{cx}" cy="{cy}" r="404" fill="none" stroke="{GOLD_L}" stroke-opacity="0.75" stroke-width="5"/>',
         f'<circle cx="{cx}" cy="{cy}" r="448" fill="none" stroke="#FFFFFF" stroke-opacity="0.1" stroke-width="28"/>']
    # 协奏能量环: 从暗金渐变到亮金, 环头一颗菱形火花
    a0, a1, steps = -52, 228, 70
    for k in range(steps):
        t0 = a0 + (a1 - a0) * k / steps
        t1 = a0 + (a1 - a0) * (k + 1) / steps + (0.4 if k < steps - 1 else 0)
        f = (k + 1) / steps
        b.append(f'<path d="{arc_path(cx, cy, 448, t0, t1)}" fill="none" stroke="{lerp_hex("#C9A35A", GOLD_L, f ** 1.1)}" '
                 f'stroke-opacity="{n(0.75 + 0.25 * f)}" stroke-width="28"/>')
    hx, hy = point(cx, cy, 448, a1 + 7)
    b.append(f'<circle cx="{n(hx)}" cy="{n(hy)}" r="40" fill="{GOLD_L}" fill-opacity="0.12"/>')
    b.append(f'<circle cx="{n(hx)}" cy="{n(hy)}" r="24" fill="{GOLD_L}" fill-opacity="0.25"/>')
    b.append(diamond(hx, hy, 36, "#FFF7DD", rot=a1 + 7 + 90, ratio=0.5))
    b.append(f'<circle cx="{cx}" cy="{cy}" r="486" fill="none" stroke="{GOLD}" stroke-opacity="0.45" stroke-width="4"/>')
    for a in (0, 180):
        x, y = point(cx, cy, 486, a)
        b.append(diamond(x, y, 16, GOLD_L, rot=a))
    return svg("\n".join(b), clip)


def small_svg(img, size):
    unit = 1024 / size  # 1 个最终像素
    dark, gold = SMALL_RING[size]
    r_out = 512 - 0.15 * unit
    r_gold = r_out - dark * unit
    r_char = r_gold - gold * unit
    vx, vy, vr = SMALL_VIEW
    k = r_char / vr
    clip = f'<clipPath id="c"><circle cx="512" cy="512" r="{n(r_char + 0.5 * unit)}"/></clipPath>'
    b = [f'<circle cx="512" cy="512" r="{n(r_out)}" fill="{INK}"/>',
         f'<circle cx="512" cy="512" r="{n(r_gold)}" fill="{RING_GOLD}"/>',
         f'<circle cx="512" cy="512" r="{n(r_char)}" fill="url(#navy)"/>',
         f'<g clip-path="url(#c)"><image href="{img}" x="{n(512 - vx * k)}" y="{n(512 - vy * k)}" '
         f'width="{n(300 * k)}" height="{n(300 * k)}"/></g>',
         # 金边压在人物外沿上, 圆边干净
         f'<circle cx="512" cy="512" r="{n(r_char + 0.25 * unit)}" fill="none" stroke="{RING_GOLD}" stroke-width="{n(0.5 * unit)}"/>']
    return svg("\n".join(b), clip)


def find_browser():
    for path in BROWSERS:
        if path and os.path.isfile(path):
            return path
    for name in ("chrome", "msedge"):
        if found := shutil.which(name):
            return found
    sys.exit("没找到 Chrome 或 Edge, 画不了 (要用它们的无头模式把 SVG 截成图)")


def render(browser, svg_text, png_path, work):
    html = Path(work) / (Path(png_path).stem + ".html")
    html.write_text('<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:transparent}'
                    'svg{display:block}</style></head><body>' + svg_text + '</body></html>', encoding="utf-8")
    profile = Path(work) / ("profile-" + Path(png_path).stem)
    subprocess.run([browser, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    f"--user-data-dir={profile}", "--no-first-run", "--default-background-color=00000000",
                    "--window-size=1024,1024", f"--screenshot={png_path}", html.resolve().as_uri()],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=True)
    image = Image.open(png_path).convert("RGBA")
    if image.size != (1024, 1024) or image.getextrema()[3][0] != 0:
        sys.exit(f"{png_path} 截出来不对: {image.size}, 要 1024 透明底")
    return image


def build(src, out):
    img = "data:image/png;base64," + base64.b64encode(Path(src).read_bytes()).decode()
    browser = find_browser()
    frames = {}
    with tempfile.TemporaryDirectory() as work:
        big = render(browser, big_svg(img), os.path.join(work, "big.png"), work)
        for size in BIG_SIZES:
            frames[size] = big.resize((size, size), Image.LANCZOS)
        for size in SMALL_SIZES:
            small = render(browser, small_svg(img, size), os.path.join(work, f"small{size}.png"), work)
            frames[size] = small.resize((size, size), Image.LANCZOS)
    order = sorted(frames, reverse=True)
    frames[order[0]].save(out, format="ICO", sizes=[(s, s) for s in order],
                          append_images=[frames[s] for s in order[1:]])
    return frames


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "icons" / "icon.png")
    out = sys.argv[2] if len(sys.argv) > 2 else str(ROOT / "icons" / "icon.ico")
    build(src, out)
    print("saved", out)
