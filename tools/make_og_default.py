"""サイト既定の OGP 画像 static/og-default.jpg(1200x630、JPEG)を作る。

白地に「ミジログ」と説明文 1 行(hugo.toml の params.description の前半)。
フォントは Windows の游ゴシック、無ければメイリオ。

    python tools/make_og_default.py
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "og-default.jpg"
W, H = 1200, 630
FONTS_BOLD = [r"C:\Windows\Fonts\YuGothB.ttc", r"C:\Windows\Fonts\meiryob.ttc"]
FONTS_REG = [r"C:\Windows\Fonts\YuGothM.ttc", r"C:\Windows\Fonts\meiryo.ttc"]


def load_font(paths: list[str], size: int) -> ImageFont.FreeTypeFont:
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    sys.exit(f"フォントが見つからない: {paths}")


def tagline() -> str:
    """説明文の前半(最初の句点まで)。"""
    conf = tomllib.loads((ROOT / "hugo.toml").read_text(encoding="utf-8"))
    desc = conf["params"]["description"]
    return desc.split("。")[0] + "。"


def main() -> None:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    title_font = load_font(FONTS_BOLD, 140)
    sub_font = load_font(FONTS_REG, 40)
    title, sub = "ミジログ", tagline()
    tb = d.textbbox((0, 0), title, font=title_font)
    sb = d.textbbox((0, 0), sub, font=sub_font)
    th, sh, gap = tb[3] - tb[1], sb[3] - sb[1], 60
    top = (H - th - gap - sh) // 2
    d.text(((W - (tb[2] - tb[0])) // 2 - tb[0], top - tb[1]), title, font=title_font, fill="#222222")
    d.text(((W - (sb[2] - sb[0])) // 2 - sb[0], top + th + gap - sb[1]), sub, font=sub_font, fill="#555555")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, "JPEG", quality=90)  # EXIF は付けない
    print(OUT)


if __name__ == "__main__":
    main()
