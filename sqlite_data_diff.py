#!/usr/bin/env python3
"""sqlite-data-diff - 2つの SQLite のデータを比べ、増えた行・消えた行・変わった値を見つけるツール

  python3 sqlite_data_diff.py 前.db 今.db                 違いを見る（値は伏せる）
  python3 sqlite_data_diff.py 前.db 今.db --show          値も表示する
  python3 sqlite_data_diff.py 前.db 今.db --summary       表ごとの件数だけを見る
  python3 sqlite_data_diff.py 前.db 今.db --ignore 更新日時   違って当然の列を除く
  python3 sqlite_data_diff.py 前.db 今.db --csv diff.csv  違いの一覧を Excel で開ける形で書き出す
  python3 sqlite_data_diff.py 前.db 今.db --sql back.sql  前の内容に戻すための SQL を書き出す（実行はしない）
  python3 sqlite_data_diff.py 前.db 今.db --quiet         何も出さず、終了コードだけを返す

DB は読み取り専用で開き、書き換えません。gzip で圧縮した控え（.gz）もそのまま比べられます。
Python 3.6 以上。標準ライブラリだけで動きます。

BSD 3-Clause License  Copyright (c) 2026 門王 https://monou.jp
https://monou-jp.github.io/SqliteDataDiff/
"""
import argparse
import csv
import fnmatch
import gzip
import io
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
import zlib
from collections import OrderedDict
from pathlib import Path
from urllib.parse import quote

__version__ = "1.1.0"
URL = "https://monou-jp.github.io/SqliteDataDiff/"
HIDDEN = "（伏せています）"
NEAR = 40                                                   # 値の表示の長さ


class Fail(Exception):
    """利用者に伝えて止めるエラー"""


class Duplicate(Exception):
    """突き合わせに使う列の値が重複している"""


class Text(bytes):
    """文字の値。BLOB と区別し、壊れた文字コードでも止まらないよう、バイトのまま扱う"""
    __slots__ = ()


ASCII = {i: i + 32 for i in range(65, 91)}


def low(s):
    """SQLite と同じく、英字だけ大文字と小文字を区別しない"""
    return s.translate(ASCII)


def q(name):
    return '"%s"' % name.replace('"', '""')


# 端末を操作する制御文字（C0・C1）と、表示の向きを変えて見た目を偽る文字
UNSAFE = re.compile("[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]+")


UNSAFE_JSON = re.compile("[\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]+")  # 改行などは json が書き換える


def one(s):
    """画面に出す前に、改行や制御文字を空白に置き換える"""
    return UNSAFE.sub(" ", s)


def pattern(p):
    return any(c in p for c in "*?[")


def pick(p, names, flag):
    """名前か、* や ? を使った形に合うものを返す。1つも合わなければ止める"""
    lp = low(p)
    if lp in names:
        return [lp]
    hit = [n for n in names if pattern(p) and fnmatch.fnmatchcase(n, lp)]
    if not hit:
        raise Fail("%s に合うものがありません: %s" % (flag, p))
    return hit


# ---------------------------------------------------------------- DB を読む
SHADOW = ("content", "docsize", "config", "data", "idx", "segments", "segdir", "stat", "node", "parent", "rowid")


class Table(object):
    def __init__(self, con, name):
        self.name, self.cols, pk = name, OrderedDict(), []
        for _, c, _, _, _, k in con.execute("PRAGMA table_info(%s)" % q(name)):
            self.cols[low(c)] = c
            if k:
                pk.append((k, low(c)))
        self.pk = [c for _, c in sorted(pk)]


def uri(path):
    """SQLite に渡す読み取り専用の URI。\\\\server\\share のような共有フォルダーも開けるようにする"""
    p = Path(path).resolve().as_posix()
    return "file://" + quote(p if p.startswith("/") else "/" + p, safe="/:$") + "?mode=ro"


class Db(object):
    def __init__(self, path, tmp, opened):
        self.path = path
        try:
            with open(str(path), "rb") as f:
                head = f.read(16)
            if head[:2] == b"\x1f\x8b":
                real = os.path.join(tmp, "%d.db" % len(os.listdir(tmp)))
                with gzip.open(str(path), "rb") as f, open(real, "wb") as g:
                    shutil.copyfileobj(f, g, 1 << 20)
                with open(real, "rb") as f:
                    head = f.read(16)
            else:
                real = str(path)
        except (OSError, EOFError, zlib.error) as e:
            raise Fail("開けません: %s（%s）" % (path, getattr(e, "strerror", None) or e))
        if head and head != b"SQLite format 3\0":
            raise Fail("SQLite の DB ではありません（暗号化された DB には対応していません）: %s" % path)
        try:
            self.con = sqlite3.connect(uri(real), uri=True, timeout=10, isolation_level=None)
            opened.append(self.con)
            # 中身を信用しない: 定義に書かれた関数を動かさず、壊れたページで止まるようにする
            for s in ("PRAGMA trusted_schema = OFF", "PRAGMA cell_size_check = ON"):
                self.con.execute(s)
            self.con.execute("BEGIN")                        # 比べている間に書き込まれても、同じ時点の内容を読む
            self.utf8 = self.con.execute("PRAGMA encoding").fetchone()[0] == "UTF-8"
            rows = self.con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' ORDER BY rowid").fetchall()
            virtual = [low(n) for n, s in rows if re.match(r"\s*CREATE\s+VIRTUAL", s or "", re.I)]
            shadow = {v + "_" + x for v in virtual for x in SHADOW}
            self.virtual = [n for n, _ in rows if low(n) in virtual]
            self.tables = OrderedDict((low(n), Table(self.con, n)) for n, _ in rows
                                      if not low(n).startswith("sqlite_") and low(n) not in shadow and low(n) not in virtual)
        except sqlite3.Error as e:
            raise Fail("DB を読めません: %s（%s）" % (path, e))
        self.con.text_factory = Text
        self.con.create_collation("DATA_DIFF_UTF8", lambda a, b: (a.encode("utf-8", "surrogatepass") > b.encode("utf-8", "surrogatepass"))
                                  - (a.encode("utf-8", "surrogatepass") < b.encode("utf-8", "surrogatepass")))

    def count(self, t):
        return self.con.execute("SELECT count(*) FROM %s" % q(t.name)).fetchone()[0]

    def rows(self, t, cols, order, loose):
        """cols の値を、先頭の order 個の列の順に読む"""
        names = [q(t.cols[c]) for c in cols]
        head = ["CAST(%s AS TEXT)" % n if loose else n for n in names[:order]]
        coll = "BINARY" if self.utf8 else "DATA_DIFF_UTF8"
        sql = "SELECT %s FROM %s ORDER BY %s" % (", ".join(head + names[order:]), q(t.name), ", ".join("%s COLLATE %s" % (h, coll) for h in head))
        return iter(self.con.execute(sql))


# ---------------------------------------------------------------- 比べる
def rank(v):
    """SQLite の並び順（NULL → 数 → 文字 → BLOB）"""
    if v is None:
        return (0, 0)
    if isinstance(v, Text):
        return (2, bytes(v))
    return (3, v) if isinstance(v, bytes) else (1, v)


def plain(v):
    """型の違いを無視して比べるための形。1 と「1」、1.0 と 1 を同じとみなす"""
    if v is None or isinstance(v, bytes):
        return v if v is None else bytes(v)
    if isinstance(v, float) and v == v and abs(v) < 1e15 and v == int(v):
        v = int(v)
    return str(v).encode()


def number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def same(a, b, loose, tol=0):
    if tol and number(a) and number(b) and abs(a - b) <= tol:
        return True
    if loose:
        return plain(a) == plain(b)
    return a == b and isinstance(a, Text) == isinstance(b, Text)


def merge(a, b, n):
    """n 個の列で並んだ2つの行の列を突き合わせ、(前の行, 新しい行) を順に返す"""
    def keyed(rows):
        last = None
        for r in rows:
            k = tuple(rank(v) for v in r[:n])
            if k == last:
                raise Duplicate()
            last = k
            yield k, r
    a, b = keyed(a), keyed(b)
    x, y = next(a, None), next(b, None)
    while x or y:
        if y is None or x is not None and x[0] < y[0]:
            yield x[1], None
            x = next(a, None)
        elif x is None or y[0] < x[0]:
            yield None, y[1]
            y = next(b, None)
        else:
            yield x[1], y[1]
            x, y = next(a, None), next(b, None)


def merge_whole(a, b):
    """行全体で突き合わせる。同じ行が何行あるかも比べる"""
    x, y = next(a, None), next(b, None)
    while x is not None or y is not None:
        i = None if x is None else tuple(rank(v) for v in x)
        j = None if y is None else tuple(rank(v) for v in y)
        if j is None or i is not None and i < j:
            yield x, None
            x = next(a, None)
        elif i is None or j < i:
            yield None, y
            y = next(b, None)
        else:
            yield x, y
            x, y = next(a, None), next(b, None)


class Result(object):
    def __init__(self, name):
        self.name, self.key, self.notes = name, [], []
        self.added = self.removed = self.changed = self.same = 0
        self.cols = OrderedDict()                            # 列 → 変わった行の数
        self.rows = []                                       # 表示する分だけ
        self.more = 0
        self.skipped = []                                    # 比べなかった列（両方にあるもの）

    @property
    def diff(self):
        return self.added + self.removed + self.changed


def compare_table(old, new, key, opt, sink):
    """表1つを比べる。sink には、違う行を1つずつ渡す"""
    o, n = old.tables[key], new.tables[key]
    res = Result(n.name)
    skip = {c for t, c in opt.ignore if t == key}
    cols = [c for c in o.cols if c in n.cols]
    only_o, only_n = [o.cols[c] for c in o.cols if c not in n.cols], [n.cols[c] for c in n.cols if c not in o.cols]
    if only_o:
        res.notes.append("前だけにある列（比べていません）: " + "、".join(map(one, only_o)))
    if only_n:
        res.notes.append("新しいほうだけにある列（比べていません）: " + "、".join(map(one, only_n)))
    keys = opt.key.get(key)
    if keys:
        for c in keys:
            if c not in cols:
                raise Fail("--key の列が、両方の「%s」にはありません: %s" % (n.name, c))
    else:
        keys = o.pk if o.pk and all(c in n.cols for c in o.pk) else n.pk if n.pk and all(c in o.cols for c in n.pk) else []
    body = [c for c in cols if c not in keys and c not in skip]
    res.skipped = [n.cols[c] for c in cols if c in skip and c not in keys]
    if not keys and not body:
        res.notes.append("比べられる列がありません")
        return res

    def run(pairs, use, k):
        res.key = [n.cols[c] for c in use[:k]]
        names = [n.cols[c] for c in use]
        for x, y in pairs:
            ch = []
            if x is None:
                res.added += 1
            elif y is None:
                res.removed += 1
            else:
                ch = [i for i in range(k, len(use)) if not same(x[i], y[i], opt.loose, opt.tolerance)] if k else []
                if not ch:
                    res.same += 1
                    continue
                res.changed += 1
                for i in ch:
                    res.cols[names[i]] = res.cols.get(names[i], 0) + 1
            row = ("add" if x is None else "remove" if y is None else "change", names, k, x, y, ch)
            sink(res, row)
            if not opt.limit or len(res.rows) < opt.limit:
                res.rows.append(row)
            else:
                res.more += 1

    if keys:
        use = keys + body
        try:
            for db, t in ((old, o), (new, n)):               # 重複があれば、書き出す前に気づけるようにする
                names = ", ".join(("CAST(%s AS TEXT)" if opt.loose else "%s") % q(t.cols[c]) + " COLLATE BINARY" for c in keys)
                if db.con.execute("SELECT 1 FROM %s GROUP BY %s HAVING count(*) > 1 LIMIT 1" % (q(t.name), names)).fetchone():
                    raise Duplicate()
            run(merge(old.rows(o, use, len(keys), opt.loose), new.rows(n, use, len(keys), opt.loose), len(keys)), use, len(keys))
            return res
        except Duplicate:
            res.notes.append("「%s」が同じ行が複数あるため、行全体で比べました" % "、".join(one(n.cols[c]) for c in keys))
    else:
        res.notes.append("主キーがないため、行全体で比べました（値が変わった行は、削除と追加に分かれます。--key で列を指定できます）")
    use = [c for c in cols if c not in skip]
    run(merge_whole(old.rows(o, use, len(use), opt.loose), new.rows(n, use, len(use), opt.loose)), use, 0)
    return res


# ---------------------------------------------------------------- 値の表示
def text(v):
    return v.decode("utf-8", "replace")


def view(v, start=0):
    if v is None:
        return "（空）"
    if isinstance(v, Text):
        s = text(v)
        cut = s[start:start + NEAR]
        return "「%s%s%s」" % ("…" if start else "", one(cut), "…" if start + NEAR < len(s) else "")
    return "（BLOB %d バイト）" % len(v) if isinstance(v, bytes) else repr(v)


def pair(a, b):
    """長い文章では、違いのある場所の近くを見せる"""
    start = 0
    if isinstance(a, Text) and isinstance(b, Text):
        x, y = text(a), text(b)
        i = next((i for i, (c, d) in enumerate(zip(x, y)) if c != d), min(len(x), len(y)))
        if i > NEAR - 10:
            start = i - 10
    s, t = view(a, start), view(b, start)
    return s, t + ("（見えない文字の違い）" if s == t else "")


def key_text(row, show):
    _, names, k, x, y, _ = row
    r = x if x is not None else y
    # 番号のキーは場所を示すために出す。文字のキーは、氏名やメールのことがあるので伏せる
    return "  ".join("%s=%s" % (one(names[i]), view(r[i]) if show or not isinstance(r[i], bytes) else HIDDEN) for i in range(k))


COLOR = {"[ OK ]": "32", "[注意]": "33", "[情報]": "36", "[追加]": "32", "[削除]": "31", "[変更]": "33"}


def width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in s)


def windows_color():
    """Windows の古いコンソールでも、色の指定が文字として出ないようにする"""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h, m = k.GetStdHandle(-11), ctypes.c_ulong()
        if k.GetConsoleMode(h, ctypes.byref(m)):
            return bool(k.SetConsoleMode(h, m.value | 4))
    except Exception:
        pass
    return False


def printer(a):
    if a.quiet:
        return lambda s="", c=None: None
    color = not a.no_color and not os.environ.get("NO_COLOR") and (bool(os.environ.get("FORCE_COLOR")) or sys.stdout.isatty())
    if color and os.name == "nt" and not os.environ.get("FORCE_COLOR"):
        color = windows_color()

    def out(s="", c=None):
        if color and c:
            s = "\x1b[%sm%s\x1b[0m" % (c, s)
        elif color and s[:6] in COLOR:
            s = "\x1b[%sm%s\x1b[0m%s" % (COLOR[s[:6]], s[:6], s[6:])
        elif color and s[:4] in COLOR:
            s = "\x1b[%sm%s\x1b[0m%s" % (COLOR[s[:4]], s[:4], s[4:])
        print(s)
    return out


def print_table(res, a, out, w):
    name = one(res.name) + " " * max(1, w - width(one(res.name)))
    if not res.diff:
        out("[ OK ] %s同じ %s 件" % (name, format(res.same, ",")))
    else:
        out("[変更] %s追加 %s / 削除 %s / 変更 %s / 同じ %s" % ((name,) + tuple(format(x, ",") for x in (res.added, res.removed, res.changed, res.same))))
    pad = " " * 9
    for n in res.notes:
        out(pad + n)
    if res.cols:
        out(pad + "変わった列: " + "、".join("%s %s" % (one(c), format(k, ",")) for c, k in sorted(res.cols.items(), key=lambda x: -x[1])))
    if a.summary:
        return
    for row in res.rows:
        kind, names, k, x, y, ch = row
        mark, col = {"add": ("+", "32"), "remove": ("-", "31"), "change": ("~", None)}[kind]
        head = "%s%s %s" % (pad, mark, key_text(row, a.show) if k else "")
        if kind != "change":
            r = x if y is None else y
            if a.show:
                head += ("  " if k else "") + "  ".join("%s=%s" % (one(names[i]), view(r[i])) for i in range(k, len(names)) if r[i] is not None)
            elif not k:
                head += HIDDEN
            out(head, col)
        elif a.show:
            out(head)
            for i in ch:
                out("%s    %s  %s → %s" % ((pad, one(names[i])) + pair(x[i], y[i])))
        else:
            out(head + "  " + "、".join(one(names[i]) for i in ch))
    if res.more:
        out("%sほか %s 件（--limit 0 で全部を表示）" % (pad, format(res.more, ",")))


# ---------------------------------------------------------------- ファイルに書き出す
class OutFile(object):
    """本人だけが読める一時ファイルに書き、終わったら置き換える。途中で失敗しても、書きかけのファイルを残さない"""

    def __init__(self, path, force, encoding):
        if os.path.lexists(path) and not force:
            raise Fail("すでにあります。上書きするときは --force を付けてください: %s" % path)
        if os.path.isdir(path):
            raise Fail("フォルダーには書き出せません: %s" % path)
        self.path = path
        try:
            fd, self.tmp = tempfile.mkstemp(prefix=".sqlite-data-diff-", suffix=".tmp", dir=os.path.dirname(os.path.abspath(path)))
        except OSError as e:
            raise Fail("書き出せません: %s（%s）" % (path, e.strerror or e))
        self.f = io.open(fd, "w", encoding=encoding, newline="")

    def done(self):
        self.f.close()
        os.replace(self.tmp, self.path)

    def drop(self):
        self.f.close()
        try:
            os.remove(self.tmp)
        except OSError:
            pass


FORMULA = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")


def safe(s):
    """表計算ソフトで数式として動かないようにする"""
    return "'" + s if s[:1] in FORMULA else s


class CsvOut(object):
    """違いを1つ1行で書き出す"""
    KIND = {"add": "追加", "remove": "削除", "change": "変更"}

    def __init__(self, path, show, force):
        self.out = OutFile(path, force, "utf-8-sig")
        self.w, self.show, self.n = csv.writer(self.out.f), show, 0
        self.w.writerow(["表", "違い", "キー", "列", "前の値", "新しい値"])

    @staticmethod
    def cell(v):
        if v is None:
            return ""
        if isinstance(v, bytes) and not isinstance(v, Text):
            return "（BLOB %d バイト）" % len(v)
        if not isinstance(v, bytes):
            return repr(v)
        return safe(text(v))

    def add(self, res, row):
        kind, names, k, x, y, ch = row
        key = [self.cell(v) if self.show or not isinstance(v, bytes) else HIDDEN for v in (x if x is not None else y)[:k]]
        head = [safe(res.name), self.KIND[kind], safe(" / ".join(key))]
        cols = ch if kind == "change" else [i for i in range(k, len(names)) if (x or y)[i] is not None] if self.show else []
        for i in cols:
            vals = [self.cell(r[i]) if r is not None else "" for r in (x, y)] if self.show else [HIDDEN, HIDDEN]
            self.w.writerow(head + [safe(names[i])] + vals)
        if not cols:
            self.w.writerow(head + ["", "", ""])
        self.n += 1

    def done(self):
        self.out.done()


def literal(v):
    """SQL に書く値"""
    if v is None:
        return "NULL"
    if isinstance(v, Text):
        try:
            s = v.decode("utf-8")
            if "\0" not in s:
                return "'%s'" % s.replace("'", "''")
        except UnicodeDecodeError:
            pass
        return "CAST(X'%s' AS TEXT)" % bytes(v).hex().upper()
    if isinstance(v, bytes):
        return "X'%s'" % v.hex().upper()
    if isinstance(v, float):
        return repr(v) if math.isfinite(v) else "%s9e999" % ("-" if v < 0 else "")
    return str(v)


class SqlOut(object):
    """新しい DB を、前の DB の内容に戻すための SQL を書く。実行はしない"""

    def __init__(self, path, force, a):
        self.out = OutFile(path, force, "utf-8")
        self.n, self.manual, self.last = 0, 0, None
        self.f = self.out.f
        self.f.write("-- sqlite-data-diff %s が作った、新しい DB を前の DB の内容に戻すための SQL です。\n"
                     "-- 前の DB:       %s\n-- 新しい DB:     %s\n"
                     "-- 実行する前に、新しい DB の控えを取り、中身を確かめてください。例:\n"
                     "--   sqlite3 新しい.db < この.sql\n"
                     "-- 比べなかった列（--ignore や、前の DB だけにある列）は戻りません。\n"
                     "-- 値を含みます。個人情報の扱いに注意してください。\n\nBEGIN;\n" % (__version__, one(a.old), one(a.new)))

    @staticmethod
    def where(names, r, k):
        return " AND ".join("%s IS %s" % (q(names[i]), literal(r[i])) for i in range(k))

    def add(self, res, row):
        kind, names, k, x, y, ch = row
        t = q(res.name)
        if res.name != self.last:
            self.last = res.name
            self.f.write("\n-- %s\n" % one(res.name))
            if res.skipped:
                self.f.write("-- 比べなかった列（戻りません）: %s\n" % "、".join(map(one, res.skipped)))
        if kind == "remove":
            cols = [i for i in range(len(names))]
            self.f.write("INSERT INTO %s (%s) VALUES (%s);\n" % (t, ", ".join(q(names[i]) for i in cols), ", ".join(literal(x[i]) for i in cols)))
        elif kind == "change":
            self.f.write("UPDATE %s SET %s WHERE %s;\n" % (t, ", ".join("%s = %s" % (q(names[i]), literal(x[i])) for i in ch), self.where(names, x, k)))
        elif k:
            self.f.write("DELETE FROM %s WHERE %s;\n" % (t, self.where(names, y, k)))
        else:
            self.manual += 1                                 # 行を決める列がないので、消すと同じ値の行まで消えてしまう
            self.f.write("-- 主キーがないため、増えた行は消していません: %s\n" % one(", ".join("%s=%s" % (names[i], literal(y[i])) for i in range(len(names)))))
        self.n += 1

    def done(self):
        self.f.write("\nCOMMIT;\n")
        self.out.done()


def json_value(v, show):
    if not show and isinstance(v, bytes):
        return HIDDEN
    if isinstance(v, Text):
        return text(v)
    if isinstance(v, float) and not math.isfinite(v):
        return repr(v)                                       # JSON では Infinity を書けない
    return {"blob_bytes": len(v)} if isinstance(v, bytes) else v


def json_row(row, show):
    kind, names, k, x, y, ch = row
    r = x if x is not None else y
    d = OrderedDict([("change", kind), ("key", OrderedDict((names[i], json_value(r[i], show)) for i in range(k)))])
    if kind == "change":
        d["columns"] = OrderedDict((names[i], [json_value(x[i], True), json_value(y[i], True)] if show else None) for i in ch)
    elif show:
        d["row"] = OrderedDict((names[i], json_value(r[i], True)) for i in range(k, len(names)))
    return d


def json_text(d):
    """端末で見ても安全なように、制御文字は \\uXXXX で書く"""
    return UNSAFE_JSON.sub(lambda m: "".join("\\u%04x" % ord(c) for c in m.group()), json.dumps(d, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- 実行
def options(a, old, new):
    """--table などの指定を確かめる"""
    known = list(OrderedDict.fromkeys(list(old.tables) + list(new.tables)))
    a.tables = {k for t in a.table for k in pick(t, known, "--table")}
    a.skips = {k for t in a.skip_table for k in pick(t, known, "--skip-table")}
    ig = set()
    for x in a.ignore:
        t, d, c = x.rpartition(".")
        # 「表.列」の表が見つからなければ、点を含む列の名前として扱う
        ts = [k for k in known if fnmatch.fnmatchcase(k, low(t))] if d and pattern(t) else [low(t)] if d and low(t) in known else None
        if not ts:
            ts, c = known, x
        hit = {(k, cc) for k in ts for db in (old, new) if k in db.tables for cc in db.tables[k].cols
               if cc == low(c) or pattern(c) and fnmatch.fnmatchcase(cc, low(c))}
        if not hit:
            raise Fail("--ignore の列がありません: %s" % x)
        ig |= hit
    a.ignore = ig
    keys = {}
    for x in a.key:
        # 表の名前に = があってもよいように、知っている表で区切る
        parts = [(x[:i], x[i + 1:]) for i, ch in enumerate(x) if ch == "="]
        t, c = next(((t, c) for t, c in parts if low(t) in known), parts[0] if parts else ("", ""))
        if not parts or not c.strip():
            raise Fail("--key は「表=列」か「表=列,列」で指定してください: %s" % x)
        if low(t) not in known:
            raise Fail("--key の表がありません: %s" % t)
        keys[low(t)] = list(OrderedDict.fromkeys(low(i.strip()) for i in c.split(",") if i.strip()))
    a.key = keys
    if a.limit < 0:
        raise Fail("--limit は 0 以上で指定してください")
    if a.tolerance < 0 or not math.isfinite(a.tolerance):
        raise Fail("--tolerance は 0 以上の数で指定してください")
    if a.sql and a.loose:
        raise Fail("--sql と --loose は一緒に使えません（--loose では、もとの値の型が分からなくなるため）")


def same_file(x, y):
    try:
        return os.path.exists(x) and os.path.exists(y) and os.path.samefile(x, y)
    except OSError:
        return False


def run(a, out, tmp):
    opened = []
    try:
        return compare(a, out, tmp, opened)
    finally:
        for con in opened:
            con.close()


def compare(a, out, tmp, opened):
    if same_file(a.old, a.new):
        raise Fail("同じファイルが指定されています: %s" % a.old)
    for flag, f in (("--csv", a.csv), ("--sql", a.sql)):
        if f and (any(same_file(f, p) or os.path.abspath(f) == os.path.abspath(p) for p in (a.old, a.new))):
            raise Fail("%s に、比べる DB と同じファイルは指定できません" % flag)
    if a.csv and a.sql and os.path.abspath(a.csv) == os.path.abspath(a.sql):
        raise Fail("--csv と --sql に同じファイルは指定できません")
    old, new = Db(a.old, tmp, opened), Db(a.new, tmp, opened)
    options(a, old, new)
    files = []
    try:
        sheet = back = None
        if a.csv:
            sheet = CsvOut(a.csv, a.show, a.force)
            files.append(sheet)
        if a.sql:
            back = SqlOut(a.sql, a.force, a)
            files.append(back)
        sinks = [s.add for s in files]

        def sink(res, row):
            for s in sinks:
                s(res, row)
        want = lambda k: (not a.tables or k in a.tables) and k not in a.skips
        both = [k for k in old.tables if k in new.tables and want(k)]
        w = min(28, max([width(one(new.tables[k].name)) for k in both] or [0]) + 2)
        if not a.json:
            out("%s → %s\n" % (one(a.old), one(a.new)))
        results, lone, hint = [], [], []
        for db, other, kind in ((old, new, "remove"), (new, old, "add")):
            for k, t in db.tables.items():
                if k not in other.tables and want(k):
                    lone.append((kind, t.name, db.count(t)))
        if a.quiet and lone and not files:
            return 1
        for k in both:
            res = compare_table(old, new, k, a, sink)
            results.append(res)
            if a.quiet and res.diff and not files:          # 違いが1つ見つかれば、答えは決まる
                return 1
            if not a.json:
                print_table(res, a, out, w)
            total = res.changed + res.same
            hint += ["%s.%s" % (res.name, c) for c, n in res.cols.items() if total >= 10 and n >= total * .9]
        diff = bool(lone) or any(r.diff for r in results)
        for f in files:
            f.done()
        files = []
        if a.json:
            print(json_text(OrderedDict([("same", not diff), ("tables", [OrderedDict([
                ("name", r.name), ("key", r.key), ("added", r.added), ("removed", r.removed), ("changed", r.changed), ("same", r.same),
                ("columns", r.cols), ("notes", r.notes), ("rows", [] if a.summary else [json_row(x, a.show) for x in r.rows]), ("rows_omitted", r.diff if a.summary else r.more)]) for r in results]),
                ("only_in_one", [{"change": k, "name": n, "rows": c} for k, n, c in lone])])))
            return 1 if diff else 0
        for kind, name, n in lone:
            out("[%s] 表 %s（%s 件）は%sにだけあります" % ("追加" if kind == "add" else "削除", one(name), format(n, ","), "新しいほう" if kind == "add" else "前"))
        for n in sorted(set(old.virtual + new.virtual)):
            out("[情報] 仮想表 %s（全文検索など）は比べていません" % one(n))
        for h in hint:
            out("[情報] %s は、ほとんどの行で違います。違って当然なら --ignore %s を付けてください" % (one(h), one(h)))
        if not both and not lone:
            out("[注意] 比べる表がありません。")
        out("")
        if not diff:
            out("[ OK ] データは同じです。" if both else "表がありません。")
        else:
            out("違いのある表が %d あります。" % (len(lone) + sum(bool(r.diff) for r in results)) + ("" if a.show or a.summary else "値は伏せています（--show で表示）。"))
        if sheet:
            out("[ OK ] %s に %s 行分の違いを書き出しました。%s" % (one(a.csv), format(sheet.n, ","), "個人情報が含まれることがあります。扱いに注意してください。" if a.show else ""))
        if back:
            out("[ OK ] %s に、前の内容に戻す SQL を %s 件書き出しました（実行はしていません）" % (one(a.sql), format(back.n, ",")))
            if back.manual:
                out("[注意] 主キーがない表で増えた %s 行は、SQL に含めていません（ファイルの中に、コメントで書いています）" % format(back.manual, ","))
            if any(lone):
                out("[注意] 片方にしかない表は、SQL に含めていません")
        return 1 if diff else 0
    finally:
        for f in files:
            f.out.drop()


_ready = []


def setup_output():
    """日本語を出せない出力先でも落ちないようにする。ファイルやパイプへは UTF-8 で出す"""
    if _ready:
        return
    _ready.append(1)
    for n in ("stdout", "stderr"):
        s = getattr(sys, n)
        enc = low(getattr(s, "encoding", None) or "").replace("-", "").replace("_", "")
        try:
            utf = enc != "utf8" and not s.isatty()
            if hasattr(s, "reconfigure"):
                s.reconfigure(encoding="utf-8" if utf else s.encoding, errors="replace")
            elif hasattr(s, "buffer"):
                setattr(sys, n, io.TextIOWrapper(s.buffer, encoding="utf-8" if utf else s.encoding, errors="replace", line_buffering=True))
        except (ValueError, OSError, AttributeError):
            pass


def parser():
    p = argparse.ArgumentParser(prog="sqlite-data-diff", add_help=False, formatter_class=argparse.RawDescriptionHelpFormatter,
                                description="2つの SQLite のデータを比べ、増えた行・消えた行・変わった値を見つけます（DB は書き換えません）",
                                epilog="終了コード: 0 = 同じ / 1 = 違いがある / 2 = 指定の間違いや失敗\nくわしくは %s をご覧ください" % URL)
    p.add_argument("old", metavar="前のDB", help="控えなど、もとになる DB（.gz も可）")
    p.add_argument("new", metavar="新しいDB", help="今の DB（.gz も可）")
    g = p.add_argument_group("表示")
    g.add_argument("--show", action="store_true", help="値を表示する（個人情報が出ることがあります）")
    g.add_argument("--summary", action="store_true", help="表ごとの件数だけを出す")
    g.add_argument("--limit", type=int, default=20, metavar="N", help="表ごとに表示する件数（既定 20、0 で全部）")
    g.add_argument("--no-color", action="store_true", help="色を付けない")
    m = g.add_mutually_exclusive_group()
    m.add_argument("--json", action="store_true", help="結果を JSON で出す")
    m.add_argument("-q", "--quiet", action="store_true", help="何も出さず、終了コードだけを返す（違いが見つかればすぐ終わる）")
    g = p.add_argument_group("比べ方")
    g.add_argument("--table", action="append", default=[], metavar="表", help="比べる表（何度でも指定できます。* や ? も使えます）")
    g.add_argument("--skip-table", action="append", default=[], metavar="表", help="比べない表（* や ? も使えます）")
    g.add_argument("--ignore", action="append", default=[], metavar="列", help="比べない列。「表.列」で1つの表だけに指定（* や ? も使えます）")
    g.add_argument("--key", action="append", default=[], metavar="表=列[,列]", help="行の突き合わせに使う列（既定: 主キー）")
    g.add_argument("--loose", action="store_true", help="数の 1 と文字の「1」を同じとみなす")
    g.add_argument("--tolerance", type=float, default=0.0, metavar="数", help="数の差がこれ以下なら同じとみなす（例: 0.001）")
    g = p.add_argument_group("書き出し")
    g.add_argument("--csv", metavar="FILE", help="違いを全部、CSV に書き出す（Excel で開けます）")
    g.add_argument("--sql", metavar="FILE", help="新しい DB を前の内容に戻すための SQL を書き出す（実行はしません）")
    g.add_argument("--force", action="store_true", help="書き出すファイルがすでにあれば上書きする")
    g = p.add_argument_group("その他")
    g.add_argument("-h", "--help", action="help", help="この説明を出す")
    g.add_argument("--version", action="version", version="sqlite-data-diff %s（SQLite %s）" % (__version__, sqlite3.sqlite_version), help="版を出す")
    return p


def main(argv=None):
    setup_output()
    a = parser().parse_args(argv)
    tmp = tempfile.mkdtemp(prefix="sqlite-data-diff-")               # 本人だけが読めるフォルダ。.gz を開くときだけ使う
    try:
        return run(a, printer(a), tmp)
    except Fail as e:
        print("[ NG ] %s" % one(str(e)), file=sys.stderr)
        return 2
    except (sqlite3.Error, OSError) as e:
        print("[ NG ] 処理に失敗しました: %s" % one(str(e)), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n中断しました。", file=sys.stderr)
        return 130
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
