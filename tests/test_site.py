"""サイトの head(OGP・X のカード・確認用 meta)と IndexNow の送り先の一覧を試す。

ビルドは一時フォルダに layouts・static・hugo.toml を写し、テスト用の記事で行う(content/ は読まない)。
IndexNow はテスト用の固定の sitemap を読み、ネットには出ない。
"""

from __future__ import annotations

import base64
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_SITEMAP = ROOT / "tests" / "fixtures" / "sitemap.xml"
BASE = "https://mijilog.pages.dev/"
# 1x1 の JPEG(EXIF なし)
TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////"
    "wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AN//Z"
)


def post(title: str, extra: str = "") -> str:
    return f'---\ntitle: "{title}"\ndate: 2026-12-12T21:00:00+09:00\ndescription: "説明"\n{extra}draft: false\n---\n\n本文。\n'


def build(tmp_path: Path, replace: dict[str, str] | None = None) -> Path:
    site = tmp_path / "site"
    site.mkdir()
    shutil.copytree(ROOT / "layouts", site / "layouts")
    shutil.copytree(ROOT / "static", site / "static")
    conf = (ROOT / "hugo.toml").read_text(encoding="utf-8")
    for old, new in (replace or {}).items():
        assert old in conf, old
        conf = conf.replace(old, new, 1)
    (site / "hugo.toml").write_text(conf, encoding="utf-8")
    a = site / "content" / "posts" / "with-image"
    a.mkdir(parents=True)
    (a / "index.md").write_text(post("画像あり", 'image: "cover.jpg"\n'), encoding="utf-8")
    (a / "cover.jpg").write_bytes(TINY_JPEG)
    b = site / "content" / "posts" / "no-image"
    b.mkdir(parents=True)
    (b / "index.md").write_text(post("画像なし"), encoding="utf-8")
    (site / "content" / "contact.md").write_text(post("問い合わせ") + "\n連絡は {{< x-link >}} の DM で。\n", encoding="utf-8")
    r = subprocess.run(["hugo", "--buildFuture", "--source", str(site)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    return site / "public"


def head(html_path: Path) -> str:
    html = html_path.read_text(encoding="utf-8")
    return html[: html.index("</head>")]


def meta(h: str, attr: str, name: str) -> list[str]:
    return re.findall(rf'<meta {attr}="{re.escape(name)}" content="([^"]*)"', h)


needs_hugo = pytest.mark.skipif(shutil.which("hugo") is None, reason="hugo が無い")


@needs_hugo
def test_post_without_image_uses_default(tmp_path):
    h = head(build(tmp_path) / "posts" / "no-image" / "index.html")
    assert meta(h, "property", "og:image") == [BASE + "og-site.jpg"]
    assert meta(h, "name", "twitter:image") == [BASE + "og-site.jpg"]
    assert meta(h, "name", "twitter:card") == ["summary_large_image"]
    assert meta(h, "property", "og:image:width") == ["1200"]
    assert meta(h, "property", "og:image:height") == ["630"]
    assert meta(h, "name", "twitter:title") == ["画像なし | ミジログ"]
    assert '"image":"https://mijilog.pages.dev/og-site.jpg"' in h
    assert '"inLanguage":"ja"' in h
    assert "twitter:site" not in h


@needs_hugo
def test_post_with_image_uses_its_own(tmp_path):
    h = head(build(tmp_path) / "posts" / "with-image" / "index.html")
    want = BASE + "posts/with-image/cover.jpg"
    assert meta(h, "property", "og:image") == [want]
    assert meta(h, "name", "twitter:image") == [want]
    assert meta(h, "name", "twitter:card") == ["summary_large_image"]
    assert meta(h, "property", "og:image:width") == []  # 寸法は既定の画像のときだけ
    assert f'"image":"{want}"' in h


@needs_hugo
def test_home_has_card(tmp_path):
    h = head(build(tmp_path) / "index.html")
    assert meta(h, "property", "og:image") == [BASE + "og-site.jpg"]
    assert meta(h, "name", "twitter:card") == ["summary_large_image"]


@needs_hugo
def test_verification_meta_absent_when_empty(tmp_path):
    h = head(build(tmp_path) / "index.html")
    assert "google-site-verification" not in h
    assert "msvalidate.01" not in h


@needs_hugo
def test_verification_meta_present_when_set(tmp_path):
    out = build(tmp_path, {'google_site_verification = ""': 'google_site_verification = "gtest"', 'msvalidate = ""': 'msvalidate = "btest"'})
    h = head(out / "index.html")
    assert meta(h, "name", "google-site-verification") == ["gtest"]
    assert meta(h, "name", "msvalidate.01") == ["btest"]


@needs_hugo
def test_x_link_with_url(tmp_path):
    out = build(tmp_path, {'x_url = "https://x.com/mijilog"': 'x_url = "https://x.example/test"'})
    html = (out / "contact" / "index.html").read_text(encoding="utf-8")
    assert '<a href="https://x.example/test" rel="me">X(旧 Twitter)</a> の DM' in html


@needs_hugo
def test_x_link_empty_is_text_only(tmp_path):
    out = build(tmp_path, {'x_url = "https://x.com/mijilog"': 'x_url = ""'})
    html = (out / "contact" / "index.html").read_text(encoding="utf-8")
    assert "連絡は X(旧 Twitter) の DM" in html
    assert 'rel="me"' not in html


@needs_hugo
def test_missing_image_file_fails_build(tmp_path):
    site = tmp_path / "s2"
    build(tmp_path)
    shutil.copytree(tmp_path / "site", site, ignore=shutil.ignore_patterns("public"))
    (site / "content" / "posts" / "with-image" / "cover.jpg").unlink()
    r = subprocess.run(["hugo", "--buildFuture", "--source", str(site)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode != 0
    out = r.stdout + r.stderr
    assert "cover.jpg" in out and "with-image" in out


def run_indexnow(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "indexnow.py"), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def test_indexnow_dry_run_lists_all_sitemap_urls():
    r = run_indexnow("--sitemap", str(FIXTURE_SITEMAP), "--dry-run")
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == [
        BASE,
        BASE + "posts/a/",
        BASE + "posts/b/",
        BASE + "privacy/",
        BASE + "tags/%E8%B2%B7%E3%81%A3%E3%81%9F%E3%82%82%E3%81%AE/",
    ]
    assert "other.example.com" not in r.stdout  # 別ホストの URL は送らない
    assert "送らない" in r.stderr


def load_indexnow():
    spec = importlib.util.spec_from_file_location("indexnow", ROOT / "tools" / "indexnow.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("n", [0, 2])
def test_find_key_stops_unless_exactly_one(tmp_path, n):
    mod = load_indexnow()
    for i in range(n):
        k = f"{i}" * 32
        (tmp_path / f"{k}.txt").write_text(k, encoding="utf-8")
    (tmp_path / "robots.txt").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        mod.find_key(tmp_path)


def test_find_key_one(tmp_path):
    k = "a" * 32
    (tmp_path / f"{k}.txt").write_text(k, encoding="utf-8")
    assert load_indexnow().find_key(tmp_path) == k


def test_indexnow_key_file_matches_its_name():
    keys = [p for p in (ROOT / "static").glob("*.txt") if re.fullmatch(r"[A-Za-z0-9]{32}", p.stem)]
    assert len(keys) == 1
    assert keys[0].read_text(encoding="utf-8") == keys[0].stem


def test_indexnow_sitemap_fetch_sends_user_agent(monkeypatch):
    # Cloudflare は Python の既定の User-Agent を 403 で弾く(2026-12-13 の公開で起きた)
    mod = load_indexnow()
    seen = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"<urlset/>"

    def fake_urlopen(req, timeout=None):
        seen["ua"] = req.get_header("User-agent")
        return Resp()

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)
    assert mod.read_sitemap("https://example.com/sitemap.xml") == b"<urlset/>"
    assert seen["ua"] and "Python-urllib" not in seen["ua"]
