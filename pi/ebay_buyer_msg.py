#!/usr/bin/env python3
"""bmw-specialist: nach bezahlter Bestellung automatische eBay-Nachricht an den Käufer (VIN-Anfrage).
Läuft auf dem Raspberry Pi (systemd-Timer, alle 5 Min). Nur Artikel, deren Titel ein Stichwort enthält.
Status lokal in /var/lib/ebay-msg/state.json (keine Cloud-Quota). Keine Kundendaten im Log.
  test   = Trockenlauf (zeigt nur Zähler)"""
import glob, json, os, sys, time, urllib.parse, urllib.request, datetime as dt, xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
CONF, STATE = "/etc/ebay-msg.json", "/var/lib/ebay-msg/state.json"
NS = {"e": "urn:ebay:apis:eBLBaseComponents"}
SUBJECT = "Ihre Bestellung: Fahrgestellnummer (VIN) benötigt"
BODY = ("Guten Tag und vielen Dank für Ihren Kauf! Damit wir die Kompatibilität des Ersatzteils bestätigen können, "
        "senden Sie uns bitte die Fahrgestellnummer (VIN) Ihres Fahrzeugs per eBay-Nachricht. "
        "Teilen Sie uns bitte außerdem mit, ob Ihr Fahrzeug ein Automatik- oder ein Schaltgetriebe hat. "
        "Vielen Dank für Ihre Mithilfe! SALHA AUTOTEILE")
DEFAULT_KW = ["verteilergetriebe", "differential", "differenzial", "diferencial", "differentiel", "kardanwelle",
              "achsträger", "hinterachsträger", "übersetzung", "übstz"]

def load(p, d):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d

def save(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f: json.dump(o, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)

cfg = load(CONF, {})
for k in ("token", "app", "cert"):
    if not cfg.get(k): sys.exit("ABORT: %s fehlt in %s" % (k, CONF))
KW = [k.lower() for k in cfg.get("keywords", DEFAULT_KW)]
DRY = len(sys.argv) > 1 and sys.argv[1] == "test"

def tgconf():
    if cfg.get("bot") and cfg.get("chat"): return cfg["bot"], cfg["chat"]
    for p in glob.glob("/home/*/.iptv-monitor/config.json"):
        c = load(p, {})
        if c.get("bot") and c.get("chat"): return c["bot"], c["chat"]
    return None, None

def tg(msg):
    bot, chat = tgconf()
    if not bot: return
    try:
        urllib.request.urlopen(urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % bot,
            data=urllib.parse.urlencode({"chat_id": chat, "text": msg}).encode()), timeout=30).read()
    except Exception: pass

def call(name, body):
    xml = ('<?xml version="1.0" encoding="utf-8"?><%sRequest xmlns="urn:ebay:apis:eBLBaseComponents">'
           '<RequesterCredentials><eBayAuthToken>%s</eBayAuthToken></RequesterCredentials>%s</%sRequest>') % (name, cfg["token"], body, name)
    h = {"X-EBAY-API-COMPATIBILITY-LEVEL": "1193", "X-EBAY-API-CALL-NAME": name, "X-EBAY-API-SITEID": "77",
         "X-EBAY-API-APP-NAME": cfg["app"], "X-EBAY-API-DEV-NAME": "dev", "X-EBAY-API-CERT-NAME": cfg["cert"], "Content-Type": "text/xml"}
    return ET.fromstring(urllib.request.urlopen(urllib.request.Request("https://api.ebay.com/ws/api.dll", data=xml.encode(), headers=h), timeout=120).read())

def t(el, path, default=""):
    x = el.find(path, NS)
    return (x.text or "").strip() if x is not None and x.text else default

st = load(STATE, {})
if "since" not in st:                       # erster Lauf: nur Bestellungen NACH jetzt
    st["since"] = dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S.000Z"); st["sent"] = {}
    if not DRY: save(STATE, st)
now = dt.datetime.utcnow(); f = lambda d: d.strftime("%Y-%m-%dT%H:%M:%S.000Z")
orders, page, pages = [], 1, 1
while page <= pages:
    r = call("GetOrders", "<DetailLevel>ReturnAll</DetailLevel><ModTimeFrom>%s</ModTimeFrom><ModTimeTo>%s</ModTimeTo>"
             "<OrderRole>Seller</OrderRole><OrderStatus>All</OrderStatus><Pagination><EntriesPerPage>100</EntriesPerPage>"
             "<PageNumber>%d</PageNumber></Pagination>" % (f(now - dt.timedelta(days=3)), f(now), page))
    if t(r, "e:Ack") not in ("Success", "Warning"):
        sys.exit("ABORT: eBay %s %s" % (t(r, "e:Ack"), t(r, "e:Errors/e:ShortMessage")))
    pages = int(t(r, "e:PaginationResult/e:TotalNumberOfPages", "1") or 1)
    orders += r.findall("e:OrderArray/e:Order", NS); page += 1

todo = []
for o in orders:
    oid = t(o, "e:OrderID"); paid = t(o, "e:PaidTime")
    if not paid or t(o, "e:OrderStatus") in ("Cancelled", "Inactive", "CancelPending") or t(o, "e:ShippedTime"): continue
    if paid < st["since"] or oid in st["sent"]: continue
    for tr in o.findall("e:TransactionArray/e:Transaction", NS):
        title = t(tr, "e:Item/e:Title")
        if any(k in title.lower() for k in KW):
            todo.append((oid, t(tr, "e:Item/e:ItemID"), t(o, "e:BuyerUserID"), title)); break
print("Bestellungen: %d | zu senden: %d | %s" % (len(orders), len(todo), "TEST" if DRY else "LIVE"), flush=True)
ok = 0
for oid, item, user, title in todo:
    if DRY: continue
    r = call("AddMemberMessageAAQToPartner", "<ItemID>%s</ItemID><MemberMessage><Subject>%s</Subject><Body>%s</Body>"
             "<QuestionType>General</QuestionType><RecipientID>%s</RecipientID></MemberMessage>" % (item, escape(SUBJECT), escape(BODY), escape(user)))
    if t(r, "e:Ack") in ("Success", "Warning"):
        ok += 1; st["sent"][oid] = int(time.time()); save(STATE, st)
        tg("✉️ رسالة VIN أُرسلت تلقائياً\nالمشتري: %s\nالقطعة: %s" % (user, title))
    else:
        print("FAIL", oid[-4:], t(r, "e:Errors/e:ShortMessage"), flush=True)
        tg("⚠️ تعذّر إرسال رسالة VIN للقطعة: %s\n%s" % (title, t(r, "e:Errors/e:ShortMessage")))
        st["sent"][oid] = -int(time.time()); save(STATE, st)   # nicht endlos wiederholen
print("Gesendet:", ok, flush=True)
