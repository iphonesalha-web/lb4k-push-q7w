#!/usr/bin/env python3
"""البحث عن أرخص عرض: eBay.de (الواجهة الرسمية) + Google Shopping و Amazon.de (عبر SerpApi)."""
import base64, getpass, html, json, os, re, time
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG = os.environ.get("PREISSUCHE_CONFIG", os.path.expanduser("~/.preissuche.json"))
PORT = 8765
ZIP = "52477"
_token = {"value": None, "until": 0}


def load_keys():
    if os.path.exists(CONFIG):
        with open(CONFIG) as f:
            return json.load(f)
    print("Erster Start: Keys eingeben (leer lassen = Quelle aus).")
    keys = {"id": input("eBay App ID: ").strip(),
            "secret": getpass.getpass("eBay Cert ID (unsichtbar): ").strip(),
            "serp": getpass.getpass("SerpApi Key (unsichtbar): ").strip()}
    fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(keys, f)
    return keys


def get_json(req):
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def token(keys):
    if time.time() < _token["until"]:
        return _token["value"]
    auth = base64.b64encode(f"{keys['id']}:{keys['secret']}".encode()).decode()
    data = urllib.parse.urlencode({"grant_type": "client_credentials",
                                   "scope": "https://api.ebay.com/oauth/api_scope"}).encode()
    res = get_json(urllib.request.Request(
        "https://api.ebay.com/identity/v1/oauth2/token", data,
        {"Authorization": "Basic " + auth, "Content-Type": "application/x-www-form-urlencoded"}))
    _token.update(value=res["access_token"], until=time.time() + res["expires_in"] - 60)
    return _token["value"]


def api_search(keys, q, condition):
    filters = ["buyingOptions:{FIXED_PRICE}", "deliveryCountry:DE"]
    if condition in ("NEW", "USED"):
        filters.append("conditions:{%s}" % condition)
    url = "https://api.ebay.com/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(
        {"q": q, "limit": 100, "sort": "price", "filter": ",".join(filters)})
    return get_json(urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token(keys),
        "X-EBAY-C-MARKETPLACE-ID": "EBAY_DE",
        "X-EBAY-C-ENDUSERCTX": "contextualLocation=" + urllib.parse.quote(f"country=DE,zip={ZIP}"),
    })).get("itemSummaries", [])


def to_offer(item):
    price = float(item["price"]["value"])
    ship = None
    for opt in item.get("shippingOptions", []):
        if "shippingCost" in opt:
            ship = float(opt["shippingCost"]["value"])
            break
    return {"title": item.get("title", ""), "price": price, "ship": ship,
            "total": price + (ship or 0), "url": item.get("itemWebUrl", ""),
            "cond": item.get("condition", ""),
            "img": item.get("image", {}).get("imageUrl", ""),
            "seller": item.get("seller", {}).get("username", "")}


def delivery_cost(text):
    """سعر الشحن من نص مثل '+ 4,99 € Versand'. ‏None = غير معروف (مثلاً مجاني بشرط)."""
    t = text.lower()
    if "gratis" in t or "kostenlos" in t:
        return None if re.search(r"\b(ab|bei|über|prime)\b", t) else 0.0
    m = re.search(r"(\d+(?:,\d{2})?)\s*€", t)
    if m and ("versand" in t or "lieferung" in t) and not re.search(r"\b(ab|bei|über)\b", t):
        return float(m.group(1).replace(",", "."))
    return None


def serp(keys, params):
    url = "https://serpapi.com/search.json?" + urllib.parse.urlencode({**params, "api_key": keys["serp"]})
    return get_json(urllib.request.Request(url))


def web_offer(item, seller, url, delivery):
    price = float(item["extracted_price"])
    ship = delivery_cost(delivery)
    return {"title": item.get("title", ""), "price": price, "ship": ship,
            "total": price + (ship or 0), "url": url or "",
            "cond": item.get("second_hand_condition", ""),
            "img": item.get("thumbnail", ""), "seller": seller}


def google_search(keys, q, condition):
    res = serp(keys, {"engine": "google_shopping", "q": q, "gl": "de", "hl": "de",
                      "google_domain": "google.de"})
    offers = []
    for item in res.get("shopping_results", []):
        used = bool(item.get("second_hand_condition"))
        if "extracted_price" not in item or (condition == "NEW" and used) or (condition == "USED" and not used):
            continue
        offers.append(web_offer(item, item.get("source", "Google"),
                                item.get("link") or item.get("product_link"), item.get("delivery", "")))
    return offers


def amazon_search(keys, q, condition):
    if condition == "USED":
        return []
    res = serp(keys, {"engine": "amazon", "k": q, "amazon_domain": "amazon.de"})
    return [web_offer(item, "Amazon.de", item.get("link_clean") or item.get("link"),
                      " ".join(item.get("delivery", [])[:1]))
            for item in res.get("organic_results", []) if "extracted_price" in item]


def ebay_search(keys, q, condition):
    return [to_offer(i) for i in api_search(keys, q, condition)
            if "price" in i and i["price"].get("currency") == "EUR"]


def search(keys, query, condition="", errors=None):
    """الكلمة التي تبدأ بـ - تُستبعد. رقم قطعة BMW (11 خانة) يُجرَّب أيضاً بآخر 7 خانات."""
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
    sources = []
    if keys.get("id") and keys.get("secret"):
        # eBay مجاني بكثرة، لذلك نجرّب الرقم القصير أيضاً
        sources.append(("eBay", ebay_search, [q, q[-7:]] if is_number and len(q) == 11 else [q]))
    if keys.get("serp"):
        # رصيد SerpApi محدود: طلب واحد لكل مصدر
        sources.append(("Google Shopping", google_search, [q]))
        sources.append(("Amazon", amazon_search, [q]))
    if not sources and errors is not None:
        errors.append("لا توجد مفاتيح في ملف الإعدادات.")
    offers = {}
    for name, function, queries in sources:
        try:
            found = [o for one in queries for o in function(keys, one, condition)]
        except urllib.error.HTTPError as ex:
            found = []
            if errors is not None:
                errors.append(f"{name}: رُفض الطلب (HTTP {ex.code})")
        except (OSError, ValueError, KeyError):
            found = []
            if errors is not None:
                errors.append(f"{name}: تعذر الاتصال")
        for offer in found:
            title = offer["title"].lower()
            if any(x in title for x in exclude):
                continue
            # للأسماء: يجب أن تظهر كل الكلمات في العنوان حتى لا تظهر إكسسوارات رخيصة
            if not is_number and not all(w.lower() in title for w in include):
                continue
            offers[offer["url"]] = offer
    # العروض ذات الشحن المعروف أولاً، ثم التي لا يُعرف شحنها
    return sorted(offers.values(), key=lambda o: (o["ship"] is None, o["total"]))[:40]


def euro(x):
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def page(query="", condition="", offers=None, error=""):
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
    out.append('<select name="c">')
    for value, label in (("", "الكل"), ("NEW", "جديد"), ("USED", "مستعمل")):
        out.append(f'<option value="{value}"{" selected" if value == condition else ""}>{label}</option>')
    out.append('</select><button>ابحث</button></form>')
    if error:
        out.append(f"<p>⚠️ {e(error)}</p>")
    if query:
        more = urllib.parse.quote_plus(query)
        if offers == []:
            out.append("<p>لا توجد نتائج.</p>")
        for i, o in enumerate(offers or []):
            ship = "الشحن غير معروف" if o["ship"] is None else f"منها الشحن <bdi>{euro(o['ship'])}</bdi>"
            out.append(f'<div class="c{" best" if i == 0 else ""}"><img src="{e(o["img"])}" alt="">'
                       f'<div><div class="p"><bdi>{euro(o["total"])}</bdi></div><div>{ship}</div>'
                       f'<a href="{e(o["url"])}" target="_blank" dir="auto">{e(o["title"])}</a>'
                       f'<div><bdi>{e(o["cond"])}</bdi> · <bdi>{e(o["seller"])}</bdi></div></div></div>')
        out.append(f'<p>ابحث يدوياً أيضاً: <a href="https://www.idealo.de/preisvergleich/MainSearchProductCategory.html?q={more}" target="_blank">idealo</a>'
                   f' · <a href="https://www.google.com/search?tbm=shop&q={more}" target="_blank">Google Shopping</a>'
                   f' · <a href="https://www.amazon.de/s?k={more}&s=price-asc-rank" target="_blank">Amazon</a></p>')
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
        c = args.get("c", [""])[0]
        offers, error = None, ""
        if q:
            errors = []
            offers = search(self.keys, q, c, errors)
            error = " · ".join(errors)
        body = page(q, c, offers, error).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    Handler.keys = load_keys()
    print(f"Fertig. Im Browser oeffnen: http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
