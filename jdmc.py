"""Janki Devi Memorial College: "Announcements" and "Upcoming Events" from the HOMEPAGE only.
(The site's View All pages are stale archives, so they are never opened.)

    python3 jdmc.py                          fetch, check links, write data/jdmc.json + data/jdmc_state.json if changed
    python3 jdmc.py --dry-run                same, but writes nothing and prints a report
    python3 jdmc.py --from-file page.html    use a saved homepage instead of fetching it

data/jdmc.json        what the hub reads: newest FEED_PER_PANEL items of each panel
data/jdmc_state.json  every item ever seen (first_seen_at lives here)
If anything looks wrong the old files are left untouched and the script exits 1. Standard library only."""
import argparse, hashlib, json, os, re, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urljoin, urlsplit

from colleges import SKIP, Node, _Builder, clean
from run import tag

HOME = "https://jdm.du.ac.in/"
COLLEGE = "janki-devi"
FEED_OUT, STATE_OUT = "data/jdmc.json", "data/jdmc_state.json"
UA = "CampusOS-notices/1.0 (student notices reader; +https://github.com/campusos-site/campusos-notices)"
IST = timezone(timedelta(hours=5, minutes=30))
PANELS = {"announcements": "announcements", "upcoming_events": "upcoming events"}
FEED_PER_PANEL = 20          # newest items per panel shown in the hub
MIN_ITEMS = 5                # a panel with fewer than this = layout changed
MAX_DROP = 0.5               # a panel shrinking below half of last time = broken page
TIMEOUT, TRIES, WORKERS = 20, 3, 4
CHECK_BUDGET = 12 * 60       # seconds; links not reached are checked on the next run
RECHECK_DAYS = {"ok": 14, "404": 1, "other": 1}
MAX_HASH_BYTES = 10 * 1024 * 1024
GENERIC = re.compile(r"^((click here|click|here|view|download|read more|link|pdf)?[\s.:>»-]*|https?://\S+)$", re.I)
VIEW_ALL = re.compile(r"^(view|see|read) (all|more)\b", re.I)


def norm(title):
    return clean(title).casefold()


def canonical(href):
    url = urljoin(HOME, href.strip())
    return quote(url, safe=":/?#[]@!$&'()*+,;=%-._~")      # encodes spaces and non-ASCII, keeps case


def open_url(url, method="GET", headers=None, sleep=time.sleep):
    """urlopen with retry and backoff. 4xx answers are final; 5xx, 429 and network errors are retried."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, **(headers or {})})
    for attempt in range(TRIES):
        try:
            return urllib.request.urlopen(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500 or attempt == TRIES - 1:
                raise
        except Exception:
            if attempt == TRIES - 1:
                raise
        sleep(2 * 3 ** attempt)


# ───────────────────────── reading the two panels ─────────────────────────
class LinkSafeBuilder(_Builder):
    """The college often forgets </a> before the "Click here" link. Like a browser, a new <a> closes the open one."""
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            for i in range(len(self.stack) - 1, 0, -1):
                if self.stack[i].tag == "a":
                    del self.stack[i:]
                    break
        super().handle_starttag(tag, attrs)


def parse_html(page):
    b = LinkSafeBuilder()
    b.feed(page)
    b.close()
    return b.root


def label(node):
    """Text of an element without its links, so <h3>Announcements <a>View All</a></h3> reads "announcements"."""
    def texts(n):
        for k in n.kids:
            if isinstance(k, str):
                yield k
            elif k.tag != "a" and k.tag not in SKIP:
                yield from texts(k)
    return norm(" ".join(texts(node))).strip(" :»>-")


def heading_nodes(root, wanted):
    return [n for n in root.walk() if n.tag not in ("script", "style", "title", "a") and label(n) == wanted
            and not any(isinstance(k, Node) and label(k) == wanted for k in n.kids)]        # innermost only


def usable(a):
    h = a.href()
    return bool(h) and not h.lower().startswith(("#", "javascript:", "mailto:", "tel:")) and not VIEW_ALL.match(a.text())


def panel_links(root, wanted):
    """From each element whose text is exactly the heading, climb until the box holds a real list of links.
    Stop if the box also holds the OTHER panel's heading. The candidate with the most links wins (beats menu entries)."""
    order = {id(n): i for i, n in enumerate(root.walk())}
    others = [h for w in PANELS.values() if w != wanted for h in heading_nodes(root, w)]
    best = (None, [])
    for head in heading_nodes(root, wanted):
        box = head.parent
        while box and box.tag not in ("root", "html", "body"):
            inside = {id(n) for n in box.walk()}
            if any(id(o) in inside for o in others):
                break
            links = [a for a in box.find_all("a") if usable(a) and order[id(a)] > order[id(head)]]
            if len(links) >= MIN_ITEMS:
                if len(links) > len(best[1]):
                    best = (box, links)
                break
            box = box.parent
    return best


def row_of(a, box):
    n = a.parent
    while n and n is not box:
        if n.tag in ("li", "tr", "p"):
            return n
        n = n.parent
    return None


def parse_panel(root, wanted):
    """-> (items in page order, number of 'Click here' links that had no title)"""
    box, links = panel_links(root, wanted)
    groups = []                                   # [row, [links]] : links of one li/tr/p stay together
    for a in links:
        row = row_of(a, box)
        if groups and row is not None and groups[-1][0] is row:
            groups[-1][1].append(a)
        else:
            groups.append([row, [a]])
    items, untitled = [], 0
    for row, group in groups:
        titled = [a for a in group if not GENERIC.match(a.text())]
        if not titled:
            text = ""
            if row is not None:                   # plain-text title followed by a "Click here" link
                text = clean(re.sub(r"(?i)\bclick\s*here\b|\bdownload\b", " ", row.text())).strip(" -:|.")
            if text and not GENERIC.match(text):
                items.append({"title": text, "urls": [canonical(a.href()) for a in group]})
            elif row is None and items:           # loose "Click here" after a title link
                items[-1]["urls"] += [canonical(a.href()) for a in group]
            else:
                untitled += 1
            continue
        pending = []
        start = len(items)
        for a in group:
            if not GENERIC.match(a.text()):
                items.append({"title": a.text(), "urls": pending + [canonical(a.href())]}); pending = []
            elif len(items) > start:
                items[-1]["urls"].append(canonical(a.href()))
            else:
                pending.append(canonical(a.href()))
    return items, untitled


def merge(items):
    """Same panel + same normalised title = one item; attachment URLs are combined."""
    out, merged = {}, 0
    for rank, it in enumerate(items, 1):
        key = norm(it["title"])
        if key in out:
            merged += 1
        else:
            out[key] = {"title": clean(it["title"]), "urls": [], "rank": rank}
        out[key]["urls"] = list(dict.fromkeys(out[key]["urls"] + it["urls"]))
    return list(out.values()), merged


# ───────────────────────── attachments ─────────────────────────
def check_link(url, download=False, sleep=time.sleep):
    result = {"link_status": "other", "content_type": None, "size": None, "sha256": None}
    methods = ["GET"] if download else ["HEAD", "GET"]        # some servers answer HEAD wrongly, so GET confirms
    for method in methods:
        try:
            headers = {"Range": "bytes=0-0"} if method == "GET" and not download else None
            with open_url(url, method, headers, sleep) as r:
                ctype = (r.headers.get_content_type() or "").lower()
                length = r.headers.get("Content-Range", "").rpartition("/")[2] or r.headers.get("Content-Length")
                result.update(content_type=ctype, size=int(length) if str(length or "").isdigit() else None)
                is_file = urlsplit(url).path.lower().endswith((".pdf", ".jpg", ".jpeg", ".png", ".doc", ".docx"))
                result["link_status"] = "other" if is_file and ctype == "text/html" else "ok"   # soft "not found" page
                if download and result["link_status"] == "ok":
                    body = r.read(MAX_HASH_BYTES + 1)
                    if len(body) <= MAX_HASH_BYTES:
                        result.update(size=len(body), sha256=hashlib.sha256(body).hexdigest())
            return result
        except urllib.error.HTTPError as e:
            result["link_status"] = "404" if e.code in (404, 410) else "other"
        except Exception:
            result["link_status"] = "other"
    return result


def check_all(attachments, today, download, sleep=time.sleep):
    due = {}
    for att in attachments:
        last = att.get("checked_on")
        if not last or (date.fromisoformat(today) - date.fromisoformat(last)).days >= RECHECK_DAYS[att["link_status"]]:
            due.setdefault(att["url"], []).append(att)
    deadline = time.monotonic() + CHECK_BUDGET

    def one(url):
        return None if time.monotonic() > deadline else check_link(url, download, sleep)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for url, res in zip(due, ex.map(one, due)):
            if res:
                for att in due[url]:
                    att.update(res, checked_on=today)


# ───────────────────────── state and output ─────────────────────────
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def title_date(title):
    """A date written in the title (event/holiday date, NOT the posting date). Never used for ordering."""
    month = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
    found = None
    if m := re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](20\d\d)\b", title):
        found = (m[3], m[2], m[1])
    elif m := re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{month},?\s+(20\d\d)\b", title, re.I):
        found = (m[3], MONTHS.index(m[2].lower()) + 1, m[1])
    elif m := re.search(rf"\b{month}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)\b", title, re.I):
        found = (m[3], MONTHS.index(m[1].lower()) + 1, m[2])
    try:
        return date(*map(int, found)).isoformat() if found else None
    except ValueError:
        return None


def overall(attachments):
    states = {a["link_status"] for a in attachments}
    return "ok" if "ok" in states else "404" if states == {"404"} else "other"


def newest_first(items):
    items = sorted(items, key=lambda i: (i["rank"], i["source"]))
    return sorted(items, key=lambda i: i["first_seen_at"], reverse=True)


def build(page, old, now, download=False, sleep=time.sleep):
    """-> (state items, feed items, report). Raises if the page looks broken."""
    root = parse_html(page)
    today, stamp = now.date().isoformat(), now.replace(tzinfo=None).isoformat(timespec="minutes")
    known = {i["id"]: i for i in old.get("items", [])}
    seeding = not known
    current, report = {}, {}
    for source, heading in PANELS.items():
        raw, untitled = parse_panel(root, heading)
        items, merged = merge(raw)
        before = old.get("counts", {}).get(source, 0)
        if len(items) < MIN_ITEMS or len(items) < before * MAX_DROP:
            raise RuntimeError(f"'{heading}': read {len(items)} items (last time {before}); keeping old data")
        report[source] = {"links_rows": len(raw), "items": len(items), "duplicates_merged": merged, "untitled_links": untitled}
        for it in items:
            iid = hashlib.sha1(f"{source}|{norm(it['title'])}".encode()).hexdigest()[:12]
            prev = known.get(iid, {})
            had = {a["url"]: a for a in prev.get("attachments", [])}
            urls = it["urls"] + [u for u in had if u not in it["urls"]]        # never drop an attachment once seen
            current[iid] = {
                "id": iid, "source": source, "title": it["title"], "rank": it["rank"],
                "first_seen_at": prev.get("first_seen_at", stamp), "last_seen_at": today,
                "backfill": prev.get("backfill", seeding),
                "attachments": [dict(had.get(u) or {"url": u, "link_status": "other", "content_type": None,
                                                    "size": None, "sha256": None, "checked_on": None}) for u in urls],
            }
    check_all([a for i in current.values() for a in i["attachments"]], today, download, sleep)
    for i in current.values():
        i["link_status"] = overall(i["attachments"])
        i["parsed_title_date"] = title_date(i["title"])
        i["parsed_title_date_confidence"] = "low" if i["parsed_title_date"] else None
    state = newest_first(list(current.values()) + [v for k, v in known.items() if k not in current])
    feed = []
    for source in PANELS:
        feed += newest_first([i for i in current.values() if i["source"] == source])[:FEED_PER_PANEL]
    notices = []
    for i in newest_first(feed):
        good = next((a["url"] for a in i["attachments"] if a["link_status"] == "ok"), HOME)   # never link to a dead file
        notices.append({**i, "description": "", "url": good, "posted": i["first_seen_at"], "dated": False,
                        "tags": ["Events"] if i["source"] == "upcoming_events" else tag(i["title"])})
    atts = [a for i in current.values() for a in i["attachments"]]
    report["attachments"] = len(atts)
    report["attachments_404"] = sum(a["link_status"] == "404" for a in atts)
    report["attachments_other"] = sum(a["link_status"] == "other" and a["checked_on"] is not None for a in atts)
    report["attachments_unchecked"] = sum(a["checked_on"] is None for a in atts)
    report["items_all_404"] = sum(i["link_status"] == "404" for i in current.values())
    return state, notices, report, list(current.values())


def load(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf8") as f:
        return json.load(f)          # a damaged state file must stop the run, not silently re-seed everything


def save(path, data):
    with open(path + ".tmp", "w", encoding="utf8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def print_report(report, current):
    print(json.dumps(report, indent=1))
    for source in PANELS:
        print(f"\n=== first 20: {source} (page order) ===")
        for i in sorted((i for i in current if i["source"] == source), key=lambda i: i["rank"])[:20]:
            print(f"{i['rank']:>3}. [{i['link_status']}] {i['title']}")
            for a in i["attachments"]:
                print(f"       {a['link_status']:5} {a['url']}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--from-file")
    ap.add_argument("--download", action="store_true", help="download new attachments to record sha256")
    ap.add_argument("--debug-page", help="save the fetched homepage here if reading it fails")
    args = ap.parse_args(argv)
    page = ""
    try:
        if args.from_file:
            with open(args.from_file, encoding="utf8", errors="ignore") as f:
                page = f.read()
        else:
            with open_url(HOME, headers={"Accept": "text/html"}) as r:
                page = r.read().decode(r.headers.get_content_charset() or "utf-8", "ignore")
        old = load(STATE_OUT)
        state, notices, report, current = build(page, old, datetime.now(IST), args.download)
    except Exception as e:
        if args.debug_page and page:
            with open(args.debug_page, "w", encoding="utf8") as f:
                f.write(page)
        print(f"::error::JDMC not updated, old data kept: {e}")
        return 1
    print_report(report, current) if args.dry_run else print(json.dumps(report))
    if args.dry_run:
        return 0
    counts = {s: report[s]["items"] for s in PANELS}
    if state == old.get("items") and load(FEED_OUT).get("notices") == notices:
        print("no change")
        return 0
    updated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    os.makedirs("data", exist_ok=True)
    save(STATE_OUT, {"college": COLLEGE, "source": HOME, "updated": updated, "counts": counts, "items": state})
    save(FEED_OUT, {"college": COLLEGE, "source": HOME, "updated": updated, "notices": notices})
    print(f"written: {len(notices)} in the hub feed, {len(state)} in state")
    return 0


if __name__ == "__main__":
    sys.exit(main())
