"""公開前の検査。記事の Markdown と画像を見て、止める(終了コード 1)/注意(表示のみ)を出す。

使い方:
    python tools/check_post.py content/posts/<記事のフォルダ> [他の記事 ...]
    python tools/check_post.py --forbidden <path> content/posts/<記事>

身元の禁止語の一覧(1 行 1 語)はリポジトリに入れない。探す順:
    1. --forbidden <path>
    2. 環境変数 MIJILOG_FORBIDDEN
    3. ホームフォルダの .mijilog/forbidden.txt
無い・空なら止める(黙って素通りさせない)。

文字は NFKC で正規化し大文字小文字を畳んでから比べる(全角の英数字・記号も同じ文字として見る)。
Python 3.13 の標準ライブラリだけで動く。
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tomllib
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import strip_exif  # noqa: E402

JST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DICT = ROOT / "tools" / "dict" / "damedashi.toml"

# 平日のこの時間帯に公開日時があると止める(JST、両端を含む)。祝日は見ない(README の「満たさないこと」)。
WORK_START = time(8, 0)
WORK_END = time(18, 30)

# いずれも正規化(NFKC + casefold)した文字に当てる
LOCAL_PATH_RE = re.compile(r"[a-z]:[\\/]+users[\\/]|/home/[^/\s]+|/users/[^/\s]+")
EMAIL_RE = re.compile(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}")
GUARANTEE_RE = re.compile(r"必ず勝|絶対に?儲|確実に勝")
DATA_SOURCE_RE = re.compile(r"jra-?van|netkeiba|jrdb|j-?quants")
RAW_DATA_RE = re.compile(r"生データ|csv")
AFFILIATE_RE = re.compile(
    r"hb\.afl\.rakuten\.co\.jp|af\.moshimo\.com|moshimo\.com/af|amzn\.to/"
    r"|amazon\.co\.jp/[^\s)\"']*[?&]tag="
)
PLACEHOLDER_RE = re.compile(r"【[^】\n]*】")
TIME_MENTION_RE = re.compile(r"\d{1,2}\s*時\s*\d{1,2}\s*分|\d{1,2}:\d{2}")
ACTION_RE = re.compile(r"買|購入|注文|ポチ|決済|作業|書い|書き|開発|コミット|実装|設定")
ACTION_WINDOW = 15  # 時刻の前後この文字数に動詞があれば注意
BOLD_RE = re.compile(r"\*\*[^*\n]+\*\*")
HEADING_RE = re.compile(r"^#{1,6}\s")
JPEG_SUFFIXES = {".jpg", ".jpeg"}
# 当面は止める画像の形式(JPEG に変換してから入れる)
OTHER_IMAGE_SUFFIXES = {".png", ".heic", ".heif", ".webp", ".gif", ".tif", ".tiff", ".bmp", ".avif", ".svg"}
TRUE_WORDS = {"true", "yes"}
ALLOWED_NAMES = {".gitkeep"}


def norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).casefold()


def compact(s: str) -> str:
    return re.sub(r"\s+", "", s)


@dataclass
class Finding:
    level: str  # "block" / "warn"
    path: str
    line: int
    message: str

    def __str__(self) -> str:
        mark = "止める" if self.level == "block" else "注意"
        where = f"{self.path}:{self.line}" if self.line else self.path
        return f"[{mark}] {where}: {self.message}"


# ---------- 読み込み ----------


def load_forbidden(path: Path | None) -> tuple[list[str], str | None]:
    """禁止語を返す。2 つ目は止める理由(無い・空のとき)。"""
    if path is None:
        env = os.environ.get("MIJILOG_FORBIDDEN")
        path = Path(env) if env else Path.home() / ".mijilog" / "forbidden.txt"
    if not path.is_file():
        return [], "身元の禁止語の一覧が無い(--forbidden / MIJILOG_FORBIDDEN / ~/.mijilog/forbidden.txt)"
    words = [w.strip() for w in path.read_text(encoding="utf-8-sig").splitlines()]
    words = [w for w in words if w and not w.startswith("#")]
    if not words:
        return [], "身元の禁止語の一覧が空"
    return words, None


def load_rules(path: Path) -> list[dict]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    rules = data.get("rule", [])
    for r in rules:
        if r.get("level") not in ("block", "warn") or not r.get("pattern"):
            raise ValueError(f"辞書の項目が不正: {r}")
    return rules


def split_front_matter(text: str) -> tuple[dict, str, int, str | None]:
    """(項目, 本文, 本文の開始行, 形式のエラー) を返す。YAML(---)は素朴に、TOML(+++)は tomllib で読む。"""
    lines = text.splitlines()
    first = lines[0].strip() if lines else ""
    if first not in ("---", "+++"):
        return {}, text, 1, "front matter が無い・形式が分からない(--- か +++ で始める)"
    for i in range(1, len(lines)):
        if lines[i].strip() == first:
            break
    else:
        return {}, text, 1, f"front matter の閉じ({first})が無い"
    head = lines[1:i]
    body = "\n".join(lines[i + 1 :])
    if first == "+++":
        try:
            fm = tomllib.loads("\n".join(head))
        except tomllib.TOMLDecodeError as e:
            return {}, body, i + 2, f"front matter(TOML)が読めない: {e}"
        return fm, body, i + 2, None
    fm = {}
    for line in head:
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip("\"'")
    return fm, body, i + 2, None


def parse_date(value) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=JST)
    return dt.astimezone(JST)


def is_true(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().strip("\"'").lower() in TRUE_WORDS


# ---------- 規則 ----------


def is_work_time(dt: datetime) -> bool:
    dt = dt.astimezone(JST)
    return dt.weekday() < 5 and WORK_START <= dt.time() <= WORK_END


def line_of(text: str, pos: int, offset: int) -> int:
    return text.count("\n", 0, pos) + offset


def check_markdown(path: Path, forbidden: list[str], rules: list[dict]) -> list[Finding]:
    raw = path.read_text(encoding="utf-8-sig")
    fm, body, body_start, fm_error = split_front_matter(raw)
    text = norm(raw)  # front matter を含む全文(正規化済み)
    nbody = norm(body)
    p = str(path)
    out: list[Finding] = []

    def add(level: str, pos: int | None, msg: str, src: str = text, offset: int = 1) -> None:
        out.append(Finding(level, p, line_of(src, pos, offset) if pos is not None else 0, msg))

    if fm_error:
        add("block", None, fm_error)

    # 身元: 禁止語(全文。空白・改行を除いた版でも照合する)
    ctext = compact(text)
    for w in forbidden:
        nw = norm(w)
        i = text.find(nw)
        if i >= 0:
            add("block", i, "身元の禁止語を含む(語は表示しない)")
        elif compact(nw) and compact(nw) in ctext:
            add("block", None, "身元の禁止語を含む(空白・改行をはさんだ形。語は表示しない)")

    for m in LOCAL_PATH_RE.finditer(text):
        add("block", m.start(), f"ローカルのパス: {m.group(0)}")
    for m in EMAIL_RE.finditer(text):
        add("block", m.start(), "メールアドレスの形")

    # 時刻: 公開日時
    if not fm_error:
        date_raw = fm.get("date")
        dt = parse_date(date_raw) if date_raw not in (None, "") else None
        if dt is None:
            add("block", None, f"front matter の date が無い・読めない: {date_raw!r}")
        elif is_work_time(dt):
            add("block", None, f"公開日時が平日の勤務時間帯(8:00〜18:30): {dt.isoformat()}")

    # 時刻: 本文の時刻の言及 + 動詞 → 注意
    for m in TIME_MENTION_RE.finditer(nbody):
        around = nbody[max(0, m.start() - ACTION_WINDOW) : m.end() + ACTION_WINDOW]
        if ACTION_RE.search(around):
            add("warn", m.start(), f"時刻と行動の組み合わせ(生活時間が分かる): {m.group(0)}", nbody, body_start)

    # 規約
    for m in GUARANTEE_RE.finditer(text):
        add("block", m.start(), f"断定の勧誘に読める: {m.group(0)}")
    pos = 0
    for para in re.split(r"\n\s*\n", text):
        start = text.find(para, pos)
        if DATA_SOURCE_RE.search(para) and RAW_DATA_RE.search(para):
            add("block", start, "データの出所の名前と「生データ」「CSV」が同じ段落にある")
        pos = start + len(para)

    # 体裁
    m = AFFILIATE_RE.search(text)
    if m and not is_true(fm.get("has_ads", "")):
        add("block", m.start(), "広告のリンクがあるのに has_ads: true でない")
    for m in PLACEHOLDER_RE.finditer(text):
        add("block", m.start(), f"書きかけの印が残っている: {m.group(0)}")

    # ダメ出し辞書: block は front matter を含む全文、warn は本文だけ
    for r in rules:
        pat = re.compile(r["pattern"] if r.get("regex") else re.escape(norm(r["pattern"])))
        src, offset = (text, 1) if r["level"] == "block" else (nbody, body_start)
        for m in pat.finditer(src):
            msg = f"「{m.group(0)}」{r.get('why', '')}。直し方: {r.get('fix', '')}"
            add(r["level"], m.start(), msg, src, offset)

    # 注意: 太字が見出し 1 つに 2 か所以上
    section_start, bold_count = body_start, 0
    for i, line in enumerate(body.splitlines()):
        if HEADING_RE.match(line):
            section_start, bold_count = body_start + i, 0
            continue
        bold_count += len(BOLD_RE.findall(line))
        if bold_count == 2 and BOLD_RE.search(line):
            out.append(Finding("warn", p, section_start, "太字が見出し 1 つに 2 か所以上"))
            bold_count = 3  # 同じ節で何度も出さない

    # 注意: 同じ文末が 4 回続く
    prev, run = "", 0
    for m in re.finditer(r"(.)。", body):
        end = m.group(1)
        run = run + 1 if end == prev else 1
        prev = end
        if run == 4:
            add("warn", m.start(), f"同じ文末「{end}。」が 4 回続く", body, body_start)

    return out


def check_image(path: Path) -> list[Finding]:
    suf = path.suffix.lower()
    p = str(path)
    if suf in OTHER_IMAGE_SUFFIXES:
        return [Finding("block", p, 0, f"{suf} は当面入れない(JPEG に変換してから入れる)")]
    if suf not in JPEG_SUFFIXES:
        if path.name in ALLOWED_NAMES:
            return []
        return [Finding("block", p, 0, f"{suf or path.name} は記事に入れない(許すのは .md と .jpg/.jpeg だけ)")]
    try:
        kinds = strip_exif.find_metadata(path.read_bytes())
    except ValueError as e:
        return [Finding("block", p, 0, f"JPEG として読めない: {e}")]
    if kinds:
        names = "・".join(sorted(set(kinds)))
        return [Finding("block", p, 0, f"JPEG に {names} が残っている(python tools/strip_exif.py で消す)")]
    return []


def collect(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files.extend(sorted(x for x in p.rglob("*") if x.is_file()))
        elif p.is_file():
            files.append(p)
        else:
            raise FileNotFoundError(p)
    return files


def check_paths(paths: list[Path], forbidden_path: Path | None = None, dict_path: Path = DEFAULT_DICT) -> list[Finding]:
    forbidden, why = load_forbidden(forbidden_path)
    rules = load_rules(dict_path)
    out: list[Finding] = []
    if why:
        out.append(Finding("block", "forbidden.txt", 0, why))
    for f in collect(paths):
        if f.suffix.lower() == ".md":
            out.extend(check_markdown(f, forbidden, rules))
        else:
            out.extend(check_image(f))
    return out


def report(findings: list[Finding]) -> int:
    for f in findings:
        print(f)
    blocks = sum(1 for f in findings if f.level == "block")
    print(f"止める {blocks} 件 / 注意 {len(findings) - blocks} 件")
    return 1 if blocks else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="公開前の検査")
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--forbidden", type=Path, default=None)
    ap.add_argument("--dict", type=Path, default=DEFAULT_DICT)
    args = ap.parse_args(argv)
    return report(check_paths(args.paths, args.forbidden, args.dict))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
