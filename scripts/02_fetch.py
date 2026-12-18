# -*- coding: utf-8 -*-
"""Fetch article text, wikitext, redirects and Wikidata for the selected nodes and their people.

Usage: python -I 02_fetch.py <data_dir>
Reads <data_dir>/selected.json and <data_dir>/candidates.json; writes <data_dir>/raw/*.json.
"""
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wiki import EN, WD, chunks, claim_ids, get, log, page_info, query_all, resolve, set_cache  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
DATA = sys.argv[1]
RAW = os.path.join(DATA, "raw")
os.makedirs(RAW, exist_ok=True)
LANGS = "en|zh|zh-hans|zh-cn|zh-hant|zh-tw|zh-hk"
PERSON_PROPS = ("P61", "P170", "P50", "P138")


def dump(name, obj):
    with open(os.path.join(RAW, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def entities(ids, props):
    ents = {}
    for batch in chunks(sorted(set(ids))):
        d = get(WD, {"action": "wbgetentities", "ids": "|".join(batch), "props": props,
                     "languages": LANGS, "sitefilter": "enwiki|zhwiki"})
        ents.update(d.get("entities", {}))
    return ents


def main():
    set_cache(os.path.join(DATA, "cache"))
    S = json.load(open(os.path.join(DATA, "selected.json"), encoding="utf-8"))
    sel = S["nodes"]
    titles = sorted({n.get("host") or n["title"] for n in sel if not n.get("lit")})
    info, norm, _ = page_info(titles)
    titles = sorted({resolve(t, norm) for t in titles})
    missing = [t for t in titles if t not in info or info[t]["missing"]]
    if missing:
        print("MISSING:", missing)

    wikitext = {}
    for batch in chunks(titles):
        for d in query_all(EN, {"action": "query", "titles": "|".join(batch), "prop": "revisions",
                                "rvprop": "content", "rvslots": "main", "redirects": "1"}):
            for p in d.get("query", {}).get("pages", []):
                revs = p.get("revisions")
                if revs:
                    wikitext[p["title"]] = revs[0]["slots"]["main"]["content"]
    print(f"wikitext: {len(wikitext)}/{len(titles)}")
    dump("wikitext.json", wikitext)

    text = {}
    log(f"fetching plain text for {len(titles)} articles")
    for i, t in enumerate(titles, 1):
        for d in query_all(EN, {"action": "query", "titles": t, "prop": "extracts", "explaintext": "1",
                                "exsectionformat": "wiki", "redirects": "1"}):
            for p in d.get("query", {}).get("pages", []):
                if p.get("extract"):
                    text[p["title"]] = p["extract"]
        if i % 25 == 0:
            print(f"  text {i}/{len(titles)}", flush=True)
    print(f"plain text: {len(text)}/{len(titles)}")
    dump("text.json", text)

    redirects = collections.defaultdict(list)
    for batch in chunks(titles):
        for d in query_all(EN, {"action": "query", "titles": "|".join(batch), "prop": "redirects",
                                "rdlimit": "max", "rdnamespace": "0", "rdprop": "title|fragment"}):
            for p in d.get("query", {}).get("pages", []):
                for r in p.get("redirects", []):
                    redirects[p["title"]].append({"title": r["title"], "fragment": r.get("fragment")})
    dump("redirects.json", redirects)

    pageinfo = {t: info.get(t) for t in titles}
    dump("pageinfo.json", pageinfo)

    qids = {info[t]["qid"] for t in titles if info.get(t) and info[t]["qid"]}
    ents = entities(qids, "claims|labels|descriptions|aliases|sitelinks")
    print(f"wikidata node entities: {len(ents)}")
    dump("wd_nodes.json", ents)

    person_q = set()
    for e in ents.values():
        for pid in PERSON_PROPS:
            person_q.update(claim_ids(e, pid))
    pinfo, pnorm, _ = page_info(S["people_titles"])
    for t in S["people_titles"]:
        e = pinfo.get(resolve(t, pnorm))
        if e and not e["missing"] and e["qid"]:
            person_q.add(e["qid"])
        else:
            print("PERSON MISSING:", t)
    pents = {q: e for q, e in entities(person_q, "claims|labels|descriptions|aliases|sitelinks").items()
             if "Q5" in claim_ids(e, "P31")}
    print(f"people: {len(pents)}")
    dump("wd_people.json", pents)


if __name__ == "__main__":
    main()
