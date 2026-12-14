#!/usr/bin/env python3
"""البحث عن أرخص عرض على eBay.de (واجهة eBay Browse API الرسمية، بدون مكتبات خارجية)."""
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
    print("Erster Start: eBay Production Keys eingeben (bleiben nur auf diesem Geraet).")
    keys = {"id": input("App ID (Client ID): ").strip(),
            "secret": getpass.getpass("Cert ID (Client Secret, unsichtbar): ").strip()}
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


def search(keys, query, condition=""):
    """الكلمة التي تبدأ بـ - تُستبعد. رقم قطعة BMW (11 خانة) يُجرَّب أيضاً بآخر 7 خانات."""
    words = query.split()
    exclude = [w[1:].lower() for w in words if w.startswith("-") and len(w) > 1]
    include = [w for w in words if not w.startswith("-")]
    if not include:
        return []
    q = " ".join(include)
    digits = re.sub(r"\s", "", q)
    is_number = digits.isdigit() and len(digits) in (7, 11)
    queries = [digits, digits[-7:]] if is_number and len(digits) == 11 else [digits if is_number else q]
    offers = {}
    for one in queries:
        for item in api_search(keys, one, condition):
            if "price" not in item or item["price"].get("currency") != "EUR":
                continue
            title = item.get("title", "").lower()
            if any(x in title for x in exclude):
                continue
            # للأسماء: يجب أن تظهر كل الكلمات في العنوان حتى لا تظهر إكسسوارات رخيصة
            if not is_number and not all(w.lower() in title for w in include):
                continue
            offers[item["itemId"]] = to_offer(item)
    # العروض ذات الشحن المعروف أولاً، ثم التي لا يُعرف شحنها
    return sorted(offers.values(), key=lambda o: (o["ship"] is None, o["total"]))[:30]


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
            out.append("<p>لا توجد نتائج على eBay.</p>")
        for i, o in enumerate(offers or []):
            ship = "الشحن غير معروف" if o["ship"] is None else f"منها الشحن <bdi>{euro(o['ship'])}</bdi>"
            out.append(f'<div class="c{" best" if i == 0 else ""}"><img src="{e(o["img"])}" alt="">'
                       f'<div><div class="p"><bdi>{euro(o["total"])}</bdi></div><div>{ship}</div>'
                       f'<a href="{e(o["url"])}" target="_blank" dir="auto">{e(o["title"])}</a>'
                       f'<div><bdi>{e(o["cond"])}</bdi> · <bdi>{e(o["seller"])}</bdi></div></div></div>')
        out.append(f'<p>قارن أيضاً: <a href="https://www.idealo.de/preisvergleich/MainSearchProductCategory.html?q={more}" target="_blank">idealo</a>'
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
            try:
                offers = search(self.keys, q, c)
            except urllib.error.HTTPError as ex:
                error = f"eBay رفض الطلب (HTTP {ex.code}). تأكد من المفاتيح في ~/.preissuche.json"
            except urllib.error.URLError:
                error = "تعذر الاتصال بـ eBay. تأكد من الإنترنت."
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
