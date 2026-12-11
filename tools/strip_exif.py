"""JPEG から EXIF・XMP・IPTC・コメント(撮影日時・位置情報・機種)を消す。画素は再圧縮しない(APP1 の区画を抜くだけ)。

使い方:
    python tools/strip_exif.py content/posts/<記事のフォルダ>   # フォルダ内の .jpg/.jpeg を全部
    python tools/strip_exif.py a.jpg b.jpeg

標準ライブラリだけで動く。読めない JPEG は書き戻さずにエラーで止める(終了コード 1)。
縦撮りの写真は、先に回転を画素に反映してから消す(EXIF の向きの情報が消えると横向きに出る)。
写り込み(窓の外・郵便物)は消せないので目で見る。
"""

from __future__ import annotations

import sys
from pathlib import Path

EXIF_ID = b"Exif\x00\x00"
XMP_ID = b"http://ns.adobe.com/xap/1.0/\x00"
XMP_EXT_ID = b"http://ns.adobe.com/xmp/extension/\x00"
STANDALONE = {0x01} | set(range(0xD0, 0xD8))  # 長さを持たない印: TEM と RST0〜7


def segments(data: bytes):
    """SOI の後の区画を (印, 区画の始まり, 中身の始まり, 区画の終わり) で返す。

    SOS に来たら終わりまでを 1 区画として返して止まる。構造が読めなければ ValueError。
    """
    if data[:2] != b"\xff\xd8":
        raise ValueError("中身が JPEG ではない")
    i, n = 2, len(data)
    while True:
        if i >= n:
            raise ValueError("画像の終わりの前にファイルが尽きた")
        if data[i] != 0xFF:
            raise ValueError(f"区画の印が無い(位置 {i})")
        start = i
        while i < n and data[i] == 0xFF:  # 詰め物の 0xFF
            i += 1
        if i >= n:
            raise ValueError("印の途中でファイルが尽きた")
        marker = data[i]
        i += 1
        if marker in (0x00, 0xD8):
            raise ValueError(f"不正な印 0x{marker:02X}(位置 {start})")
        if marker == 0xD9:  # 画素データより前の EOI
            yield marker, start, i, i
            return
        if marker in STANDALONE:
            yield marker, start, i, i
            continue
        if i + 2 > n:
            raise ValueError("区画の長さが読めない")
        size = int.from_bytes(data[i : i + 2], "big")
        if size < 2 or i + size > n:
            raise ValueError(f"区画の長さが不正(位置 {start})")
        if marker == 0xDA:  # ここから先は画素データ
            yield marker, start, i + 2, n
            return
        yield marker, start, i + 2, i + size
        i += size


def metadata_kind(data: bytes, marker: int, body: int) -> str | None:
    if marker == 0xED:  # APP13(Photoshop / IPTC)
        return "IPTC"
    if marker == 0xFE:  # COM(コメント)
        return "COM"
    if marker != 0xE1:
        return None
    if data.startswith(XMP_EXT_ID, body):
        return "XMP"
    if data.startswith(EXIF_ID, body):
        return "EXIF"
    if data.startswith(XMP_ID, body):
        return "XMP"
    return None


def find_metadata(data: bytes) -> list[str]:
    """残っている EXIF / XMP の名前を返す。読めなければ ValueError。"""
    return [k for m, _s, b, _e in segments(data) if (k := metadata_kind(data, m, b))]


def strip(data: bytes) -> bytes:
    out = bytearray(data[:2])
    for marker, s, b, e in segments(data):
        if not metadata_kind(data, marker, b):
            out += data[s:e]
    return bytes(out)


def main(argv: list[str]) -> int:
    files: list[Path] = []
    for a in argv:
        p = Path(a)
        if p.is_dir():
            files += [x for x in sorted(p.rglob("*")) if x.suffix.lower() in (".jpg", ".jpeg")]
        else:
            files.append(p)
    failed = 0
    for f in files:
        before = f.read_bytes()
        try:
            after = strip(before)
        except ValueError as e:
            print(f"読めないので触らない: {f}: {e}", file=sys.stderr)
            failed += 1
            continue
        if after != before:
            f.write_bytes(after)
            print(f"EXIF/XMP を消した: {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
