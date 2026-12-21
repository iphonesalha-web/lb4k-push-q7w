#!/usr/bin/env python3
"""يبني ملف EPG صغير (XMLTV) لتطبيق LIBANON 4K Pro من عدة مصادر مجانية.
- يجرّب كل مصدر؛ الفاشل يُتجاهل ويُكتب في السجل.
- يحتفظ فقط بالبرامج من قبل 3 ساعات حتى بعد 36 ساعة (الملف يبقى صغيراً).
- يكتب كل عناصر <channel> أولاً ثم <programme> (ترتيب XMLTV الذي يعتمد عليه التطبيق)."""
import gzip, io, os, sys, time, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

SOURCES = [
    # يُولَّد في نفس الـ workflow بأداة iptv-org/epg من elCinema (فيه القنوات اللبنانية)
    "file:lebanon.xml",
    # free-epg.de (مجاني بلا تسجيل)
    "https://www.free-epg.de/api/epg/lb.xml.gz",
    "file:elcinema.xml",
    # ألماني
    "https://epgshare01.online/epgshare01/epg_ripper_DE1.xml.gz",
    "https://www.free-epg.de/api/epg/de.xml.gz",
    # عربي
    "https://raw.githubusercontent.com/GhalebAldoboni/EPG-Guide/master/ArabicEPG.xml",
    "https://epgshare01.online/epgshare01/epg_ripper_AE1.xml.gz",
    "https://www.free-epg.de/api/epg/sa.xml.gz",
    "https://www.free-epg.de/api/epg/ae.xml.gz",
    "https://www.free-epg.de/api/epg/qa.xml.gz",
    "https://www.free-epg.de/api/epg/eg.xml.gz",
    "https://www.free-epg.de/api/epg/ma.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_SA1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_EG1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_QA1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_LB1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_BEIN1.xml.gz",
]
now = datetime.now(timezone.utc)
lo, hi = now - timedelta(hours=3), now + timedelta(hours=36)

def ptime(s):
    s = (s or "").strip()
    try:
        dt = datetime.strptime(s[:14], "%Y%m%d%H%M%S")
        tz = s[14:].strip()
        off = 0
        if len(tz) >= 5 and tz[0] in "+-":
            off = (1 if tz[0] == "+" else -1) * (int(tz[1:3]) * 60 + int(tz[3:5]))
        return dt.replace(tzinfo=timezone.utc) - timedelta(minutes=off)
    except Exception:
        return None

# أسماء إضافية حتى تطابق أسماء القنوات في لوحات IPTV
EXTRA_NAMES = {
    "MTV.lb@SD": ["MTV Lebanon", "MTV Liban", "MTV LB"],
    "AlJadeed.lb@SD": ["Al Jadeed", "Aljadeed", "Al Jadeed Lebanon", "New TV"],
    "LBCInternational.lb@SD": ["LBCI", "LBC International", "LBCI Lebanon", "LBC Lebanon"],
    "AlManar.lb@SD": ["Al Manar", "Almanar"],
    "LanaTV.lb@SD": ["Lana TV", "LTV Lebanon"],
    "OTV.lb@SD": ["OTV Lebanon", "OTV LB", "Orange TV"],
    "NBN.lb@SD": ["NBN Lebanon", "NBN LB"],
}

import re
JUNK = ["HEVC", "FHD", "UHD", "4K", "HD", "SD", "RAW", "H265", "H264"]
def norm(raw):
    s = (raw or "").upper()
    s = re.sub(r"^[A-Z]{2,4}[:|]\s*", "", s)
    s = re.sub(r"^[A-Z]{2}\s*-\s*", "", s)
    s = re.sub(r"\[[^\]]*\]", "", s)
    for j in JUNK: s = s.replace(j, "")
    return re.sub(r"[^A-Z0-9]", "", s)

claimed = set()   # أسماء قنوات لها دليل من مصدر سابق — لا نكرّرها
channels, progs, seen = {}, [], set()
for url in SOURCES:
    try:
        if url.startswith("file:"):
            if not os.path.exists(url[5:]):
                print(f"SKIP {url} (not generated)"); continue
            raw = open(url[5:], "rb").read()
        else:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            raw = urllib.request.urlopen(req, timeout=120).read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        n_ch = n_pr = 0
        latest = None
        keep, got = set(), set()
        for ev, el in ET.iterparse(io.BytesIO(raw), events=("end",)):
            if el.tag == "channel":
                cid = el.get("id")
                names = {norm(d.text) for d in el.findall("display-name")} - {""}
                if cid and cid not in channels and names and not (names & claimed):
                    channels[cid] = el; keep.add(cid); n_ch += 1
                else:
                    el.clear()
            elif el.tag == "programme":
                st, sp = ptime(el.get("start")), ptime(el.get("stop"))
                if st and (latest is None or st > latest): latest = st
                key = (el.get("channel"), el.get("start"))
                if el.get("channel") in keep and st and sp and sp > lo and st < hi and key not in seen:
                    seen.add(key)
                    t = el.find("title")
                    p = ET.Element("programme", start=el.get("start"), stop=el.get("stop"), channel=el.get("channel"))
                    if t is not None:
                        ET.SubElement(p, "title", t.attrib).text = t.text
                    dsc = el.find("desc")
                    if dsc is not None and dsc.text and dsc.text.strip():
                        d = " ".join(dsc.text.split())
                        ET.SubElement(p, "desc").text = d if len(d) <= 240 else d[:237].rsplit(" ", 1)[0] + "…"
                    progs.append(p); n_pr += 1; got.add(el.get("channel"))
                el.clear()
        newly = {cid for cid in keep if cid in got}
        for cid in newly:
            for d in channels[cid].findall("display-name"):
                if norm(d.text): claimed.add(norm(d.text))
        print(f"OK   {url}  channels={n_ch} programmes_kept={n_pr} latest={latest}")
    except Exception as e:
        print(f"FAIL {url}  {e}")

used = {p.get("channel") for p in progs}
root = ET.Element("tv", {"generator-info-name": "LIBANON EPG builder"})
for cid, el in channels.items():
    if cid in used:
        c = ET.SubElement(root, "channel", id=cid)
        for d in el.findall("display-name"):
            ET.SubElement(c, "display-name", d.attrib).text = d.text
        for d in el.findall("display-name"):
            # free-epg يكتب "LB - MTV 00s"؛ نضيف الاسم بدون البادئة حتى يطابق التطبيق
            m = re.match(r"^\s*[A-Za-z]{2}\s*-\s*(.+)$", d.text or "")
            if m:
                ET.SubElement(c, "display-name", {"lang": "en"}).text = m.group(1)
        for n in EXTRA_NAMES.get(cid, []):
            ET.SubElement(c, "display-name", {"lang": "en"}).text = n
progs.sort(key=lambda p: (p.get("channel"), p.get("start")))
root.extend(progs)
out = sys.argv[1] if len(sys.argv) > 1 else "guide.xml"
ET.ElementTree(root).write(out, encoding="UTF-8", xml_declaration=True)
print(f"WROTE {out}: channels={len(used)} programmes={len(progs)}")
if not progs:
    sys.exit(1)
