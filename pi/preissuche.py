#!/usr/bin/env python3
"""أرخص عرض: الجديد من Google Shopping، والمستعمل من Kleinanzeigen و eBay.de. بدون مكتبات خارجية."""
import base64, getpass, html, json, os, re
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG = os.environ.get("PREISSUCHE_CONFIG", os.path.expanduser("~/.preissuche.json"))
PORT = 8765
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129 Safari/537.36"


def load_keys():
    if os.path.exists(CONFIG):
        with open(CONFIG) as f:
            return json.load(f)
    keys = {"serper": getpass.getpass("Serper API Key (unsichtbar): ").strip()}
    fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(keys, f)
    return keys


def get_json(req):
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def parse_price(text):
    """'1.299 €' → 1299.0 و '1.299,50 €' → 1299.5"""
    m = re.search(r"\d[\d.,]*", text or "")
    if not m:
        return None
    n = m.group(0).rstrip(".,")
    if re.search(r",\d{1,2}$", n):
        n = n.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}([.,]\d{3})+", n):
        n = n.replace(".", "").replace(",", "")
    else:
        n = n.replace(",", "")
    try:
        return float(n)
    except ValueError:
        return None


def delivery_cost(text):
    """سعر الشحن من نص مثل '+ 4,99 € Versand'. ‏None = غير معروف (مثلاً مجاني بشرط)."""
    t = text.lower()
    if "gratis" in t or "kostenlos" in t:
        return None if re.search(r"\b(ab|bei|über|prime)\b", t) else 0.0
    m = re.search(r"(\d+(?:,\d{2})?)\s*€", t)
    if m and ("versand" in t or "lieferung" in t) and not re.search(r"\b(ab|bei|über)\b", t):
        return float(m.group(1).replace(",", "."))
    return None


def serpapi_shopping(key, q):
    url = "https://serpapi.com/search.json?" + urllib.parse.urlencode(
        {"engine": "google_shopping", "q": q, "gl": "de", "hl": "de",
         "google_domain": "google.de", "api_key": key})
    res = get_json(urllib.request.Request(url))
    return [{"title": i.get("title", ""), "price": i.get("price"), "delivery": i.get("delivery"),
             "link": i.get("link") or i.get("product_link", ""), "imageUrl": i.get("thumbnail", ""),
             "source": i.get("source", "")} for i in res.get("shopping_results", [])]


def serper_shopping(key, q):
    body = json.dumps({"q": q, "gl": "de", "hl": "de", "num": 40}).encode()
    res = get_json(urllib.request.Request("https://google.serper.dev/shopping", body,
                   {"X-API-KEY": key, "Content-Type": "application/json"}))
    return res.get("shopping", [])


def shopping(keys, q):
    key = keys["serper"]
    # مفتاح SerpApi طوله 64 حرفاً، ومفتاح Serper أقصر
    fetch = serpapi_shopping if len(key) == 64 else serper_shopping
    offers = []
    for item in fetch(key, q):
        price = parse_price(item.get("price"))
        if price is None:
            continue
        ship = delivery_cost(item.get("delivery") or "")
        offers.append({"title": item.get("title", ""), "price": price, "ship": ship,
                       "total": price + (ship or 0), "url": item.get("link", ""),
                       "img": item.get("imageUrl", ""), "seller": item.get("source", "")})
    return offers


def kleinanzeigen(q):
    """قراءة صفحة البحث مباشرة (لا توجد واجهة رسمية)، بنفس طريقة مراقب القطع."""
    url = "https://www.kleinanzeigen.de/s-" + urllib.parse.quote(q.replace(" ", "-"), safe="-") + "/k0"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return parse_kleinanzeigen(r.read().decode("utf-8", "ignore"))


def parse_kleinanzeigen(source):
    offers = []
    for m in re.finditer(r'<article[^>]*data-adid="\d+"[^>]*data-href="([^"]+)"(.*?)</article>', source, re.S):
        href, block = m.group(1), m.group(2)
        t = re.search(r'"title":"(.*?)"', block)
        if t:
            title = html.unescape(json.loads('"' + t.group(1) + '"'))
        else:
            t = re.search(r'<a[^>]*ellipsis[^>]*>(.*?)</a>', block, re.S)
            title = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else ""
        p = re.search(r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?\s*€", re.sub(r"<[^>]+>", " ", block))
        price = parse_price(p.group(0)) if p else None
        # إعلانات "أبحث عن" ليست عروضاً
        if not title or price is None or re.search(r"\bsuche\b|gesucht", title.lower()):
            continue
        img = re.search(r'<img[^>]*src="(https://img\.kleinanzeigen\.de[^"]+)"', block)
        offers.append({"title": title, "price": price, "ship": None, "total": price,
                       "url": "https://www.kleinanzeigen.de" + href,
                       "img": html.unescape(img.group(1)) if img else "", "seller": "Kleinanzeigen"})
    return offers


def ebay_used(key, q):
    """إعلانات eBay.de المستعملة (شراء فوري) عبر SerpApi، دون مفاتيح eBay."""
    url = "https://serpapi.com/search.json?" + urllib.parse.urlencode(
        {"engine": "ebay", "ebay_domain": "ebay.de", "_nkw": q, "LH_ItemCondition": "3000",
         "buying_format": "BIN", "api_key": key})
    offers = []
    for item in get_json(urllib.request.Request(url)).get("organic_results", []):
        info = item.get("price") or {}
        price = info.get("extracted", (info.get("from") or {}).get("extracted"))
        if price is None:
            continue
        text = str(item.get("shipping") or "").lower()
        number = re.search(r"\d[\d.,]*", text)
        ship = 0.0 if "kostenlos" in text else parse_price(number.group(0)) if number else None
        offers.append({"title": item.get("title", ""), "price": float(price), "ship": ship,
                       "total": float(price) + (ship or 0), "url": item.get("link", ""),
                       "img": item.get("thumbnail", ""), "seller": "eBay"})
    return offers


def autoteile_markt(q):
    """Autoteile-Markt: مستعمل من شركات التفكيك (الصفحة جاهزة بدون جافاسكربت)."""
    url = "https://www.autoteile-markt.de/shop/q-" + urllib.parse.quote(q, safe="")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as r:
        doc = r.read().decode("utf-8", "replace")
    offers = []
    for card in doc.split('class="card itemRow')[1:]:
        t = re.search(r'itemTitle">\s*(.*?)\s*</span>', card, re.S)
        pr = re.search(r'class="price">\s*([^<]+?)\s*</div>', card, re.S)
        h = re.search(r'data-href64="([A-Za-z0-9+/=]+)"', card)
        if not (t and pr and h):
            continue
        price = parse_price(html.unescape(pr.group(1)).replace("\xa0", " "))
        if price is None:
            continue
        try:
            path = base64.b64decode(h.group(1)).decode()
        except ValueError:
            continue
        sh = re.search(r'Versand:\s*([^<]+)', card)
        ship = delivery_cost(sh.group(1)) if sh else None
        img = re.search(r'<img src="([^"]+)"', card)
        offers.append({"title": html.unescape(t.group(1)), "price": price, "ship": ship,
                       "total": price + (ship or 0), "url": "https://www.autoteile-markt.de" + path,
                       "img": img.group(1) if img else "", "seller": "Autoteile-Markt"})
    return offers


def search(keys, query, min_price=0, errors=None, used=False):
    """الكلمة التي تبدأ بـ - تُستبعد. رقم القطعة يُبحث عنه دون مسافات."""
    words = query.split()
    exclude = [w[1:].lower() for w in words if w.startswith("-") and len(w) > 1]
    include = [w for w in words if not w.startswith("-")]
    if not include:
        return []
    q = " ".join(include)
    digits = re.sub(r"\s", "", q)
    is_number = digits.isdigit() and len(digits) in (7, 11)
    if is_number:
        q = digits
    key = keys.get("serper", "")
    if used:
        sources = [("Kleinanzeigen", lambda: kleinanzeigen(q)),
                   ("Autoteile-Markt", lambda: autoteile_markt(q))]
        if len(key) == 64:
            sources.append(("eBay", lambda: ebay_used(key, q)))
    elif key:
        sources = [("خدمة البحث", lambda: shopping(keys, q))]
    else:
        sources = []
        if errors is not None:
            errors.append("لا يوجد مفتاح بحث.")
    found = []
    for name, fetch in sources:
        try:
            found += fetch()
        except urllib.error.HTTPError as ex:
            if errors is not None:
                errors.append(f"{name}: رُفض الطلب (HTTP {ex.code})")
        except (OSError, ValueError):
            if errors is not None:
                errors.append(f"{name}: تعذر الاتصال")
    # المقارنة دون مسافات: '512gb' تطابق '512 GB'
    squash = lambda text: re.sub(r"[\s\-]", "", text.lower())
    allowed = [o for o in found if o["price"] >= min_price
               and not any(x in o["title"].lower() for x in exclude)]
    offers = allowed if is_number else [
        o for o in allowed if all(squash(w) in squash(o["title"]) for w in include)]
    if allowed and not offers:
        # لا تطابق تام (خطأ إملائي مثلاً): نعرض نتائج Google مع تنبيه
        offers = [{**o, "loose": True} for o in allowed]
    # في المستعمل نرتب بالسعر (Kleinanzeigen لا يذكر الشحن)، وفي الجديد نؤخر مجهول الشحن
    if used:
        return sorted(offers, key=lambda o: o["total"])[:60]
    return sorted(offers, key=lambda o: (o["ship"] is None, o["total"]))[:40]


def euro(x):
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def page(query="", min_price="", offers=None, error="", used=False):
    e = html.escape
    out = ['<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width,initial-scale=1">'
           '<title>أرخص سعر</title><style>:root{color-scheme:light dark}'
           'body{font-family:system-ui;max-width:640px;margin:auto;padding:16px}'
           'input,select,button{font-size:17px;padding:10px;margin:4px 0;width:100%;box-sizing:border-box}'
           '.c{display:flex;gap:12px;border:1px solid #8886;border-radius:10px;padding:10px;margin:10px 0}'
           '.c img{width:80px;height:80px;object-fit:cover}.best{border:2px solid #2a2}'
           '.p{font-size:20px;font-weight:bold}</style><h2>أرخص سعر</h2><form>']
    out.append(f'<input name="q" value="{e(query)}" placeholder="اسم القطعة أو رقمها" required>')
    out.append(f'<select name="c"><option value="new">جديد (متاجر)</option>'
               f'<option value="used"{" selected" if used else ""}>مستعمل (Kleinanzeigen و Autoteile-Markt و eBay)</option></select>')
    out.append(f'<input name="min" type="number" min="0" step="0.01" value="{e(min_price)}" '
               'placeholder="أقل سعر (اختياري)"><button>ابحث</button></form>')
    if error:
        out.append(f"<p>⚠️ {e(error)}</p>")
    if query:
        more = urllib.parse.quote_plus(query)
        if offers == [] and not error:
            out.append("<p>لا توجد نتائج مطابقة. جرّب اسماً أقصر أو احذف أقل سعر.</p>")
        if offers and offers[0].get("loose"):
            out.append("<p>⚠️ لا يوجد عنوان يطابق كل الكلمات، فهذه نتائج مشابهة. تأكد من الإملاء ومن القطعة.</p>")
        for i, o in enumerate(offers or []):
            ship = "الشحن غير محسوب" if o["ship"] is None else f"منها الشحن <bdi>{euro(o['ship'])}</bdi>"
            out.append(f'<div class="c{" best" if i == 0 else ""}"><img src="{e(o["img"])}" alt="">'
                       f'<div><div class="p"><bdi>{euro(o["total"])}</bdi></div><div>{ship}</div>'
                       f'<a href="{e(o["url"])}" target="_blank" dir="auto">{e(o["title"])}</a>'
                       f'<div><bdi>{e(o["seller"])}</bdi></div></div></div>')
        links = (("idealo", "https://www.idealo.de/preisvergleich/MainSearchProductCategory.html?q="),
                 ("Geizhals", "https://geizhals.de/?sort=p&fs="),
                 ("Amazon", "https://www.amazon.de/s?s=price-asc-rank&k="),
                 ("eBay", "https://www.ebay.de/sch/i.html?_sop=15&_nkw="))
        if used:
            slug = urllib.parse.quote("-".join(query.split()), safe="-")
            links = ((f"https://www.kleinanzeigen.de/s-{slug}/k0", "Kleinanzeigen"),
                     (f"https://www.ebay.de/sch/i.html?LH_ItemCondition=3000&_sop=15&_nkw={more}", "eBay مستعمل"),
                     (f"https://ovoko.de/suche?q={more}&exact=1", "Ovoko"),
                     (f"https://www.autoparts24.eu/search/1/?type=oemcode&q={more}", "Autoparts24"),
                     (f"https://www.daparto.de/search?q={more}", "Daparto"))
        else:
            links = tuple((url + more, name) for name, url in links)
        out.append("<p>ابحث يدوياً أيضاً: " + " · ".join(
            f'<a href="{e(url)}" target="_blank">{name}</a>' for url, name in links) + "</p>")
    return "".join(out)


class Handler(BaseHTTPRequestHandler):
    keys = None

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path != "/":
            self.send_error(404)
            return
        args = urllib.parse.parse_qs(url.query)
        q = args.get("q", [""])[0].strip()
        low = args.get("min", [""])[0]
        used = args.get("c", [""])[0] == "used"
        offers, error = None, ""
        if q:
            try:
                min_price = float(low or 0)
            except ValueError:
                min_price = 0
            errors = []
            offers = search(self.keys, q, min_price, errors, used)
            error = " · ".join(errors)
        body = page(q, low, offers, error, used).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    Handler.keys = load_keys()
    print(f"Fertig. Im Browser oeffnen: http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
