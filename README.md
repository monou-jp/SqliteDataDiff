# sqlite-data-diff

> 2つの SQLite のデータを比べ、増えた行・消えた行・変わった値を見つけるツール

[![test](https://github.com/monou-jp/SqliteDataDiff/actions/workflows/test.yml/badge.svg)](https://github.com/monou-jp/SqliteDataDiff/actions/workflows/test.yml) [![License: BSD 3-Clause](https://img.shields.io/badge/License-BSD%203--Clause-blue.svg)](LICENSE) ![Python 3.6+](https://img.shields.io/badge/Python-3.6%2B-blue.svg) ![依存](https://img.shields.io/badge/dependencies-none-green.svg) ![1ファイル](https://img.shields.io/badge/single--file-yes-green.svg)

「データが消えた」と言われたとき、控えのどこを見ればよいでしょうか。sqlite-data-diff は、2つの DB を行ごとに突き合わせて、増えた行、消えた行、変わった値を一覧にします。DB は書き換えず、値は伏せて表示します。必要なら、前の内容に戻すための SQL も作れます。

![違いを見る（値は伏せる）](docs/img/diff.png)

画像つきのマニュアル: **https://monou-jp.github.io/SqliteDataDiff/**

## 目次

- [どんなツールか](#どんなツールか) / [こんなときに](#こんなときに) / [解決できること](#解決できること)
- [インストール](#インストール) / [まず試す](#まず試す) / [使い方](#使い方)
- [機能](#機能) / [指定の一覧](#指定の一覧) / [画面の例](#画面の例)
- [自動で確かめる](#自動で確かめる) / [注意点](#注意点) / [よくある質問](#よくある質問)
- [ファイル構成](#ファイル構成) / [開発](#開発) / [ライセンス](#ライセンス)

## どんなツールか

SQLite の DB の「中身」を比べるツールです。2つの DB の行を主キーで1つずつ突き合わせ、増えた行、消えた行、変わった値を一覧にします。比べるだけで、DB は書き換えません。表や列の構造を比べるツールは [sqlite-schema-diff](https://github.com/monou-jp/SqliteSchemaDiff) です。

![2つの DB の行を突き合わせて、違いを見つける](docs/img/hero.svg)

## こんなときに

- 「データが消えた」「値が変わっている」と連絡があり、控えと今の DB を見比べたい
- システムの移行や更新のあと、変わるはずのないデータが変わっていないか確かめたい
- 一括で書き換える処理の前後を比べ、想定した行だけが変わったか見たい
- 2か所にある DB のどこが食い違っているか知りたい
- 毎晩の控えと比べて、思わぬ変更がないか自動で見張りたい

## 解決できること

| 困りごと | sqlite-data-diff では |
|---|---|
| 「データが消えた」と言われたが、どの行か分からない | 控えと比べて、消えた行の番号を出す |
| 消えた行を、控えから戻したい | 戻すための SQL を書き出す（`--sql`）。中身を確かめてから実行できる |
| 移行のあと、全部のデータが移ったか目で確かめきれない | 全部の行を突き合わせ、違いがなければ「同じ」と示す |
| 更新日時まで違いとして出て、大事な変更が埋もれる | `--ignore` で、違って当然の列を外す（`*.更新日時` のようにまとめて指定もできる） |
| 確認の画面や記録に、個人情報が残ってしまう | 指定しなければ、値は表示しない |
| 結果を上司や業者と共有したい | Excel で開ける CSV に書き出す |

## 使い方の流れ

![使い方の流れ](docs/img/flow.svg)

## インストール

用意するのは **Python 3.6 以上** だけです。追加のライブラリはいりません。Windows・macOS・Linux で動きます。

### A. 1ファイルだけ置く（いちばん手軽）

`sqlite_data_diff.py` を、使いたい場所に置くだけです。

```sh
curl -O https://raw.githubusercontent.com/monou-jp/SqliteDataDiff/main/sqlite_data_diff.py
python3 sqlite_data_diff.py --version
```

Windows では、[sqlite_data_diff.py](https://raw.githubusercontent.com/monou-jp/SqliteDataDiff/main/sqlite_data_diff.py) を右クリックで保存し、`py` で動かします。

```bat
py sqlite_data_diff.py --version
```

### B. コマンドとして入れる

入れたあとは、どのフォルダーからでも `sqlite-data-diff` だけで呼び出せます。

```sh
python3 -m pip install git+https://github.com/monou-jp/SqliteDataDiff
sqlite-data-diff --version
```

[pipx](https://pipx.pypa.io/) を使うと、ほかの Python の環境を汚さずに入れられます。

```sh
pipx install git+https://github.com/monou-jp/SqliteDataDiff
```

消すときは `python3 -m pip uninstall sqlite-data-diff` です。

## まず試す

見本の DB を作って、手元で試せます。見本の名前や電話番号は架空のものです。

```sh
git clone https://github.com/monou-jp/SqliteDataDiff
cd SqliteDataDiff
# 見本を作る（sample/backup.db と sample/app.db）
python3 examples/make_sample.py
# 違いを見る（値は伏せる）
python3 sqlite_data_diff.py sample/backup.db sample/app.db
# 更新日時を除いて、値も見る
python3 sqlite_data_diff.py sample/backup.db sample/app.db --ignore 更新日時 --show
# CSV に書き出す
python3 sqlite_data_diff.py sample/backup.db sample/app.db --show --csv sample/diff.csv
# 前の内容に戻すための SQL を作る（実行はしない）
python3 sqlite_data_diff.py sample/backup.db sample/app.db --sql sample/back.sql
```

Windows では `python3` を `py` に読み替えてください。

## 使い方

```
sqlite-data-diff 前のDB 新しいDB [指定...]
```

1つ目に「もとになる DB（控え）」、2つ目に「今の DB」を指定します。結果は「前 → 新しい」の向きで、`+` が増えた行、`-` が消えた行、`~` が値の変わった行です。

| やりたいこと | コマンド |
|---|---|
| 違いを見る（値は伏せる） | `sqlite-data-diff backup.db app.db` |
| 表ごとの件数だけを見る | `sqlite-data-diff backup.db app.db --summary` |
| 値も表示する | `sqlite-data-diff backup.db app.db --show` |
| 1つの表だけを、更新日時を除いて比べる | `sqlite-data-diff backup.db app.db --table 患者 --ignore 更新日時` |
| すべての表の「更新日時」「作成日時」を除く | `sqlite-data-diff backup.db app.db --ignore "*.*日時"` |
| ログの表をまとめて除く | `sqlite-data-diff backup.db app.db --skip-table "log_*"` |
| 主キーの代わりに使う列を決める | `sqlite-data-diff backup.db app.db --key 患者=診察券番号` |
| 小数の小さな誤差を無視する | `sqlite-data-diff backup.db app.db --tolerance 0.001` |
| 違いを全部、CSV に書き出す | `sqlite-data-diff backup.db app.db --show --csv diff.csv` |
| 前の内容に戻すための SQL を作る | `sqlite-data-diff backup.db app.db --sql back.sql` |
| gzip で圧縮した控えと比べる | `sqlite-data-diff backup.db.gz app.db` |
| 結果だけを終了コードで知る | `sqlite-data-diff backup.db app.db --quiet` |
| ほかのプログラムで使う形で出す | `sqlite-data-diff backup.db app.db --json` |

`*` や `?` を使うときは、シェルに展開されないよう `"` で囲んでください。

## 機能

| 機能 | 内容 |
|---|---|
| 行の突き合わせ | 主キーで同じ行を見つけ、追加・削除・変更に分ける。主キーがない表は行全体で比べる |
| 値を伏せる | 氏名などが画面やログに残らないよう、何も付けなければ値は表示しない |
| 列や表を除く | 更新日時のような違って当然の列を外せる。`*` や `?` でまとめて指定できる。ほとんどの行で違う列は知らせる |
| Excel で開ける一覧 | 違いを全部 CSV に書き出す。文字化けせず、数式として動く値も文字にする |
| 戻すための SQL | 消えた行を戻す INSERT、変わった値を戻す UPDATE、増えた行を消す DELETE を書き出す。実行はしない |
| 圧縮した控え | .gz のまま比べられる |
| 列が違う DB どうし | 両方にある列だけを比べ、片方にしかない列と表は知らせる |
| 型の違いも見つける | 文字の「1」と数の 1 を区別。`--loose` で同じとみなす。`--tolerance` で小数の誤差を許す |
| 自動で確かめる | `--quiet` で終了コードだけを返す。違いが見つかればすぐ終わる |
| 大きな DB | 1行ずつ読むので、メモリーをほとんど使わない |
| 共有フォルダー | `\\server\share\app.db` のような Windows の共有フォルダーの DB も開ける |

## 指定の一覧

`sqlite-data-diff --help` でも確かめられます。

| 指定 | 内容 |
|---|---|
| `--show` | 値を表示する（個人情報が出ることがあります） |
| `--summary` | 表ごとの件数だけを出す |
| `--limit N` | 表ごとに表示する件数（既定 20、0 で全部） |
| `--no-color` | 色を付けない（環境変数 `NO_COLOR` でも同じ） |
| `--json` | 結果を JSON で出す |
| `-q`, `--quiet` | 何も出さず、終了コードだけを返す |
| `--table 表` | 比べる表。何度でも指定でき、`*` や `?` も使える |
| `--skip-table 表` | 比べない表 |
| `--ignore 列` | 比べない列。`表.列` で1つの表だけに指定 |
| `--key 表=列[,列]` | 行の突き合わせに使う列（既定は主キー） |
| `--loose` | 数の 1 と文字の「1」を同じとみなす |
| `--tolerance 数` | 数の差がこれ以下なら同じとみなす |
| `--csv FILE` | 違いを全部、CSV に書き出す |
| `--sql FILE` | 新しい DB を前の内容に戻すための SQL を書き出す |
| `--force` | 書き出すファイルがすでにあれば上書きする |

### 終了コード

| コード | 意味 |
|---|---|
| 0 | 同じ |
| 1 | 違いがある |
| 2 | 指定の間違いや、DB を開けないなどの失敗 |
| 130 | Ctrl+C で中断した |

## 画面の例

### 値も表示する

`--show` を付けると値を表示します。末尾の空白のような見えにくい違いも、「」で囲むので分かります。

![値も表示する](docs/img/show.png)

### 表ごとの件数だけを見る

![表ごとの件数だけを見る](docs/img/summary.png)

### CSV に書き出す

![CSV に書き出す](docs/img/csv.png)

### 前の内容に戻すための SQL を作る

![戻すための SQL](docs/img/sql.png)

書き出した SQL は、**新しい DB の控えを取ってから**、中身を確かめて実行してください。

```sh
cp app.db app.db.before-restore
sqlite3 app.db < back.sql
```

消えた行だけを戻したいときは、ファイルから INSERT の行だけを残して使えます。

## 自動で確かめる

`--quiet` は何も表示せず、終了コード（0 = 同じ、1 = 違いがある）だけを返します。cron やタスク スケジューラ、CI で使えます。

![終了コードだけを返す](docs/img/quiet.png)

```sh
if ! sqlite-data-diff /backup/app.db.gz /srv/app/app.db --quiet --skip-table "log_*" --ignore "*.更新日時"; then
  echo "データが変わっています" | mail -s "DB の確認" admin@example.com
fi
```

毎晩比べて結果をファイルに残す例: [examples/check_backup.sh](examples/check_backup.sh)

## ほかのツールとの違い

- **[sqlite-schema-diff](https://github.com/monou-jp/SqliteSchemaDiff)**: 表や列など、DB の構造を比べて直すツールです。sqlite-data-diff は、中に入っているデータを比べます。
- **sqldiff**（SQLite 公式）: 片方の DB をもう片方に合わせる SQL を出します。sqlite-data-diff は、人が違いを見て確かめることを主にし、値を伏せる・列を除く・CSV に出すなど、確認の作業に向けた機能を備えます。

## 注意点

- **`--show` と `--csv`、または `--sql` を使うと、個人情報を含むファイルができます。** 置き場所と、消し忘れに注意してください。
- 番号の主キーは、行を探せるように最初から表示します。メールアドレスなど、文字の主キーは伏せます。
- `--sql` は SQL を書き出すだけで、実行はしません。比べなかった列（`--ignore` や、前の DB だけにある列）は戻りません。主キーがない表で増えた行は、同じ値の行まで消えてしまうため、SQL に含めずコメントで示します。
- 主キーを振り直した DB どうしでは、別の行が同じ番号で突き合わされます。`--key` で、変わらない列を指定してください。
- DB の構造（列の型や索引）の違いは表示しません。
- 全文検索（FTS）などの仮想表と、暗号化した DB には対応していません。
- 動いているシステムの DB を直接比べると、比べ終わるまでのあいだ、そのシステムからの書き込みが待たされることがあります（WAL モードでない DB の場合）。大きな DB は、複製してから比べてください。
- .gz の控えは、本人だけが読める一時フォルダに展開し、終わると消します。DB と同じ大きさの空きが必要です。

## よくある質問

**Q. DB を壊したり書き換えたりしませんか？**
A. 2つの DB は読み取り専用で開きます。`--sql` で作った SQL も、自分で実行しない限り DB は変わりません。

**Q. 主キーのない表はどう比べますか？**
A. 行全体で比べます。このとき、値が変わった行は「削除」と「追加」に分かれて出ます。変わらない列（診察券番号など）があれば、`--key 表=列` で指定すると「変更」として出せます。

**Q. 何百万行もある DB でも使えますか？**
A. 使えます。両方の DB を並べ替えながら1行ずつ読むので、メモリーはほとんど使いません。時間は行数にほぼ比例します。

**Q. 文字の「1」と数の 1 が違いとして出ます。**
A. SQLite では型が違う値なので、違いとして出します。同じとみなしたいときは `--loose` を付けてください。

**Q. 日本語の表名や列名は使えますか？**
A. 使えます。英字の大文字と小文字は、SQLite と同じく区別しません。

## ファイル構成

```
sqlite_data_diff.py      本体（この1ファイルだけで動く）
tests/                   テスト（python -m unittest）
examples/                見本の DB を作るスクリプトと、定期チェックの例
docs/                    GitHub Pages のマニュアル（index.html と画像）
.github/                 テストの自動実行、Issue と Pull Request のひな形
pyproject.toml           pip で入れるための設定
```

## 開発

```sh
python -m unittest discover -s tests
```

くわしくは [CONTRIBUTING.md](CONTRIBUTING.md) をご覧ください。脆弱性の報告は [SECURITY.md](SECURITY.md) の手順でお願いします。変更履歴は [CHANGELOG.md](CHANGELOG.md) にあります。

## ライセンス

[BSD 3-Clause License](LICENSE)

SQLite は Hipp, Wyrick & Company, Inc. の登録商標です。このツールは、SQLite の公式プロジェクトとは関係ありません。

制作: [門王](https://monou.jp)

---

### English summary

**sqlite-data-diff** compares the *data* in two SQLite databases row by row (matched by primary key) and lists added rows, removed rows and changed values. It opens both databases read-only, hides values unless `--show` is given, can export a CSV (`--csv`) or an SQL script that restores the old contents (`--sql`, never executed automatically), and returns exit code 0 (same) / 1 (different) / 2 (error) for automation (`--quiet`). Single file, Python 3.6+, no dependencies. The interface and messages are in Japanese.

```sh
python3 -m pip install git+https://github.com/monou-jp/SqliteDataDiff
sqlite-data-diff backup.db app.db --summary
```
