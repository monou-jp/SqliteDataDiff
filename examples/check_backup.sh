#!/bin/sh
# 控えと今の DB を比べ、変わるはずのない表が変わっていたら知らせる例です。
# cron などで毎晩動かす想定です。違いがあれば終了コード 1 を返すので、
# 監視の仕組みや、メールを送る処理につなげられます。
#
#   sh examples/check_backup.sh /backup/app-20261224.db.gz /srv/app/app.db
#
# 結果のファイル（値は伏せています）は、同じフォルダーに日付つきで残します。
set -u

OLD=${1:?前の DB を指定してください}
NEW=${2:?今の DB を指定してください}
TOOL=${SQLITE_DATA_DIFF:-sqlite-data-diff}
OUT=${OUT_DIR:-.}/data-diff-$(date +%Y%m%d).txt

# 更新日時やログのように、変わって当然のものは外す
$TOOL "$OLD" "$NEW" --summary --no-color \
  --skip-table 'log_*' \
  --ignore '*.更新日時' \
  > "$OUT" 2>&1
code=$?

case $code in
  0) echo "同じです: $OUT" ;;
  1) echo "違いがあります。$OUT を確かめてください" >&2 ;;
  *) echo "比べられませんでした（終了コード $code）。$OUT を確かめてください" >&2 ;;
esac
exit $code
