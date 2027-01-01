#!/bin/bash
# اختبار 2: متصفح Chromium حقيقي (بنافذة، داخل شاشة افتراضية) وملف تعريف ثابت — هل يمرّ Ovoko؟
#   curl -fsSL https://raw.githubusercontent.com/iphonesalha-web/lb4k-push-q7w/main/pi/probe-ovoko2.sh -o /tmp/p2.sh && bash /tmp/p2.sh
set -e
CH=$(command -v chromium || command -v chromium-browser || true)
[ -n "$CH" ] || { echo "❌ Chromium غير مثبت"; exit 1; }
command -v xvfb-run >/dev/null || { echo "⏳ تثبيت xvfb"; sudo apt-get install -y xvfb >/dev/null; }
D=/tmp/pwtest2; rm -rf $D; python3 -m venv $D >/dev/null
$D/bin/pip -q install playwright
cat > $D/t.py <<PY
from playwright.sync_api import sync_playwright
URLS = ("https://ovoko.de/suche?q=6792474&exact=1", "https://www.daparto.de/", "https://www.autoparts24.eu/search/1/?type=oemcode&q=6792474")
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context("$HOME/.ovoko-profile", executable_path="$CH", headless=False,
        locale="de-DE", viewport={"width":1280,"height":900}, ignore_default_args=["--enable-automation"],
        args=["--no-sandbox","--disable-blink-features=AutomationControlled"])
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    for url in URLS:
        try:
            pg.goto(url, timeout=45000, wait_until="domcontentloaded")
            for _ in range(8):
                pg.wait_for_timeout(3000)
                if "Moment" not in pg.title(): break
            t = pg.title()
            n = len(pg.locator("text=/\\\\d+[.,]\\\\d{2}\\\\s*€/").all())
            print(("✅ مفتوح: " if "Moment" not in t else "⛔ محجوب: ") + url.split("/")[2] + f" | {t[:50]} | أسعار ظاهرة: {n}")
        except Exception as e:
            print("⚠️ خطأ:", url.split("/")[2], str(e)[:80])
    ctx.close()
PY
xvfb-run -a $D/bin/python $D/t.py
rm -rf $D
