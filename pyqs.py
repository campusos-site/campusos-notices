"""Campus OS - PYQs robot.
Reads the public page https://thecallistoofficial.com/pyqs, pulls the paper list
(with the exact Google Docs / PDF links) and writes data/pyqs.json.
Uses only Python's built-in tools, so nothing needs installing.
If anything looks wrong it stops WITHOUT touching the old data/pyqs.json.
Test on your own computer with a saved page:  python3 pyqs.py saved_page.html
"""
import json, re, sys, urllib.request
from datetime import datetime, timezone

URL = "https://thecallistoofficial.com/pyqs"
OUT = "data/pyqs.json"

# Callisto's type codes -> the names the Campus OS hubs use
TYPE_LABEL = {
    "honours": "Honours",
    "major": "Major (B.A. Programme)",
    "bsc_programme": "B.Sc. Programme",
    "bcom_programme": "B.Com Programme",
    "minor": "Minor", "sec": "SEC", "vac": "VAC",
    "ge": "GE", "aec": "AEC", "dse": "DSE",
}


def get_html():
    if len(sys.argv) > 1:
        return open(sys.argv[1], encoding="utf-8", errors="replace").read()
    req = urllib.request.Request(URL, headers={"User-Agent": "CampusOS-PYQ-robot/1.0 (campusos.site@gmail.com)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")


def flight_text(html):
    """The page carries its data inside self.__next_f.push([1,"..."]) pieces. Join and decode them."""
    parts = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', html):
        try:
            parts.append(json.loads(m.group(1)))
        except Exception:
            pass
    return "".join(parts)


def find_subjects(text):
    dec = json.JSONDecoder()
    for m in re.finditer(r'"subjects":\[', text):
        try:
            arr, _ = dec.raw_decode(text[m.end() - 1:])
        except Exception:
            continue
        if arr and isinstance(arr[0], dict) and "courses" in arr[0]:
            return arr
    return None


def main():
    html = get_html()
    subjects = find_subjects(flight_text(html))
    if not subjects:
        sys.exit("ERROR: could not find the paper list on the page. Old pyqs.json left untouched.")

    papers = []
    for s in subjects:
        for c in s.get("courses", []):
            if not c.get("docLink") and not c.get("pdfLink"):
                continue
            types = [TYPE_LABEL.get(t, t) for t in (c.get("types") or [])]
            papers.append({
                "subject": s.get("slug"),
                "subject_name": s.get("name"),
                "name": c.get("name"),
                "sem": c.get("semester"),
                "code": c.get("paperCode"),
                "years": c.get("years"),
                "types": types,
                "read_paper": c.get("docLink"),
                "dl_paper": c.get("pdfLink"),
                "read_unit": c.get("unitDocLink"),
                "dl_unit": c.get("unitPdfLink"),
            })

    if len(papers) < 100:
        sys.exit("ERROR: only %d papers found - looks wrong. Old pyqs.json left untouched." % len(papers))

    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "source": URL, "papers": papers}
    import os
    os.makedirs("data", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("OK: wrote %d papers across %d subjects" % (len(papers), len(subjects)))


main()
