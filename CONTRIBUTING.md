# 開発に参加する

不具合の報告や機能の提案は、[Issue](https://github.com/monou-jp/SqliteDataDiff/issues) からお願いします。脆弱性は [SECURITY.md](SECURITY.md) の手順で、非公開でお知らせください。

## 守っていること

- 1ファイル・標準ライブラリだけ・Python 3.6 で動くことを保ちます（f 文字列や `:=` は使いません）
- DB は読み取り専用で開き、DB を書き換える機能は入れません（`--sql` は SQL を書き出すだけです）
- 値を出す処理を足すときは、`--show` がなければ伏せることをテストで確かめます
- DB から来た文字（表名・列名・値）を画面に出すときは `one()` を通し、CSV に書くときは `safe()` を通します
- 画面の言葉は、短く、やさしい日本語にします

## 手元で試す

```sh
git clone https://github.com/monou-jp/SqliteDataDiff
cd SqliteDataDiff
python -m unittest discover -s tests -v
```

でたらめなデータでの試験を増やすときは、`DATA_DIFF_RANDOM` で回数を決めます。追加・削除・変更の数が、単純な方法で数えた答えと同じになることと、`--sql` で書き出した SQL を当てると前の DB と同じになることを確かめます。

```sh
DATA_DIFF_RANDOM=2000 python -m unittest tests.test_sqlite_data_diff.RandomTest
```

コマンドとして入れて試すときは、編集がそのまま反映されるように入れます。

```sh
python -m pip install -e .
sqlite-data-diff --version
```

## Pull Request の前に

- [ ] `python -m unittest discover -s tests` が通る
- [ ] 機能を変えたら、README.md・docs/index.html・CHANGELOG.md の `[Unreleased]` も直した
- [ ] 画面の例が変わったら、docs/img の画像も作り直した

## リリースの手順

1. `sqlite_data_diff.py` の `__version__` と、CHANGELOG.md の版と日付を直す
2. main の GitHub Actions（test）が通ったことを確かめ、`git tag v1.2.3 && git push origin v1.2.3`
3. GitHub Actions が、もう一度テストを通したあと、配布用のファイル（wheel と sdist）をつけた Release を作ります

## ドキュメントのページ

`docs/` を GitHub Pages で公開しています（Settings → Pages → Branch: `main` / `docs`）。画像は `docs/img/` にあります。
