#!/usr/bin/env python3
"""جسر التحكّم بجهاز التلفزيون (Xiaomi TV Box) من Claude عبر GitHub — يعمل على الـ Pi.

- Claude يكتب طلباً في مستودع خاص:  cmd/<id>.json
- الجسر (هنا) يقرؤه كل 5 ثوانٍ، ينفّذه على الجهاز بـ ADB، ويرفع النتيجة إلى out/<id>/
- أمان: قائمة أوامر محدّدة فقط (لا يوجد تنفيذ أوامر حرّة على الـ Pi ولا على الجهاز).
الإعداد: ~/.tv-bridge/config.json  {token, repo, box}
"""
import base64, json, os, re, subprocess, sys, tempfile, time, urllib.request, urllib.error

DIR = os.path.expanduser("~/.tv-bridge")
conf = json.load(open(os.path.join(DIR, "config.json")))
API = f"https://api.github.com/repos/{conf['repo']}/contents"
BOX = conf["box"] if ":" in conf["box"] else conf["box"] + ":5555"

KEYS = {"up": 19, "down": 20, "left": 21, "right": 22, "ok": 23, "enter": 66, "back": 4, "home": 3,
        "menu": 82, "play": 85, "pause": 85, "stop": 86, "next": 87, "prev": 88, "ffwd": 90, "rew": 89,
        "volup": 24, "voldown": 25, "mute": 164, "chup": 166, "chdown": 167, "info": 165, "guide": 172,
        "settings": 176, "del": 67, "0": 7, "1": 8, "2": 9, "3": 10, "4": 11, "5": 12, "6": 13, "7": 14, "8": 15, "9": 16}
PKG_OK = re.compile(r"^(com\.libanon\.pro|com\.nms\.player|com\.libanon\.[a-z.]+|com\.nms\.[a-z.]+|com\.teamsmart\.videomanager\.tv|org\.smarttube\.[a-z.]+)$")
URL_OK = re.compile(r"^https://github\.com/iphonesalha-web/(lb4k-upd-7k2x|nms-upd-9k4z)/releases/download/[\w.\-]+/[\w.\-]+\.apk$")

def gh(method, path, body=None):
    req = urllib.request.Request(f"{API}/{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + conf["token"],
                                          "Accept": "application/vnd.github+json", "User-Agent": "tv-bridge"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise

def put(path, data: bytes, msg):
    old = gh("GET", path)
    body = {"message": msg, "content": base64.b64encode(data).decode()}
    if isinstance(old, dict) and old.get("sha"):
        body["sha"] = old["sha"]
    gh("PUT", path, body)

def adb(*args, timeout=40, binary=False):
    r = subprocess.run(["adb", "-s", BOX, *args], capture_output=True, timeout=timeout)
    return r.stdout if binary else (r.stdout + r.stderr).decode("utf-8", "replace")

def ensure_connected():
    out = subprocess.run(["adb", "connect", BOX], capture_output=True, timeout=20).stdout.decode()
    r = subprocess.run(["adb", "-s", BOX, "get-state"], capture_output=True, timeout=10)
    state = (r.stdout + r.stderr).decode().strip()
    if state != "device":
        if "unauthorized" in state:
            raise RuntimeError("الجهاز يرفض الاتصال (unauthorized): وافق على سؤال USB-Debugging على شاشة التلفزيون واختر «Immer zulassen».")
        raise RuntimeError(f"الجهاز غير متصل ({state or out.strip()}). إذا ظهر على التلفزيون سؤال USB-Debugging اختر «Immer zulassen».")

def run(cmd):
    """ينفّذ طلباً واحداً ويعيد (نص النتيجة، ملفات إضافية {اسم: بايتات})."""
    a = cmd.get("action")
    files = {}
    ensure_connected()
    if a == "screenshot":
        png = adb("exec-out", "screencap", "-p", binary=True)
        if not png.startswith(b"\x89PNG"):
            raise RuntimeError("فشل تصوير الشاشة")
        files["screen.png"] = png
        return "ok", files
    if a == "keys":
        seq = cmd.get("keys", [])[:30]
        for k in seq:
            if k not in KEYS:
                raise ValueError(f"زر غير معروف: {k}")
        for k in seq:
            adb("shell", "input", "keyevent", str(KEYS[k]))
            time.sleep(float(cmd.get("delay", 0.4)))
        if cmd.get("shot", True):
            time.sleep(1.0)
            files["screen.png"] = adb("exec-out", "screencap", "-p", binary=True)
        return "ok", files
    if a == "hold":
        k = cmd.get("key", "")
        if k not in KEYS:
            raise ValueError(f"زر غير معروف: {k}")
        ms = max(300, min(int(float(cmd.get("seconds", 2)) * 1000), 8000))
        t0 = time.time()
        adb("shell", "input", "keyevent", "--duration", str(ms), str(KEYS[k]), timeout=30)
        return f"held {k} {ms}ms (took {time.time() - t0:.1f}s)", files
    if a == "text":
        t = str(cmd.get("text", ""))[:120]
        if not re.fullmatch(r"[\w .,:/@\-+]*", t):
            raise ValueError("نص غير مسموح")
        adb("shell", "input", "text", t.replace(" ", "%s"))
        return "ok", files
    if a in ("launch", "stop", "clear"):
        p = cmd.get("package", "")
        if not PKG_OK.match(p):
            raise ValueError("تطبيق غير مسموح")
        if a == "launch":
            out = adb("shell", "monkey", "-p", p, "-c", "android.intent.category.LEANBACK_LAUNCHER", "1")
            if "No activities" in out:
                out = adb("shell", "monkey", "-p", p, "-c", "android.intent.category.LAUNCHER", "1")
        elif a == "stop":
            out = adb("shell", "am", "force-stop", p)
        else:
            if not cmd.get("confirm"):
                raise ValueError("clear يحتاج confirm=true (يمسح بيانات التطبيق)")
            out = adb("shell", "pm", "clear", p)
        time.sleep(2)
        files["screen.png"] = adb("exec-out", "screencap", "-p", binary=True)
        return out, files
    if a == "install":
        url = cmd.get("url", "")
        if not URL_OK.match(url):
            raise ValueError("رابط غير مسموح (فقط إصدارات مستودعات التحديث)")
        with tempfile.NamedTemporaryFile(suffix=".apk", delete=False) as f:
            f.write(urllib.request.urlopen(url, timeout=120).read())
            apk = f.name
        out = adb("install", "-r", apk, timeout=180)
        os.unlink(apk)
        return out, files
    if a == "logcat":
        lines = min(int(cmd.get("lines", 400)), 3000)
        args = ["logcat", "-d", "-t", str(lines)]
        if cmd.get("errors_only"):
            args += ["*:E"]
        out = adb(*args, timeout=60)
        p = cmd.get("package")
        if p and PKG_OK.match(p):
            pid = adb("shell", "pidof", p).strip()
            if pid:
                out = "\n".join(l for l in out.splitlines() if f" {pid} " in l or "AndroidRuntime" in l or "FATAL" in l)
        files["logcat.txt"] = out.encode()
        return f"{len(out.splitlines())} lines", files
    if a == "ui":
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", timeout=60)
        xml = adb("shell", "cat", "/sdcard/ui.xml", timeout=30)
        files["ui.xml"] = xml.encode()
        return f"{xml.count('<node')} nodes", files
    if a == "logcat_clear":
        return adb("logcat", "-c"), files
    if a == "info":
        info = {
            "model": adb("shell", "getprop", "ro.product.model").strip(),
            "android": adb("shell", "getprop", "ro.build.version.release").strip(),
            "focus": adb("shell", "dumpsys", "window").split("mCurrentFocus=")[-1].splitlines()[0] if "mCurrentFocus=" in adb("shell", "dumpsys", "window") else "",
        }
        for p in ("com.libanon.pro", "com.nms.player"):
            d = adb("shell", "dumpsys", "package", p)
            m = re.search(r"versionName=(\S+)", d)
            info[p] = m.group(1) if m else "غير مثبّت"
        return json.dumps(info, ensure_ascii=False, indent=1), files
    raise ValueError(f"أمر غير معروف: {a}")

def loop_once():
    items = gh("GET", "cmd") or []
    for it in sorted((i for i in items if i["name"].endswith(".json")), key=lambda i: i["name"]):
        cid = it["name"][:-5]
        raw = gh("GET", f"cmd/{it['name']}")
        cmd = {}
        try:
            cmd = json.loads(base64.b64decode(raw["content"]).decode())
            text, files = run(cmd)
            res = {"ok": True, "result": text[-20000:] if isinstance(text, str) else str(text)}
        except Exception as e:
            res, files = {"ok": False, "error": str(e)}, {}
        res["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        for name, data in files.items():
            put(f"out/{cid}/{name}", data, f"out {cid} {name}")
        put(f"out/{cid}/result.json", json.dumps(res, ensure_ascii=False, indent=1).encode(), f"result {cid}")
        gh("DELETE", f"cmd/{it['name']}", {"message": f"done {cid}", "sha": raw["sha"]})
        print(time.strftime("%H:%M:%S"), cid, cmd.get("action", "?"), "ok" if res["ok"] else res["error"], flush=True)

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        ensure_connected()
        print("✅ متصل بالجهاز:", adb("shell", "getprop", "ro.product.model").strip())
        print("✅ GitHub:", "OK" if gh("GET", "") is not None else "المستودع فارغ أو غير موجود")
        return
    while True:
        try:
            loop_once()
        except Exception as e:
            print(time.strftime("%H:%M:%S"), "error:", e, flush=True)
            time.sleep(20)
        time.sleep(5)

if __name__ == "__main__":
    main()
