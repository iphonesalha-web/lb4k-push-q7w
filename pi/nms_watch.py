#!/usr/bin/env python3
"""مراقب NMS PLAYER على الـ Pi (بلا مكتبات خارجية):
1) أي جهاز جديد يبدأ الفترة التجريبية (مجموعة trials في Firebase) → رسالة تيليجرام.
   يشمل نسخة أمازون التي لا ترسل شيئاً بنفسها.
2) اختياري: حساب السيرفر التجريبي لأمازون — رسالة عندما يبدأ أحد المشاهدة به (active_cons > 0).
الإعداد في ~/.nms-watch/config.json (صلاحية 600). يعمل كل 3 دقائق من cron.
تشغيل يدوي:  python3 nms_watch.py test"""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime

DIR = os.path.expanduser("~/.nms-watch")
CONF = os.path.join(DIR, "config.json")
STATE = os.path.join(DIR, "state.json")
API_KEY = "AIzaSyBtbx1mLPoABObVi-dmFu7PP6S4BwUOQY8"   # مفتاح Firebase العام للوحة (ليس سرّاً)
PROJECT = "nms-player"
LRI, PDI = "⁦", "⁩"   # عزل الأرقام والمعرّفات داخل النص العربي

conf = json.load(open(CONF))
state = json.load(open(STATE)) if os.path.exists(STATE) else {}

def save():
    tmp = STATE + ".tmp"
    json.dump(state, open(tmp, "w"))
    os.replace(tmp, STATE)

def http(url, data=None, headers=None, timeout=20):
    body = None
    if data is not None:
        body = json.dumps(data).encode() if isinstance(data, dict) else data
    req = urllib.request.Request(url, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        # نُظهر سبب الخطأ الحقيقي من Google (مثل INVALID_LOGIN_CREDENTIALS) بدل "Bad Request" فقط
        try:
            msg = json.loads(e.read().decode()).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        raise RuntimeError(f"HTTP {e.code} {msg}".strip()) from None

def tg(text):
    data = urllib.parse.urlencode({"chat_id": conf["chat"], "text": text}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{conf['bot']}/sendMessage", data=data, timeout=20)

def id_token():
    """تسجيل دخول المسؤول؛ نحفظ refreshToken حتى لا نرسل كلمة السر كل مرة."""
    now = time.time()
    if state.get("idToken") and state.get("exp", 0) > now + 60:
        return state["idToken"]
    try:
        if state.get("refresh"):
            r = http(f"https://securetoken.googleapis.com/v1/token?key={API_KEY}",
                     data=urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": state["refresh"]}).encode(),
                     headers={"Content-Type": "application/x-www-form-urlencoded"})
            state.update(idToken=r["id_token"], refresh=r["refresh_token"], exp=now + int(r["expires_in"]))
            return state["idToken"]
    except Exception:
        pass
    r = http(f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={API_KEY}",
             data={"email": conf["email"], "password": conf["password"], "returnSecureToken": True},
             headers={"Content-Type": "application/json"})
    state.update(idToken=r["idToken"], refresh=r["refreshToken"], exp=now + int(r["expiresIn"]))
    return state["idToken"]

def list_trials():
    out, page = [], ""
    while True:
        url = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents/trials?pageSize=300"
        if page:
            url += "&pageToken=" + urllib.parse.quote(page)
        r = http(url, headers={"Authorization": "Bearer " + id_token()})
        for d in r.get("documents", []):
            f = d.get("fields", {})
            out.append({
                "id": d["name"].rsplit("/", 1)[-1],
                "model": f.get("model", {}).get("stringValue", "?"),
                "start": f.get("startedAt", {}).get("timestampValue", ""),
            })
        page = r.get("nextPageToken")
        if not page:
            return out

def is_amazon_review(model):
    m = model.lower()
    return m.startswith("amazon") or any(x in m for x in ("aft", "kfm", "kft"))

def check_trials(first_run):
    seen = set(state.get("seen", []))
    trials = list_trials()
    new = [t for t in trials if t["id"] not in seen]
    if not first_run:
        for t in new:
            when = t["start"][:16].replace("T", " ")
            tag = "🛒 على الأغلب جهاز مراجعة أمازون" if is_amazon_review(t["model"]) else "📱 جهاز جديد"
            tg(f"🎁 تجربة جديدة — NMS PLAYER (من مراقب الـ Pi)\n\n"
               f"الجهاز: {t['model']}\nالمعرّف: {LRI}{t['id']}{PDI}\nبدأت: {LRI}{when} UTC{PDI}\n{tag}")
    state["seen"] = sorted(seen | {t["id"] for t in trials})
    return len(trials), len(new)

def check_review_account():
    a = conf.get("review")
    if not a:
        return None
    url = a["server"].rstrip("/") + "/player_api.php?" + urllib.parse.urlencode({"username": a["user"], "password": a["pass"]})
    r = http(url, timeout=20)
    ui = r.get("user_info", {})
    cons = int(ui.get("active_cons") or 0)
    was = state.get("review_cons", 0)
    if cons > 0 and was == 0:
        tg(f"👀 أحد يشاهد الآن بحساب مراجعة أمازون\n\nالاتصالات النشطة: {LRI}{cons}{PDI}\nالحساب: {LRI}{a['user']}{PDI}\nالوقت: {LRI}{datetime.now():%d.%m.%Y %H:%M}{PDI}")
    state["review_cons"] = cons
    return cons, ui.get("status"), ui.get("exp_date")

def main():
    test = len(sys.argv) > 1 and sys.argv[1] == "test"
    first = "seen" not in state
    total, new = check_trials(first)
    rev = None
    try:
        rev = check_review_account()
    except Exception as e:
        if test:
            rev = f"خطأ: {e}"
    save()
    if test or first:
        lines = [f"✅ مراقب NMS على الـ Pi يعمل (كل 3 دقائق)", f"أجهزة في الفترة التجريبية حالياً: {LRI}{total}{PDI}"]
        if isinstance(rev, tuple):
            exp = datetime.fromtimestamp(int(rev[2])).strftime("%d.%m.%Y") if rev[2] else "—"
            lines.append(f"حساب أمازون: {rev[1]} · ينتهي {LRI}{exp}{PDI} · يشاهد الآن: {LRI}{rev[0]}{PDI}")
        elif rev:
            lines.append(f"حساب أمازون: {rev}")
        lines.append("من الآن تصلك رسالة عند كل تجربة جديدة" + (" وعند استعمال حساب أمازون." if conf.get("review") else "."))
        tg("\n".join(lines))
        print("\n".join(lines))

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(datetime.now(), "error:", e, file=sys.stderr)
        save()
        sys.exit(1)
