# -*- coding: utf-8 -*-
"""Gather candidate English Wikipedia articles for the learning-theory map and score them.

Usage: python -I 01_candidates.py <data_dir>
Writes <data_dir>/candidates.json and <data_dir>/candidates.tsv (sorted by score, for screening).
"""
import collections
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wiki import EN, chunks, log, page_info, query_all, resolve, set_cache, sparql  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
DATA = sys.argv[1]
os.makedirs(DATA, exist_ok=True)

HUBS = ["Learning theory (education)", "Educational psychology", "Instructional theory", "Learning sciences"]
CATS = {"Category:Learning theory (education)": 1, "Category:Education theory": 1,
        "Category:Educational psychology": 0, "Category:Learning methods": 0,
        "Category:Instructional design": 0, "Category:Motivational theories": 0}
CORE = [
    "Behaviorism", "Cognitivism (psychology)", "Constructivism (philosophy of education)",
    "Social constructivism", "Connectivism", "Situated learning", "Experiential learning",
    "Social learning theory", "Social cognitive theory", "Cognitive load theory",
    "Self-determination theory", "Zone of proximal development", "Instructional scaffolding",
    "Andragogy", "Transformative learning", "Bloom's taxonomy", "Theory of multiple intelligences",
    "Self-regulated learning", "Technological pedagogical content knowledge", "SAMR",
    "Technology acceptance model", "Unified theory of acceptance and use of technology",
    "Community of inquiry", "Expectancy-value theory", "Self-efficacy", "Flow (psychology)",
    "Cognitive apprenticeship", "Activity theory", "Community of practice",
    "Legitimate peripheral participation", "Mastery learning", "Metacognition",
    "Universal Design for Learning", "Problem-based learning", "Inquiry-based learning",
    "Flipped classroom", "Desirable difficulty", "Testing effect", "Formative assessment",
    "First Principles of Instruction", "ADDIE model", "Conversation theory", "Distributed cognition",
    "Embodied cognition", "Transfer of learning", "Mindset", "Practice (learning method)",
    "Discovery learning", "Programmed learning", "Operant conditioning", "Classical conditioning",
    "Schema (psychology)", "Working memory", "Meaningful learning", "Spacing effect",
    "Genetic epistemology", "Piaget's theory of cognitive development", "Humanistic psychology",
    "Maslow's hierarchy of needs", "Critical pedagogy", "Progressive education",
    "Collaborative learning", "Cooperative learning", "Active learning", "Direct instruction",
    "Learning styles", "Lev Vygotsky", "Jean Piaget",
]
# Wikidata classes that are never theory nodes (country, organisation, journal, list, software ...)
EXCLUDE_TYPES = {"Q6256", "Q3624078", "Q43229", "Q4830453", "Q3918", "Q2385804", "Q5633421",
                 "Q737498", "Q4167410", "Q13406463", "Q7397", "Q11424", "Q5398426", "Q1656682",
                 "Q41298", "Q7725634", "Q571", "Q47461344"}


def links_of(title):
    out = set()
    for d in query_all(EN, {"action": "query", "titles": title, "prop": "links", "pllimit": "max",
                            "plnamespace": "0", "redirects": "1"}):
        for p in d.get("query", {}).get("pages", []):
            out.update(l["title"] for l in p.get("links", []))
    return out


def cat_members(cat, depth):
    pages, subs = set(), set()
    for d in query_all(EN, {"action": "query", "list": "categorymembers", "cmtitle": cat,
                            "cmlimit": "max", "cmtype": "page|subcat"}):
        for m in d.get("query", {}).get("categorymembers", []):
            (pages if m["ns"] == 0 else subs).add(m["title"])
    if depth > 0:
        for s in sorted(subs):
            pages |= cat_members(s, depth - 1)[0]
    return pages, subs


def main():
    set_cache(os.path.join(DATA, "cache"))
    src = collections.defaultdict(set)
    for h in HUBS:
        ls = links_of(h)
        print(f"hub {h}: {len(ls)} links")
        for t in ls:
            src[t].add("hub:" + h)
        src[h].add("hub-self")
    for c, depth in CATS.items():
        ps, subs = cat_members(c, depth)
        print(f"{c}: {len(ps)} pages (depth {depth}); subcats: {sorted(subs)}")
        for t in ps:
            src[t].add("cat:" + c.split(":", 1)[1])
    for t in CORE:
        src[t].add("core")

    log(f"stage: page info for {len(src)} titles")
    info, norm, frag = page_info(list(src))
    cands = {}
    for t, s in src.items():
        rt = resolve(t, norm)
        e = info.get(rt)
        if not e or e["missing"] or e["disamb"]:
            if "core" in s:
                print(f"   core title unresolved: {t}")
            continue
        c = cands.setdefault(rt, {**e, "title": rt, "sources": set(), "via": set()})
        c["sources"] |= s
        if rt != t:
            c["via"].add(t + ("#" + frag[t] if t in frag else ""))
    print(f"resolved candidates: {len(cands)}")

    log("stage: backlinks")
    back = set()
    targets = HUBS + ["Learning theory", "Learning theories"]
    for batch in chunks(sorted(cands)):
        for d in query_all(EN, {"action": "query", "titles": "|".join(batch), "prop": "links",
                                "pltitles": "|".join(targets), "pllimit": "max"}):
            for p in d.get("query", {}).get("pages", []):
                if p.get("links"):
                    back.add(p["title"])

    log("stage: pageviews")
    pv = {}
    for batch in chunks(sorted(cands)):
        for d in query_all(EN, {"action": "query", "titles": "|".join(batch), "prop": "pageviews",
                                "pvipdays": "60"}):
            for p in d.get("query", {}).get("pages", []):
                v = p.get("pageviews")
                if v:
                    pv[p["title"]] = sum(x for x in v.values() if x)

    log("stage: wikidata types")
    p31 = collections.defaultdict(set)
    qids = sorted({c["qid"] for c in cands.values() if c["qid"]})
    for batch in chunks(qids, 250):
        rows = sparql("SELECT ?i ?t WHERE { VALUES ?i { " + " ".join("wd:" + q for q in batch)
                      + " } ?i wdt:P31 ?t }")
        for r in rows:
            p31[r["i"]["value"].rsplit("/", 1)[1]].add(r["t"]["value"].rsplit("/", 1)[1])

    out = []
    for t, c in cands.items():
        types = p31.get(c["qid"], set())
        hubs = sorted(s[4:] for s in c["sources"] if s.startswith("hub:"))
        cats = sorted(s[4:] for s in c["sources"] if s.startswith("cat:"))
        score = ((3 if "core" in c["sources"] else 0) + 1.5 * len(hubs)
                 + (2 if "Learning theory (education)" in cats else 0) + len(cats)
                 + (1 if t in back else 0) + math.log10(pv.get(t, 0) + 1) / 2)
        out.append({"title": t, "qid": c["qid"], "zh": c["zh"], "desc": c["desc"],
                    "human": "Q5" in types, "excluded": bool(types & EXCLUDE_TYPES),
                    "types": sorted(types), "hubs": hubs, "cats": cats, "core": "core" in c["sources"],
                    "backlink": t in back, "pv60": pv.get(t, 0), "via": sorted(c["via"]),
                    "score": round(score, 2)})
    out.sort(key=lambda r: -r["score"])
    with open(os.path.join(DATA, "candidates.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    with open(os.path.join(DATA, "candidates.tsv"), "w", encoding="utf-8") as f:
        for r in out:
            flag = ("P" if r["human"] else "") + ("X" if r["excluded"] else "")
            marks = ("C" if r["core"] else "-") + str(len(r["hubs"])) + ("L" if "Learning theory (education)" in r["cats"] else "-") \
                + ("E" if any(c != "Learning theory (education)" for c in r["cats"]) else "-") + ("B" if r["backlink"] else "-")
            f.write(f"{r['score']:.1f}\t{flag}\t{marks}\t{r['pv60']}\t{r['title']}\t{(r['desc'] or '')[:60]}\n")
    n_h = sum(r["human"] for r in out)
    n_x = sum(r["excluded"] and not r["human"] for r in out)
    print(f"people: {n_h}; excluded types: {n_x}; other: {len(out) - n_h - n_x}")


if __name__ == "__main__":
    main()
