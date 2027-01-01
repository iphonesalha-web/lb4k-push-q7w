#!/usr/bin/env python3
"""مراقب Ovoko: يبحث كل ساعة عن قطع في قائمتك ويرسل Telegram بكل العروض (مرتبة بالأرخص) ثم بكل عرض جديد أو نزل سعره.
يستعمل Chromium حقيقياً (داخل xvfb) بملف تعريف ثابت لتجاوز حماية Cloudflare.
الأوامر:  list | add "<رقم أو اسم> -vorn +hinten" (الكلمة بـ - تُستبعد وبـ + تُشترط) | del <رقم> | test <بحث> | (بدون أمر = فحص الكل)"""
import json, os, re, subprocess, sys, shutil, urllib.parse, urllib.request, time

DIR = os.path.expanduser("~/.ovoko-watch")
CONF, STATE = f"{DIR}/config.json", f"{DIR}/state.json"
PROFILE = os.path.expanduser("~/.ovoko-profile")


def load(path, default):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def save(path, data):
    json.dump(data, open(path, "w"), ensure_ascii=False, indent=1)
    os.chmod(path, 0o600)


def tg(conf, text):
    data = urllib.parse.urlencode({"chat_id": conf["chat"], "text": text,
                                   "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{conf['bot']}/sendMessage", data=data, timeout=20)


def split_query(q):
    """'6792474 -vorn +hinten' → (نص البحث، مطلوب، مستبعد). كلمة بـ - تُستبعد، بـ + تُشترط."""
    words = q.split()
    must = [w[1:].lower() for w in words if w.startswith("+") and len(w) > 1]
    bad = [w[1:].lower() for w in words if w.startswith("-") and len(w) > 1]
    base = " ".join(w for w in words if w[0] not in "+-") or q
    return base, must, bad


def keep(offer, must, bad):
    hay = (offer["text"] + " " + offer["url"]).lower()
    return all(m in hay for m in must) and not any(b in hay for b in bad)


def price_of(text):
    m = re.search(r"(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{2}))?\s*€", text)
    if not m:
        return None
    return float(m.group(1).replace(".", "") + "." + (m.group(2) or "00"))


JS = """() => {
  const out = [], seen = new Set();
  document.querySelectorAll('a[href*="/gebrauchte-ersatzteile/"]').forEach(a => {
    let el = a, txt = '';
    for (let i = 0; i < 6 && el; i++) {
      txt = (el.innerText || '').trim();
      if (/\\d\\s*€/.test(txt) && txt.length < 700) break;
      el = el.parentElement; txt = '';
    }
    if (!txt || seen.has(a.href)) return;
    seen.add(a.href);
    const img = el.querySelector('img');
    out.push({url: a.href, text: txt.replace(/\\s+/g, ' '), img: img ? img.src : ''});
  });
  return out;
}"""


def fetch_all(queries):
    """يفتح Ovoko مرة واحدة ويبحث عن كل الاستعلامات. يعيد {query: [عروض]}"""
    from playwright.sync_api import sync_playwright
    chromium = shutil.which("chromium") or shutil.which("chromium-browser")
    res = {}
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, executable_path=chromium, headless=False, locale="de-DE",
            viewport={"width": 1280, "height": 900}, ignore_default_args=["--enable-automation"],
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"])
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        for q in queries:
            base, must, bad = split_query(q)
            exact = "&exact=1" if re.fullmatch(r"[\w.-]*\d[\w.-]*", base) else ""
            url = "https://ovoko.de/suche?q=" + urllib.parse.quote(base) + exact
            try:
                pg.goto(url, timeout=45000, wait_until="domcontentloaded")
                for _ in range(10):
                    pg.wait_for_timeout(3000)
                    if "Moment" not in pg.title():
                        break
                else:
                    res[q] = None  # محجوب
                    continue
                pg.wait_for_timeout(2500)
                offers = []
                for c in pg.evaluate(JS):
                    pr = price_of(c["text"])
                    o = {"url": c["url"], "price": pr, "text": c["text"][:140]}
                    if pr is not None and keep(o, must, bad):
                        offers.append(o)
                res[q] = offers
            except Exception as ex:
                print("خطأ:", q, str(ex)[:100])
                res[q] = None
        ctx.close()
    return res


DEFAULT_MAX = 200.0  # إن لم تحدد سعراً: رخيص = أقل من 200 €
WATCHES_URL = "https://raw.githubusercontent.com/iphonesalha-web/aachen-news-ios/main/data/parts_watches.json"


def app_items():
    """القطع التي أضفتها من تطبيق أخبار آخن بخيار Ovoko."""
    try:
        req = urllib.request.Request(WATCHES_URL, headers={"User-Agent": "ovoko-watch"})
        data = json.load(urllib.request.urlopen(req, timeout=20))
    except (OSError, ValueError):
        return []
    return [{"q": w["name"], "max": float(w.get("max_price") or 0)} for w in data if w.get("ovoko") and w.get("name")]


def run_all():
    conf = load(CONF, {})
    local = conf.get("items", [])
    items = local + [i for i in app_items() if i["q"] not in {x["q"] for x in local}]
    if not items:
        return print("القائمة فارغة: أضف قطعة من التطبيق (خيار Ovoko) أو add <رقم> <أقصى سعر>")
    state = load(STATE, {"seen": {}, "blocked": 0})
    results = fetch_all([i["q"] for i in items])
    if all(v is None for v in results.values()):
        state["blocked"] = state.get("blocked", 0) + 1
        if state["blocked"] == 3:
            tg(conf, "⚠️ مراقب Ovoko: تعذر فتح الموقع 3 مرات متتالية (حجب أو عطل).")
        save(STATE, state)
        return
    state["blocked"] = 0
    seen = state.setdefault("seen", {})
    for it in items:
        offers = results.get(it["q"])
        if not offers:
            continue
        new = [o for o in offers if o["url"] not in seen or o["price"] < seen[o["url"]]]
        for o in offers:
            seen[o["url"]] = min(o["price"], seen.get(o["url"], o["price"]))
        if not new:
            continue
        new.sort(key=lambda o: o["price"])
        first = all(o["url"] not in state.get("old", {}) for o in new) and len(new) == len(offers)
        head = f"🔔 Ovoko — {it['q']} — {len(new)} " + ("عرض" if first else "عرض جديد/أرخص")
        block = head
        for o in new:
            line = f"\n\n{o['price']:.2f} €  {o['text'][:90]}\n{o['url']}"
            if len(block) + len(line) > 3800:
                tg(conf, block); block = head + " (تابع)"
            block += line
        tg(conf, block)
    save(STATE, state)


def main():
    os.makedirs(DIR, exist_ok=True)
    a = sys.argv[1:]
    conf = load(CONF, {})
    if not a:
        return run_all()
    if a[0] == "list":
        for i in conf.get("items", []):
            print(i["q"], "≤", i["max"], "€")
    elif a[0] == "add" and len(a) in (2, 3):
        mx = float(a[2].replace(",", ".")) if len(a) == 3 else 0.0
        conf["items"] = [i for i in conf.get("items", []) if i["q"] != a[1]] + [{"q": a[1], "max": mx}]
        save(CONF, conf); print("✅ أُضيفت", a[1])
    elif a[0] == "del" and len(a) == 2:
        conf["items"] = [i for i in conf.get("items", []) if i["q"] != a[1]]
        save(CONF, conf); print("✅ حُذفت", a[1])
    elif a[0] == "test" and len(a) == 2:
        r = fetch_all([a[1]])[a[1]]
        if r is None:
            return print("⛔ محجوب أو خطأ")
        print(f"عروض مقروءة: {len(r)}")
        for o in sorted(r, key=lambda x: x["price"])[:10]:
            print(f"{o['price']:8.2f} €  {o['text'][:90]}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
