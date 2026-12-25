# 変更履歴

このプロジェクトの主な変更を記録します。書き方は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/)、版の付け方は [セマンティック バージョニング](https://semver.org/lang/ja/) に従います。

## [Unreleased]

## [1.1.0] - 2026-12-25

### 追加

- `--sql FILE`: 新しい DB を前の DB の内容に戻すための SQL（INSERT・UPDATE・DELETE）を書き出す。実行はしない
- `-q`, `--quiet`: 何も出さず、終了コードだけを返す。違いが見つかればすぐ終わる
- `--table`・`--skip-table`・`--ignore` で `*` や `?` を使えるようにした（例: `--skip-table "log_*"`、`--ignore "*.更新日時"`）
- `--tolerance`: 数の差が指定した値以下なら同じとみなす
- Windows の共有フォルダー（`\\server\share\app.db`）にある DB を開けるようにした
- 見本の DB に住所の列と休診日の表を足し、見えにくい違い（末尾の空白）を試せるようにした
- 定期チェックの例（`examples/check_backup.sh`）

### 変更

- `--help` を「表示」「比べ方」「書き出し」に分けて読みやすくした
- CSV は一時ファイルに書いてから置き換えるようにした。途中で失敗しても、書きかけのファイルが残らない

### セキュリティ

- CSV で、値だけでなく表名・列名・キーも、`=` `+` `-` `@` や全角の `＝` などで始まるときは数式として動かないようにした
- DB の中の文字に含まれる C1 制御文字（`\x9b` など）や、表示の向きを変える文字（`U+202E` など）を、画面・エラー表示・JSON にそのまま出さないようにした
- DB を開くとき `trusted_schema` を切り、DB の定義に書かれた関数を動かさないようにした

### 修正

- 表名に `=` を含むとき、`--key` を正しく読めなかった
- 列名に `.` を含むとき、`--ignore` で指定できなかった
- 壊れた .gz を渡すと、Python のエラーのまま止まっていた
- 値が無限大のとき、JSON が正しくない形になっていた
- ドキュメントと `--help` の URL が、実際のリポジトリ（SqliteDataDiff）と違っていた

## [1.0.0] - 2026-12-25

### 追加

- 行の突き合わせ（追加・削除・変更）、列や表の除外、突き合わせに使う列の指定
- 値を伏せた表示、CSV と JSON への書き出し
- gzip で圧縮した控えの比較

[Unreleased]: https://github.com/monou-jp/SqliteDataDiff/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/monou-jp/SqliteDataDiff/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/monou-jp/SqliteDataDiff/releases/tag/v1.0.0
