#!/bin/bash
# أرخص سعر — صفحة بحث في Google Shopping (serper.dev) تعمل على الـ Pi (المنفذ 8765)
#   تثبيت:  curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/install-preissuche.sh -o /tmp/x.sh && sudo bash /tmp/x.sh
#   إلغاء:  sudo bash /tmp/x.sh remove
#   تغيير المفاتيح:  sudo bash /tmp/x.sh keys
set -e
[ "$(id -u)" = 0 ] || { echo "شغّله مع sudo"; exit 1; }
CFG=/etc/preissuche.json
APP=/usr/local/bin/preissuche.py
RUN_USER=${SUDO_USER:-nizar_salha}

if [ "$1" = "remove" ]; then
  systemctl disable --now preissuche.service 2>/dev/null || true
  rm -f /etc/systemd/system/preissuche.service "$APP" "$CFG"
  systemctl daemon-reload
  echo "✅ أُزيل."
  exit 0
fi

B=https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi
curl -fsSL $B/preissuche.py -o "$APP"
chmod 755 "$APP"

[ -s "$CFG" ] || install -m 600 -o "$RUN_USER" /dev/null "$CFG"
[ "$1" = "keys" ] && : > "$CFG"

has() { python3 -c 'import json,sys
try: sys.exit(0 if json.load(open(sys.argv[1])).get(sys.argv[2]) else 1)
except ValueError: sys.exit(1)' "$CFG" "$1"; }

save() { python3 -c 'import json,sys
path,names=sys.argv[1],sys.argv[2:]
try: data=json.load(open(path))
except ValueError: data={}
for name,value in zip(names,sys.stdin.read().split("\n")): data[name]=value.strip()
json.dump(data,open(path,"w"))' "$CFG" "$@"; }

if ! has serper; then
  echo "مفتاح serper.dev (وليس serpapi.com)"
  read -r -s -p "Serper API Key — لا يظهر أثناء اللصق: " KEY < /dev/tty; echo
  KEY=$(printf '%s' "$KEY" | tr -cd 'A-Za-z0-9')
  [ -n "$KEY" ] || { echo "❌ لم يصل المفتاح. أعد تشغيل الأمر والصقه ثم اضغط Enter."; exit 1; }
  echo "✔ تم استلام ${#KEY} حرفاً"
  printf '%s\n' "$KEY" | save serper
fi

cat > /etc/systemd/system/preissuche.service <<UNIT
[Unit]
Description=Cheapest price search
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
Environment=PREISSUCHE_CONFIG=$CFG
ExecStart=/usr/bin/python3 -u $APP
Restart=always
RestartSec=20

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable preissuche.service >/dev/null 2>&1
systemctl restart preissuche.service

echo "⏳ فحص المفاتيح ببحث تجريبي..."
if PREISSUCHE_CONFIG=$CFG python3 -c 'import sys; sys.path.insert(0,"/usr/local/bin")
sys.dont_write_bytecode=True
import preissuche as p
errors = []
print("نتائج التجربة:", len(p.search(p.load_keys(), "BMW Spiegel", errors=errors)))
if errors: sys.exit("\n".join(errors))'; then
  echo "✅ جاهز. افتح على الآيفون: http://$(hostname -I | awk '{print $1}'):8765"
else
  echo "❌ الخدمة تعمل لكن البحث التجريبي فشل. انسخ آخر سطر من الخطأ. لإعادة إدخال المفاتيح: sudo bash /tmp/x.sh keys"
  exit 1
fi
