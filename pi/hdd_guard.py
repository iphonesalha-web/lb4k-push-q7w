#!/usr/bin/env python3
"""حارس الهارد ديسك (/mnt/hdd) — يعمل كخدمة root على الـ Pi.

كل 20 ثانية:
- الهارد مركّب ويقرأ ⇒ كل شيء طبيعي (وإن كان Immich أوقفناه نحن، نشغّله).
- الهارد غير مركّب لكن موصول ⇒ نركّبه تلقائياً ثم نشغّل Immich.
- الهارد مفصول ⇒ نوقف Immich (حتى لا يحفظ الصور على قرص النظام) + رسالة 🔴.
- عند الرجوع ⇒ رسالة 🟢 مع مدة الانقطاع.
يستعمل نفس بوت مراقب الـ Pi (~/.iptv-monitor/config.json).
"""
import glob, json, os, subprocess, sys, time, urllib.parse, urllib.request

MNT = "/mnt/hdd"
STATE = "/var/lib/hdd-guard/state.json"
CONTAINERS = ["immich_server", "immich_machine_learning"]
EVERY = 20


def conf():
    for p in glob.glob("/home/*/.iptv-monitor/config.json") + ["/root/.iptv-monitor/config.json"]:
        try:
            c = json.load(open(p))
            if c.get("bot") and c.get("chat"):
                return c
        except (OSError, ValueError):
            pass
    return None


def send(text):
    c = conf()
    if not c:
        print("no bot config", flush=True)
        return
    try:
        data = urllib.parse.urlencode({"chat_id": c["chat"], "text": text}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{c['bot']}/sendMessage", data=data, timeout=20)
    except Exception as e:
        print("telegram failed:", e, flush=True)


def sh(*cmd, timeout=60):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return 1, str(e)


def load():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {}


def save(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(st, open(STATE + ".tmp", "w"))
    os.replace(STATE + ".tmp", STATE)


def fstab_source():
    """مصدر /mnt/hdd في fstab (UUID=… أو /dev/…)، إن وُجد."""
    try:
        for line in open("/etc/fstab"):
            f = line.split()
            if len(f) >= 2 and not f[0].startswith("#") and f[1] == MNT:
                return f[0]
    except OSError:
        pass
    return None


def healthy():
    """مركّب ويُقرأ فعلاً (ليس تركيباً معلّقاً بعد فصل الكابل)."""
    if not os.path.ismount(MNT):
        return False
    rc, _ = sh("timeout", "10", "ls", MNT, timeout=15)
    return rc == 0


def device_present(src):
    if src and src.startswith("UUID="):
        return os.path.exists("/dev/disk/by-uuid/" + src[5:])
    if src and src.startswith("/dev/"):
        return os.path.exists(src)
    return False


def try_mount(src):
    if os.path.ismount(MNT):          # تركيب معلّق: نفكّه أولاً
        sh("umount", "-l", MNT)
    rc, out = sh("mount", MNT, timeout=120)
    if rc != 0 and src:
        rc, out = sh("mount", src, MNT, timeout=120)
    return rc == 0 and healthy(), out


def containers(action):
    for c in CONTAINERS:
        sh("docker", action, c, timeout=120)


def dur(s):
    s = int(s)
    return f"{s // 3600} س {s % 3600 // 60} د" if s >= 3600 else f"{s // 60} د {s % 60} ث"


def tick(st):
    src = fstab_source() or st.get("src")
    if healthy():
        if src:
            st["src"] = src
        if st.get("down_since"):
            send(f"🟢 الهارد ديسك رجع ويعمل (انقطع {dur(time.time() - st['down_since'])})"
                 + ("\n▶️ أُعيد تشغيل Immich" if st.get("stopped_immich") else ""))
        if st.get("stopped_immich"):
            containers("start")
        st.pop("down_since", None); st.pop("stopped_immich", None); st.pop("alerted", None)
        return

    # غير سليم
    if not st.get("down_since"):
        st["down_since"] = time.time()
    if not st.get("stopped_immich"):
        containers("stop")
        st["stopped_immich"] = True

    if device_present(src):
        ok, out = try_mount(src)
        if ok:
            return tick(st)   # يرسل 🟢 ويشغّل Immich
        if not st.get("alerted"):
            send("🔴 الهارد ديسك موصول لكن فشل تركيبه تلقائياً على /mnt/hdd\n"
                 "⏸ أوقفت Immich حتى لا تُحفظ الصور على قرص النظام\n" + out[-300:])
            st["alerted"] = True
    elif not st.get("alerted") and time.time() - st["down_since"] > 30:
        send("🔴 الهارد ديسك انفصل عن الـ Pi!\n"
             "⏸ أوقفت Immich حتى لا تُحفظ الصور على قرص النظام\n"
             "🔌 تأكد من كابل USB ومحوّل الكهرباء — سأركّبه وحدي عند رجوعه.")
        st["alerted"] = True


def main():
    if os.geteuid() != 0:
        sys.exit("يجب تشغيله كـ root")
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        print("fstab:", fstab_source(), "| healthy:", healthy(), "| bot:", bool(conf()))
        send("🧪 حارس الهارد ديسك يعمل ✅")
        return
    while True:
        st = load()
        try:
            tick(st)
        except Exception as e:
            print("error:", e, flush=True)
        save(st)
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
