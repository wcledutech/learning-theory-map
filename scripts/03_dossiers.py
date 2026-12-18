# -*- coding: utf-8 -*-
"""Build per-node dossiers (lead text + relation-bearing sentences) for relation extraction.

Usage: python -I 03_dossiers.py <data_dir> [n_batches]
Reads <data_dir>/selected.json and <data_dir>/raw/*.json.
Writes <data_dir>/node_index.json, <data_dir>/aliases.json and <data_dir>/dossiers/batch_K.json.
"""
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
DATA = sys.argv[1]
N_BATCHES = int(sys.argv[2]) if len(sys.argv) > 2 else 5
RAW = os.path.join(DATA, "raw")
OUT = os.path.join(DATA, "dossiers")
os.makedirs(OUT, exist_ok=True)

SKIP_SECTIONS = {"see also", "references", "further reading", "external links", "notes", "bibliography",
                 "sources", "works", "publications", "selected works", "selected publications",
                 "citations", "footnotes", "works cited", "books", "awards", "honors", "honours",
                 "personal life", "early life"}
GENERIC = {"learning", "memory", "practice", "mindset", "schema", "flow", "transfer", "motivation",
           "attention", "intelligence", "education", "teaching", "pedagogy", "theory", "model",
           "knowledge", "skill", "skills", "assessment", "feedback", "play", "experience", "behavior",
           "behaviour", "cognition", "instruction", "curriculum", "training", "school", "student",
           "students", "teacher", "teachers", "concept", "development", "psychology", "habit",
           "reinforcement theory", "e-learning", "self", "need", "needs", "goal", "goals", "drive"}
CUES = re.compile(r"\b(based on|builds? on|built on|extend(s|ed)?|extension|derived|derives|draws on|drew on|"
                  r"influenc\w*|inspired|proposed|introduced|coined|developed|formulated|originat\w*|"
                  r"critici[sz]\w*|critique|reject\w*|in contrast|contrast\w*|oppos\w*|alternative to|"
                  r"challeng\w*|part of|component|includes?|consists? of|subset|type of|form of|"
                  r"applied|application|implement\w*|precursor|successor|predecessor|response to|reaction)\b",
                  re.I)


YEAR = re.compile(r"\b(18|19|20)\d{2}\b")


def load(name):
    with open(os.path.join(RAW, name), encoding="utf-8") as f:
        return json.load(f)


def slug(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def sections(txt):
    """Split TextExtracts plain text (wiki section format) into [(heading, body)]."""
    out, head, buf = [], "", []
    for line in txt.split("\n"):
        m = re.match(r"^(=+)\s*(.*?)\s*\1\s*$", line)
        if m:
            out.append((head, "\n".join(buf)))
            head, buf = m.group(2), []
        else:
            buf.append(line)
    out.append((head, "\n".join(buf)))
    return out


def sentences(body):
    out = []
    for para in body.split("\n"):
        para = para.strip()
        if len(para) < 40:
            continue
        for s in re.split(r"(?<=[.!?])[\"”)]?\s+(?=[A-Z0-9\"“(])", para):
            s = s.strip()
            if 30 <= len(s):
                out.append(s)
    return out


def cap_words(s, n):
    w = s.split()
    return s if len(w) <= n else " ".join(w[:n]) + " …"


def main():
    sel = json.load(open(os.path.join(DATA, "selected.json"), encoding="utf-8"))["nodes"]
    text, redirects = load("text.json"), load("redirects.json")
    wd_nodes, wd_people, pageinfo = load("wd_nodes.json"), load("wd_people.json"), load("pageinfo.json")

    # ---- node index (theories/concepts) and people
    nodes = []
    for n in sel:
        art = None if n.get("lit") else n.get("host") or n["title"]
        pi = pageinfo.get(art) or {} if art else {}
        qid = None if n.get("host") or n.get("lit") else pi.get("qid")
        ent = wd_nodes.get(qid, {}) if qid else {}
        desc = n.get("desc") or (pi.get("desc") if not n.get("host") else None) \
            or ent.get("descriptions", {}).get("en", {}).get("value")
        nodes.append({**n, "id": n.get("id") or slug(n["title"]), "article": art, "qid": qid,
                      "zhwiki": None if n.get("host") else pi.get("zh"), "desc": desc})
    people = []
    for q, e in wd_people.items():
        enwiki = e.get("sitelinks", {}).get("enwiki", {}).get("title")
        en = e.get("labels", {}).get("en", {}).get("value") or enwiki or next(iter(e.get("labels", {}).values()), {}).get("value") or q
        people.append({"id": "p-" + slug(en), "qid": q, "en": en, "enwiki": enwiki})

    # ---- aliases used to spot mentions of other nodes inside sentences
    alias = {}

    def add(term, nid, case=False):
        term = term.strip()
        if len(term) < 4 or term.lower() in GENERIC:
            return
        key = term if case else term.lower()
        alias.setdefault((key, case), set()).add(nid)

    for n in nodes:
        add(n["title"], n["id"])
        add(re.sub(r"\s*\(.*?\)\s*$", "", n["title"]), n["id"])
        for m in n.get("match", []):
            add(m, n["id"])
        if not n.get("host"):
            for r in redirects.get(n["article"], []):
                if not r.get("fragment"):
                    add(re.sub(r"\s*\(.*?\)\s*$", "", r["title"]), n["id"])
            ent = wd_nodes.get(n["qid"], {}) if n["qid"] else {}
            for a in ent.get("aliases", {}).get("en", []):
                add(a["value"], n["id"])
    for p in people:
        add(p["en"], p["id"])
        if p["enwiki"]:
            add(re.sub(r"\s*\(.*?\)\s*$", "", p["enwiki"]), p["id"])
        sur = p["en"].split()[-1] if p["en"].split() else ""
        if len(sur) >= 4 and sur[0].isupper():
            add(sur, p["id"], case=True)
    pats = []
    for (term, case), ids in alias.items():
        pats.append((re.compile(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", 0 if case else re.I), sorted(ids)))
    print(f"nodes {len(nodes)}, people {len(people)}, alias patterns {len(pats)}")

    def mentions(s):
        found = set()
        for rx, ids in pats:
            if rx.search(s):
                found.update(ids)
        return found

    # ---- dossiers
    dossiers = []
    for n in nodes:
        if n.get("lit"):
            continue
        txt = text.get(n["article"], "")
        secs = sections(txt)
        if n.get("host"):
            terms = [t.lower() for t in n.get("match", [])]
            hit = [b for h, b in secs if any(t in h.lower() for t in terms)]
            lead_src = hit[0] if hit else next((b for h, b in secs if any(t in b.lower() for t in terms)), "")
        else:
            lead_src = secs[0][1] if secs else ""
        lead = cap_words(" ".join(lead_src.split()), 230)
        scored = []
        for idx, (h, body) in enumerate(secs):
            if h.lower() in SKIP_SECTIONS:
                continue
            for s in sentences(body):
                if n.get("host") and not any(t.lower() in s.lower() for t in n.get("match", [])) \
                        and not any(t.lower() in h.lower() for t in n.get("match", [])):
                    continue
                ms = mentions(s) - {n["id"]}
                ctx = bool(CUES.search(s) or YEAR.search(s))
                if not ms and not (n.get("host") or ctx):
                    continue
                score = len(ms) + (2 if CUES.search(s) else 0) + (1 if idx == 0 else 0) + (3 if n.get("host") else 0) - (4 if not ms else 0)
                scored.append((score, len(scored), s, sorted(ms)))
        top = sorted(scored, key=lambda x: (-x[0], x[1]))[:18]
        top.sort(key=lambda x: x[1])
        ent = wd_nodes.get(n["qid"], {}) if n["qid"] else {}
        zh_labels = {k: v["value"] for k, v in ent.get("labels", {}).items() if k.startswith("zh")}
        zh_alias = sorted({a["value"] for k, v in ent.get("aliases", {}).items() if k.startswith("zh") for a in v})
        dossiers.append({
            "id": n["id"], "title": n["title"], "source_article": n["article"],
            "section_level": bool(n.get("host")), "lane": n["lane"], "type": n["type"], "desc": n["desc"],
            "zh_candidates": {"zhwiki_title": n["zhwiki"], "wikidata_labels": zh_labels, "wikidata_aliases": zh_alias},
            "lead": lead,
            "sentences": [{"s": cap_words(s, 70), "mentions": ms} for _, _, s, ms in top],
        })

    # ---- batches grouped by lane order, roughly equal size
    order = {k: i for i, k in enumerate(["behaviorism", "cognitivism", "constructivism", "sociocultural",
                                         "experiential", "motivation", "instructional", "edtech"])}
    dossiers.sort(key=lambda d: (order.get(d["lane"], 99), d["title"]))
    size = -(-len(dossiers) // N_BATCHES)
    for k in range(N_BATCHES):
        part = dossiers[k * size:(k + 1) * size]
        if part:
            with open(os.path.join(OUT, f"batch_{k + 1}.json"), "w", encoding="utf-8") as f:
                json.dump(part, f, ensure_ascii=False, indent=1)
            print(f"batch_{k + 1}: {len(part)} nodes, {sum(len(d['sentences']) for d in part)} sentences, "
                  f"{sum(len(json.dumps(d, ensure_ascii=False)) for d in part) // 1000} kB")
    index = {"nodes": [{"id": n["id"], "en": n["title"], "lane": n["lane"], "type": n["type"],
                        "desc": n["desc"]} for n in nodes],
             "people": [{"id": p["id"], "en": p["en"]} for p in sorted(people, key=lambda p: p["en"])]}
    with open(os.path.join(DATA, "node_index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    with open(os.path.join(DATA, "nodes_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"nodes": nodes, "people": people}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
