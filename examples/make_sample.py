"""試すための DB を2つ（sample/backup.db と sample/app.db）作ります。

  python3 examples/make_sample.py            sample/ に作る
  python3 examples/make_sample.py 別のフォルダ  ほかの場所に作る

人の名前や電話番号、住所はすべて架空のものです。
backup.db を控え、app.db を今の DB に見立て、app.db だけを少し変えています。
  - 患者 id=18 を消す（あわせて、その人の予約 4 件も消す）
  - 患者 id=25 の電話と更新日時を変える
  - 患者 id=40 の住所の末尾に、見えにくい空白を足す
  - 患者 id=241 を増やす
"""
import sqlite3
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):                       # 日本語を出せない出力先でも落ちないようにする
    sys.stdout.reconfigure(errors="replace")

d = Path(sys.argv[1] if len(sys.argv) > 1 else "sample")
if (d / "app.db").exists() or (d / "backup.db").exists():
    sys.exit("すでにあります: %s（作り直すときは消してください）" % d)
d.mkdir(parents=True, exist_ok=True)
for name in ("backup.db", "app.db"):
    con = sqlite3.connect(str(d / name))
    con.executescript("""
    CREATE TABLE 患者 (id INTEGER PRIMARY KEY, 氏名 TEXT, 電話 TEXT, 住所 TEXT, 更新日時 TEXT);
    CREATE TABLE 予約 (id INTEGER PRIMARY KEY, 患者id INTEGER, 日付 TEXT);
    CREATE TABLE 休診日 (日付 TEXT PRIMARY KEY, 理由 TEXT);
    """)
    con.executemany("INSERT INTO 患者 VALUES (?, ?, ?, ?, ?)",
                    [(i, "見本 %d" % i, "000-0000-%04d" % i, "見本市本町%d" % i, "2026-12-01") for i in range(1, 241)])
    con.executemany("INSERT INTO 予約 VALUES (?, ?, ?)", [(i, i % 240 + 1, "2026-12-%02d" % (i % 28 + 1)) for i in range(1, 861)])
    con.execute("INSERT INTO 休診日 VALUES ('2026-12-29', '年末')")
    if name == "app.db":                                     # 今の DB だけ、少し変える
        con.execute("DELETE FROM 患者 WHERE id = 18")
        con.execute("DELETE FROM 予約 WHERE 患者id = 18")
        con.execute("UPDATE 患者 SET 電話 = '000-0000-2222', 更新日時 = '2026-12-24' WHERE id = 25")
        con.execute("UPDATE 患者 SET 住所 = 住所 || ' ' WHERE id = 40")
        con.execute("INSERT INTO 患者 VALUES (241, '見本 花子', '000-0000-1111', '見本市新町1', '2026-12-24')")
    con.commit()
    con.close()
print("作りました: %s、%s" % (d / "backup.db", d / "app.db"))
print("試す:      python3 sqlite_data_diff.py %s %s" % (d / "backup.db", d / "app.db"))
