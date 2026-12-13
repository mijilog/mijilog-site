"""公開中のサイトの URL を IndexNow(Bing など)に知らせる。

sitemap.xml の URL を全部、https://api.indexnow.org/indexnow に POST する。
公開(本番のデプロイ)の後に本人が手で回す。自動では回さない。

    python tools/indexnow.py              # 送る
    python tools/indexnow.py --dry-run    # 送らずに URL の一覧だけ出す
    python tools/indexnow.py --sitemap public/sitemap.xml --dry-run   # 手元のファイルを読む

鍵は static/<鍵>.txt(中身は鍵そのもの)。IndexNow の仕様上、鍵は公開されるもので秘密ではない。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
ENDPOINT = "https://api.indexnow.org/indexnow"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
KEY_RE = re.compile(r"^[A-Za-z0-9]{32}$")
USER_AGENT = "Mozilla/5.0 (compatible; mijilog-indexnow/1.0)"


def base_url() -> str:
    conf = tomllib.loads((ROOT / "hugo.toml").read_text(encoding="utf-8"))
    return conf["baseURL"].rstrip("/") + "/"


def find_key(static: Path) -> str:
    keys = [p.stem for p in static.glob("*.txt") if KEY_RE.match(p.stem) and p.read_text(encoding="utf-8").strip() == p.stem]
    if len(keys) != 1:
        sys.exit(f"static/ に鍵のファイルが 1 つでない({len(keys)} 個)")
    return keys[0]


def parse_sitemap(xml: bytes) -> list[str]:
    root = ET.fromstring(xml)
    return [loc.text.strip() for loc in root.iter(f"{NS}loc") if loc.text and loc.text.strip()]


def read_sitemap(src: str) -> bytes:
    if src.startswith(("http://", "https://")):
        # Cloudflare は Python の既定の User-Agent(Python-urllib)を 403 で弾く(2026-12-13)
        req = urllib.request.Request(src, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    return Path(src).read_bytes()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="送らずに URL の一覧だけ出す")
    ap.add_argument("--sitemap", help="sitemap.xml の URL かファイル(既定は公開中のサイトの sitemap.xml)")
    args = ap.parse_args(argv)

    base = base_url()
    host = urlparse(base).netloc
    key = find_key(ROOT / "static")
    urls = parse_sitemap(read_sitemap(args.sitemap or base + "sitemap.xml"))
    urls = [u for u in urls if urlparse(u).netloc == host]
    if not urls:
        print("sitemap に URL が無い", file=sys.stderr)
        return 1
    for u in urls:
        print(u)
    print(f"{len(urls)} 件", file=sys.stderr)
    if args.dry_run:
        print("--dry-run: 送らない", file=sys.stderr)
        return 0

    body = json.dumps({"host": host, "key": key, "keyLocation": f"{base}{key}.txt", "urlList": urls}).encode("utf-8")
    req = urllib.request.Request(ENDPOINT, data=body, headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"IndexNow: HTTP {r.status}", file=sys.stderr)
            return 0 if r.status in (200, 202) else 1
    except urllib.error.HTTPError as e:
        print(f"IndexNow: HTTP {e.code} {e.reason}", file=sys.stderr)
        return 1
    except urllib.error.URLError as e:
        print(f"IndexNow: 送れなかった: {e.reason}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
