# -*- coding: utf-8 -*-
"""
نرم‌افزار تجمیع‌کنندهٔ اخبار اقتصادی، تجاری و سرمایه‌گذاری عراق
=============================================================
با هر بار اجرا، خودکار به اینترنت متصل می‌شود، اخبار را از منابع خبری
و (در صورت پیکربندی) شبکه‌های اجتماعی جمع‌آوری می‌کند و خروجی را در
فایل news.html به زبان فارسی می‌سازد. اخبار جدید همیشه در بالای صفحه
نمایش داده می‌شوند.

فقط از کتابخانهٔ استاندارد پایتون استفاده می‌کند؛ نیازی به نصب هیچ بسته‌ای نیست.
"""

import hashlib
import html as html_lib
import json
import os
import re
import ssl
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
ARCHIVE_PATH = os.path.join(DATA_DIR, "archive.json")
OUTPUT_PATH = os.path.join(BASE_DIR, "news.html")

MAX_ARCHIVE_ITEMS = 3000
FETCH_TIMEOUT = 25
MAX_SUMMARY_LEN = 320
ITEMS_PER_FEED = 60

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
    "Accept-Language": "fa,en;q=0.8,ar;q=0.6",
}

# --------------------------------------------------------------------------
# پیکربندی منابع
# --------------------------------------------------------------------------

BING_QUERIES = [
    "اقتصاد عراق",
    "سرمایه گذاری عراق",
    "تجارت عراق",
    "نفت عراق",
    "دینار عراق",
    "بورس عراق",
    "بازار عراق",
    "قرارداد عراق چین",
]

GOOGLE_QUERIES = [
    "اقتصاد عراق",
    "سرمایه گذاری عراق",
    "تجارت عراق",
    "نفت عراق",
    "دینار عراق",
]

# فیدهای مستقیم. requires_keyword=True یعنی فقط خبرهایی که به عراق مربوط‌اند نگه داشته شوند.
DIRECT_FEEDS = [
    {"url": "https://feeds.bbci.co.uk/persian/rss.xml", "name": "بی‌بی‌سی فارسی", "lang": "fa"},
    {"url": "https://rss.dw.com/xml/rss-per-all", "name": "دویچه‌وله فارسی", "lang": "fa"},
    {"url": "https://www.radiofarda.com/rss/", "name": "رادیو فردا", "lang": "fa"},
    {"url": "https://parsi.euronews.com/rss", "name": "یورونیوز فارسی", "lang": "fa"},
    {"url": "https://www.isna.ir/rss", "name": "ایسنا", "lang": "fa"},
    {"url": "https://irna.ir/rss", "name": "ایرنا", "lang": "fa"},
    {"url": "https://www.mehrnews.com/rss", "name": "خبرگزاری مهر", "lang": "fa"},
    {"url": "https://www.farsnews.ir/rss", "name": "خبرگزاری فارس", "lang": "fa"},
    {"url": "https://www.yjc.ir/rss", "name": "باشگاه خبرنگاران جوان", "lang": "fa"},
    {"url": "https://www.khabaronline.ir/rss", "name": "خبر آنلاین", "lang": "fa"},
    {"url": "https://www.ilna.news/rss", "name": "ایلنا", "lang": "fa"},
    {"url": "https://www.mizan.news/rss", "name": "میزان", "lang": "fa"},
    {"url": "https://www.tasnimnews.com/fa/rss", "name": "تسنیم", "lang": "fa"},
    {"url": "https://www.alsumaria.tv/rss/news", "name": "السومریه", "lang": "ar"},
]

# شبکه‌های اجتماعی (اختیاری). برای فعال‌سازی، enabled را True کنید.
# خروجی RSS باید به‌صورت Nitter یا RSSHub باشد.
SOCIAL_FEEDS = [
    {"url": "https://nitter.net/CBI_iq/rss", "name": "بانک مرکزی عراق (X)", "lang": "ar", "enabled": False},
    {"url": "https://nitter.net/IraqiPMO/rss", "name": "دفتر نخست‌وزیری عراق (X)", "lang": "ar", "enabled": False},
    {"url": "https://rsshub.app/telegram/channel/iraqeconomy", "name": "کانال تلگرام اقتصاد عراق", "lang": "fa", "enabled": False},
]

IRAQ_KEYWORDS = [
    "عراق", "بغداد", "اربیل", "هولیر", "کرکوک", "بصره", "نجف", "کربلا",
    "سلیمانیه", "اقلیم کردستان", "کوردستان", "دینار عراق", "سامرا", "موصل",
    "العراق", "بغداد", "كركوك", "البصرة", "النجف", "السومالية",
    "Iraq", "Baghdad", "Kurdistan", "Erbil", "Basra", "Mosul",
]

CATEGORY_RULES = [
    ("نفت و انرژی", ["نفت", "گاز", "اوپک", "انرژی", "پالایشگاه", "برق", "پتروشیمی", "نفط", "النفط", "الطاقة"]),
    ("ارز و بانک", ["دینار", "ارز", "بانک", "بورس", "تورم", "دلار", "صرافی", "مصرف", "الصرافة", "الدولار"]),
    ("سرمایه‌گذاری", ["سرمایه گذاری", "سرمایه‌گذاری", "استثمار", "الاستثمار", "مناقصه", "پروژه", "قرارداد", "طرح توسعه", "مشارکت"]),
    ("تجارت", ["تجارت", "تجاری", "صادرات", "واردات", "گمرک", "مرز", "بازارچه", "تجارة", "التجارة", "الصادرات", "الواردات"]),
]

# --------------------------------------------------------------------------
# دریافت و پردازش فیدها
# --------------------------------------------------------------------------


def fetch_url(url):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers=HTTP_HEADERS)
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT, context=ctx) as resp:
        return resp.read()


def local_name(tag):
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def strip_html(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def extract_real_link(link):
    """لینک‌های ریدایرکت بینگ را به آدرس اصلی خبر تبدیل می‌کند."""
    if not link:
        return link
    try:
        parsed = urllib.parse.urlsplit(link)
        if "bing.com" in parsed.netloc:
            qs = urllib.parse.parse_qs(parsed.query)
            if "url" in qs:
                return urllib.parse.unquote(qs["url"][0])
    except Exception:
        pass
    return link


def parse_date(value):
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(value, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            continue
    return None


def parse_feed(xml_bytes, feed_name, lang):
    """RSS 2.0 و Atom را پردازش می‌کند و فهرست خبر خام برمی‌گرداند."""
    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        return []

    items = []
    containers = []
    for el in root.iter():
        if local_name(el.tag) in ("item", "entry"):
            containers.append(el)
        if len(containers) >= ITEMS_PER_FEED:
            break

    for el in containers:
        title, link, summary, image, date_str, source = "", "", "", "", "", feed_name
        for child in el.iter():
            tag = local_name(child.tag)
            if tag == "title" and not title:
                title = strip_html(child.text or "")
            elif tag == "link" and not link:
                if child.get("href"):
                    if child.get("rel") in (None, "alternate"):
                        link = child.get("href")
                elif child.text and child.text.strip():
                    link = child.text.strip()
            elif tag in ("description", "summary", "encoded") and not summary:
                summary = strip_html(child.text or "")
            elif tag in ("pubdate", "published", "updated", "date") and not date_str:
                date_str = child.text or ""
            elif tag in ("thumbnail", "image") and not image:
                image = child.get("url") or ""
            elif tag == "content" and child.get("url") and not image:
                image = child.get("url")
            elif tag == "source" and not source and child.text:
                source = strip_html(child.text)
            elif tag == "enclosure" and not image and (child.get("type") or "").startswith("image"):
                image = child.get("url") or ""
        if not image:
            for child in el.iter():
                if local_name(child.tag) == "image":
                    image = child.get("url") or ""
                    break
        if title and link:
            items.append(
                {
                    "title": title,
                    "link": extract_real_link(link),
                    "summary": summary[:MAX_SUMMARY_LEN],
                    "image": image,
                    "date": parse_date(date_str),
                    "source": source,
                    "lang": lang,
                }
            )
    return items


def bing_feed_url(query):
    return "https://www.bing.com/news/search?q={}&format=RSS&setmkt=fa-IR".format(
        urllib.parse.quote_plus(query)
    )


def google_feed_url(query):
    return "https://news.google.com/rss/search?q={}&hl=fa&gl=IQ&ceid=IQ:fa".format(
        urllib.parse.quote_plus(query)
    )


def collect_source_tasks():
    tasks = []
    for q in BING_QUERIES:
        tasks.append({"url": bing_feed_url(q), "name": "بینگ‌نیوز: " + q, "lang": "fa", "prefiltered": True})
    for q in GOOGLE_QUERIES:
        tasks.append({"url": google_feed_url(q), "name": "گوگل‌نیوز: " + q, "lang": "fa", "prefiltered": True})
    for f in DIRECT_FEEDS:
        tasks.append(f)
    for f in SOCIAL_FEEDS:
        if f.get("enabled"):
            tasks.append(f)
    return tasks


def is_iraq_related(item):
    text = (item["title"] + " " + item["summary"]).lower()
    return any(k.lower() in text for k in IRAQ_KEYWORDS)


def classify(text):
    for cat, words in CATEGORY_RULES:
        if any(w in text for w in words):
            return cat
    return "اقتصاد عمومی"


# --------------------------------------------------------------------------
# آرشیو
# --------------------------------------------------------------------------


def load_archive():
    if os.path.exists(ARCHIVE_PATH):
        try:
            with open(ARCHIVE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"items": {}}


def save_archive(archive):
    items = archive["items"]
    if len(items) > MAX_ARCHIVE_ITEMS:
        ordered = sorted(items.values(), key=lambda x: x.get("first_seen", ""), reverse=True)
        keep = {it["id"]: it for it in ordered[:MAX_ARCHIVE_ITEMS]}
        archive["items"] = keep
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = ARCHIVE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(archive, f, ensure_ascii=False)
    os.replace(tmp, ARCHIVE_PATH)


def item_id(link, title):
    raw = (link or title).strip().lower()
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# تاریخ و اعداد فارسی
# --------------------------------------------------------------------------

FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
JALALI_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
                 "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


def to_fa(text):
    return str(text).translate(FA_DIGITS)


def gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def format_jalali(dt):
    jy, jm, jd = gregorian_to_jalali(dt.year, dt.month, dt.day)
    return "{} {} {} - {:02d}:{:02d}".format(jd, JALALI_MONTHS[jm - 1], jy, dt.hour, dt.minute)


def relative_time(dt, now):
    diff = (now - dt).total_seconds()
    if diff < 0:
        diff = 0
    if diff < 90:
        return "لحظه‌ای پیش"
    if diff < 3600:
        return to_fa(int(diff // 60)) + " دقیقه پیش"
    if diff < 86400:
        return to_fa(int(diff // 3600)) + " ساعت پیش"
    if diff < 7 * 86400:
        return to_fa(int(diff // 86400)) + " روز پیش"
    return format_jalali(dt)


# --------------------------------------------------------------------------
# جمع‌آوری و ساخت خروجی
# --------------------------------------------------------------------------


def fetch_one(task):
    try:
        data = fetch_url(task["url"])
        items = parse_feed(data, task["name"], task.get("lang", "fa"))
        return task["name"], items, None
    except Exception as exc:
        return task["name"], [], str(exc)


def collect_news():
    tasks = collect_source_tasks()
    all_items = []
    failed = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(fetch_one, t): t for t in tasks}
        for fut in as_completed(futures):
            task = futures[fut]
            name, items, error = fut.result()
            if error:
                failed.append(name)
                continue
            if task.get("prefiltered"):
                all_items.extend(items)
            else:
                all_items.extend(it for it in items if is_iraq_related(it))
    return all_items, failed


def normalize_for_dedup(title):
    return re.sub(r"[\s\u200c\u064b-\u0652]+", " ", title or "").strip().lower()


def merge_into_archive(archive, fetched):
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%d%H%M%S")
    seen_links = {}
    fresh_ids = []
    new_count = 0

    for it in fetched:
        if not it["link"] or it["link"].startswith("javascript"):
            continue
        text = it["title"] + " " + it["summary"]
        key = it["link"]
        norm_title = normalize_for_dedup(it["title"])
        dedup_key = "t:" + norm_title[:120]
        if key in seen_links or dedup_key in seen_links:
            continue
        seen_links[key] = True
        seen_links[dedup_key] = True

        iid = item_id(it["link"], it["title"])
        if iid in archive["items"]:
            continue

        dt = it["date"] or now
        archive["items"][iid] = {
            "id": iid,
            "title": it["title"],
            "link": it["link"],
            "summary": it["summary"],
            "image": it["image"],
            "source": it["source"],
            "category": classify(text),
            "lang": it["lang"],
            "published": dt.astimezone(timezone.utc).isoformat(),
            "first_seen": now.isoformat(),
            "run": run_id,
        }
        fresh_ids.append(iid)
        new_count += 1

    archive.setdefault("meta", {})
    archive["meta"]["last_run"] = now.isoformat()
    archive["meta"]["last_run_id"] = run_id
    archive["meta"]["last_run_new"] = new_count
    return fresh_ids, new_count


def esc(s):
    return html_lib.escape(s or "", quote=True)


def render_item_card(item, now, is_new):
    dt = None
    try:
        dt = datetime.fromisoformat(item["published"])
    except Exception:
        dt = now
    img = item.get("image") or ""
    image_html = ""
    if img:
        image_html = '<div class="thumb"><img src="{}" alt="" loading="lazy" onerror="this.parentNode.style.display=\'none\'"></div>'.format(
            esc(img)
        )
    new_badge = '<span class="badge-new">جدید</span>' if is_new else ""
    summary = item.get("summary") or ""
    summary_html = '<p class="summary">{}</p>'.format(esc(summary)) if summary else ""
    return (
        '<article class="card" data-cat="{cat}" data-new="{isnew}">'
        "{image}"
        '<div class="card-body">'
        '<div class="meta-line"><span class="source">{source}</span>'
        '<span class="cat">{cat}</span>{badge}'
        '<span class="time">{time}</span></div>'
        '<h2><a href="{link}" target="_blank" rel="noopener">{title}</a></h2>'
        "{summary}"
        "</div></article>"
    ).format(
        cat=esc(item["category"]),
        isnew="1" if is_new else "0",
        image=image_html,
        source=esc(item["source"]),
        badge=new_badge,
        time=esc(relative_time(dt, now)),
        link=esc(item["link"]),
        title=esc(item["title"]),
        summary=summary_html,
    )


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>اخبار اقتصادی عراق</title>
<style>
:root{
  --bg:#0f1420; --panel:#171e2e; --panel2:#1d2740; --text:#e8edf7;
  --muted:#93a0b8; --accent:#22c55e; --accent2:#38bdf8; --border:#28324a;
  --new:#f59e0b;
}
*{box-sizing:border-box; margin:0; padding:0}
body{background:var(--bg); color:var(--text); font-family:"Vazirmatn","Tahoma","Segoe UI",sans-serif; line-height:1.8}
.wrap{max-width:980px; margin:0 auto; padding:24px 16px 60px}
header.hero{background:linear-gradient(135deg,#14532d,#0f1420 70%); border:1px solid var(--border); border-radius:18px; padding:28px 24px; margin-bottom:20px}
.hero h1{font-size:1.7rem; margin-bottom:6px}
.hero .sub{color:var(--muted); font-size:.95rem}
.stats{display:flex; flex-wrap:wrap; gap:10px; margin-top:16px}
.stat{background:rgba(255,255,255,.06); border:1px solid var(--border); border-radius:12px; padding:8px 14px; font-size:.9rem}
.stat b{color:var(--accent2)}
.warn{background:#7c2d12; border:1px solid #ea580c; border-radius:12px; padding:12px 16px; margin-bottom:16px; font-size:.95rem}
.toolbar{display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin:18px 0; position:sticky; top:0; background:var(--bg); padding:10px 0; z-index:5}
.chip{background:var(--panel); border:1px solid var(--border); color:var(--text); border-radius:999px; padding:6px 16px; cursor:pointer; font-size:.9rem; font-family:inherit}
.chip.active{background:var(--accent); border-color:var(--accent); color:#04220f; font-weight:700}
.search{flex:1; min-width:200px; background:var(--panel); border:1px solid var(--border); border-radius:12px; color:var(--text); padding:9px 14px; font-family:inherit; font-size:.95rem}
.section-title{display:flex; align-items:center; gap:10px; margin:26px 0 14px; font-size:1.15rem}
.section-title .dot{width:10px; height:10px; border-radius:50%; background:var(--new); box-shadow:0 0 10px var(--new)}
.section-title.archive .dot{background:var(--accent2); box-shadow:0 0 10px var(--accent2)}
.cards{display:grid; gap:14px}
.card{display:flex; gap:14px; background:var(--panel); border:1px solid var(--border); border-radius:14px; padding:14px; transition:border-color .15s}
.card:hover{border-color:var(--accent2)}
.card.is-new{border-right:4px solid var(--new)}
.thumb{flex:0 0 130px}
.thumb img{width:130px; height:88px; object-fit:cover; border-radius:10px}
.card-body{flex:1; min-width:0}
.meta-line{display:flex; flex-wrap:wrap; gap:8px 14px; font-size:.8rem; color:var(--muted); margin-bottom:6px; align-items:center}
.source{color:var(--accent2); font-weight:600}
.cat{background:var(--panel2); border-radius:6px; padding:1px 8px}
.badge-new{background:var(--new); color:#3b2200; border-radius:6px; padding:1px 8px; font-weight:700}
.card h2{font-size:1.02rem; font-weight:600}
.card h2 a{color:var(--text); text-decoration:none}
.card h2 a:hover{color:var(--accent2)}
.summary{color:var(--muted); font-size:.88rem; margin-top:6px}
footer{margin-top:40px; color:var(--muted); font-size:.82rem; text-align:center; border-top:1px solid var(--border); padding-top:16px}
@media (max-width:560px){ .thumb{display:none} .hero h1{font-size:1.35rem} }
</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <h1>📊 مرکز اخبار اقتصادی، تجاری و سرمایه‌گذاری عراق</h1>
    <div class="sub">جمع‌آوری خودکار از رسانه‌های خبری فارسی، عربی و منابع چندرسانه‌ای — آخرین بروزرسانی: <b>__LAST_UPDATE__</b></div>
    <div class="stats">
      <div class="stat">📰 کل اخبار ذخیره‌شده: <b>__TOTAL__</b></div>
      <div class="stat">🆕 اخبار جدید این اجرا: <b>__NEW_COUNT__</b></div>
      <div class="stat">📡 منابع فعال: <b>__SOURCES_OK__</b> از __SOURCES_ALL__</div>
    </div>
  </header>
  __WARNING__
  <div class="toolbar">
    <button class="chip active" data-cat="all">همه</button>
    __CHIPS__
    <input class="search" id="q" type="search" placeholder="جست‌وجو در اخبار...">
  </div>
  <div id="newSection">
    <div class="section-title"><span class="dot"></span> اخبار جدید</div>
    <div class="cards" id="newCards">__NEW_CARDS__</div>
  </div>
  <div id="archiveSection">
    <div class="section-title archive"><span class="dot"></span> آرشیو اخبار (جدید به قدیم)</div>
    <div class="cards" id="archiveCards">__ARCHIVE_CARDS__</div>
  </div>
  <footer>
    این صفحه به‌صورت خودکار از فیدهای عمومی خبری گردآوری شده است؛ اعتبار محتوا بر عهدهٔ منبع اصلی هر خبر است.<br>
    برای بروزرسانی، دوباره روی آیکون اجرای نرم‌افزار کلیک کنید.
  </footer>
</div>
<script>
var chips = document.querySelectorAll('.chip');
var q = document.getElementById('q');
function applyFilter(){
  var cat = document.querySelector('.chip.active').dataset.cat;
  var term = q.value.trim();
  ['newCards','archiveCards'].forEach(function(id){
    var box = document.getElementById(id);
    if(!box) return;
    var cards = box.querySelectorAll('.card');
    cards.forEach(function(c){
      var okCat = (cat==='all' || c.dataset.cat===cat);
      var okTerm = !term || c.textContent.indexOf(term) !== -1;
      c.style.display = (okCat && okTerm) ? '' : 'none';
    });
  });
  var ns = document.getElementById('newSection');
  var as = document.getElementById('archiveSection');
  var anyNewVisible = ns && Array.from(ns.querySelectorAll('.card')).some(function(c){return c.style.display !== 'none';});
  var anyArchVisible = as && Array.from(as.querySelectorAll('.card')).some(function(c){return c.style.display !== 'none';});
  ns.style.display = anyNewVisible ? '' : 'none';
  as.style.display = anyArchVisible ? '' : 'none';
}
chips.forEach(function(ch){
  ch.addEventListener('click', function(){
    chips.forEach(function(x){x.classList.remove('active');});
    ch.classList.add('active');
    applyFilter();
  });
});
q.addEventListener('input', applyFilter);
</script>
</body>
</html>
"""


def build_html(archive, fresh_ids, failed, sources_total):
    now = datetime.now(timezone.utc)
    items = list(archive["items"].values())

    def sort_key(it):
        try:
            return datetime.fromisoformat(it["published"])
        except Exception:
            return datetime.min.replace(tzinfo=timezone.utc)

    fresh_set = set(fresh_ids)
    new_items = sorted([it for it in items if it["id"] in fresh_set], key=sort_key, reverse=True)
    old_items = sorted([it for it in items if it["id"] not in fresh_set], key=sort_key, reverse=True)

    max_display_old = 600
    old_items = old_items[:max_display_old]

    new_cards = "".join(render_item_card(it, now, True) for it in new_items)
    archive_cards = "".join(render_item_card(it, now, False) for it in old_items)

    cats = []
    for it in items:
        if it["category"] not in cats:
            cats.append(it["category"])
    chips = "".join('<button class="chip" data-cat="{}">{}</button>'.format(esc(c), esc(c)) for c in cats)

    last_update = format_jalali(now)
    warning = ""
    if failed:
        shown = "، ".join(failed[:6])
        warning = (
            '<div class="warn">⚠️ برخی منابع در این اجرا در دسترس نبودند '
            '({}{}). اخبار ذخیره‌شدهٔ قبلی همچنان نمایش داده می‌شوند.</div>'
        ).format(esc(shown), " و ..." if len(failed) > 6 else "")
    if not items:
        warning = (
            '<div class="warn">⚠️ هیچ خبری دریافت نشد. اتصال اینترنت را بررسی کنید و '
            'دوباره نرم‌افزار را اجرا کنید. (در شبکه‌هایی که گوگل فیلتر است، منابع بینگ استفاده می‌شوند)</div>'
        )

    html_out = (
        HTML_TEMPLATE
        .replace("__LAST_UPDATE__", esc(last_update))
        .replace("__TOTAL__", to_fa(len(items)))
        .replace("__NEW_COUNT__", to_fa(len(new_items)))
        .replace("__SOURCES_OK__", to_fa(sources_total - len(failed)))
        .replace("__SOURCES_ALL__", to_fa(sources_total))
        .replace("__WARNING__", warning)
        .replace("__CHIPS__", chips)
        .replace("__NEW_CARDS__", new_cards)
        .replace("__ARCHIVE_CARDS__", archive_cards)
    )
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(html_out)
    return OUTPUT_PATH


# --------------------------------------------------------------------------
# اجرا
# --------------------------------------------------------------------------


def run_selftest():
    now = datetime.now(timezone.utc)
    sample = [
        {
            "title": "عراق بورس اوراق بهادار بغداد رشد روزانه را ثبت کرد",
            "link": "https://example.com/news/1",
            "summary": "شاخص بورس بغداد در معاملات امروز با رشد همراه بود و ارزش معاملات افزایش یافت.",
            "image": "",
            "date": now - timedelta(minutes=5),
            "source": "خبر آزمایشی",
            "lang": "fa",
        },
        {
            "title": "قرارداد سرمایه گذاری مشترک برای ساخت پالایشگاه در بصره امضا شد",
            "link": "https://example.com/news/2",
            "summary": "وزارت نفت عراق از امضای قرارداد ساخت پالایشگاه جدید در بصره با شرکت‌های بین‌المللی خبر داد.",
            "image": "",
            "date": now - timedelta(hours=2),
            "source": "خبر آزمایشی",
            "lang": "fa",
        },
        {
            "title": "صادرات نفت عراق در ماه جاری افزایش یافت",
            "link": "https://example.com/news/3",
            "summary": "آمار رسمی نشان می‌دهد صادرات نفت عراق از بندر بصره نسبت به ماه گذشته بیشتر شده است.",
            "image": "",
            "date": now - timedelta(days=1),
            "source": "خبر آزمایشی",
            "lang": "fa",
        },
    ]
    archive = {"items": {}}
    fresh, new_count = merge_into_archive(archive, sample)
    path = build_html(archive, fresh, [], 3)
    print("خروجی آزمایشی ساخته شد:", path)


def main():
    if "--selftest" in sys.argv:
        run_selftest()
        return

    print("در حال اتصال به اینترنت و جمع‌آوری اخبار اقتصادی عراق ...")
    fetched, failed = collect_news()
    print("تعداد خبر دریافت‌شده از منابع: {}".format(len(fetched)))
    if failed:
        print("منابع در دسترس‌نبود: {} مورد".format(len(failed)))

    archive = load_archive()
    fresh_ids, new_count = merge_into_archive(archive, fetched)
    save_archive(archive)
    print("اخبار جدید این اجرا: {}".format(new_count))

    sources_total = len(collect_source_tasks())
    path = build_html(archive, fresh_ids, failed, sources_total)
    print("خروجی ساخته شد:", path)


if __name__ == "__main__":
    main()
