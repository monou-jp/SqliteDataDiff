# 例

| ファイル | 内容 |
|---|---|
| [make_sample.py](make_sample.py) | 試すための DB を2つ（`sample/backup.db` と `sample/app.db`）作ります。名前や電話番号は架空のものです |
| [check_backup.sh](check_backup.sh) | 控えと今の DB を毎晩比べ、違いがあれば終了コード 1 で知らせる例です |

## 見本で試す

```
python3 examples/make_sample.py
python3 sqlite_data_diff.py sample/backup.db sample/app.db
python3 sqlite_data_diff.py sample/backup.db sample/app.db --ignore 更新日時 --show
python3 sqlite_data_diff.py sample/backup.db sample/app.db --sql sample/back.sql
```

`sample/` は `.gitignore` に入っているので、誤って公開されることはありません。
