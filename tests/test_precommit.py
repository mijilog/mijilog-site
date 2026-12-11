"""pre-commit を本物の呼ばれ方(git commit からフック)で試す。一時フォルダの中だけで git init する。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
OK = "---\ntitle: \"t\"\ndate: 2026-12-12T21:00:00+09:00\n---\n\n普通の文。\n"
BAD = "---\ntitle: \"t\"\ndate: 2026-12-12T21:00:00+09:00\n---\n\n価格は【確定後に差し替え】円。\n"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git が無い")


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "site"
    r.mkdir()
    shutil.copytree(ROOT / "tools", r / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / ".githooks", r / ".githooks")
    forbidden = tmp_path / "forbidden.txt"
    forbidden.write_text("DummyName\n", encoding="utf-8")
    env = dict(os.environ, MIJILOG_FORBIDDEN=str(forbidden), PYTHON=sys.executable)
    env.pop("GIT_DIR", None)
    env.pop("GIT_INDEX_FILE", None)

    def git(*args, check=True):
        return subprocess.run(
            ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
            cwd=r, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=check,
        )

    git("init", "-q")
    git("config", "core.hooksPath", ".githooks")
    git("config", "core.autocrlf", "false")
    git("add", "tools", ".githooks")
    git("commit", "-q", "-m", "init")
    return r, git


def write(r: Path, rel: str, text: str) -> None:
    p = r / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_japanese_folder_bad_post_is_rejected(repo):
    r, git = repo
    write(r, "content/posts/日本語の記事/index.md", BAD)
    git("add", "-A")
    res = git("commit", "-m", "post", check=False)
    assert res.returncode != 0, res.stdout + res.stderr
    assert "書きかけ" in res.stdout + res.stderr
    assert "日本語の記事" in res.stdout + res.stderr


def test_japanese_folder_clean_post_is_accepted(repo):
    r, git = repo
    write(r, "content/posts/日本語の記事/index.md", OK)
    git("add", "-A")
    res = git("commit", "-m", "post", check=False)
    assert res.returncode == 0, res.stdout + res.stderr


def test_staged_version_is_checked_not_worktree(repo):
    r, git = repo
    write(r, "content/posts/a/index.md", BAD)
    git("add", "-A")
    write(r, "content/posts/a/index.md", OK)  # 作業中だけ直す(ステージしない)
    assert git("commit", "-m", "post", check=False).returncode != 0


def test_staged_clean_with_dirty_worktree_is_accepted(repo):
    r, git = repo
    write(r, "content/posts/a/index.md", OK)
    git("add", "-A")
    write(r, "content/posts/a/index.md", BAD)  # 作業中だけ壊す
    assert git("commit", "-m", "post", check=False).returncode == 0


@pytest.mark.parametrize("rel", ["content/about.md", "content/posts/loose.md"])
def test_md_outside_post_folder_is_checked(repo, rel):
    r, git = repo
    write(r, rel, BAD)
    git("add", "-A")
    assert git("commit", "-m", "x", check=False).returncode != 0


def test_image_change_checks_staged_image(repo):
    r, git = repo
    write(r, "content/posts/a/index.md", OK)
    git("add", "-A")
    git("commit", "-q", "-m", "post")
    exif = b"\xff\xd8\xff\xe1\x00\x0cExif\x00\x00II*\x00\xff\xda\x00\x02\x12\x34\xff\xd9"
    (r / "content/posts/a/写真.jpg").write_bytes(exif)
    git("add", "-A")
    res = git("commit", "-m", "img", check=False)
    assert res.returncode != 0 and "EXIF" in res.stdout + res.stderr
