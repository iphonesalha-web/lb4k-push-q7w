#!/bin/bash
# مراقب Ovoko على الـ Pi: تنبيه تيليجرام عند ظهور قطعة بسعر ≤ حدّك (فحص كل ساعة)
#   curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/install-ovoko-watch.sh -o /tmp/o.sh && bash /tmp/o.sh
#   إضافة قطعة:  python3 ~/.ovoko-watch/ovoko_watch.py add 6792474 500
set -e
DIR="$HOME/.ovoko-watch"
mkdir -p "$DIR"
command -v xvfb-run >/dev/null || sudo apt-get install -y xvfb >/dev/null
CH=$(command -v chromium || command -v chromium-browser || true)
[ -n "$CH" ] || { echo "❌ Chromium غير مثبت"; exit 1; }
[ -x "$DIR/venv/bin/python" ] || { python3 -m venv "$DIR/venv" && "$DIR/venv/bin/pip" -q install playwright; }
curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/ovoko_watch.py -o "$DIR/ovoko_watch.py"
chmod 700 "$DIR" "$DIR/ovoko_watch.py"

if [ ! -s "$DIR/config.json" ]; then
  echo "=== مراقب Ovoko ==="
  OLD="$HOME/.iptv-monitor/config.json"; BOT=""; CHAT=""
  if [ -f "$OLD" ]; then
    BOT=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("bot",""))' "$OLD")
    CHAT=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("chat",""))' "$OLD")
  fi
  if [ -n "$BOT" ]; then
    read -rp "توكن بوت آخر؟ (Enter = نفس بوت مراقب السيرفرات): " NB </dev/tty
    [ -n "$NB" ] && BOT="$NB"
  else
    read -rsp "توكن بوت تيليجرام (لا يظهر): " BOT </dev/tty; echo
  fi
  read -rp "Chat ID [${CHAT:-7859811941}]: " NC </dev/tty; CHAT=${NC:-${CHAT:-7859811941}}
  read -rp "أول قطعة (رقم OE، مثل 6792474): " Q </dev/tty
  read -rp "أقصى سعر بـ€ (مثل 500): " M </dev/tty
  python3 - "$DIR/config.json" "$BOT" "$CHAT" "$Q" "$M" <<'PY'
import json, sys
p, bot, chat, q, m = sys.argv[1:]
json.dump({"bot": bot, "chat": chat, "items": [{"q": q, "max": float(m.replace(",", "."))}] if q and m else []}, open(p, "w"), ensure_ascii=False, indent=1)
PY
  chmod 600 "$DIR/config.json"
fi

RUN="xvfb-run -a $DIR/venv/bin/python $DIR/ovoko_watch.py"
( crontab -l 2>/dev/null | grep -v ovoko_watch ; echo "7 * * * * $RUN >> $DIR/log.txt 2>&1" ) | crontab -
echo "⏳ فحص تجريبي لأول قطعة…"
Q1=$(python3 -c 'import json,sys;i=json.load(open(sys.argv[1])).get("items",[]);print(i[0]["q"] if i else "")' "$DIR/config.json")
[ -n "$Q1" ] && xvfb-run -a "$DIR/venv/bin/python" "$DIR/ovoko_watch.py" test "$Q1"
echo "✅ مثبّت — فحص كل ساعة."
