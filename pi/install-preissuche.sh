#!/bin/bash
# أرخص سعر — صفحة بحث على eBay.de و Google Shopping و Amazon.de تعمل على الـ Pi (المنفذ 8765)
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
try: sys.exit(0 if sys.argv[2] in json.load(open(sys.argv[1])) else 1)
except ValueError: sys.exit(1)' "$CFG" "$1"; }

save() { python3 -c 'import json,sys
path,names=sys.argv[1],sys.argv[2:]
try: data=json.load(open(path))
except ValueError: data={}
for name,value in zip(names,sys.stdin.read().split("\n")): data[name]=value.strip()
json.dump(data,open(path,"w"))' "$CFG" "$@"; }

if ! has id; then
  echo "eBay Production Keys (developer.ebay.com) — Enter فارغ لتخطي eBay"
  read -r -p "App ID (Client ID): " ID < /dev/tty
  read -r -s -p "Cert ID (Client Secret) — لا يظهر أثناء اللصق: " SECRET < /dev/tty; echo
  printf '%s\n%s\n' "$ID" "$SECRET" | save id secret
fi
if ! has serp; then
  echo "مفتاح SerpApi (serpapi.com) لبحث Google Shopping و Amazon — Enter فارغ للتخطي"
  read -r -s -p "SerpApi Key — لا يظهر أثناء اللصق: " SERP < /dev/tty; echo
  printf '%s\n' "$SERP" | save serp
fi

cat > /etc/systemd/system/preissuche.service <<UNIT
[Unit]
Description=eBay cheapest price search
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
  echo "❌ الخدمة تعمل لكن أحد المصادر فشل. انسخ آخر سطر من الخطأ. لإعادة إدخال المفاتيح: sudo bash /tmp/x.sh keys"
  exit 1
fi
