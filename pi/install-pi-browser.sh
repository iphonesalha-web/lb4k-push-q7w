#!/bin/bash
# متصفح Chromium على التلفزيون (HDMI) بالماوس ولوحة المفاتيح، بجانب شاشة SALHA PI
#   الفتح: نقرة ماوس يسرى أو Enter على شاشة SALHA PI — الرجوع: F10
#   تثبيت:  sudo bash install-pi-browser.sh          إلغاء:  sudo bash install-pi-browser.sh remove
set -e
[ "$(id -u)" = 0 ] || { echo "شغّله مع sudo"; exit 1; }
U=tvbrowser

if [ "$1" = "remove" ]; then
  systemctl disable --now pi-browser-keys.service 2>/dev/null || true
  systemctl stop pi-browser.service 2>/dev/null || true
  rm -f /etc/systemd/system/pi-browser.service /etc/systemd/system/pi-browser-keys.service \
        /usr/local/bin/pi_browser_keys.py /usr/local/bin/pi-browser-run
  systemctl daemon-reload
  systemctl start pi-screen.service 2>/dev/null || true
  echo "✅ أُزيل المتصفح ورجعت شاشة SALHA PI. (بيانات التصفح باقية في /var/lib/$U)"
  exit 0
fi

[ -e /etc/systemd/system/pi-screen.service ] || { echo "❌ شاشة SALHA PI غير مركّبة (pi-screen.service)"; exit 1; }

echo "… تنزيل المتصفح (قد يأخذ عدة دقائق)"
apt-get update -qq || true
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
  chromium cage wlr-randr kbd libpam-systemd dbus-user-session libgl1-mesa-dri libegl-mesa0 \
  pipewire pipewire-pulse wireplumber fonts-dejavu-core fonts-noto-core fonts-noto-color-emoji >/dev/null

# مستخدم مستقل: المتصفح لا يصل إلى ملفات البوتات والتوكنات
id $U >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/$U --shell /usr/sbin/nologin $U
chmod 700 /var/lib/$U
for g in audio video render; do getent group $g >/dev/null && usermod -aG $g $U; done

cat > /usr/local/bin/pi-browser-run <<'EOF'
#!/bin/sh
# يعمل داخل cage: يبقي دقة التلفزيون الأصلية (تغييرها أثناء التشغيل أفسد الحجم والألوان) ويكبّر الخط حسبها
systemctl --user start pipewire.socket pipewire-pulse.socket wireplumber.service 2>/dev/null
R=$(wlr-randr 2>&1); echo "$R" | grep -E '^[^ ]|current|Scale|Transform'
W=$(echo "$R" | awk '/current/{split($1,a,"x"); print a[1]; exit}')
S=1.25; [ "${W:-0}" -ge 2500 ] && S=1.75; [ "${W:-0}" -ge 3800 ] && S=2.5
echo "width=$W scale=$S"
exec chromium --ozone-platform=wayland --start-maximized --no-first-run \
  --password-store=basic --hide-crash-restore-bubble --force-device-scale-factor=$S \
  https://www.google.de
EOF

cat > /usr/local/bin/pi_browser_keys.py <<'EOF'
#!/usr/bin/env python3
# نقرة/Enter على شاشة SALHA PI تفتح المتصفح، و F10 يغلقه. لا يسجّل ولا يحفظ أي ضغطة.
import glob, os, select, struct, subprocess, time
EV = struct.Struct("llHHi")
EV_KEY, ENTER, KPENTER, F10, BTN_LEFT = 1, 28, 96, 68, 0x110

def action(code, running, vt):
    if running:
        return "stop" if code == F10 else None
    return "start" if vt == "tty1" and code in (ENTER, KPENTER, BTN_LEFT) else None

def running():
    r = subprocess.run(["systemctl", "is-active", "pi-browser.service"], capture_output=True, text=True)
    return r.stdout.strip() in ("active", "activating")

def main():
    fds, scan = {}, 0
    while True:
        if time.time() - scan > 3:              # أجهزة وُصلت لاحقاً
            scan = time.time()
            for p in glob.glob("/dev/input/event*"):
                if p not in fds.values():
                    try: fds[os.open(p, os.O_RDONLY | os.O_NONBLOCK)] = p
                    except OSError: pass
        if not fds:
            time.sleep(3); continue
        for fd in select.select(list(fds), [], [], 3)[0]:
            try: data = os.read(fd, EV.size * 64)
            except BlockingIOError: continue
            except OSError: data = b""
            if not data:
                os.close(fd); del fds[fd]; continue
            for *_, typ, code, val in EV.iter_unpack(data[:len(data) // EV.size * EV.size]):
                if typ == EV_KEY and val == 1 and code in (ENTER, KPENTER, F10, BTN_LEFT):
                    vt = open("/sys/class/tty/tty0/active").read().strip()
                    a = action(code, running(), vt)
                    if a:
                        subprocess.run(["systemctl", "--no-block", a, "pi-browser.service"])
                        time.sleep(1)

if __name__ == "__main__":
    main()
EOF
chmod 755 /usr/local/bin/pi-browser-run /usr/local/bin/pi_browser_keys.py

cat > /etc/systemd/system/pi-browser.service <<EOF
[Unit]
Description=Chromium on HDMI (tty1)
After=systemd-user-sessions.service systemd-logind.service pi-screen.service
Wants=systemd-logind.service
Conflicts=pi-screen.service getty@tty1.service
OnSuccess=pi-screen.service
OnFailure=pi-screen.service

[Service]
Type=simple
User=$U
WorkingDirectory=/var/lib/$U
PAMName=login
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
StandardInput=tty
StandardOutput=journal
StandardError=journal
Environment=XDG_SESSION_TYPE=wayland
Environment=XKB_DEFAULT_LAYOUT=de,ara
Environment=XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle
ExecStartPre=+-/usr/bin/chvt 1
ExecStart=/usr/bin/cage -s -- /usr/local/bin/pi-browser-run
TimeoutStopSec=10
EOF

cat > /etc/systemd/system/pi-browser-keys.service <<EOF
[Unit]
Description=Open/close TV browser with mouse or keyboard

[Service]
ExecStart=/usr/bin/python3 -u /usr/local/bin/pi_browser_keys.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl stop pi-browser.service 2>/dev/null || true
systemctl enable pi-browser-keys.service
systemctl restart pi-browser-keys.service
echo "✅ جاهز. انقر بالماوس أو اضغط Enter على شاشة SALHA PI لفتح المتصفح، و F10 للرجوع."
echo "   إن لم يفتح: sudo journalctl -u pi-browser -n 30 --no-pager"
