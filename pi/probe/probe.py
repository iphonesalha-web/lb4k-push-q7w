import json, os, re
from playwright.sync_api import sync_playwright
Q = os.environ.get("PQ", "7841137")
SITES = {
 "ovoko": "https://ovoko.de/",
 "autoparts24": "https://www.autoparts24.eu/",
 "autoteile-markt": "https://www.autoteile-markt.de/",
 "daparto": "https://www.daparto.de/",
}
OUT = "pi/probe/out"; os.makedirs(OUT, exist_ok=True)
JS = """() => {
  const res = []; const seen = new Set();
  document.querySelectorAll('*').forEach(el => {
    if (el.children.length > 6) return;
    const t = (el.innerText||'').trim();
    if (!t || t.length > 300 || !/\\d[\\d.,]*\\s*(€|EUR)/.test(t)) return;
    let a = el.closest('a'); if (!a) { let p = el.parentElement; for (let i=0;i<6&&p&&!a;i++){ a = p.querySelector('a[href]'); p = p.parentElement; } }
    const key = t.slice(0,80)+(a?a.href:''); if (seen.has(key)) return; seen.add(key);
    res.push({text: t.replace(/\\s+/g,' ').slice(0,200), href: a?a.href:null, cls: el.className && String(el.className).slice(0,80), tag: el.tagName});
  });
  return res.slice(0,40);
}"""
with sync_playwright() as p:
    b = p.chromium.launch()
    for name, url in SITES.items():
        info = {"site": name}
        try:
            ctx = b.new_context(locale="de-DE", viewport={"width":1280,"height":900})
            pg = ctx.new_page(); pg.goto(url, timeout=45000, wait_until="domcontentloaded"); pg.wait_for_timeout(3000)
            for txt in ("Alle akzeptieren","Akzeptieren","Zustimmen","Alles akzeptieren","Accept all"):
                try:
                    pg.get_by_role("button", name=re.compile(txt, re.I)).first.click(timeout=1500); break
                except Exception: pass
            info["home_title"] = pg.title()
            box = None
            for sel in ('input[type=search]','input[name*=search i]','input[name=q]','input[placeholder*=such i]','input[type=text]'):
                loc = pg.locator(sel).first
                try:
                    if loc.is_visible(timeout=1500): box = loc; info["input"] = sel; break
                except Exception: pass
            if box:
                box.fill(Q); box.press("Enter"); pg.wait_for_timeout(6000)
            info["url"] = pg.url; info["title"] = pg.title()
            info["cards"] = pg.evaluate(JS)
            open(f"{OUT}/{name}.html","w",encoding="utf8").write(pg.content()[:400000])
            pg.screenshot(path=f"{OUT}/{name}.png")
        except Exception as ex:
            info["error"] = repr(ex)[:300]
        json.dump(info, open(f"{OUT}/{name}.json","w"), ensure_ascii=False, indent=1)
    b.close()
