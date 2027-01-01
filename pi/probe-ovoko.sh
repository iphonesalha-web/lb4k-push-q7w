#!/bin/bash
# اختبار: هل يفتح Ovoko من الـ Pi بمتصفح Chromium؟ (لا يغيّر شيئاً في النظام غير مجلد مؤقت)
#   curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/probe-ovoko.sh -o /tmp/p.sh && bash /tmp/p.sh
set -e
CH=$(command -v chromium || command -v chromium-browser || true)
[ -n "$CH" ] || { echo "❌ Chromium غير مثبت (ثبّت المتصفح أولاً: install-pi-browser.sh)"; exit 1; }
D=/tmp/pwtest; rm -rf $D; python3 -m venv $D >/dev/null
$D/bin/pip -q install playwright
cat > $D/t.py <<PY
import sys, re
from playwright.sync_api import sync_playwright
Q = "7841137"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="$CH", headless=True, args=["--no-sandbox"])
    pg = b.new_context(locale="de-DE").new_page()
    for url in ("https://ovoko.de/", "https://www.autoparts24.eu/search/1/?type=oemcode&q="+Q, "https://www.daparto.de/"):
        try:
            pg.goto(url, timeout=45000, wait_until="domcontentloaded"); pg.wait_for_timeout(9000)
            t = pg.title()
            print(("✅ مفتوح: " if "Moment" not in t else "⛔ محجوب: ") + url + " | " + t[:60])
        except Exception as e:
            print("⚠️ خطأ:", url, str(e)[:80])
    b.close()
PY
$D/bin/python $D/t.py
rm -rf $D
