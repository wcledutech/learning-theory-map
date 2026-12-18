# -*- coding: utf-8 -*-
"""Dossiers for the second extraction round: new nodes, literature-only nodes, and nodes with key papers.

Usage: python -I 06_extra_dossiers.py <data_dir>
Reads nodes_meta.json, node_index.json, dossiers/batch_*.json, raw/text.json, refs/refs_final.json,
refs/node_refs.json and refs/refs.json (abstracts, written by 05_refs.py). Writes dossiers/extra.json.
"""
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
DATA = sys.argv[1]
NEW = {"self-concept": ["self-concept", "self concept"], "samr-model": ["SAMR"],
       "advance-organizer": ["advance organizer", "advance organiser"],
       "anchored-instruction": ["anchored instruction"],
       "cognitive-flexibility-theory": ["cognitive flexibility theory", "cognitive flexibility"]}
SKIP = {"see also", "references", "further reading", "external links", "notes", "bibliography", "sources",
        "citations", "footnotes", "works cited"}


def jl(p):
    with open(os.path.join(DATA, p), encoding="utf-8") as f:
        return json.load(f)


def sentences(txt):
    out, head = [], ""
    for line in txt.split("\n"):
        m = re.match(r"^(=+)\s*(.*?)\s*\1\s*$", line)
        if m:
            head = m.group(2).lower()
            continue
        line = line.strip()
        if head in SKIP or len(line) < 40:
            continue
        for s in re.split(r"(?<=[.!?])[\"”)]?\s+(?=[A-Z0-9\"“(])", line):
            if len(s.strip()) >= 30:
                out.append(s.strip())
    return out


def cap(s, n=70):
    w = s.split()
    return s if len(w) <= n else " ".join(w[:n]) + " …"


def main():
    meta = jl("nodes_meta.json")
    nodes = {n["id"]: n for n in meta["nodes"]}
    text = jl("raw/text.json")
    refs, node_refs = jl("refs/refs_final.json"), jl("refs/node_refs.json")
    abstracts = {doi: r.get("abstract") or "" for doi, r in jl("refs/refs.json").items()}
    base = {d["id"]: d for f in sorted(glob.glob(os.path.join(DATA, "dossiers", "batch_*.json")))
            for d in json.load(open(f, encoding="utf-8"))}
    sent_by_article = {n["article"]: sentences(text.get(n["article"], "")) for n in nodes.values()
                       if n.get("article") and not n.get("host")}
    terms = dict(NEW)
    for nid, n in nodes.items():
        if n.get("host"):
            terms[nid] = n.get("match", [])
    targets = list(NEW) + [k for k in node_refs if k not in NEW]
    out = []
    for nid in targets:
        n = nodes[nid]
        d = {"id": nid, "title": n["title"], "lane": n["lane"], "type": n["type"],
             "status": "new" if nid in NEW else "existing",
             "source": "literature only" if n.get("lit") else
                       ("section of Wikipedia article " + n["host"]) if n.get("host") else "Wikipedia article " + n["article"],
             "papers": [{"doi": doi, "cite": refs[doi]["cite"], "abstract": abstracts.get(doi, "")}
                        for doi in node_refs.get(nid, [])]}
        if nid == "self-concept":
            b = base.get(nid, {})
            d["own_article"] = n["article"]
            d["lead"] = b.get("lead", "")
            d["sentences"] = b.get("sentences", [])
        if nid in terms and terms[nid]:
            rx = re.compile("|".join(r"(?<![\w-])" + re.escape(t) + r"(?![\w-])" for t in terms[nid]),
                            0 if nid == "samr-model" else re.I)
            inc = []
            for oid, o in nodes.items():
                art = o.get("article")
                if oid == nid or not art or o.get("host") or art == n.get("host") or art == n.get("article"):
                    continue
                for s in sent_by_article.get(art, []):
                    if rx.search(s):
                        inc.append({"from": oid, "article": art, "s": cap(s)})
            d["incoming"] = inc[:15]
        out.append(d)
        print(f"{nid}: papers {len(d['papers'])} (abstracts {sum(1 for p in d['papers'] if p['abstract'])}), "
              f"incoming {len(d.get('incoming', []))}, own sentences {len(d.get('sentences', []))}")
    with open(os.path.join(DATA, "dossiers", "extra.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
