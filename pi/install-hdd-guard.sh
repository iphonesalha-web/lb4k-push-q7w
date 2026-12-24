#!/bin/bash
# تثبيت حارس الهارد ديسك: تنبيه + تركيب تلقائي + إيقاف/تشغيل Immich
set -e
[ "$(id -u)" = 0 ] || { echo "شغّله بـ sudo"; exit 1; }
curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/hdd_guard.py -o /usr/local/bin/hdd_guard.py
chmod 755 /usr/local/bin/hdd_guard.py

# fstab: نضمن سطراً لـ /mnt/hdd بالـ UUID مع nofail (حتى لا يتعطّل الإقلاع إن كان الهارد مفصولاً)
if mountpoint -q /mnt/hdd; then
  DEV=$(findmnt -no SOURCE /mnt/hdd); UUID=$(blkid -s UUID -o value "$DEV"); FS=$(blkid -s TYPE -o value "$DEV")
  if ! grep -qE "^[^#]\S*\s+/mnt/hdd\s" /etc/fstab; then
    cp /etc/fstab /etc/fstab.bak-hddguard
    echo "UUID=$UUID /mnt/hdd $FS defaults,nofail,x-systemd.device-timeout=10s 0 2" >> /etc/fstab
    echo "✅ أُضيف /mnt/hdd إلى fstab (نسخة احتياطية: /etc/fstab.bak-hddguard)"
  else
    echo "ℹ️ /mnt/hdd موجود أصلاً في fstab:"; grep -E "\s/mnt/hdd\s" /etc/fstab
  fi
  systemctl daemon-reload
else
  echo "⚠️ الهارد غير مركّب الآن — ركّبه أولاً ثم أعد التثبيت"; exit 1
fi

cat > /etc/systemd/system/hdd-guard.service <<UNIT
[Unit]
Description=HDD guard (/mnt/hdd auto-remount + Telegram alert + Immich pause)
After=docker.service network-online.target
Wants=network-online.target
[Service]
ExecStart=/usr/bin/python3 /usr/local/bin/hdd_guard.py
Restart=always
RestartSec=10
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now hdd-guard >/dev/null
python3 /usr/local/bin/hdd_guard.py test
echo "✅ حارس الهارد يعمل. لإيقافه: sudo systemctl disable --now hdd-guard"
