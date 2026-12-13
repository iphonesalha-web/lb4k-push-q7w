#!/bin/bash
# تثبيت مراقب NMS PLAYER على الـ Pi: تنبيه تيليجرام عند كل تجربة مجانية جديدة
# (يشمل أجهزة مراجعي أمازون) وعند استعمال حساب السيرفر التجريبي لأمازون.
set -e
DIR="$HOME/.nms-watch"
mkdir -p "$DIR"
curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/nms_watch.py -o "$DIR/nms_watch.py"
chmod 700 "$DIR" "$DIR/nms_watch.py"

echo "=== مراقب NMS PLAYER ==="
# بوت تيليجرام: نفس بوت مراقب السيرفرات إن وُجد
OLD="$HOME/.iptv-monitor/config.json"
BOT=""; CHAT=""
if [ -f "$OLD" ]; then
  BOT=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("bot",""))' "$OLD")
  CHAT=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("chat",""))' "$OLD")
fi
if [ -n "$BOT" ]; then
  read -rp "توكن بوت آخر؟ (Enter = نفس بوت مراقب السيرفرات): " NB </dev/tty
  [ -n "$NB" ] && BOT="$NB"
else
  read -rp "توكن بوت تيليجرام: " BOT </dev/tty
fi
read -rp "Chat ID [${CHAT:-7859811941}]: " NC </dev/tty; CHAT=${NC:-${CHAT:-7859811941}}

echo
echo "— حساب المسؤول في لوحة NMS (نفس الذي تدخل به إلى اللوحة) —"
EMAIL=""; PASS=""
while [ -z "$EMAIL" ]; do read -rp "البريد: " EMAIL </dev/tty; done
while [ -z "$PASS" ]; do read -rsp "كلمة السر (لا تظهر أثناء الكتابة): " PASS </dev/tty; echo; done

echo
echo "— حساب السيرفر التجريبي الذي أعطيته لأمازون (Enter للتخطي) —"
read -rp "رابط السيرفر (مثل http://nms4k.com): " RS </dev/tty
RU=""; RP=""
if [ -n "$RS" ]; then
  read -rp "اسم المستخدم: " RU </dev/tty
  read -rsp "كلمة السر: " RP </dev/tty; echo
fi

python3 - "$DIR/config.json" "$BOT" "$CHAT" "$EMAIL" "$PASS" "$RS" "$RU" "$RP" <<'PY'
import json, sys
p, bot, chat, email, pw, rs, ru, rp = sys.argv[1:]
c = {"bot": bot, "chat": chat, "email": email, "password": pw}
if rs and ru:
    c["review"] = {"server": rs if rs.startswith("http") else "http://" + rs, "user": ru, "pass": rp}
json.dump(c, open(p, "w"), ensure_ascii=False, indent=1)
PY
chmod 600 "$DIR/config.json"
rm -f "$DIR/state.json"

( crontab -l 2>/dev/null | grep -v nms_watch ; echo "*/3 * * * * /usr/bin/python3 $DIR/nms_watch.py >> $DIR/log.txt 2>&1" ) | crontab -
echo
echo "يفحص الآن ويرسل رسالة تجريبية إلى تيليجرام…"
python3 "$DIR/nms_watch.py" test && echo "✅ تم التثبيت — الفحص كل 3 دقائق." || echo "❌ حدث خطأ — أرسل الرسالة أعلاه لـ Claude."
