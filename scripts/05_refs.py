# -*- coding: utf-8 -*-
"""Verify key literature for nodes Wikipedia covers poorly (Crossref metadata + OpenAlex abstracts).

Usage: python -I 05_refs.py <data_dir>
Writes <data_dir>/refs/refs.json (by DOI) and <data_dir>/refs/node_refs.json (node id -> DOIs),
and prints a check table. Searches Crossref by title for the entries listed in SEARCH.
refs.json holds the abstracts that 04_build.py and 06_extra_dossiers.py check quotes against.
It stays out of git (abstracts belong to their publishers), so run this script before those two.
The citations shown on the site come from the hand-checked refs/refs_final.json.
"""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
DATA = sys.argv[1]
OUT = os.path.join(DATA, "refs")
os.makedirs(OUT, exist_ok=True)
UA = os.environ.get("LTM_USER_AGENT", "LearningTheoryMap/1.0 (python-urllib)")  # Wikimedia asks for contact info: set LTM_USER_AGENT

NODE_REFS = {
    "icap-framework": ["10.1080/00461520.2014.965823", "10.1111/j.1756-8765.2008.01005.x"],
    "pedagogical-content-knowledge": ["10.3102/0013189X015002004", "10.17763/haer.57.1.j463w79r56455411"],
    "growth-mindset": ["10.1037/0033-295X.95.2.256", "10.1111/j.1467-8624.2007.00995.x"],
    "deliberate-practice": ["10.1037/0033-295X.100.3.363"],
    "component-display-theory": ["10.1007/BF00120003"],
    "elaboration-theory": ["10.1007/BF00177327"],
    "heutagogy": ["10.29173/cmplct8766", "10.19173/irrodl.v13i1.1076"],
    "samr-model": ["10.1007/s11528-016-0091-y"],
    "advance-organizer": ["10.1037/h0046669"],
    "anchored-instruction": ["10.3102/0013189X019006002"],
    "cognitive-flexibility-theory": ["10.2190/4T1B-HBP0-3F7E-J4PN"],
    "technology-acceptance-model": ["10.2307/249008", "10.1287/mnsc.35.8.982"],
    "unified-theory-of-acceptance-and-use-of-technology": ["10.2307/30036540"],
    "cultural-historical-activity-theory": ["10.1080/13639080020028747"],
    "reciprocal-teaching": ["10.1207/s1532690xci0102_1"],
    "situated-cognition": ["10.3102/0013189X018001032"],
    "technological-pedagogical-content-knowledge": ["10.1111/j.1467-9620.2006.00684.x"],
    "community-of-inquiry": ["10.1016/S1096-7516(00)00016-6"],
}
SEARCH = [
    "Heutagogy: a child of complexity theory Hase Kenyon",
    "The new component design theory: Instructional design for courseware authoring Merrill",
    "The elaboration theory of instruction: A model for sequencing and synthesizing instruction",
    "Hypertext learning environments, cognitive flexibility, and the transfer of complex knowledge",
    "Cognitive flexibility, constructivism, and hypertext: Random access instruction Spiro",
]
_last = [0.0]


def fetch(url):
    for attempt in range(5):
        wait = 1.0 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code not in (429, 500, 502, 503) or attempt == 4:
                raise
            time.sleep(10 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError):
            if attempt == 4:
                raise
            time.sleep(5)


def strip_jats(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def oa_abstract(inv):
    if not inv:
        return ""
    pos = [(i, w) for w, idx in inv.items() for i in idx]
    return " ".join(w for _, w in sorted(pos))


def cite(m):
    authors = m.get("author", [])
    names = []
    for a in authors:
        if a.get("family"):
            ini = " ".join(p[0] + "." for p in re.split(r"[\s-]+", a.get("given", "")) if p)
            names.append(f"{a['family']}, {ini}".strip().rstrip(","))
        elif a.get("name"):
            names.append(a["name"])
    if len(names) > 2:
        au = ", ".join(names[:-1]) + ", & " + names[-1]
    else:
        au = " & ".join(names)
    year = (m.get("issued", {}).get("date-parts") or [[None]])[0][0]
    title = strip_jats((m.get("title") or [""])[0])
    journal = strip_jats((m.get("container-title") or [""])[0])
    vol, iss, pg = m.get("volume"), m.get("issue"), m.get("page")
    tail = journal + (f", {vol}" if vol else "") + (f"({iss})" if iss else "") + (f", {pg}" if pg else "")
    return f"{au} ({year}). {title}. {tail}.", year, title, journal


def main():
    refs = {}
    for nid, dois in NODE_REFS.items():
        for doi in dois:
            if doi in refs:
                continue
            m = fetch("https://api.crossref.org/works/" + urllib.parse.quote(doi))
            if not m:
                print(f"!! {nid}: DOI not found in Crossref: {doi}")
                continue
            m = m["message"]
            c, year, title, journal = cite(m)
            oa = fetch("https://api.openalex.org/works/https://doi.org/" + urllib.parse.quote(doi)) or {}
            ab = strip_jats(m.get("abstract")) or oa_abstract(oa.get("abstract_inverted_index"))
            refs[doi] = {"doi": m.get("DOI", doi), "cite": c, "year": year, "title": title, "journal": journal,
                         "type": m.get("type"), "authors": [{"family": a.get("family"), "given": a.get("given")}
                                                             for a in m.get("author", [])],
                         "abstract": ab, "cited_by": oa.get("cited_by_count")}
            print(f"{nid}: {c}  [{m.get('type')}; abstract {len(ab.split())} words; cited {oa.get('cited_by_count')}]")
    print("\n--- title searches ---")
    for q in SEARCH:
        d = fetch("https://api.crossref.org/works?rows=3&query.bibliographic=" + urllib.parse.quote(q))
        for it in (d or {}).get("message", {}).get("items", []):
            c, *_ = cite(it)
            print(f"[{q[:40]}] {it.get('DOI')} :: {c[:200]}")
    json.dump(refs, open(os.path.join(OUT, "refs.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(NODE_REFS, open(os.path.join(OUT, "node_refs.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
