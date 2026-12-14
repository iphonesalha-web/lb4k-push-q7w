#!/bin/bash
# أرخص سعر — صفحة بحث على eBay.de تعمل على الـ Pi (المنفذ 8765)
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

if [ ! -s "$CFG" ] || [ "$1" = "keys" ]; then
  echo "eBay Production Keys (developer.ebay.com → Application Keysets)"
  read -r -p "App ID (Client ID): " ID < /dev/tty
  read -r -s -p "Cert ID (Client Secret) — لا يظهر أثناء اللصق: " SECRET < /dev/tty; echo
  install -m 600 -o "$RUN_USER" /dev/null "$CFG"
  printf '%s\n%s\n' "$ID" "$SECRET" | python3 -c 'import json,sys
i,s=sys.stdin.read().split("\n")[:2]
json.dump({"id":i.strip(),"secret":s.strip()},open(sys.argv[1],"w"))' "$CFG"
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

echo "⏳ فحص المفاتيح مع eBay..."
if PREISSUCHE_CONFIG=$CFG python3 -c 'import sys; sys.path.insert(0,"/usr/local/bin")
sys.dont_write_bytecode=True
import preissuche as p
print("نتائج التجربة:", len(p.search(p.load_keys(), "BMW Spiegel")))'; then
  echo "✅ جاهز. افتح على الآيفون: http://$(hostname -I | awk '{print $1}'):8765"
else
  echo "❌ الخدمة تعمل لكن فحص eBay فشل. انسخ آخر سطر من الخطأ. لإعادة إدخال المفاتيح: sudo bash /tmp/x.sh keys"
  exit 1
fi
