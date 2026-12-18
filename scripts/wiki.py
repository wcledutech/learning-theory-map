# -*- coding: utf-8 -*-
"""Small helpers for the MediaWiki, Wikidata and SPARQL APIs: throttled, retrying, POST-based."""
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = os.environ.get("LTM_USER_AGENT", "LearningTheoryMap/1.0 (python-urllib)")  # Wikimedia asks for contact info: set LTM_USER_AGENT
EN = "https://en.wikipedia.org/w/api.php"
WD = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
_last = [0.0]
_stats = {"net": 0, "cache": 0}
CACHE = [None]


def set_cache(path):
    os.makedirs(path, exist_ok=True)
    CACHE[0] = path


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def _post(url, params, accept="application/json", pause=1.0):
    body = urllib.parse.urlencode(sorted(params.items())).encode("utf-8")
    fp = None
    if CACHE[0]:
        fp = os.path.join(CACHE[0], hashlib.sha1(url.encode() + b"?" + body).hexdigest() + ".json")
        if os.path.exists(fp):
            _stats["cache"] += 1
            with open(fp, encoding="utf-8") as f:
                return json.load(f)
    for attempt in range(8):
        wait = pause - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        req = urllib.request.Request(url, data=body, headers={
            "User-Agent": UA, "Accept": accept,
            "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            _stats["net"] += 1
            if _stats["net"] % 20 == 0:
                log(f"  ... {_stats['net']} requests ({_stats['cache']} from cache)")
            if fp:
                with open(fp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
            return data
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 7:
                raise
            ra = exc.headers.get("Retry-After")
            s = min(int(ra) if ra and ra.isdigit() else 8 * (attempt + 1), 120)
            log(f"  HTTP {exc.code} from {url.split('/')[2]}, retry in {s}s")
            time.sleep(s)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == 7:
                raise
            log(f"  network error {type(exc).__name__}: {exc}; retry")
            time.sleep(6 * (attempt + 1))


def get(url, params):
    p = dict(params)
    p.setdefault("format", "json")
    if url == EN:
        p.setdefault("formatversion", "2")
    return _post(url, p)


def sparql(query):
    d = _post(SPARQL, {"query": query, "format": "json"}, accept="application/sparql-results+json")
    return d["results"]["bindings"]


def query_all(url, params):
    cont = {}
    while True:
        d = get(url, {**params, **cont})
        if "error" in d:
            raise RuntimeError(d["error"])
        yield d
        if "continue" not in d:
            return
        cont = d["continue"]


def chunks(seq, n=50):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def page_info(titles):
    """Resolve titles, following redirects. Returns (info by final title, from->to map, from->fragment map)."""
    info, norm, frag = {}, {}, {}
    for batch in chunks(sorted(set(titles))):
        for d in query_all(EN, {"action": "query", "titles": "|".join(batch),
                                "prop": "langlinks|pageprops|description", "lllang": "zh",
                                "lllimit": "max", "ppprop": "wikibase_item|disambiguation",
                                "redirects": "1"}):
            q = d.get("query", {})
            for n in q.get("normalized", []) + q.get("redirects", []):
                norm[n["from"]] = n["to"]
                if n.get("tofragment"):
                    frag[n["from"]] = n["tofragment"]
            for p in q.get("pages", []):
                e = info.setdefault(p["title"], {"missing": bool(p.get("missing") or p.get("invalid")),
                                                 "zh": None, "qid": None, "disamb": False, "desc": None})
                for ll in p.get("langlinks", []):
                    e["zh"] = ll.get("title")
                pp = p.get("pageprops", {})
                if "wikibase_item" in pp:
                    e["qid"] = pp["wikibase_item"]
                if "disambiguation" in pp:
                    e["disamb"] = True
                if p.get("description"):
                    e["desc"] = p["description"]
    return info, norm, frag


def resolve(t, norm):
    seen = set()
    while t in norm and t not in seen:
        seen.add(t)
        t = norm[t]
    return t


def wd_entities(ids, props="claims|labels|descriptions|aliases",
                languages="en|zh|zh-hans|zh-cn|zh-hant|zh-tw|zh-hk"):
    ents = {}
    for batch in chunks(sorted(set(ids))):
        d = get(WD, {"action": "wbgetentities", "ids": "|".join(batch), "props": props,
                     "languages": languages})
        ents.update(d.get("entities", {}))
    return ents


def claim_ids(ent, pid):
    out = []
    for c in ent.get("claims", {}).get(pid, []):
        v = (c.get("mainsnak", {}).get("datavalue") or {}).get("value")
        if isinstance(v, dict) and v.get("id"):
            out.append(v["id"])
    return out


def claim_year(ent, pid):
    for c in ent.get("claims", {}).get(pid, []):
        v = (c.get("mainsnak", {}).get("datavalue") or {}).get("value")
        if isinstance(v, dict) and v.get("time"):
            t = v["time"]
            try:
                return (-1 if t[0] == "-" else 1) * int(t[1:].split("-")[0])
            except ValueError:
                continue
    return None


def label(ent, langs=("zh-cn", "zh-hans", "zh", "zh-hant", "zh-tw", "zh-hk")):
    labels = ent.get("labels", {})
    for k in langs:
        if k in labels:
            return labels[k]["value"]
    return None
