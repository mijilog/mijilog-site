"""check_post の各「止める」規則に、引っかかる例と引っかからない例を 1 つずつ置く。

禁止語の一覧は一時フォルダの偽物を渡す(本物の ~/.mijilog/forbidden.txt は読まない)。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_post  # noqa: E402
import strip_exif  # noqa: E402

OK_DATE = "2026-12-12T21:00:00+09:00"  # 土曜の夜


@pytest.fixture(autouse=True)
def _no_real_forbidden(monkeypatch, tmp_path):
    # 本物を読まないよう、既定の探し先をすべて一時フォルダへ向ける
    monkeypatch.delenv("MIJILOG_FORBIDDEN", raising=False)
    monkeypatch.setattr(check_post.Path, "home", classmethod(lambda cls: tmp_path / "nohome"))


@pytest.fixture
def forbidden(tmp_path):
    f = tmp_path / "forbidden.txt"
    f.write_text("# コメント行\nYamadaTaro\n架空町\n", encoding="utf-8")
    return f


def post(tmp_path, body, date=OK_DATE, extra="", name="index.md"):
    d = tmp_path / "post"
    d.mkdir(exist_ok=True)
    (d / name).write_text(f"---\ntitle: \"t\"\ndate: {date}\n{extra}---\n\n{body}\n", encoding="utf-8")
    return d


def run(paths, forbidden):
    return check_post.check_paths([paths], forbidden)


def blocks(findings):
    return [f for f in findings if f.level == "block"]


def warns(findings):
    return [f for f in findings if f.level == "warn"]


# ---------- 素通りの基準 ----------


def test_clean_post_passes(tmp_path, forbidden):
    d = post(tmp_path, "NAS を買った。8TB を 2 本入れて、5 年の総額は約 23 万円になる見込み。")
    assert blocks(run(d, forbidden)) == []
    assert check_post.main([str(d), "--forbidden", str(forbidden)]) == 0


# ---------- 禁止語の一覧 ----------


def test_forbidden_missing_blocks(tmp_path):
    d = post(tmp_path, "普通の文。")
    fs = blocks(check_post.check_paths([d], None))
    assert any("無い" in f.message for f in fs)
    assert check_post.main([str(d)]) == 1


def test_forbidden_empty_blocks(tmp_path):
    empty = tmp_path / "empty.txt"
    empty.write_text("\n# コメントだけ\n", encoding="utf-8")
    d = post(tmp_path, "普通の文。")
    assert any("空" in f.message for f in blocks(run(d, empty)))


def test_forbidden_from_env(tmp_path, forbidden, monkeypatch):
    monkeypatch.setenv("MIJILOG_FORBIDDEN", str(forbidden))
    d = post(tmp_path, "普通の文。")
    assert blocks(check_post.check_paths([d], None)) == []


def test_forbidden_word_blocks_case_insensitive(tmp_path, forbidden):
    d = post(tmp_path, "書いた人は yamadataro です。")
    fs = blocks(run(d, forbidden))
    assert len(fs) == 1 and "禁止語" in fs[0].message
    assert "yamadataro" not in fs[0].message.lower()  # 語そのものは表示しない


def test_forbidden_word_absent_passes(tmp_path, forbidden):
    d = post(tmp_path, "書いた人はミジログです。")
    assert blocks(run(d, forbidden)) == []


@pytest.mark.parametrize(
    "s",
    [
        "書いた人は ＹａｍａｄａＴａｒｏ です。",  # 全角
        "書いた人は Yamada Taro です。",  # 空白をはさむ
        "書いた人は Yamada\nTaro です。",  # 改行をはさむ
    ],
)
def test_forbidden_word_variants_block(tmp_path, forbidden, s):
    d = post(tmp_path, s)
    assert any("禁止語" in f.message for f in blocks(run(d, forbidden)))


def test_forbidden_fullwidth_entry_matches_halfwidth_text(tmp_path):
    f = tmp_path / "fw.txt"
    f.write_text("ＡＢＣｄｅｆ\n", encoding="utf-8")
    d = post(tmp_path, "abcDEF を含む。")
    assert any("禁止語" in x.message for x in blocks(run(d, f)))


def test_forbidden_word_in_title_blocks(tmp_path, forbidden):
    d = post(tmp_path, "本文。", extra="description: \"YamadaTaro の記録\"\n")
    assert any("禁止語" in f.message for f in blocks(run(d, forbidden)))


# ---------- ローカルパス・メール ----------


@pytest.mark.parametrize("s", [r"C:\Users\someone\projects", "c:/users/x/y", "/home/someone/x", "/Users/someone/x"])
def test_local_path_blocks(tmp_path, forbidden, s):
    d = post(tmp_path, f"置き場所は {s} です。")
    assert any("パス" in f.message for f in blocks(run(d, forbidden)))


def test_relative_path_passes(tmp_path, forbidden):
    d = post(tmp_path, "置き場所は tools/check_post.py です。")
    assert blocks(run(d, forbidden)) == []


def test_email_blocks(tmp_path, forbidden):
    d = post(tmp_path, "連絡は someone@example.com へ。")
    assert any("メール" in f.message for f in blocks(run(d, forbidden)))


def test_fullwidth_email_blocks(tmp_path, forbidden):
    d = post(tmp_path, "連絡は ｓｏｍｅｏｎｅ＠ｅｘａｍｐｌｅ．ｃｏｍ へ。")
    assert any("メール" in f.message for f in blocks(run(d, forbidden)))


def test_fullwidth_path_blocks(tmp_path, forbidden):
    d = post(tmp_path, "置き場所は Ｃ：＼Ｕｓｅｒｓ＼someone です。")
    assert any("パス" in f.message for f in blocks(run(d, forbidden)))


def test_at_sign_without_email_passes(tmp_path, forbidden):
    d = post(tmp_path, "単価 @ 1,200 円で計算した。")
    assert blocks(run(d, forbidden)) == []


# ---------- 仕事を思わせる語(辞書の block) ----------


def test_work_word_blocks(tmp_path, forbidden):
    d = post(tmp_path, "年度末で時間が取れなかった。")
    assert any("年度末" in f.message for f in blocks(run(d, forbidden)))


@pytest.mark.parametrize("key", ["title", "description"])
def test_work_word_in_front_matter_blocks(tmp_path, forbidden, key):
    d = tmp_path / "post"
    d.mkdir()
    (d / "index.md").write_text(f"---\n{key}: \"残業の合間に\"\ndate: {OK_DATE}\n---\n本文。\n", encoding="utf-8")
    assert any("残業" in f.message for f in blocks(run(d, forbidden)))


def test_warn_rule_in_front_matter_ignored(tmp_path, forbidden):
    d = post(tmp_path, "本文。", extra="description: \"本記事では\"\n")
    assert not any("本記事では" in f.message for f in run(d, forbidden))


def test_work_word_absent_passes(tmp_path, forbidden):
    d = post(tmp_path, "忙しい時期で時間が取れなかった。")
    assert blocks(run(d, forbidden)) == []


# ---------- 公開日時 ----------


@pytest.mark.parametrize(
    "date,blocked",
    [
        ("2026-12-14T12:00:00+09:00", True),  # 月曜 12:00
        ("2026-12-14T08:00:00+09:00", True),  # 端(含む)
        ("2026-12-14T18:30:00+09:00", True),  # 端(含む)
        ("2026-12-14T03:00:00Z", True),  # UTC 表記でも JST 12:00
        ("2026-12-14T12:00:00", True),  # 時差なしは JST とみなす
        ("2026-12-12T12:00:00+09:00", False),  # 土曜 12:00
        ("2026-12-14T21:00:00+09:00", False),  # 平日 21:00
        ("2026-12-14T18:31:00+09:00", False),
        ("2026-12-14T07:59:00+09:00", False),
        ("2026-12-14 12:00", True),  # 区切りが空白
        ("\"2026-12-14T12:00:00+09:00\"", True),  # 引用符つき
        ("2026-12-14", False),  # 日付だけは 0:00 とみなす
        ("2026-12-12", False),
    ],
)
def test_publish_time(tmp_path, forbidden, date, blocked):
    d = post(tmp_path, "普通の文。", date=date)
    hit = any("勤務時間帯" in f.message for f in blocks(run(d, forbidden)))
    assert hit is blocked


def test_missing_date_blocks(tmp_path, forbidden):
    d = tmp_path / "post"
    d.mkdir()
    (d / "index.md").write_text("---\ntitle: t\n---\n本文。\n", encoding="utf-8")
    assert any("date" in f.message for f in blocks(run(d, forbidden)))


@pytest.mark.parametrize(
    "fm,blocked",
    [
        ("+++\ntitle = \"t\"\ndate = 2026-12-14T12:00:00+09:00\n+++\n", True),
        ("+++\ntitle = \"t\"\ndate = 2026-12-12T21:00:00+09:00\n+++\n", False),
        ("+++\ntitle = \"t\"\ndate = 2026-12-14\n+++\n", False),
    ],
)
def test_toml_front_matter(tmp_path, forbidden, fm, blocked):
    d = tmp_path / "post"
    d.mkdir()
    (d / "index.md").write_text(fm + "本文。\n", encoding="utf-8")
    fs = blocks(run(d, forbidden))
    assert any("勤務時間帯" in f.message for f in fs) is blocked
    assert not any("front matter" in f.message or "date" in f.message for f in fs)


@pytest.mark.parametrize(
    "content",
    [
        "本文だけ。\n",
        "---\ntitle: t\n本文。\n",  # 閉じが無い
        "+++\ntitle = \n+++\n本文。\n",  # TOML が壊れている
    ],
)
def test_bad_front_matter_blocks(tmp_path, forbidden, content):
    d = tmp_path / "post"
    d.mkdir()
    (d / "index.md").write_text(content, encoding="utf-8")
    assert any("front matter" in f.message for f in blocks(run(d, forbidden)))


def test_time_mention_with_action_warns_only(tmp_path, forbidden):
    d = post(tmp_path, "12時05分に注文した。")
    fs = run(d, forbidden)
    assert blocks(fs) == []
    assert any("時刻" in f.message for f in warns(fs))


def test_time_mention_without_action_no_warn(tmp_path, forbidden):
    d = post(tmp_path, "レースは15:40に発走だった。")
    assert not any("時刻" in f.message for f in run(d, forbidden))


# ---------- 規約 ----------


@pytest.mark.parametrize("s", ["この方法なら必ず勝てる。", "絶対に儲かる。", "確実に勝てる。"])
def test_guarantee_blocks(tmp_path, forbidden, s):
    d = post(tmp_path, s)
    assert any("断定" in f.message for f in blocks(run(d, forbidden)))


def test_guarantee_absent_passes(tmp_path, forbidden):
    d = post(tmp_path, "勝てるかは分からない。負けた週も書く。")
    assert blocks(run(d, forbidden)) == []


def test_data_source_with_raw_blocks(tmp_path, forbidden):
    d = post(tmp_path, "JRA-VAN の生データを並べた表。")
    assert any("出所" in f.message for f in blocks(run(d, forbidden)))


def test_data_source_with_csv_in_other_paragraph_passes(tmp_path, forbidden):
    d = post(tmp_path, "データは JRA-VAN を契約している。\n\n家計簿は CSV で書き出した。")
    assert blocks(run(d, forbidden)) == []


# ---------- 体裁 ----------


@pytest.mark.parametrize(
    "url",
    [
        "https://hb.afl.rakuten.co.jp/hgc/xxxx/",
        "https://af.moshimo.com/af/c/click?a_id=1",
        "https://www.amazon.co.jp/dp/B000?tag=foo-22",
        "https://amzn.to/abc",
    ],
)
def test_affiliate_without_has_ads_blocks(tmp_path, forbidden, url):
    d = post(tmp_path, f"[買った物]({url})")
    assert any("has_ads" in f.message for f in blocks(run(d, forbidden)))


@pytest.mark.parametrize("v", ["true", "True", "yes", "\"true\""])
def test_affiliate_with_has_ads_passes(tmp_path, forbidden, v):
    d = post(tmp_path, "[買った物](https://amzn.to/abc)", extra=f"has_ads: {v}\n")
    assert blocks(run(d, forbidden)) == []


def test_affiliate_with_has_ads_false_blocks(tmp_path, forbidden):
    d = post(tmp_path, "[買った物](https://amzn.to/abc)", extra="has_ads: false\n")
    assert any("has_ads" in f.message for f in blocks(run(d, forbidden)))


def test_affiliate_toml_has_ads_true_passes(tmp_path, forbidden):
    d = tmp_path / "post"
    d.mkdir()
    fm = f"+++\ntitle = \"t\"\ndate = {OK_DATE}\nhas_ads = true\n+++\n"
    (d / "index.md").write_text(fm + "[x](https://amzn.to/abc)\n", encoding="utf-8")
    assert blocks(run(d, forbidden)) == []


def test_plain_amazon_link_passes(tmp_path, forbidden):
    d = post(tmp_path, "[商品ページ](https://www.amazon.co.jp/dp/B000)")
    assert blocks(run(d, forbidden)) == []


def test_placeholder_blocks(tmp_path, forbidden):
    d = post(tmp_path, "価格は【確定後に差し替え】円。")
    assert any("書きかけ" in f.message for f in blocks(run(d, forbidden)))


def test_no_placeholder_passes(tmp_path, forbidden):
    d = post(tmp_path, "価格は 23 万円(税込)。")
    assert blocks(run(d, forbidden)) == []


# ---------- 辞書 ----------


def test_dict_block_rule(tmp_path, forbidden):
    d = post(tmp_path, "いかがでしたか。")
    assert any("いかがでしたか" in f.message for f in blocks(run(d, forbidden)))


def test_dict_warn_rule_does_not_block(tmp_path, forbidden):
    d = post(tmp_path, "本記事では NAS の話をする。")
    fs = run(d, forbidden)
    assert blocks(fs) == []
    assert any("本記事では" in f.message for f in warns(fs))


def test_dict_file_is_valid():
    rules = check_post.load_rules(check_post.DEFAULT_DICT)
    assert any(r["pattern"] == "いかがでしたか" and r["level"] == "block" for r in rules)


# ---------- 注意: 太字・文末 ----------


def test_bold_twice_in_section_warns(tmp_path, forbidden):
    d = post(tmp_path, "## 見出し\n\n**一つ目** と **二つ目**。\n")
    assert any("太字" in f.message for f in warns(run(d, forbidden)))


def test_bold_once_per_section_no_warn(tmp_path, forbidden):
    d = post(tmp_path, "## A\n\n**一つ目**。\n\n## B\n\n**二つ目**。\n")
    assert not any("太字" in f.message for f in run(d, forbidden))


def test_same_ending_four_times_warns(tmp_path, forbidden):
    d = post(tmp_path, "買った。届いた。開けた。動いた。")
    assert any("文末" in f.message for f in warns(run(d, forbidden)))


def test_same_ending_three_times_no_warn(tmp_path, forbidden):
    d = post(tmp_path, "買った。届いた。開けた。動く。")
    assert not any("文末" in f.message for f in run(d, forbidden))


# ---------- 画像 ----------

# 最小の JPEG: SOI, APP1(Exif), SOS(中身は仮), EOI
EXIF_SEG = b"\xff\xe1" + (2 + 6 + 4).to_bytes(2, "big") + b"Exif\x00\x00" + b"II*\x00"
APP0_SEG = b"\xff\xe0" + (2 + 5).to_bytes(2, "big") + b"JFIF\x00"
SOS_REST = b"\xff\xda\x00\x02" + b"\x12\x34" + b"\xff\xd9"
XMP_BODY = b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta/>"
XMP_SEG = b"\xff\xe1" + (2 + len(XMP_BODY)).to_bytes(2, "big") + XMP_BODY


def test_jpeg_with_xmp_blocks_and_strips(tmp_path, forbidden):
    d = post(tmp_path, "写真。")
    img = d / "b.jpeg"
    img.write_bytes(b"\xff\xd8" + XMP_SEG + SOS_REST)
    assert any("XMP" in f.message for f in blocks(run(d, forbidden)))
    assert strip_exif.main([str(img)]) == 0
    assert blocks(run(d, forbidden)) == []


def test_jpeg_in_subfolder_checked(tmp_path, forbidden):
    d = post(tmp_path, "写真。")
    (d / "img").mkdir()
    (d / "img" / "c.jpg").write_bytes(b"\xff\xd8" + EXIF_SEG + SOS_REST)
    assert any("EXIF" in f.message for f in blocks(run(d, forbidden)))


def test_jpeg_with_fill_bytes_and_standalone_marker(tmp_path, forbidden):
    data = b"\xff\xd8" + b"\xff\xff" + APP0_SEG + b"\xff\x01" + EXIF_SEG + SOS_REST
    assert strip_exif.find_metadata(data) == ["EXIF"]
    stripped = strip_exif.strip(data)
    assert strip_exif.find_metadata(stripped) == []
    assert stripped == b"\xff\xd8" + b"\xff\xff" + APP0_SEG + b"\xff\x01" + SOS_REST


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xd8" + b"\xff\xe1\x00\xff" + b"Exif",  # 長さがファイルより長い
        b"\xff\xd8\x00\x00",  # 印が無い
        b"\xff\xd8",  # 途中で尽きる
    ],
)
def test_broken_jpeg_blocks_and_not_written(tmp_path, forbidden, data):
    d = post(tmp_path, "写真。")
    img = d / "x.jpg"
    img.write_bytes(data)
    assert any("読めない" in f.message for f in blocks(run(d, forbidden)))
    assert strip_exif.main([str(img)]) == 1
    assert img.read_bytes() == data


def test_jpg_suffix_not_jpeg_blocks(tmp_path, forbidden):
    d = post(tmp_path, "写真。")
    (d / "x.jpg").write_bytes(b"\x89PNG\r\n\x1a\n....")
    assert any("JPEG ではない" in f.message for f in blocks(run(d, forbidden)))


@pytest.mark.parametrize("suffix", [".png", ".HEIC", ".webp", ".gif"])
def test_other_image_formats_block(tmp_path, forbidden, suffix):
    d = post(tmp_path, "写真。")
    (d / f"x{suffix}").write_bytes(b"whatever")
    assert any("JPEG に変換" in f.message for f in blocks(run(d, forbidden)))


def test_jpeg_with_exif_blocks(tmp_path, forbidden):
    d = post(tmp_path, "写真。")
    (d / "a.jpg").write_bytes(b"\xff\xd8" + APP0_SEG + EXIF_SEG + SOS_REST)
    assert any("EXIF" in f.message for f in blocks(run(d, forbidden)))


def test_jpeg_after_strip_passes(tmp_path, forbidden):
    d = post(tmp_path, "写真。")
    img = d / "a.JPG"
    img.write_bytes(b"\xff\xd8" + APP0_SEG + EXIF_SEG + SOS_REST)
    strip_exif.main([str(d)])
    assert img.read_bytes() == b"\xff\xd8" + APP0_SEG + SOS_REST
    assert blocks(run(d, forbidden)) == []


@pytest.mark.parametrize("name", ["x.html", "x.txt", "x.pdf", "x.markdown"])
def test_other_file_types_block(tmp_path, forbidden, name):
    d = post(tmp_path, "本文。")
    (d / name).write_text("x", encoding="utf-8")
    assert any("許すのは" in f.message for f in blocks(run(d, forbidden)))


def test_gitkeep_passes(tmp_path, forbidden):
    d = post(tmp_path, "本文。")
    (d / ".gitkeep").write_bytes(b"")
    assert blocks(run(d, forbidden)) == []


@pytest.mark.parametrize(
    "seg,kind",
    [
        (b"\xff\xe1" + (2 + 35).to_bytes(2, "big") + b"http://ns.adobe.com/xmp/extension/\x00", "XMP"),
        (b"\xff\xed" + (2 + 4).to_bytes(2, "big") + b"8BIM", "IPTC"),
        (b"\xff\xfe" + (2 + 5).to_bytes(2, "big") + b"hello", "COM"),
    ],
)
def test_xmp_ext_iptc_comment_detected_and_stripped(tmp_path, forbidden, seg, kind):
    d = post(tmp_path, "写真。")
    img = d / "a.jpg"
    img.write_bytes(b"\xff\xd8" + APP0_SEG + seg + SOS_REST)
    assert any(kind in f.message for f in blocks(run(d, forbidden)))
    assert strip_exif.main([str(img)]) == 0
    assert img.read_bytes() == b"\xff\xd8" + APP0_SEG + SOS_REST
    assert blocks(run(d, forbidden)) == []
