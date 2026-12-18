# Learning Theory Map

[中文说明](README.zh-CN.md)

An interactive map of learning and instructional theories, in English and Chinese. It links 133 theories, concepts and pedagogies, grouped into eight schools of thought, to the 98 people who proposed them through 693 typed links. Every link points back to its source: a sentence in English Wikipedia, a Wikidata statement, or a paper in a peer-reviewed journal.

**Live map:** <https://wcledutech.github.io/learning-theory-map/>. It opens in any browser, with nothing to install.

![The network view in English](assets/screenshot-en.png)

## Features

- **Three views.** A network of links, a timeline with one lane per school, and a sortable list.
- **A card for every node.** It shows the definition, proposers, key papers and all links. AI-extracted links have a button that opens the supporting Wikipedia sentence, highlighted on the page, or the paper's DOI.
- **Filters and search.** Turn schools, link types and people on or off, and search in English or Chinese.
- **English and Chinese.** The button at the top right switches the whole interface. The page starts in the browser's language and remembers your choice.

## Schools and link types

| School | 流派 |
|---|---|
| Behaviorism | 行为主义 |
| Cognitivism & information processing | 认知主义与信息加工 |
| Constructivism | 建构主义 |
| Sociocultural & situated learning | 社会文化与情境学习 |
| Experiential & humanistic learning | 经验学习与人本主义 |
| Social cognition & motivation | 社会认知与动机 |
| Instructional design & pedagogy | 教学设计与教学法 |
| Educational technology & networked learning | 教育技术与网络学习 |

Links between theories are *builds on*, *includes*, *informs*, *is a kind of*, *critiques or contrasts with* and *related*. People are linked to the theories they *proposed* and to each other by *influence*.

## Run it locally

The page is one HTML file with no libraries. It loads three JSON files, so serve the `site` folder over HTTP instead of opening the file directly:

```
python -m http.server 8765 --directory site
```

Then open http://127.0.0.1:8765.

## Where the links come from

1. **Wikidata.** Between theories: subclass of, part of, has part, based on, opposite of, and proposer properties. Between people: influenced by, student of and doctoral advisor.
2. **"See also".** Two nodes that list each other under "See also" count as related.
3. **AI extraction.** A large language model read each node's lead section, the sentences in other articles that mention it and, where available, the abstracts of its key papers. It extracted five link types and recorded the first 6 to 10 words of each supporting sentence. `04_build.py` keeps a link only if those words appear in the full Wikipedia article or the paper's abstract.
4. **Literature.** Wikipedia covers some theories poorly. Four have no article (SAMR, advance organizer, anchored instruction, cognitive flexibility theory). Seven exist only as a section of another article (ICAP, pedagogical content knowledge, growth mindset, deliberate practice, component display theory, elaboration theory, heutagogy). Seven more have proposers without an article (TAM, UTAUT, cultural-historical activity theory, reciprocal teaching, situated cognition, TPACK, community of inquiry). These are sourced from 23 English-language papers in peer-reviewed journals, each checked against Crossref.

Chinese theory names follow mainland Chinese scholarship, with Taiwanese and older translations kept as alternatives. People are named in English; the Chinese interface adds the Chinese name in brackets.

## Rebuild the data

Tested with Python 3.12. The graph layout needs networkx and numpy:

```
pip install -r requirements.txt
```

Wikimedia asks API clients to identify themselves, so first set a User-Agent with your contact details:

```
export LTM_USER_AGENT="LearningTheoryMap/1.0 (you@example.org)"      # PowerShell: $env:LTM_USER_AGENT = "..."
```

| Step | Command | Writes |
|---|---|---|
| 1. Collect candidate articles from 4 overview articles and 6 categories, with backlinks, page views and Wikidata types | `python scripts/01_candidates.py data` | `data/candidates.json`, `.tsv` |
| 2. Choose the nodes by hand: title, school and kind. Section-level nodes add `host` and `match`; literature-only nodes add `lit` | edit by hand | `data/selected.json` |
| 3. Fetch article text, wikitext, redirects and Wikidata for nodes and people | `python scripts/02_fetch.py data` | `data/raw/` |
| 4. Build a dossier for each node: its lead section and the sentences that mention other nodes | `python scripts/03_dossiers.py data 6` | `data/dossiers/batch_*.json`, `data/nodes_meta.json`, `data/node_index.json` |
| 5. AI extraction, first round | LLM, see below | `data/extract/batch_*.out.json` |
| 6. Check the key papers in Crossref and fetch their abstracts from OpenAlex | `python scripts/05_refs.py data` | `data/refs/refs.json` |
| 7. Second-round dossiers for new and literature-based nodes: abstracts plus sentences from other articles | `python scripts/06_extra_dossiers.py data` | `data/dossiers/extra.json` |
| 8. AI extraction, second round, and English translations of the link notes | LLM | `data/extract/extra.out.json`, `data/translate/notes_en.json` |
| 9. Merge the links, verify every quote and lay out the graph | `python scripts/04_build.py data site` | `site/data/nodes.json`, `edges.json`, `meta.json` |

Everything except `data/raw/`, `data/cache/`, `data/refs/refs.json` and `data/dossiers/extra.json` is in the repository. To rebuild the site from the committed extraction results, run steps 3, 6 and 9. The first fetch takes 10 to 20 minutes, because Wikipedia throttled anonymous requests to about 20 a minute. Responses are cached in `data/cache/`, so later runs are fast. Wikipedia keeps changing: the committed data were fetched in December 2026, and links whose quoted words are no longer in the current article are dropped.

The AI steps have no script. Each dossier batch went to the model with instructions to use only the sentences in it and to return JSON:

- First round, one object per node: `id`, `zh`, `zh_alt`, `type`, `lane`, `year`, `year_basis`, `proposers`, `def_zh`, `def_en`, and `relations`, each with `target`, `type`, `note_zh`, `quote_start` and `conf`.
- Second round: each relation has `from`, `to`, `type`, `note_zh`, `note_en`, `conf` and an `evidence` object. Its `kind` is `wiki` (with `article`) or `lit` (with `doi`), plus `quote_start`.

Manual corrections that override extracted values are in `data/overrides.json`. `data/person_zh.json` holds the Chinese names of people, and `data/name_en.json` the English names that replace Chinese names in notes and definitions.

## Repository layout

| Path | Contents |
|---|---|
| `site/index.html` | The page |
| `site/data/` | Built data: nodes, links and method notes |
| `scripts/` | The pipeline. `wiki.py` holds throttled, cached API helpers |
| `data/selected.json` | Chosen nodes and theorists |
| `data/dossiers/` | What the model read in the first round |
| `data/extract/` | What the model extracted |
| `data/translate/` | Link notes in Chinese and English |
| `data/refs/` | Checked citations (`refs_final.json`), the node-to-paper map, and people known only from papers |
| `data/method.json`, `data/method_en.json` | The "how this was built" notes on the page |

## Limitations

- Experts have not reviewed the AI-extracted links, years and Chinese names. Check the source before citing any of them.
- The SAMR paper has no abstract in Crossref or OpenAlex, and no Wikipedia article mentions SAMR, so its only link is to its proposer.
- Four proposer links are missing because the people have neither a Wikipedia article nor a paper found to source them: Grant Wiggins (Understanding by Design), David H. Rose (Universal Design for Learning) and Dave Cormier (MOOC, rhizomatic learning).
- Two of the journals, TechTrends and Complicity, are peer-reviewed, but their SSCI indexing has not been checked.

## License

- Code (`scripts/`, `site/index.html`): [MIT](LICENSE).
- Data (`data/`, `site/data/`): [CC BY-SA 4.0](LICENSE-DATA). They are derived from English Wikipedia (CC BY-SA 4.0) and Wikidata (CC0). Paper abstracts are not redistributed; `05_refs.py` fetches them.
