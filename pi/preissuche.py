#!/usr/bin/env python3
"""البحث عن أرخص عرض في Google Shopping (ألمانيا) عبر serper.dev. بدون مكتبات خارجية."""
import getpass, html, json, os, re
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG = os.environ.get("PREISSUCHE_CONFIG", os.path.expanduser("~/.preissuche.json"))
PORT = 8765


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


def search(keys, query, min_price=0, errors=None):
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
    problem = None
    found = []
    if not keys.get("serper"):
        problem = "لا يوجد مفتاح بحث."
    else:
        try:
            found = shopping(keys, q)
        except urllib.error.HTTPError as ex:
            problem = f"خدمة البحث رفضت الطلب (HTTP {ex.code}). تأكد من المفتاح وتفعيل الحساب والرصيد."
        except (OSError, ValueError):
            problem = "تعذر الاتصال بخدمة البحث."
    if problem and errors is not None:
        errors.append(problem)
    # المقارنة دون مسافات: '512gb' تطابق '512 GB'
    squash = lambda text: re.sub(r"[\s\-]", "", text.lower())
    allowed = [o for o in found if o["price"] >= min_price
               and not any(x in o["title"].lower() for x in exclude)]
    offers = allowed if is_number else [
        o for o in allowed if all(squash(w) in squash(o["title"]) for w in include)]
    if allowed and not offers:
        # لا تطابق تام (خطأ إملائي مثلاً): نعرض نتائج Google مع تنبيه
        offers = [{**o, "loose": True} for o in allowed]
    # العروض ذات الشحن المعروف أولاً، ثم التي لا يُعرف شحنها
    return sorted(offers, key=lambda o: (o["ship"] is None, o["total"]))[:40]


def euro(x):
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def page(query="", min_price="", offers=None, error=""):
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
            ship = "الشحن غير معروف" if o["ship"] is None else f"منها الشحن <bdi>{euro(o['ship'])}</bdi>"
            out.append(f'<div class="c{" best" if i == 0 else ""}"><img src="{e(o["img"])}" alt="">'
                       f'<div><div class="p"><bdi>{euro(o["total"])}</bdi></div><div>{ship}</div>'
                       f'<a href="{e(o["url"])}" target="_blank" dir="auto">{e(o["title"])}</a>'
                       f'<div><bdi>{e(o["seller"])}</bdi></div></div></div>')
        links = (("idealo", "https://www.idealo.de/preisvergleich/MainSearchProductCategory.html?q="),
                 ("Geizhals", "https://geizhals.de/?sort=p&fs="),
                 ("Amazon", "https://www.amazon.de/s?s=price-asc-rank&k="),
                 ("eBay", "https://www.ebay.de/sch/i.html?_sop=15&_nkw="))
        out.append("<p>ابحث يدوياً أيضاً: " + " · ".join(
            f'<a href="{e(url + more)}" target="_blank">{name}</a>' for name, url in links) + "</p>")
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
        offers, error = None, ""
        if q:
            try:
                min_price = float(low or 0)
            except ValueError:
                min_price = 0
            errors = []
            offers = search(self.keys, q, min_price, errors)
            error = " · ".join(errors)
        body = page(q, low, offers, error).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    Handler.keys = load_keys()
    print(f"Fertig. Im Browser oeffnen: http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
