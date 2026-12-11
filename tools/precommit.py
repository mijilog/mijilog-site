"""pre-commit から呼ぶ。ステージした版(作業中のファイルではない)を一時フォルダへ書き出して検査する。

対象: content/ の下で変更された .md と、記事のフォルダ(content/posts/<名前>/)に入っているファイル全部。
記事のフォルダの中が 1 つでも変わったら、そのフォルダの全ファイル(ステージした版)を検査する。
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_post  # noqa: E402


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], check=True, capture_output=True).stdout


def zsplit(out: bytes) -> list[str]:
    return [p.decode("utf-8") for p in out.split(b"\0") if p]


def units(changed: list[str]) -> list[str]:
    """検査の単位(記事のフォルダか、単独の .md)を返す。"""
    out: set[str] = set()
    for p in changed:
        parts = p.split("/")
        if parts[0] != "content":
            continue
        if len(parts) >= 4 and parts[1] == "posts":
            out.add("/".join(parts[:3]))
        elif p.lower().endswith(".md"):
            out.add(p)
        else:
            out.add(p)  # content/ 直下などの画像も単独で見る
    return sorted(out)


def main() -> int:
    changed = zsplit(git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"))
    todo = units(changed)
    if not todo:
        return 0
    with tempfile.TemporaryDirectory(prefix="mijilog-check-") as tmp:
        root = Path(tmp)
        targets: list[Path] = []
        for u in todo:
            files = zsplit(git("ls-files", "-z", "--cached", "--", u))
            for f in files:
                dest = root / f
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(git("show", f":{f}"))
            if files:
                targets.append(root / u)
        findings = check_post.check_paths(targets)
        prefix = str(root) + "\\" if sys.platform == "win32" else str(root) + "/"
        for f in findings:
            f.path = f.path.replace(prefix, "").replace("\\", "/")
        return check_post.report(findings)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
