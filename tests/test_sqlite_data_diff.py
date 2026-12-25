import contextlib
import csv
import gzip
import io
import json
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlite_data_diff as lr  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.d), True)

    def db(self, name, sql, rows=()):
        c = sqlite3.connect(str(self.d / name))
        c.executescript(sql)
        for s, xs in rows:
            c.executemany(s, xs)
        c.commit()
        c.close()
        return str(self.d / name)

    def go(self, *a):
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            try:
                c = lr.main([str(x) for x in a])
            except SystemExit as x:
                c = x.code
        return c, o.getvalue() + e.getvalue()

    def js(self, a, b, *x):
        c, o = self.go(a, b, "--json", "--limit", "0", *x)
        r = json.loads(o)
        self.assertEqual(c, 0 if r["same"] else 1)
        return r

    def num(self, t):
        return t["added"], t["removed"], t["changed"], t["same"]

    def apply(self, sql_file, db):
        with io.open(sql_file, encoding="utf-8") as f:
            sql = f.read()
        con = sqlite3.connect(db)
        con.executescript(sql)
        con.close()


T = "CREATE TABLE 患者(id INTEGER PRIMARY KEY, 氏名 TEXT, 電話 TEXT);"


class DiffTest(Base):
    def test_basic(self):
        a = self.db("a.db", T + "INSERT INTO 患者 VALUES(1,'見本一','1'),(2,'見本二','2'),(3,'見本三','3');")
        b = self.db("b.db", T + "INSERT INTO 患者 VALUES(1,'見本一','1'),(3,'見本三','33'),(4,'見本四',NULL);")
        t = self.js(a, b, "--show")["tables"][0]
        self.assertEqual(self.num(t), (1, 1, 1, 1))
        self.assertEqual([r["change"] for r in t["rows"]], ["remove", "change", "add"])
        self.assertEqual(t["rows"][1]["columns"], {"電話": ["3", "33"]})
        self.assertEqual(self.js(a, b, "--ignore", "電話")["tables"][0]["changed"], 0)
        c, o = self.go(a, b)
        self.assertEqual(c, 1)
        self.assertIn("~ id=3  電話", o)
        c, o = self.go(a, b, "--show")
        self.assertIn("電話  「3」 → 「33」", o)

    def test_values_are_hidden(self):
        s = "CREATE TABLE t(mail TEXT PRIMARY KEY, a TEXT);CREATE TABLE u(a TEXT);"
        a = self.db("a.db", s + "INSERT INTO t VALUES('SECRET1','x');INSERT INTO u VALUES('SECRET2');")
        b = self.db("b.db", s + "INSERT INTO t VALUES('SECRET1','SECRET3'),('SECRET4','y');")
        f = self.d / "o.csv"
        out = self.go(a, b)[1] + self.go(a, b, "--json")[1] + self.go(a, b, "--csv", f)[1] + f.read_text(encoding="utf-8")
        self.assertNotIn("SECRET", out)
        self.assertIn("SECRET4", self.go(a, b, "--show")[1])

    def test_same_and_order(self):
        a = self.db("a.db", "CREATE TABLE t(a INTEGER PRIMARY KEY, b, c);INSERT INTO t VALUES(1,2,3),(2,NULL,'');")
        b = self.db("b.db", "CREATE TABLE T(C, B, A INTEGER PRIMARY KEY);INSERT INTO T VALUES('',NULL,2),(3,2,1);")
        self.assertEqual(self.go(a, b)[0], 0)

    def test_types(self):
        s = "CREATE TABLE t(id INTEGER PRIMARY KEY, a);"
        a = self.db("a.db", s + "INSERT INTO t VALUES(1,1),(2,'x'),(3,NULL),(4,1.0),(5,'001');")
        b = self.db("b.db", s + "INSERT INTO t VALUES(1,'1'),(2,x'78'),(3,''),(4,1),(5,'1');")
        self.assertEqual(self.num(self.js(a, b)["tables"][0]), (0, 0, 4, 1))
        self.assertEqual(self.num(self.js(a, b, "--loose")["tables"][0]), (0, 0, 2, 3))

    def test_loose_key(self):
        a = self.db("a.db", "CREATE TABLE t(id INTEGER PRIMARY KEY, a);INSERT INTO t VALUES(2,'a'),(10,'b');")
        b = self.db("b.db", "CREATE TABLE t(id TEXT PRIMARY KEY, a);INSERT INTO t VALUES('2','a'),('10','c');")
        self.assertEqual(self.num(self.js(a, b)["tables"][0]), (2, 2, 0, 0))
        self.assertEqual(self.num(self.js(a, b, "--loose")["tables"][0]), (0, 0, 1, 1))

    def test_no_key(self):
        a = self.db("a.db", "CREATE TABLE t(a,b);INSERT INTO t VALUES(1,1),(1,1),(2,2),(NULL,'x');")
        b = self.db("b.db", "CREATE TABLE t(a,b);INSERT INTO t VALUES(2,3),(NULL,'x'),(1,1);")
        self.assertEqual(self.num(self.js(a, b)["tables"][0]), (1, 2, 0, 2))

    def test_key_option_and_duplicates(self):
        a = self.db("a.db", "CREATE TABLE t(a,b);INSERT INTO t VALUES(1,1),(2,2);")
        b = self.db("b.db", "CREATE TABLE t(a,b);INSERT INTO t VALUES(1,1),(2,3);")
        self.assertEqual(self.num(self.js(a, b, "--key", "t=a")["tables"][0]), (0, 0, 1, 1))
        c = self.db("c.db", "CREATE TABLE t(a,b);INSERT INTO t VALUES(1,1),(2,2),(2,3);")
        t = self.js(a, c, "--key", "t=a")["tables"][0]
        self.assertEqual(self.num(t), (1, 0, 0, 2))
        self.assertIn("複数", t["notes"][0])

    def test_nocase_key(self):
        s = "CREATE TABLE t(k TEXT COLLATE NOCASE, v, PRIMARY KEY(k));"
        a = self.db("a.db", s + "INSERT INTO t VALUES('B',1),('a',2),('c',3);")
        b = self.db("b.db", s + "INSERT INTO t VALUES('b',1),('a',2),('c',4);")
        self.assertEqual(self.num(self.js(a, b)["tables"][0]), (1, 1, 1, 1))

    def test_composite_and_without_rowid(self):
        s = "CREATE TABLE t(a TEXT, b INTEGER, v, PRIMARY KEY(b, a)) WITHOUT ROWID;"
        a = self.db("a.db", s + "INSERT INTO t VALUES('x',1,1),('y',1,1);")
        b = self.db("b.db", s + "INSERT INTO t VALUES('x',1,1),('y',1,2),('x',2,1);")
        t = self.js(a, b)["tables"][0]
        self.assertEqual((self.num(t), t["key"]), ((1, 0, 1, 1), ["b", "a"]))

    def test_schema_difference(self):
        a = self.db("a.db", "CREATE TABLE t(id INTEGER PRIMARY KEY, a, x);CREATE TABLE g(a);INSERT INTO t VALUES(1,1,1);")
        b = self.db("b.db", "CREATE TABLE t(id INTEGER PRIMARY KEY, a, y);CREATE TABLE h(a);INSERT INTO t VALUES(1,1,2);INSERT INTO h VALUES(1);")
        r = self.js(a, b)
        self.assertEqual(r["tables"][0]["same"], 1)
        self.assertEqual(len(r["tables"][0]["notes"]), 2)
        self.assertEqual([(x["change"], x["name"], x["rows"]) for x in r["only_in_one"]], [("remove", "g", 0), ("add", "h", 1)])
        self.assertTrue(self.js(a, b, "--table", "t")["same"])

    def test_utf16_and_broken_text(self):
        ks = ["\U0001F600", "Ａ", "あ", "a", ""]
        a = self.db("a.db", "CREATE TABLE t(k TEXT PRIMARY KEY, v);", [("INSERT INTO t VALUES(?,1)", [(k,) for k in ks])])
        b = self.db("b.db", "PRAGMA encoding='UTF-16';CREATE TABLE t(k TEXT PRIMARY KEY, v);", [("INSERT INTO t VALUES(?,1)", [(k,) for k in ks])])
        self.assertEqual(self.js(a, b)["tables"][0]["same"], 5)
        c = self.db("c.db", "CREATE TABLE t(k TEXT PRIMARY KEY, v);INSERT INTO t VALUES(CAST(x'82a0ff' AS TEXT), 1);")
        self.assertEqual(self.go(a, c, "--show")[0], 1)

    def test_gz_and_read_only(self):
        a = self.db("a.db", T + "INSERT INTO 患者 VALUES(1,'x','1');")
        raw = Path(a).read_bytes()
        with gzip.open(str(self.d / "a.db.gz"), "wb") as f:
            f.write(raw)
        self.assertEqual(self.go(self.d / "a.db.gz", a)[0], 0)
        self.assertEqual(Path(a).read_bytes(), raw)
        self.assertEqual(sorted(p.name for p in self.d.iterdir()), ["a.db", "a.db.gz"])

    def test_broken_gz(self):
        (self.d / "x.gz").write_bytes(b"\x1f\x8b" + b"\x00" * 40)
        c, o = self.go(self.d / "x.gz", self.db("a.db", T))
        self.assertEqual(c, 2, o)
        self.assertIn("[ NG ]", o)

    def test_path_with_special_chars(self):
        (self.d / "控え #1 %20").mkdir()
        a = self.db("控え #1 %20/a.db", T + "INSERT INTO 患者 VALUES(1,'x','1');")
        b = self.db("b.db", T + "INSERT INTO 患者 VALUES(1,'x','1');")
        self.assertEqual(self.go(a, b), (0, self.go(a, b)[1]))

    @unittest.skipUnless(os.name == "nt", "Windows の共有フォルダー")
    def test_unc_path(self):
        a = self.db("a.db", T)
        unc = "\\\\localhost\\%s$%s" % (a[0], a[2:])
        if not os.path.exists(unc):
            self.skipTest("管理共有なし")
        self.assertEqual(self.go(unc, self.db("b.db", T))[0], 0)

    def test_csv(self):
        a = self.db("a.db", T + "INSERT INTO 患者 VALUES(1,'=1+1','-5'),(2,'改\n行','2');")
        b = self.db("b.db", T + "INSERT INTO 患者 VALUES(1,'@x','-5');")
        f = str(self.d / "o.csv")
        self.go(a, b, "--csv", f, "--show")
        with io.open(f, encoding="utf-8-sig", newline="") as h:
            r = list(csv.reader(h))
        self.assertEqual(r[1], ["患者", "変更", "1", "氏名", "'=1+1", "'@x"])
        self.assertEqual(r[2], ["患者", "削除", "2", "氏名", "改\n行", ""])
        self.assertEqual(self.go(a, b, "--csv", f)[0], 2)
        self.assertEqual(self.go(a, b, "--csv", a, "--force")[0], 2)
        if os.name == "posix":
            self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)
        self.assertEqual(self.go(a, b, "--csv", f, "--force")[0], 1)

    def test_csv_names_are_not_formulas(self):
        s = 'CREATE TABLE "=HYPERLINK(""x"")"(id INTEGER PRIMARY KEY, "@c" TEXT);'
        a = self.db("a.db", s + 'INSERT INTO "=HYPERLINK(""x"")" VALUES(1, \'a\');')
        b = self.db("b.db", s + 'INSERT INTO "=HYPERLINK(""x"")" VALUES(1, \'＝1\');')
        f = str(self.d / "o.csv")
        self.go(a, b, "--csv", f, "--show")
        with io.open(f, encoding="utf-8-sig", newline="") as h:
            r = list(csv.reader(h))
        self.assertEqual(r[1], ["'=HYPERLINK(\"x\")", "変更", "1", "'@c", "a", "'＝1"])

    def test_no_partial_file(self):
        a = self.db("a.db", T)
        b = self.db("b.db", T)
        self.assertEqual(self.go(a, b, "--csv", self.d / "o.csv", "--table", "zz")[0], 2)
        self.assertEqual(self.go(a, b, "--csv", self.d / "nofolder" / "o.csv")[0], 2)
        self.assertEqual(self.go(a, b, "--csv", self.d / "o.csv", "--sql", self.d / "nofolder" / "o.sql")[0], 2)
        self.assertEqual(sorted(p.name for p in self.d.iterdir()), ["a.db", "b.db"])

    def test_control_chars_are_not_printed(self):
        bad = "x\x1b[31m\x9b31m\u202eevil"
        s = "CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT);"
        a = self.db("a.db", s + "INSERT INTO t VALUES(1,'a');")
        b = self.db("b.db", s, [("INSERT INTO t VALUES(?,?)", [(1, bad)])])
        o = self.go(a, b, "--show", "--no-color")[1]
        for c in ("\x1b", "\x9b", "\u202e"):
            self.assertNotIn(c, o)
        o = self.go(a, b, "--show", "--json")[1]
        for c in ("\x1b", "\x9b", "\u202e"):
            self.assertNotIn(c, o)
        self.assertEqual(json.loads(o)["tables"][0]["rows"][0]["columns"]["v"][1], bad)
        c, o = self.go(a, b, "--key", "t\x1b[2J=zz")
        self.assertEqual(c, 2)
        self.assertNotIn("\x1b", o)

    def test_long_text_and_invisible(self):
        s = "CREATE TABLE t(id INTEGER PRIMARY KEY, a);"
        a = self.db("a.db", s, [("INSERT INTO t VALUES(?,?)", [(1, "長" * 100 + "前" + "い" * 100), (2, "x\n")])])
        b = self.db("b.db", s, [("INSERT INTO t VALUES(?,?)", [(1, "長" * 100 + "後" + "い" * 100), (2, "x\t")])])
        o = self.go(a, b, "--show")[1]
        self.assertIn("前", o)
        self.assertIn("後", o)
        self.assertIn("見えない文字", o)

    def test_hint_limit(self):
        s = "CREATE TABLE t(id INTEGER PRIMARY KEY, 更新日時);"
        a = self.db("a.db", s, [("INSERT INTO t VALUES(?,?)", [(i, "a") for i in range(50)])])
        b = self.db("b.db", s, [("INSERT INTO t VALUES(?,?)", [(i, "b") for i in range(50)])])
        o = self.go(a, b)[1]
        self.assertIn("--ignore t.更新日時", o)
        self.assertIn("ほか 30 件", o)
        self.assertNotIn("id=", self.go(a, b, "--summary")[1])

    def test_quiet(self):
        a = self.db("a.db", T + "INSERT INTO 患者 VALUES(1,'x','1');")
        b = self.db("b.db", T + "INSERT INTO 患者 VALUES(1,'x','2');")
        self.assertEqual(self.go(a, b, "-q"), (1, ""))
        self.assertEqual(self.go(a, b, "-q", "--ignore", "電話"), (0, ""))
        self.assertEqual(self.go(a, a, "-q")[0], 2)
        self.assertEqual(self.go(a, b, "-q", "--json")[0], 2)
        f = self.d / "o.csv"
        self.assertEqual(self.go(a, b, "-q", "--csv", f), (1, ""))
        self.assertTrue(f.exists())

    def test_patterns(self):
        s = ("CREATE TABLE log_a(id INTEGER PRIMARY KEY, v, 更新日時);CREATE TABLE log_b(id INTEGER PRIMARY KEY, v, 更新日時);"
             "CREATE TABLE main(id INTEGER PRIMARY KEY, v, 更新日時);")
        a = self.db("a.db", s + "INSERT INTO log_a VALUES(1,1,1);INSERT INTO log_b VALUES(1,1,1);INSERT INTO main VALUES(1,1,1);")
        b = self.db("b.db", s + "INSERT INTO log_a VALUES(1,2,2);INSERT INTO log_b VALUES(1,2,2);INSERT INTO main VALUES(1,1,2);")
        self.assertEqual([t["name"] for t in self.js(a, b, "--table", "LOG_*")["tables"]], ["log_a", "log_b"])
        self.assertTrue(self.js(a, b, "--skip-table", "log_?", "--ignore", "*.更新*")["same"])
        self.assertEqual(self.js(a, b, "--ignore", "log_*.v")["tables"][0]["columns"], {"更新日時": 1})
        self.assertEqual(self.go(a, b, "--table", "nothing_*")[0], 2)
        self.assertEqual(self.go(a, b, "--ignore", "*.nothing")[0], 2)

    def test_dotted_column_and_key_with_equals(self):
        s = 'CREATE TABLE "a=b"("x.y", z);'
        a = self.db("a.db", s + 'INSERT INTO "a=b" VALUES(1,1),(2,2);')
        b = self.db("b.db", s + 'INSERT INTO "a=b" VALUES(1,9),(2,2);')
        self.assertTrue(self.js(a, b, "--ignore", "z")["same"])
        t = self.js(a, b, "--key", "a=b=x.y")["tables"][0]
        self.assertEqual((self.num(t), t["key"]), ((0, 0, 1, 1), ["x.y"]))
        self.assertTrue(self.js(a, b, "--key", "a=b=x.y", "--ignore", "a=b.z")["same"])

    def test_tolerance(self):
        s = "CREATE TABLE t(id INTEGER PRIMARY KEY, a);"
        a = self.db("a.db", s + "INSERT INTO t VALUES(1,0.1),(2,1),(3,'1'),(4,5);")
        b = self.db("b.db", s + "INSERT INTO t VALUES(1,0.1000001),(2,1.0005),(3,'1.0001'),(4,6);")
        self.assertEqual(self.num(self.js(a, b)["tables"][0]), (0, 0, 4, 0))
        self.assertEqual(self.num(self.js(a, b, "--tolerance", "0.001")["tables"][0]), (0, 0, 2, 2))
        self.assertEqual(self.go(a, b, "--tolerance", "-1")[0], 2)

    def test_json_infinity(self):
        s = "CREATE TABLE t(id INTEGER PRIMARY KEY, a);"
        a = self.db("a.db", s + "INSERT INTO t VALUES(1,9e999);")
        b = self.db("b.db", s + "INSERT INTO t VALUES(1,-9e999);")
        self.assertEqual(self.js(a, b, "--show")["tables"][0]["rows"][0]["columns"]["a"], ["inf", "-inf"])

    def test_sql(self):
        w = '"we""ird"'
        s = "CREATE TABLE t(id INTEGER PRIMARY KEY, a, b);CREATE TABLE u(a, b);CREATE TABLE %s(k TEXT, j, v, PRIMARY KEY(k, j)) WITHOUT ROWID;" % w
        a = self.db("a.db", s, [("INSERT INTO t VALUES(?,?,?)", [(1, "it's", b"\x00\xff"), (2, 1.5, None), (3, "x\x00y", float("inf"))]),
                                ("INSERT INTO u VALUES(?,?)", [(1, 1), (2, 2)]),
                                ("INSERT INTO %s VALUES(?,?,?)" % w, [("あ", 1, "改\n行"), ("い", 2, None)])])
        b = self.db("b.db", s, [("INSERT INTO t VALUES(?,?,?)", [(1, "its", b"\x00\xff"), (4, "new", 1)]),
                                ("INSERT INTO u VALUES(?,?)", [(1, 1), (3, 3)]),
                                ("INSERT INTO %s VALUES(?,?,?)" % w, [("あ", 1, "改行"), ("う", 3, 1)])])
        f = str(self.d / "back.sql")
        c, o = self.go(a, b, "--sql", f)
        self.assertEqual(c, 1, o)
        self.assertIn("主キーがない表で増えた 1 行", o)
        c = str(self.d / "c.db")
        shutil.copy(b, c)
        self.apply(f, c)
        r = self.js(a, c)
        self.assertEqual([self.num(t) for t in r["tables"]], [(0, 0, 0, 3), (1, 0, 0, 2), (0, 0, 0, 2)])
        self.assertEqual(self.go(a, b, "--sql", f)[0], 2)
        self.assertEqual(self.go(a, b, "--sql", f, "--force", "--loose")[0], 2)
        self.assertEqual(self.go(a, b, "--sql", f, "--csv", f, "--force")[0], 2)

    def test_errors(self):
        a = self.db("a.db", T)
        b = self.db("b.db", T)
        (self.d / "x").write_bytes(b"not a db" * 10)
        for x in ((a, a), (a, self.d / "none"), (a, self.d / "x"), (a, b, "--table", "zz"), (a, b, "--ignore", "zz"), (a, b, "--key", "患者"),
                  (a, b, "--key", "患者=zz"), (a, b, "--key", "zz=id"), (a, b, "--limit", "-1")):
            c, o = self.go(*x)
            self.assertEqual(c, 2, o)
        self.assertFalse((self.d / "none").exists())

    def test_virtual(self):
        try:
            a = self.db("a.db", "CREATE VIRTUAL TABLE f USING fts5(a);INSERT INTO f VALUES('x');" + T)
        except sqlite3.Error:
            self.skipTest("fts5 なし")
        c, o = self.go(a, self.db("b.db", T))
        self.assertEqual(c, 0, o)
        self.assertIn("仮想表 f", o)


class RandomTest(Base):
    """でたらめなデータで、単純な方法で数えた答えと一致することを確かめる"""
    N = int(os.environ.get("DATA_DIFF_RANDOM", "60"))

    def test_random(self):
        for seed in range(self.N):
            r = random.Random(seed)
            val = lambda: r.choice([None, 0, 1, 1.5, -3, 2 ** 60, "", "a", "A", "あ", "1", "it's", b"", b"a", b"\xff", "\U0001F600", "Ａ"])
            pk = r.choice(["", "PRIMARY KEY(k)", "PRIMARY KEY(k, j)"])
            n = 0 if not pk else pk.count(",") + 1
            s = "CREATE TABLE t(k, j, v, w%s);" % (", " + pk if pk else "")
            data = []
            for i in range(2):
                rows, seen = [], set()
                for _ in range(r.randint(0, 25)):
                    x = (r.choice([1, 2, 3, "a", "b", "A", "あ", b"a", 1.5, "\U0001F600", "Ａ"]), r.choice([1, "x"]), val(), val())
                    k = tuple(lr.rank(lr.Text(c.encode()) if isinstance(c, str) else c) for c in x[:n])
                    if not n or k not in seen:
                        seen.add(k)
                        rows.append(x)
                data.append(rows)
            if r.random() < .3:
                data[1] = data[0][::-1]
            ps = [self.db("%d.db" % i, ("PRAGMA encoding='UTF-16le';" if r.random() < .3 else "") + s, [("INSERT INTO t VALUES(?,?,?,?)", rows)]) for i, rows in enumerate(data)]
            tag = lambda row: tuple((type(c) in (int, float) and "n" or type(c).__name__, c) for c in row)
            a, b = [[tag(x) for x in rows] for rows in data]
            if n:
                x, y = {t[:n]: t for t in a}, {t[:n]: t for t in b}
                want = (len(set(y) - set(x)), len(set(x) - set(y)), sum(x[k] != y[k] for k in x if k in y), sum(x[k] == y[k] for k in x if k in y))
            else:
                rest, same = list(b), 0
                for t in a:
                    if t in rest:
                        rest.remove(t)
                        same += 1
                want = (len(rest), len(a) - same, 0, same)
            f = str(self.d / "back.sql")
            got = self.js(ps[0], ps[1], "--sql", f, "--force")["tables"][0]
            self.assertEqual(self.num(got), want, "seed %d" % seed)
            if n:                                            # 書き出した SQL で、前の内容に戻ること
                self.apply(f, ps[1])
                self.assertTrue(self.js(ps[0], ps[1])["same"], "seed %d" % seed)
            for p in ps:
                os.remove(p)


if __name__ == "__main__":
    unittest.main()
