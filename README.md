# mijilog-site

筆名「ミジログ」のサイト(https://mijilog.pages.dev/)。Hugo(extended)で作り、Cloudflare Pages で公開する。
テーマは自作の最小のもの(`layouts/`)。外部テーマは入れない。

## 置き場所と身元の守り

- このフォルダは `C:\Users\<name>\mijilog\` の下に置く。ここだけ git の名前・メール・SSH 鍵がミジログ用に切り替わる(`includeIf`)
- **`git init` やコミットの前に**、このフォルダで `git config user.name` と `git config user.email` がミジログ用になっていることを確かめる
- 身元の禁止語の一覧はリポジトリに入れない。`C:\Users\<name>\.mijilog\forbidden.txt` に 1 行 1 語(本名・メール・PC のユーザー名・今のアカウント名・住んでいる地域など。`#` で始まる行はコメント)
  - 別の場所に置くときは環境変数 `MIJILOG_FORBIDDEN` か `--forbidden <path>` で渡す
  - **無い・空なら検査は止まる**

## 記事の書き方

1 記事 1 フォルダ: `content/posts/<英数字の名前>/index.md` と画像。フォルダ名が URL になる(`/posts/<名前>/`)。

```yaml
---
title: "題"
date: 2026-12-12T21:00:00+09:00     # 公開日時(JST)。平日 8:00〜18:30 は検査で止まる
lastmod: 2026-12-12T21:00:00+09:00  # 更新日時。公開日と日が違えば記事に「更新」が出る
description: "一覧・OGP・検索結果に出る説明"
tags: ["nas"]
has_ads: false                       # 広告のリンクがあれば true(冒頭に PR 表記が出る)
draft: false
---
```

- 見出し(`##` `###`)が 3 個以上あると目次が出る
- 記事の末尾には「AI(Claude)と一緒に書いています」が自動で付く
- front matter は YAML(`---`)か TOML(`+++`)。どちらでもないと検査で止まる
- 画像は **JPEG だけ**(.jpg / .jpeg)。PNG・HEIC・WebP・GIF など対象外の形式は、JPEG に変換してから入れる(検査で止まる)
- **縦撮りの写真は、回転を画素に反映してから** `strip_exif.py` で EXIF を消す(EXIF の向きの情報が消えると横向きに出る)
- 未来の `date` の記事は、その日時を過ぎてからのビルドで出る(手元で先に見るときは `hugo server --buildFuture`)

## 検査

```sh
python tools/check_post.py content/posts/<記事>      # 止める項目があれば終了コード 1
python tools/strip_exif.py content/posts/<記事>      # JPEG の EXIF・XMP(位置情報など)を消す。読めない JPEG は触らずに止まる
python -m pytest tests                               # 検査のテスト(pytest が要る。uv なら uv run --with pytest python -m pytest tests)
```

止める: 禁止語 / ローカルのパス(`C:\Users\` など)/ メールアドレス / 仕事を思わせる語(辞書の block)/
平日 8:00〜18:30 の公開日時 / 「必ず勝」「絶対に儲」「確実に勝」/ データの出所の名前と「生データ」「CSV」が同じ段落 /
広告のリンクがあるのに `has_ads: true` でない / 【 】の書きかけの印 / EXIF・XMP が残った JPEG / 読めない JPEG /
JPEG 以外の画像 / `date` が無い / front matter の形式が分からない

文字は NFKC で正規化して大文字小文字を畳んでから比べる(全角の英数字・記号も同じ文字として見る)。禁止語は空白・改行をはさんだ形でも探す。
止める側の辞書の語は title・description を含む全文に当てる(注意は本文だけ)。

注意(表示のみ): 辞書の warn の言い回し / 時刻と行動(買う・作業する)の組み合わせ / 太字が見出し 1 つに 2 か所以上 / 同じ文末が 4 回続く

ダメ出し辞書は `tools/dict/damedashi.toml`。ダメ出しが出るたびに `[[rule]]` を足す(`level` は block / warn、`regex = true` で正規表現)。

### 満たさないこと(既知の限界)

- 検査は書かれた文字しか見ない。生活の細部の積み重ねから身元が推測できる書き方は、読んで止める
- 画像は EXIF を消すだけ。写り込み(窓の外の景色・郵便物)は目で見る
- 公開日時の判定は土日だけを休みとみなす。**祝日の昼は止めない**(祝日の昼に出すなら、それでよいか自分で判断する)

### pre-commit

`git init` の後に一度だけ:

```sh
git config core.hooksPath .githooks
```

コミットのたびに `tools/precommit.py` が走る。content/ の下で変わった .md と、変わった記事のフォルダの全ファイルを、
**ステージした版**(作業中のファイルではない)で一時フォルダへ書き出して検査する。Python の場所は環境変数 `PYTHON` で変えられる。

## 公開の流れ

1. ブランチを切って記事を書く → `python tools/check_post.py content/posts/<記事>` → コミット(pre-commit でも走る)
2. GitHub に push して PR を作る(ブラウザで作る。`gh` は使わない。別のアカウントでログインしているため)
3. Cloudflare Pages が PR ごとにプレビューの URL を出す → 読む
4. マージで本番に出る。**マージは本人だけ**
5. 本番に出たのを確かめてから `python tools/indexnow.py` で Bing などに知らせる(`--dry-run` で送らずに一覧だけ。自動では回さない。鍵は `static/<鍵>.txt` で、仕様上公開されるもの)

### Cloudflare Pages の設定(ミジログ用のブラウザで行う)

Pages → Git に接続 → `mijilog-site` → プロジェクト名 `mijilog` → フレームワーク Hugo、
ビルドコマンド `hugo --minify`、出力 `public`、環境変数 `HUGO_VERSION` にローカルと同じ版(`hugo version` で見る。作成時は `0.171.2`)。
