#!/bin/bash
# رسالة VIN تلقائية لمشتري bmw-specialist — فحص كل 5 دقائق على الـ Pi
#   تثبيت:  curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/install-ebay-msg.sh -o /tmp/ebm.sh && sudo bash /tmp/ebm.sh
#   إلغاء:  sudo bash /tmp/ebm.sh remove
set -e
[ "$(id -u)" = 0 ] || { echo "شغّله مع sudo"; exit 1; }
if [ "$1" = "remove" ]; then
  systemctl disable --now ebay-msg.timer 2>/dev/null || true
  rm -f /etc/systemd/system/ebay-msg.{service,timer} /usr/local/bin/ebay_buyer_msg.py
  systemctl daemon-reload; echo "✅ أُزيلت (الإعدادات في /etc/ebay-msg.json باقية)"; exit 0
fi
B=https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi
curl -fsSL $B/ebay_buyer_msg.py -o /usr/local/bin/ebay_buyer_msg.py
chmod 755 /usr/local/bin/ebay_buyer_msg.py
if [ ! -f /etc/ebay-msg.json ]; then
  echo "الصق القيم الثلاث (لا تظهر على الشاشة) ثم Enter:"
  read -rs -p "eBay User Token (bmw-specialist): " TOK </dev/tty; echo
  read -rs -p "eBay App ID (Client ID): " APP </dev/tty; echo
  read -rs -p "eBay Cert ID (Client Secret): " CERT </dev/tty; echo
  TOK="$TOK" APP="$APP" CERT="$CERT" python3 -c "
import json, os
json.dump({'token': os.environ['TOK'], 'app': os.environ['APP'], 'cert': os.environ['CERT']}, open('/etc/ebay-msg.json', 'w'), indent=2)"
  chmod 600 /etc/ebay-msg.json
fi
mkdir -p /var/lib/ebay-msg
cat > /etc/systemd/system/ebay-msg.service <<'U'
[Unit]
Description=eBay buyer VIN message
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /usr/local/bin/ebay_buyer_msg.py
TimeoutStartSec=120
U
cat > /etc/systemd/system/ebay-msg.timer <<'U'
[Unit]
Description=eBay buyer VIN message (every 5 min)
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
U
systemctl daemon-reload
echo "… فحص تجريبي (لا يرسل شيئاً)"
python3 /usr/local/bin/ebay_buyer_msg.py test
systemctl enable --now ebay-msg.timer >/dev/null 2>&1
echo "✅ يعمل: فحص كل 5 دقائق. يرسل فقط للطلبات المدفوعة بعد الآن. السجل: journalctl -u ebay-msg -n 20"
