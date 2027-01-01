"""One small reader ("adapter") per college website.
Each college has: URL (the page that lists notices) and parse(page_html) -> list of
{"title", "description", "posted", "url"}   ("posted" = "YYYY-MM-DDTHH:MM:SS" or None if the site shows no date).
Everything here uses only Python's built-in libraries, so nothing needs installing."""
import re, html
from html.parser import HTMLParser
from datetime import datetime
from urllib.parse import urljoin

# ───────────────────────── tiny HTML reader (so we never depend on exact quote styles / spacing) ─────────────────────────
VOID = {"br", "img", "input", "meta", "link", "hr", "source", "area", "base", "col", "embed", "wbr", "track", "param"}
SKIP = {"script", "style", "svg", "noscript", "template"}
IMPLIED = {"li": {"ul", "ol"}, "tr": {"table", "tbody", "thead", "tfoot"}, "td": {"tr", "table"}, "th": {"tr", "table"},
           "p": {"div", "td", "li", "body"}, "option": {"select"}}

class Node:
    __slots__ = ("tag", "attrs", "kids", "parent")
    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.kids, self.parent = tag, dict(attrs or {}), [], parent
    def classes(self): return (self.attrs.get("class") or "").split()
    def has_class(self, c): return c in self.classes()
    def texts(self):
        """every piece of visible text below this node, in order (scripts/styles skipped)"""
        for k in self.kids:
            if isinstance(k, str): yield k
            elif k.tag not in SKIP: yield from k.texts()
    def text(self): return clean(" ".join(self.texts()))
    def walk(self):
        for k in self.kids:
            if isinstance(k, Node):
                yield k
                yield from k.walk()
    def find_all(self, tag=None, cls=None, pred=None):
        for n in self.walk():
            if tag and n.tag != tag: continue
            if cls and not n.has_class(cls): continue
            if pred and not pred(n): continue
            yield n
    def find(self, *a, **k): return next(self.find_all(*a, **k), None)
    def href(self): return (self.attrs.get("href") or "").strip()

class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root"); self.stack = [self.root]
    def handle_starttag(self, tag, attrs):
        if tag in IMPLIED:
            for n in reversed(self.stack):
                if n.tag in IMPLIED[tag]: break
                if n.tag == tag:
                    del self.stack[self.stack.index(n):]; break
        node = Node(tag, [(k, v or "") for k, v in attrs], self.stack[-1])
        self.stack[-1].kids.append(node)
        if tag not in VOID: self.stack.append(node)
    def handle_startendtag(self, tag, attrs):
        node = Node(tag, [(k, v or "") for k, v in attrs], self.stack[-1]); self.stack[-1].kids.append(node)
    def handle_endtag(self, tag):
        if tag in VOID: return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]; return
    def handle_data(self, data): self.stack[-1].kids.append(data)

def parse_html(page):
    b = _Builder(); b.feed(page); b.close(); return b.root

def clean(x): return re.sub(r"\s+", " ", html.unescape(x or "")).strip()

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
def mon(s): return MONTHS.get((s or "")[:3].lower())
def iso(y, m, d, hh=0, mm=0):
    try: return datetime(int(y), int(m), int(d), hh, mm).isoformat()
    except (TypeError, ValueError): return None
def fullyear(y):
    y = int(y); return y + 2000 if y < 100 else y
def absu(base, href): return urljoin(base, href)

# ───────────────────────── SGGSCC (already live, kept exactly as before) ─────────────────────────
class SGGSCC:
    URL = "https://www.sggscc.ac.in/notices"
    ROW = re.compile(r'<tr>\s*<td data-title="Title">(.*?)</td>\s*<td data-title="Description"[^>]*>(.*?)</td>\s*'
                     r'<td data-title="Posted On">(.*?)</td>\s*<td data-title="Details">(.*?)</td>\s*</tr>', re.S)
    @staticmethod
    def parse(page):
        out = []
        for title, desc, posted, details in SGGSCC.ROW.findall(page):
            links = re.findall(r'href="([^"]+)"', details)
            try: when = datetime.strptime(clean(re.sub(r"<[^>]+>", " ", posted)), "%d %b %Y, %I:%M %p")
            except ValueError: continue
            d = clean(re.sub(r"<[^>]+>", " ", desc))
            out.append({"title": clean(re.sub(r"<[^>]+>", " ", title)), "description": "" if d.lower() == "refer to attachment" else d,
                        "posted": when.isoformat(), "url": links[0] if links else SGGSCC.URL})
        return out

# ───────────────────────── DDUC ─────────────────────────
class DDUC:
    URL = "https://ddu-college.du.ac.in/information/all-notices"
    @staticmethod
    def parse(page):
        out = []
        for a in parse_html(page).find_all("a", pred=lambda n: "website-data/notices/" in n.href()):
            t = a.text(); m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
            if not m: continue
            title = clean(t[m.end():])
            if title: out.append({"title": title, "description": "", "posted": iso(*m.groups()), "url": absu(DDUC.URL, a.href())})
        return out

# ───────────────────────── SRCC ─────────────────────────
class SRCC:
    URL = "https://www.srcc.edu/announcements"
    @staticmethod
    def parse(page):
        out = []
        for blk in parse_html(page).find_all(cls="tab-pane01"):
            t = blk.find(cls="announcementtime"); lst = blk.find(cls="annoncementList"); a = lst.find("a") if lst else None
            if not (t and a): continue
            m = re.search(r"(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})", t.text())
            if not m or not mon(m.group(2)): continue
            out.append({"title": a.text(), "description": "", "posted": iso(m.group(3), mon(m.group(2)), m.group(1)), "url": absu(SRCC.URL, a.href())})
        return out

# ───────────────────────── Daulat Ram ─────────────────────────
class DRC:
    URL = "https://www.dr.du.ac.in/notifications-for-student"
    @staticmethod
    def parse(page):
        out = []
        for tr in parse_html(page).find_all("tr"):
            t = tr.find("td", cls="views-field-field-title-notice"); f = tr.find("td", cls="views-field-field-upload-pdf"); d = tr.find("td", cls="views-field-field-upload-date")
            if not (t and d): continue
            m = re.search(r"(\d{1,2})-(\d{1,2})-(\d{4})", d.text()); a = f.find("a") if f else None
            if not m: continue
            out.append({"title": t.text(), "description": "", "posted": iso(m.group(3), m.group(2), m.group(1)),
                        "url": absu(DRC.URL, a.href()) if a and a.href() else DRC.URL})
        return out

# ───────────────────────── Gargi / SGTB Khalsa / Hansraj  (same website maker: "card-date-col" date boxes) ─────────────────────────
def card_date(box):
    """date box holds a day number and 'Mon, YY' in either order, e.g. '12' + 'Oct, 26'  or  'Sep, 26' + '18'"""
    day = my = None
    for piece in (clean(x) for x in box.texts()):
        if not piece: continue
        m = re.fullmatch(r"([A-Za-z]{3,9})\.?,?\s*(\d{2,4})", piece)
        if m and mon(m.group(1)): my = (mon(m.group(1)), fullyear(m.group(2))); continue
        if re.fullmatch(r"\d{1,2}", piece): day = int(piece)
    return iso(my[1], my[0], day) if (my and day) else None

def card_rows(page, base):
    out = []
    for box in parse_html(page).find_all(cls="card-date-col"):
        row = box.parent
        while row and row.tag not in ("tr", "li"): row = row.parent
        if not row: continue
        a = row.find("a", pred=lambda n: n.href() and not n.href().startswith(("#", "javascript")))
        if row.tag == "tr":
            tds = [k for k in row.kids if isinstance(k, Node) and k.tag == "td"]
            title = next((td.text() for td in tds if not td.find(cls="card-date-col") and not td.find("a") and td.text()), "")
        else:
            det = row.find(cls="card-detail-col")
            if not det: continue                                   # the little "Latest Updates" side box repeats the same notices
            ta = det.find("a", pred=lambda n: n.text() and not n.find("img"))
            title = ta.text() if ta else det.text(); a = ta or a
        when = card_date(box)
        if title and when: out.append({"title": title, "description": "", "posted": when, "url": absu(base, a.href()) if a else base})
    return out

class Gargi:
    URL = "https://www.gargicollege.in/notice/students"
    parse = staticmethod(lambda page: card_rows(page, Gargi.URL))
class SGTBK:
    URL = "https://sgtbkhalsadu.ac.in/notice/students"
    parse = staticmethod(lambda page: card_rows(page, SGTBK.URL))
class Hansraj:
    URL = "https://www.hansrajcollege.ac.in/announcements/general"
    parse = staticmethod(lambda page: card_rows(page, Hansraj.URL))

# ───────────────────────── Miranda House ─────────────────────────
class Miranda:
    URL = "https://www.mirandahouse.ac.in/notice.php?type=GENERAL"
    @staticmethod
    def parse(page):
        out = []; root = parse_html(page)
        table = root.find("table", pred=lambda n: n.attrs.get("id") == "table2") or root
        for tr in table.find_all("tr"):
            tds = [k for k in tr.kids if isinstance(k, Node) and k.tag == "td"]
            if len(tds) < 3: continue
            m = re.search(r"(\d{1,2})\s+([A-Za-z]+),?\s+(\d{4})", tds[2].text())
            if not (m and mon(m.group(2))): continue
            a = tr.find("a", pred=lambda n: n.href())
            out.append({"title": tds[1].text(), "description": "", "posted": iso(m.group(3), mon(m.group(2)), m.group(1)),
                        "url": absu(Miranda.URL, a.href()) if a else Miranda.URL})
        return out

# ───────────────────────── Kirori Mal ─────────────────────────
class KMC:
    URL = "https://kmc.du.ac.in/news/notices"
    @staticmethod
    def parse(page):
        out = []
        for tr in parse_html(page).find_all("tr"):
            tm = tr.find("time"); t = tr.find("td", cls="st__t"); ta = t.find("a") if t else None
            if not (tm and ta): continue
            m = re.match(r"(\d{4})-(\d{2})-(\d{2})", tm.attrs.get("datetime", ""))
            if not m: continue
            files = [a.href() for a in tr.find_all("a", cls="st__ib") if "download" not in a.classes() and not a.has_class("st__ib--dl")]
            link = files[0] if len(files) == 1 else ta.href()          # one attachment -> open it directly, else the notice page
            out.append({"title": ta.text(), "description": "", "posted": iso(*m.groups()), "url": absu(KMC.URL, link)})
        return out

# ───────────────────────── Sri Venkateswara  (site shows no dates) ─────────────────────────
class Venky:
    URL = "https://www.svc.ac.in/notices/students"
    @staticmethod
    def parse(page):
        out = []; root = parse_html(page)
        table = root.find("table", pred=lambda n: n.attrs.get("id") == "noticeTable") or root
        for tr in table.find_all("tr"):
            t = tr.find(cls="listing-title"); a = tr.find("a", pred=lambda n: n.href())
            if t and t.text(): out.append({"title": t.text(), "description": "", "posted": None, "url": absu(Venky.URL, a.href()) if a else Venky.URL})
        return out

# ───────────────────────── Ramjas  (site shows no dates; newest first) ─────────────────────────
class Ramjas:
    URL = "https://ramjas.du.ac.in/college/web/index.php?r=students-zone/students-notice"
    @staticmethod
    def parse(page):
        out = []
        for ul in parse_html(page).find_all("ul", cls="list-group"):
            if "notice board" not in ul.text().lower()[:40]: continue
            for li in ul.find_all("li"):
                a = li.find("a", pred=lambda n: n.href())
                if li.has_class("active") or not a or not a.text(): continue
                out.append({"title": a.text(), "description": "", "posted": None, "url": absu(Ramjas.URL, a.href())})
                if len(out) >= 80: return out
            if out: break
        return out

# ───────────────────────── DCAC ─────────────────────────
class DCAC:
    URL = "https://dcac.du.ac.in/home/notification/notice"
    @staticmethod
    def parse(page):
        out = []
        for li in parse_html(page).find_all("li", pred=lambda n: n.find(cls="post-date") and n.find("h3")):
            a = li.find("h3").find("a"); m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s*(\d{4})", li.find(cls="post-date").text())
            if not (a and m and mon(m.group(1))): continue
            out.append({"title": a.text(), "description": "", "posted": iso(m.group(3), mon(m.group(1)), m.group(2)), "url": absu(DCAC.URL, a.href())})
        return out

# id (folder name on the website) -> adapter
# ───────────────────────── Hindu ─────────────────────────
class Hindu:
    URL = "https://www.hinducollege.ac.in/news-all.aspx"
    @staticmethod
    def parse(page):
        out = []
        for li in parse_html(page).find_all("li", cls="news-item"):
            a = li.find("a", pred=lambda n: n.href())
            d = li.find("p")
            m = d and re.search(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", d.text())
            if not (a and a.text() and m): continue
            title = re.sub(r"(?i)^notice for interview for the appointment of assistant professor/?s? on guest basis in (the )?", "Guest faculty interview: ", a.text())
            out.append({"title": title, "description": "", "posted": iso(m.group(3), m.group(2), m.group(1)), "url": absu(Hindu.URL, a.href())})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

# ───────────────────────── Kalindi ─────────────────────────
class Kalindi:
    URL = "https://www.kalindicollege.in/notice/"
    @staticmethod
    def parse(page):
        out, seen = [], set()
        root = parse_html(page)
        for tab in ("general", "students"):                       # the Staff tab is left out
            for box in root.find_all("div", pred=lambda n: n.attrs.get("id") == tab):
                for tr in box.find_all("tr"):
                    td = [k for k in tr.walk() if k.tag == "td"]
                    if len(td) < 4: continue
                    a = td[3].find("a", pred=lambda n: n.href())
                    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3,9}),?\s*(\d{4})", td[2].text())
                    if not (a and m and mon(m.group(2))): continue
                    key = (td[1].text(), a.href())
                    if key in seen: continue
                    seen.add(key)
                    out.append({"title": td[1].text(), "description": "", "posted": iso(m.group(3), mon(m.group(2)), m.group(1)), "url": absu(Kalindi.URL, a.href())})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

# ───────────────────────── PGDAV and Maitreyi (same website template) ─────────────────────────
def date_table(cid, url):
    class Reader:
        URL = url
        @staticmethod
        def parse(page):
            out = []
            for tr in parse_html(page).find_all("tr"):
                td = [k for k in tr.walk() if k.tag == "td"]
                a = tr.find("a", cls="table-pdf-link")
                if len(td) < 3 or not a or not a.href(): continue
                stamp, when = td[0].text(), None
                m = re.search(r"([A-Za-z]{3,9})\s+(\d{2})\s+(\d{1,2})$", stamp)          # PGDAV: "Dec 26 10"
                n = re.search(r"^(\d{1,2})\s+([A-Za-z]{3,9}),?\s*(\d{2})$", stamp)       # Maitreyi: "12 Nov, 26"
                if m and mon(m.group(1)): when = iso(2000 + int(m.group(2)), mon(m.group(1)), m.group(3))
                elif n and mon(n.group(2)): when = iso(2000 + int(n.group(3)), mon(n.group(2)), n.group(1))
                if not when: continue
                title = clean(" ".join(t for t in td[1].kids if isinstance(t, str))) or td[1].text()
                out.append({"title": title, "description": "", "posted": when, "url": absu(url, a.href())})
            return out[:80]
    return Reader

PGDAV = date_table("pgdav", "https://www.pgdavcollege.in/announcements/general")
Maitreyi = date_table("maitreyi", "https://www.maitreyi.ac.in/notice/students")

# ───────────────────────── Rajdhani ─────────────────────────
class Rajdhani:
    URL = "https://www.rajdhanicollege.ac.in/Base/noticelist"
    @staticmethod
    def parse(page):
        out = []
        root = parse_html(page)
        for tid in ("dtTabGeneral", "dtTabStudents"):                 # Staff and DU tabs are left out
            for table in root.find_all("table", pred=lambda n: n.attrs.get("id") == tid):
                for tr in table.find_all("tr"):
                    a = tr.find("a", pred=lambda n: n.href())
                    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)\s+([A-Za-z]{3,9}),?\s*(\d{4})", tr.text())
                    if not (a and a.text() and m and mon(m.group(2))): continue
                    out.append({"title": a.text(), "description": "", "posted": iso(m.group(3), mon(m.group(2)), m.group(1)), "url": absu(Rajdhani.URL, a.href())})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

# ───────────────────────── Satyawati (no dates on the site) ─────────────────────────
class Satyawati:
    URL = "https://satyawati.du.ac.in/notices.php"
    @staticmethod
    def parse(page):
        out = []
        for li in parse_html(page).find_all("li", cls="list-group-item"):
            a = li.find("a", pred=lambda n: n.href())
            if a and a.text(): out.append({"title": a.text(), "description": "", "posted": None, "url": absu(Satyawati.URL, a.href())})
        return out[:80]

# ───────────────────────── Swami Shraddhanand (no dates on the site) ─────────────────────────
class SSN:
    URL = "https://ss.du.ac.in/announcements.php"
    @staticmethod
    def parse(page):
        out, root = [], parse_html(page)
        for box in root.find_all("div", pred=lambda n: any(isinstance(k, Node) and k.tag == "h4" and k.text() == "Announcements" for k in n.kids)):
            for li in box.find_all("li"):
                a = li.find("a", pred=lambda n: n.href())
                if a and a.text(): out.append({"title": a.text(), "description": "", "posted": None, "url": absu(SSN.URL, a.href())})
            break
        return out[:80]

# ───────────────────────── CVS (React site: robot's browser fallback renders the page, then this reads the table) ─────────────────────────
class CVS:
    URL = "https://cvs.du.ac.in/"
    @staticmethod
    def parse(page):
        out, seen = [], set()
        for a in parse_html(page).find_all("a", pred=lambda n: "/notice/details/" in n.href() and n.has_class("list-group-item")):
            m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s*(\d{4})", a.text())
            divs = [d.text() for d in a.find_all("div") if d.text()]
            title = divs[-1] if divs else clean(a.attrs.get("aria-label") or "")
            if not (title and m and mon(m.group(1))): continue
            url = absu(CVS.URL, a.href())
            if url in seen: continue
            seen.add(url)
            out.append({"title": title, "description": "", "posted": iso(m.group(3), mon(m.group(1)), m.group(2)), "url": url})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

# ───────────────────────── St Stephen's ("General Notifications") ─────────────────────────
class StStephens:
    URL = "https://www.ststephens.edu/general-notifications"
    @staticmethod
    def parse(page):
        out = []
        for a in parse_html(page).find_all("a", cls="nt-item"):
            t, d = a.find(cls="nt-item-title"), a.find(cls="nt-item-date")
            if not (t and d and a.href()): continue
            title = clean(" ".join(k for k in t.kids if isinstance(k, str)))   # direct text only, so the "Expired" badge span is left out
            m = re.search(r"(\d{1,2})\s+([A-Za-z]{3,9}),?\s*(\d{4})", d.text())
            if not (title and m and mon(m.group(2))): continue
            out.append({"title": title, "description": "", "posted": iso(m.group(3), mon(m.group(2)), m.group(1)), "url": absu(StStephens.URL, a.href())})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

# ───────────────────────── Kamala Nehru (Students notices table: Date | Title | Link) ─────────────────────────
class KamalaNehru:
    URL = "https://knc.du.ac.in/notice/students"
    @staticmethod
    def parse(page):
        out = []
        for tr in parse_html(page).find_all("tr"):
            cells = [c for c in tr.kids if isinstance(c, Node) and c.tag in ("td", "th")]
            if len(cells) < 2: continue
            m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{2,4})", cells[0].text())
            title = cells[1].text()
            a = tr.find("a", pred=lambda n: n.href())
            if not (m and mon(m.group(2)) and title): continue
            out.append({"title": title, "description": "",
                        "posted": iso(fullyear(m.group(3)), mon(m.group(2)), m.group(1)),
                        "url": absu(KamalaNehru.URL, a.href()) if a else KamalaNehru.URL})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

# ───────────────────────── Maharaja Agrasen (General notices table: S.No. | Title, latest first, no dates shown) ─────────────────────────
# The https://mac.du.ac.in address times out from the robot (direct fetch and the
# Playwright browser fallback in run.py both hung on it, 30 Dec 2026 run), so this
# uses the plain http www address, which the college server answers (it is the
# address web archives captured successfully). If the direct fetch still fails,
# run.py's browser fallback renders this same URL, like CVS. The parser below
# reads both the raw server HTML and the browser-rendered DOM: it keys off the
# S.No. cell, takes the title from the next cell (or its link), and returns rows
# in S.No. order, which is latest first on the site.
class MaharajaAgrasen:
    URL = "https://mac.du.ac.in/notice-student.aspx"
    URLS = ["https://mac.du.ac.in/notice-student.aspx",
            "https://www.mac.du.ac.in/notice-student.aspx",
            "http://www.mac.du.ac.in/notice-student.aspx",
            "http://mac.du.ac.in/notice-student.aspx"]
    BASE = "https://mac.du.ac.in/notice-student.aspx"
    @staticmethod
    def parse(page):
        rows, seen = [], set()
        for tr in parse_html(page).find_all("tr"):
            cells = [c for c in tr.kids if isinstance(c, Node) and c.tag in ("td", "th")]
            if len(cells) < 2: continue
            m = re.fullmatch(r"(\d{1,3})\.?", cells[0].text())
            if not m: continue
            sno = int(m.group(1))
            a = cells[1].find("a", pred=lambda n: n.href() and not n.href().startswith(("#", "javascript")))
            if not a:  # some rows put the file link in a third "Link" cell
                a = tr.find("a", pred=lambda n: n.href() and not n.href().startswith(("#", "javascript")))
            title = cells[1].text()
            if a and a.text() and len(a.text()) > len(title): title = a.text()
            title = clean(re.sub(r"(?i)\b(click here|view|download)\b\s*$", "", title))
            if not title or title.lower() in ("title", "s.no.", "s no"): continue
            url = absu(MaharajaAgrasen.BASE, a.href()) if a else MaharajaAgrasen.BASE
            key = (sno, title, url)
            if key in seen: continue
            seen.add(key)
            rows.append((sno, {"title": title, "description": "", "posted": None, "url": url}))
        rows.sort(key=lambda r: r[0])          # S.No. 1 is the newest notice
        return [r for _, r in rows][:80]

# ───────────────────────── Vivekananda (Students notices table: Date | Title | Link) ─────────────────────────
class Vivekananda:
    URL = "https://www.vivekanandacollege.edu.in/announcements/students"
    @staticmethod
    def parse(page):
        out, seen = [], set()
        # split rows first: a stray extra </div> in the date cell breaks tree parsing
        for frag in re.findall(r"<tr.*?</tr>", page, re.S | re.I):
            tr = parse_html(frag)
            cells = [c for c in tr.find_all() if c.tag in ("td", "th")]
            if len(cells) < 2: continue
            m = re.search(r"(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})", cells[0].text())
            title = cells[1].text().strip(" \u201c\u201d\"")
            a = tr.find("a", pred=lambda n: n.href() and not n.href().startswith(("#", "javascript")))
            if not (m and mon(m.group(2)) and title): continue
            url = absu(Vivekananda.URL, a.href()) if a else Vivekananda.URL
            if url in seen: continue
            seen.add(url)
            out.append({"title": title, "description": "",
                        "posted": iso(m.group(3), mon(m.group(2)), m.group(1)), "url": url})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

class Aditi:
    URL = "https://aditi.du.ac.in/notice-for-student/"
    @staticmethod
    def parse(page):
        out, seen = [], set()
        for frag in re.findall(r"<tr.*?</tr>", page, re.S | re.I):
            tr = parse_html(frag)
            cells = [c for c in tr.find_all() if c.tag in ("td", "th")]
            if len(cells) < 2: continue
            m = re.search(r"(\d{1,2})-(\d{1,2})-(\d{4})", cells[-1].text())
            a = tr.find("a", pred=lambda n: n.href() and "aditi.du.ac.in" in n.href())
            title = a.text() if a else cells[1].text()
            if not (m and a and title) or a.href() in seen: continue
            seen.add(a.href())
            out.append({"title": title, "description": "",
                        "posted": iso(m.group(3), m.group(2), m.group(1)), "url": absu(Aditi.URL, a.href())})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

# ───────────────────────── Sri Aurobindo (Morning) (Student Notices cards: Mon DD / YY, title link) ─────────────────────────
class SriAurobindo:
    URL = "https://www.aurobindo.du.ac.in/notices"
    @staticmethod
    def parse(page):
        i = page.find("Student Notices -->")
        seg = page[i:] if i >= 0 else page
        out, seen = [], set()
        for mon_s, day, yy, url, title in re.findall(
                r'card-date-col">\s*<span>([A-Za-z]{3}) (\d{1,2})</span>(\d{2})\s*</div>\s*'
                r'<div class="card-detail-col">\s*<p>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', seg, re.S):
            title = clean(re.sub(r"<[^>]+>", " ", title))
            if not (mon(mon_s) and title) or url in seen: continue
            seen.add(url)
            out.append({"title": title, "description": "",
                        "posted": iso(fullyear(yy), mon(mon_s), day),
                        "url": absu(SriAurobindo.URL, url)})
        return sorted(out, key=lambda r: r["posted"] or "", reverse=True)[:80]

# ───────────────────────── Lady Irwin (JS-rendered /notices; robot browser fallback renders, then this reads) ─────────────────────────
class LadyIrwin:
    URL = "https://ladyirwin.edu.in/notices"
    @staticmethod
    def parse(page):
        out, seen = [], set()
        for li in parse_html(page).find_all("li", cls="news-item"):
            a = li.find("a", pred=lambda n: n.href() and not n.href().startswith(("#", "javascript")))
            t = li.find(cls="newstitle")
            title = clean(re.sub(r"(?i)\bnew\b\s*$", "", (t.text() if t else (a.text() if a else ""))))
            d = li.find(cls="newsdate")
            when = None
            if d:
                m = re.search(r"(\d{1,2})[-/ ]([A-Za-z]{3,9}|\d{1,2})[-/ ](\d{2,4})", d.text())
                if m:
                    mm = mon(m.group(2)) if m.group(2).isalpha() else int(m.group(2))
                    if mm: when = iso(fullyear(m.group(3)), mm, m.group(1))
            if not title or title.lower() in seen: continue
            seen.add(title.lower())
            out.append({"title": title, "description": "", "posted": when,
                        "url": absu(LadyIrwin.URL, a.href()) if a else LadyIrwin.URL})
        return out[:80]

COLLEGES = {"sggscc": SGGSCC, "dduc": DDUC, "srcc": SRCC, "drc": DRC, "gargi": Gargi, "sgtbk": SGTBK, "hansraj": Hansraj, "ladyirwin": LadyIrwin,
            "mirandahouse": Miranda, "kmc": KMC, "venky": Venky, "ramjas": Ramjas, "dcac": DCAC,
            "hindu": Hindu, "kalindi": Kalindi,
            "pgdav": PGDAV, "cvs": CVS, "maitreyi": Maitreyi, "rajdhani": Rajdhani, "satyawati": Satyawati, "ssn": SSN,
            "ststephens": StStephens, "kamalanehru": KamalaNehru, "maharajaagrasen": MaharajaAgrasen,
            "vivekananda": Vivekananda, "aditi": Aditi, "sriaurobindo": SriAurobindo}
