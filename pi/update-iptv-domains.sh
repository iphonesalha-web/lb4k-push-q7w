#!/bin/bash
# تحديث دومينات مراقب سيرفرات IPTV على الـ Pi — بدون إعادة إدخال التوكن أو كلمات السر.
#   curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/update-iptv-domains.sh | bash
set -e
CONF="$HOME/.iptv-monitor/config.json"
[ -f "$CONF" ] || CONF=$(ls /home/*/.iptv-monitor/config.json 2>/dev/null | head -1)
[ -f "$CONF" ] || { echo "❌ لم أجد إعدادات المراقب (~/.iptv-monitor/config.json)"; exit 1; }
cp "$CONF" "$CONF.bak"
python3 - "$CONF" <<'PY'
import json,sys
p=sys.argv[1]; c=json.load(open(p))
URLS={
 "Neo":["http://nms4k.com","http://pro.nms4k.com","http://cf.nms4k.com","http://apps.nms4k.com",
        "http://pro.business-cloud-neo.com"],
 "Dino":["http://maripor.com","http://tmasta.com"],
}
for a in c.get("accounts",[]):
    if a.get("name") in URLS:
        a["urls"]=URLS[a["name"]]
        print("✅",a["name"],"→"," ".join(a["urls"]))
json.dump(c,open(p,"w"),ensure_ascii=False,indent=1)
PY
chmod 600 "$CONF"
DIR=$(dirname "$CONF")
curl -fsSL "https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/iptv_monitor.py?t=$(date +%s)" -o "$DIR/iptv_monitor.py"
echo "يُرسل الآن تقرير تجريبي إلى تيليجرام…"
python3 "$DIR/iptv_monitor.py" test
