# -*- coding: utf-8 -*-
"""Merge Wikidata, See also and AI-extracted relations into the site's data files and lay out the graph.

Usage: python 04_build.py <data_dir> <site_dir>   (needs networkx)
Reads <data_dir>/candidates.json, nodes_meta.json, raw/*.json, dossiers/*.json, extract/*.out.json,
refs/refs_final.json, refs/node_refs.json, refs/people.json, refs/refs.json (abstracts, from 05_refs.py),
translate/notes_en.json, overrides.json, name_en.json, person_zh.json and method*.json.
Writes <site_dir>/data/nodes.json, edges.json, meta.json.
"""
import collections
import datetime
import glob
import json
import math
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wiki import EN, WD, chunks, claim_ids, claim_year, get, label, log, page_info, query_all, resolve, set_cache  # noqa: E402,E501
import networkx as nx  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
DATA, SITE = sys.argv[1], sys.argv[2]
RAW = os.path.join(DATA, "raw")
OUTD = os.path.join(SITE, "data")
os.makedirs(OUTD, exist_ok=True)
set_cache(os.path.join(DATA, "cache"))
LANES = ["behaviorism", "cognitivism", "constructivism", "sociocultural", "experiential", "motivation",
         "instructional", "edtech"]
KINDS = {"paradigm", "theory", "concept", "pedagogy"}
TYPES = {"builds_on", "contrasts", "has_concept", "applied_as", "is_a", "related"}
LINK = re.compile(r"\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|[^\[\]]*)?\]\]")


def jl(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def slug(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def norm_ws(s):
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def norm_title(t):
    t = re.sub(r"\s+", " ", t.split("#")[0].replace("_", " ")).strip()
    return t[:1].upper() + t[1:] if t else t


def norm_name(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace(".", " ")
    return " ".join(s.split())


NAME_EN = {}


def en_names(s):
    """Write people's names in English inside Chinese text (longest Chinese name first)."""
    if not s:
        return s
    for zh in sorted(NAME_EN, key=len, reverse=True):
        s = s.replace(zh, NAME_EN[zh])
    s = re.sub(r"(?<=[\u4e00-\u9fff])(?=[A-Za-zÀ-ÿ])|(?<=[A-Za-zÀ-ÿ.])(?=[\u4e00-\u9fff])", " ", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def write_lines(path, arr):
    with open(path, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in arr) + "\n]\n")


def entities(ids):
    ents = {}
    for batch in chunks(sorted(set(ids))):
        d = get(WD, {"action": "wbgetentities", "ids": "|".join(batch),
                     "props": "claims|labels|aliases|sitelinks", "sitefilter": "enwiki|zhwiki",
                     "languages": "en|zh|zh-hans|zh-cn|zh-hant|zh-tw|zh-hk"})
        ents.update(d.get("entities", {}))
    return ents


def main():
    meta = jl(os.path.join(DATA, "nodes_meta.json"))
    nodes = {n["id"]: n for n in meta["nodes"]}
    people = {p["id"]: p for p in meta["people"]}
    wd_nodes, wd_people = jl(os.path.join(RAW, "wd_nodes.json")), jl(os.path.join(RAW, "wd_people.json"))
    wikitext, redirects = jl(os.path.join(RAW, "wikitext.json")), jl(os.path.join(RAW, "redirects.json"))
    cands = {c["title"]: c for c in jl(os.path.join(DATA, "candidates.json"))}
    dossiers = {d["id"]: d for f in sorted(glob.glob(os.path.join(DATA, "dossiers", "batch_*.json"))) for d in jl(f)}
    ext = {}
    for f in sorted(glob.glob(os.path.join(DATA, "extract", "batch_*.out.json"))):
        for o in jl(f):
            ext[o["id"]] = o
    xp = os.path.join(DATA, "extract", "extra.out.json")
    extra = jl(xp) if os.path.exists(xp) else []
    for o in extra:
        if o.get("zh"):
            ext[o["id"]] = {**{k: v for k, v in o.items() if k != "relations"}, "relations": []}
    text = jl(os.path.join(RAW, "text.json"))
    refs = jl(os.path.join(DATA, "refs", "refs_final.json"))
    rp = os.path.join(DATA, "refs", "refs.json")  # abstracts; written by 05_refs.py, not kept in git
    if not os.path.exists(rp):
        sys.exit(f"{rp} is missing: run 05_refs.py first (it fetches the abstracts used to check quotes)")
    abstracts = {doi: r.get("abstract") or "" for doi, r in jl(rp).items()}
    node_refs = jl(os.path.join(DATA, "refs", "node_refs.json"))
    refpeople = jl(os.path.join(DATA, "refs", "people.json"))
    np_ = os.path.join(DATA, "translate", "notes_en.json")
    notes_en = jl(np_) if os.path.exists(np_) else {}
    ov_path = os.path.join(DATA, "overrides.json")
    for nid, fields in (jl(ov_path) if os.path.exists(ov_path) else {}).items():
        if nid in ext:
            ext[nid].update(fields)
    NAME_EN.update(jl(os.path.join(DATA, "name_en.json")))
    pzh_path = os.path.join(DATA, "person_zh.json")
    person_zh = jl(pzh_path) if os.path.exists(pzh_path) else {}
    st = collections.Counter()
    print(f"nodes {len(nodes)}, extracted {len(ext)}, missing extraction: {[i for i in nodes if i not in ext]}")

    # ---------- people named by the extraction but not yet known
    pid_by_q = {p["qid"]: pid for pid, p in people.items()}
    new_names = sorted({pr[4:].strip() for o in ext.values() for pr in o.get("proposers", [])
                        if isinstance(pr, str) and pr.startswith("new:")})
    name_to_pid = {}
    if new_names:
        info, norm, _ = page_info(new_names)
        q2name = {}
        for nm_ in new_names:
            e = info.get(resolve(nm_, norm))
            if e and not e["missing"] and e["qid"]:
                q2name[e["qid"]] = nm_
            else:
                log(f"  proposer not on enwiki: {nm_}")
        for q, e in entities(q2name).items():
            if "Q5" not in claim_ids(e, "P31"):
                log(f"  proposer is not a person on Wikidata: {q2name[q]}")
                continue
            if q not in pid_by_q:
                en = e.get("labels", {}).get("en", {}).get("value") or q2name[q]
                pid = "p-" + slug(en)
                people[pid] = {"id": pid, "qid": q, "en": en,
                               "enwiki": e.get("sitelinks", {}).get("enwiki", {}).get("title")}
                wd_people[q] = e
                pid_by_q[q] = pid
            name_to_pid[q2name[q]] = pid_by_q[q]

    for pid, p in refpeople["lit_people"].items():
        people.setdefault(pid, {"id": pid, "qid": None, "en": p["en"], "enwiki": None, "lit": True,
                                "zh": p["zh"], "refs": [p["ref"]]})
    en2pid = {norm_name(p["en"]): pid for pid, p in people.items()}

    # ---------- edges
    edges = {}

    def add(s, t, typ, src, note=None, ev=None, conf=None, note_en=None):
        if s == t:
            return
        if typ == "related" and s > t:
            s, t = t, s
        e = edges.setdefault((s, t, typ), {"s": s, "t": t, "type": typ, "src": [], "note": None, "note_en": None,
                                           "ev": [], "conf": None})
        for x in ([src] if isinstance(src, str) else src):
            if x not in e["src"]:
                e["src"].append(x)
        if note and not e["note"]:
            e["note"], e["note_en"] = note, note_en
        if ev and ev not in e["ev"]:
            e["ev"].append(ev)
        if conf and e["conf"] != "high":
            e["conf"] = conf

    for nid, o in ext.items():
        if nid not in nodes:
            st["extraction for unknown node"] += 1
            continue
        hay = norm_ws(text.get(nodes[nid].get("article") or "", ""))
        for r in o.get("relations", []):
            t, typ = r.get("target"), r.get("type")
            if t not in nodes or typ not in TYPES or t == nid:
                st["ai: bad target or type"] += 1
                log(f"  bad relation {nid} -> {t} ({typ})")
                continue
            q = re.sub(r"\s*…\s*$", "", (r.get("quote_start") or "").strip())
            if len(q) >= 12 and norm_ws(q) in hay:
                add(nid, t, typ, "ai", r.get("note_zh"), {"a": nodes[nid]["article"], "q": q}, r.get("conf"),
                    notes_en.get(f"{nid}|{t}|{typ}"))
                st["ai: kept"] += 1
            else:
                st["ai: quote not found, dropped"] += 1
                log(f"  unverified quote {nid} -> {t}: {q[:70]!r}")
        for pr in o.get("proposers", []):
            pid = pr if pr in people else (name_to_pid.get(pr[4:].strip()) or en2pid.get(norm_name(pr[4:]))) \
                if str(pr).startswith("new:") else None
            if pid:
                add(nid, pid, "proposed", "ai")
            else:
                st["proposer unresolved"] += 1
                log(f"  proposer unresolved for {nid}: {pr}")

    for o in extra:
        for r in o.get("relations", []):
            s_, t, typ, ev = r.get("from"), r.get("to"), r.get("type"), r.get("evidence") or {}
            if s_ not in nodes or t not in nodes or s_ == t or typ not in TYPES or o["id"] not in (s_, t):
                st["extra: bad relation"] += 1
                log(f"  bad extra relation {s_} -> {t} ({typ})")
                continue
            q = re.sub(r"\s*…\s*$", "", (ev.get("quote_start") or "").strip())
            if ev.get("kind") == "wiki":
                hay, evd, srcs = norm_ws(text.get(ev.get("article") or "", "")), {"a": ev.get("article"), "q": q}, ("ai",)
            elif ev.get("kind") == "lit":
                hay = norm_ws(abstracts.get(ev.get("doi") or "", ""))
                evd, srcs = {"doi": ev.get("doi"), "q": q}, ("ai", "lit")
            else:
                st["extra: no evidence"] += 1
                continue
            if len(q) >= 12 and norm_ws(q) in hay:
                add(s_, t, typ, srcs, r.get("note_zh"), evd, r.get("conf"), r.get("note_en"))
                st["extra: kept " + ev["kind"]] += 1
            else:
                st["extra: quote not found, dropped"] += 1
                log(f"  unverified extra quote {s_} -> {t}: {q[:70]!r}")
    for pid, p in refpeople["lit_people"].items():
        for nid in p["nodes"]:
            if nid in nodes:
                add(nid, pid, "proposed", "lit", ev={"doi": p["ref"]})
    for nid, names in refpeople["wiki_proposers"].items():
        for nm_ in names:
            pid = en2pid.get(norm_name(nm_))
            if pid and nid in nodes:
                add(nid, pid, "proposed", "lit", ev={"doi": node_refs[nid][0]})

    q2node = {n["qid"]: nid for nid, n in nodes.items() if n.get("qid")}
    for nid, n in nodes.items():
        e = wd_nodes.get(n.get("qid") or "", {})
        for p in ("P61", "P170", "P50"):
            for q in claim_ids(e, p):
                if q in pid_by_q:
                    add(nid, pid_by_q[q], "proposed", "wikidata")
        for p, typ, rev in (("P279", "is_a", 0), ("P1269", "is_a", 0), ("P361", "has_concept", 1),
                            ("P527", "has_concept", 0), ("P144", "builds_on", 0), ("P737", "builds_on", 0),
                            ("P941", "builds_on", 0), ("P461", "contrasts", 0), ("P460", "related", 0)):
            for q in claim_ids(e, p):
                if q in q2node and q2node[q] != nid:
                    s, t = (q2node[q], nid) if rev else (nid, q2node[q])
                    add(s, t, typ, "wikidata")
    for q, e in wd_people.items():
        if q not in pid_by_q:
            continue
        for p in ("P737", "P1066", "P184"):
            for q2 in claim_ids(e, p):
                if q2 in pid_by_q:
                    add(pid_by_q[q], pid_by_q[q2], "influenced", "wikidata")
        for p in ("P802", "P185"):
            for q2 in claim_ids(e, p):
                if q2 in pid_by_q:
                    add(pid_by_q[q2], pid_by_q[q], "influenced", "wikidata")

    # See also: corroborates an existing typed relation, otherwise becomes a "related" edge
    title2node = {}
    for nid, n in nodes.items():
        if n.get("host"):
            for m in n.get("match", []):
                title2node.setdefault(norm_title(m), nid)
            continue
        if n.get("lit"):
            continue
        title2node[n["article"]] = nid
        for r in redirects.get(n["article"], []):
            if not r.get("fragment"):
                title2node.setdefault(r["title"], nid)
    typed = collections.defaultdict(list)
    for k, e in edges.items():
        if e["type"] != "related":
            typed[frozenset((e["s"], e["t"]))].append(k)
    for nid, n in nodes.items():
        if n.get("host") or n.get("lit"):
            continue
        m = re.search(r"^==\s*See also\s*==\s*$(.*?)(?=^==[^=]|\Z)", wikitext.get(n["article"], ""), re.M | re.S | re.I)
        for lk in LINK.findall(m.group(1) if m else ""):
            t = title2node.get(norm_title(lk))
            if not t or t == nid:
                continue
            st["see also links between nodes"] += 1
            ks = typed.get(frozenset((nid, t)))
            if ks:
                for k in ks:
                    if "see_also" not in edges[k]["src"]:
                        edges[k]["src"].append("see_also")
            else:
                add(nid, t, "related", "see_also")

    # keep people who proposed at least one node; drop the rest and their influence edges
    keep_p = {e["t"] for e in edges.values() if e["type"] == "proposed"}
    for k in [k for k, e in edges.items() if e["type"] == "influenced" and not (e["s"] in keep_p and e["t"] in keep_p)]:
        del edges[k]
    people = {pid: p for pid, p in people.items() if pid in keep_p}

    # ---------- people data: years, Chinese names, pageviews
    pv_people = {}
    titles = [p["enwiki"] for p in people.values() if p.get("enwiki")]
    for batch in chunks(sorted(titles)):
        for d in query_all(EN, {"action": "query", "titles": "|".join(batch), "prop": "pageviews", "pvipdays": "60"}):
            for pg in d.get("query", {}).get("pages", []):
                if pg.get("pageviews"):
                    pv_people[pg["title"]] = sum(x for x in pg["pageviews"].values() if x)
    out_nodes, missing_zh = [], []
    for pid, p in sorted(people.items()):
        if p.get("lit"):
            out_nodes.append({"id": pid, "zh": p.get("zh") or person_zh.get(pid), "en": p["en"], "kind": "person",
                              "lit": True, "refs": p.get("refs")})
            continue
        e = wd_people.get(p["qid"], {})
        zh = person_zh.get(pid)
        if not zh:
            missing_zh.append(f'"{pid}": "{label(e) or ""}",  # {p["en"]}')
        out_nodes.append({"id": pid, "zh": zh or label(e) or p["en"], "en": p["en"], "kind": "person",
                          "born": claim_year(e, "P569"), "died": claim_year(e, "P570"),
                          "pv": pv_people.get(p.get("enwiki"), 0), "wiki": p.get("enwiki"),
                          "zhwiki": e.get("sitelinks", {}).get("zhwiki", {}).get("title"), "qid": p["qid"]})
    if missing_zh:
        print("PEOPLE WITHOUT CURATED CHINESE NAME (Wikidata label shown):\n  " + "\n  ".join(missing_zh))

    stripped = collections.Counter(re.sub(r"\s*\(.*?\)\s*$", "", n["title"]) for n in nodes.values())
    for nid, n in nodes.items():
        o = ext.get(nid, {})
        en = re.sub(r"\s*\(.*?\)\s*$", "", n["title"])
        if stripped[en] > 1:
            en = n["title"]
        kind = o.get("type") if o.get("type") in KINDS else n["type"]
        if kind != n["type"]:
            log(f"  type changed by extraction: {nid} {n['type']} -> {kind}")
        if o.get("lane") and o["lane"] != n["lane"]:
            log(f"  extraction suggests lane {o['lane']} for {nid} (kept {n['lane']})")
        e = wd_nodes.get(n.get("qid") or "", {})
        alt = [a for a in (o.get("zh_alt") or []) if a and a != o.get("zh")][:6]
        out_nodes.append({"id": nid, "zh": o.get("zh") or label(e) or None, "en": en, "alt": alt, "kind": kind,
                          "lane": n["lane"], "year": o.get("year") if isinstance(o.get("year"), int) else None,
                          "def": en_names(o.get("def_zh")), "defEn": o.get("def_en"),
                          "pv": 0 if n.get("host") or n.get("lit") else cands.get(n["title"], {}).get("pv60", 0),
                          "wiki": None if n.get("host") or n.get("lit") else n["article"], "host": n.get("host"),
                          "lit": bool(n.get("lit")) or None, "refs": node_refs.get(nid),
                          "zhwiki": n.get("zhwiki"), "qid": n.get("qid")})

    # ---------- layout: theories first (pulled to one anchor per lane), then people around their theories
    weight = {"builds_on": 1.0, "has_concept": 1.0, "applied_as": .9, "is_a": 1.0, "contrasts": .7,
              "proposed": 1.0, "influenced": .3, "related": .3}
    lane_of = {n["id"]: n.get("lane") for n in out_nodes if n["kind"] != "person"}
    rnd = random.Random(7)
    G, init, fixed = nx.Graph(), {}, []
    for i, l in enumerate(LANES):
        a = 2 * math.pi * i / len(LANES) - math.pi / 2
        G.add_node("@" + l)
        init["@" + l] = (1.6 * math.cos(a), math.sin(a))
        fixed.append("@" + l)
    for nid, l in lane_of.items():
        G.add_edge(nid, "@" + l, weight=3.0)
        ax, ay = init["@" + l]
        init[nid] = (ax * .8 + rnd.uniform(-.15, .15), ay * .8 + rnd.uniform(-.15, .15))
    for e in edges.values():
        if e["s"] in lane_of and e["t"] in lane_of:
            w = weight[e["type"]] * (1.0 if lane_of[e["s"]] == lane_of[e["t"]] else .22)
            G.add_edge(e["s"], e["t"], weight=max(w, G.get_edge_data(e["s"], e["t"], {}).get("weight", 0)))
    pos = nx.spring_layout(G, pos=init, fixed=fixed, k=.15, iterations=700, weight="weight", seed=7)
    H = nx.Graph()
    H.add_nodes_from(lane_of)
    init2 = {nid: pos[nid] for nid in lane_of}
    for e in edges.values():
        if e["type"] in ("proposed", "influenced"):
            H.add_edge(e["s"], e["t"], weight=weight[e["type"]])
    for n in out_nodes:
        if n["kind"] == "person":
            nb = [pos[x] for x in H.neighbors(n["id"]) if x in lane_of] if n["id"] in H else []
            cx = sum(p[0] for p in nb) / len(nb) if nb else 0
            cy = sum(p[1] for p in nb) / len(nb) if nb else 0
            init2[n["id"]] = (cx * 1.08 + rnd.uniform(-.06, .06), cy * 1.08 + rnd.uniform(-.06, .06))
            H.add_node(n["id"])
    pos.update(nx.spring_layout(H, pos=init2, fixed=list(lane_of), k=.09, iterations=300, weight="weight", seed=7))
    for n in out_nodes:
        n["x"], n["y"] = round(float(pos[n["id"]][0]), 4), round(float(pos[n["id"]][1]), 4)

    # ---------- write
    out_edges = []
    for e in edges.values():
        x = {"s": e["s"], "t": e["t"], "type": e["type"], "src": e["src"]}
        if e["note"]:
            x["note"] = en_names(e["note"])
        if e.get("note_en"):
            x["noteEn"] = e["note_en"]
        if e["ev"]:
            x["ev"] = e["ev"]
        if e["conf"]:
            x["conf"] = e["conf"]
        out_edges.append(x)
    out_nodes = [{k: v for k, v in n.items() if v not in (None, [], "")} for n in out_nodes]
    write_lines(os.path.join(OUTD, "nodes.json"), out_nodes)
    write_lines(os.path.join(OUTD, "edges.json"), out_edges)
    mfile = os.path.join(DATA, "method.json")
    method = jl(mfile) if os.path.exists(mfile) else []
    mfile_en = os.path.join(DATA, "method_en.json")
    method_en = jl(mfile_en) if os.path.exists(mfile_en) else []
    used = sorted({d for ds in node_refs.values() for d in ds} | {p["ref"] for p in refpeople["lit_people"].values()})
    with open(os.path.join(OUTD, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"built": datetime.date.today().isoformat(), "method": method, "methodEn": method_en,
                   "refs": {d: refs[d]["cite"] for d in used if d in refs},
                   "anchors": {l: [round(init["@" + l][0], 4), round(init["@" + l][1], 4)] for l in LANES}},
                  f, ensure_ascii=False, indent=1)

    th = [n for n in out_nodes if n["kind"] != "person"]
    deg = collections.Counter()
    for e in out_edges:
        deg[e["s"]] += 1
        deg[e["t"]] += 1
    print(f"nodes: {len(th)} theory/concept + {len(out_nodes) - len(th)} people; edges: {len(out_edges)}")
    print("by type:", dict(collections.Counter(e["type"] for e in out_edges)))
    print("by source:", dict(collections.Counter(s for e in out_edges for s in e["src"])))
    print("checks:", dict(st))
    print("isolated nodes:", [n["id"] for n in th if not deg[n["id"]]])
    print("no year:", [n["id"] for n in th if not n.get("year")])


if __name__ == "__main__":
    main()
