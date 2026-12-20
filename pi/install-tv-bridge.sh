#!/bin/bash
# تثبيت جسر التحكّم بالتلفزيون (Claude ← GitHub ← Pi ← ADB ← TV Box)
set -e
DIR="$HOME/.tv-bridge"; mkdir -p "$DIR"; chmod 700 "$DIR"
command -v adb >/dev/null || { echo "تثبيت ADB…"; sudo apt-get install -y -qq adb >/dev/null; }
curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/tv_bridge.py -o "$DIR/tv_bridge.py"
chmod 700 "$DIR/tv_bridge.py"

echo "=== جسر التحكّم بالتلفزيون ==="
read -rp "عنوان جهاز التلفزيون (IP، مثل 192.168.178.50): " BOX </dev/tty
read -rp "المستودع [iphonesalha-web/tv-bridge]: " REPO </dev/tty; REPO=${REPO:-iphonesalha-web/tv-bridge}
TOKEN=""; while [ -z "$TOKEN" ]; do read -rsp "توكن GitHub (لا يظهر أثناء الكتابة): " TOKEN </dev/tty; echo; done
python3 -c 'import json,sys; json.dump({"box":sys.argv[1],"repo":sys.argv[2],"token":sys.argv[3]}, open(sys.argv[4],"w"))' "$BOX" "$REPO" "$TOKEN" "$DIR/config.json"
chmod 600 "$DIR/config.json"

echo; echo "الاتصال بالتلفزيون… انظر إلى الشاشة: إذا ظهر سؤال USB-Debugging اختر «Immer zulassen» ثم OK"
adb connect "$BOX" || true; sleep 8; adb connect "$BOX" || true
python3 "$DIR/tv_bridge.py" test

sudo tee /etc/systemd/system/tv-bridge.service >/dev/null <<UNIT
[Unit]
Description=TV bridge (Claude via GitHub -> ADB)
After=network-online.target
Wants=network-online.target
[Service]
User=$USER
ExecStart=/usr/bin/python3 $DIR/tv_bridge.py
Restart=always
RestartSec=15
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload && sudo systemctl enable --now tv-bridge >/dev/null
echo "✅ الجسر يعمل كخدمة (tv-bridge). لإيقافه:  sudo systemctl disable --now tv-bridge"
