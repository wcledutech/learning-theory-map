# 学习理论地图

[English](README.md)

一张中英文双语的学习理论知识地图。133 个学习与教学理论、概念和教学法分属 8 个流派，通过 693 条带类型的关系连到提出它们的 98 位人物。每条关系都能追溯到出处：英文维基百科里的一句话、一条 Wikidata 陈述，或一篇同行评议期刊论文。

**在线地址：**<https://wcledutech.github.io/learning-theory-map/>，用浏览器直接打开，不用安装。

![中文界面的关系网络](assets/screenshot-zh.png)

## 功能

- **三种视图**：关系网络、按流派分泳道的发展时间线、可排序的条目列表。
- **节点卡片**：显示定义、提出者、核心文献和全部关系。AI 抽取的关系带“原文”或“文献”按钮，点开就能在维基百科上看到高亮的支撑句，或跳到论文的 DOI 页面。
- **筛选和搜索**：可以按流派、关系类型筛选，也可以显示或隐藏人物；中英文都能搜。
- **中英文切换**：右上角的按钮切换整个界面。页面默认跟随浏览器语言，并记住你上次的选择。

## 本地运行

页面是一个不依赖任何库的 HTML 文件，会读取三个 JSON 文件，所以要通过 HTTP 打开 `site` 文件夹，不能直接双击文件：

```
python -m http.server 8765 --directory site
```

然后打开 http://127.0.0.1:8765 。

## 关系从哪里来

1. **Wikidata**：理论之间的 subclass of、part of、has part、based on、opposite of 和提出者属性；人物之间的 influenced by、student of、doctoral advisor。
2. **See also**：两个节点在各自条目的“See also”里互相列出，就记为“相关”。
3. **AI 抽取**：大语言模型阅读每个节点条目的导言、其他条目里提到它的句子，以及有摘要的核心文献，抽出源于、包含、指导、归属、批判/对立五类关系，每条都记下支撑句开头的 6–10 个词。`04_build.py` 只保留能在维基全文或论文摘要里找到这几个词的关系。
4. **文献**：英文维基对一部分理论覆盖很弱。SAMR 模型、先行组织者、抛锚式教学、认知灵活性理论没有条目；ICAP 框架、学科教学知识、成长型思维、刻意练习、成分显示理论、细化理论、自我决定学习只是其他条目里的一节；技术接受模型、整合型技术接受与使用理论、文化历史活动理论、交互式教学、情境认知、整合技术的学科教学知识、探究社区的提出者没有条目。这些理论都改用 23 篇同行评议期刊上的英文论文作为来源，DOI 都在 Crossref 上核对过。

理论的中文名以大陆学界通行译名为准，台湾译名和旧译列为别名。人名一律用英文，中文界面在括号里附中文译名。

## 重建数据

在 Python 3.12 上测试过。布局需要 networkx 和 numpy：

```
pip install -r requirements.txt
```

维基媒体要求 API 客户端写明身份，所以先设置一个带联系方式的 User-Agent：

```
export LTM_USER_AGENT="LearningTheoryMap/1.0 (you@example.org)"      # PowerShell：$env:LTM_USER_AGENT = "..."
```

| 步骤 | 命令 | 输出 |
|---|---|---|
| 1. 从 4 个总览条目和 6 个分类收集候选条目，附反向链接数、浏览量和 Wikidata 类型 | `python scripts/01_candidates.py data` | `data/candidates.json`、`.tsv` |
| 2. 人工挑选节点：标题、流派、类型。只在其他条目里有一节的加 `host` 和 `match`，只有文献来源的加 `lit` | 手工编辑 | `data/selected.json` |
| 3. 抓取节点和人物的正文、wikitext、重定向和 Wikidata | `python scripts/02_fetch.py data` | `data/raw/` |
| 4. 给每个节点做“卷宗”：导言，加上提到其他节点的句子 | `python scripts/03_dossiers.py data 6` | `data/dossiers/batch_*.json`、`data/nodes_meta.json`、`data/node_index.json` |
| 5. 第一轮 AI 抽取 | 大语言模型，见下文 | `data/extract/batch_*.out.json` |
| 6. 在 Crossref 核对核心文献，从 OpenAlex 取摘要 | `python scripts/05_refs.py data` | `data/refs/refs.json` |
| 7. 第二轮卷宗：新节点和以文献为来源的节点，含摘要和其他条目里的句子 | `python scripts/06_extra_dossiers.py data` | `data/dossiers/extra.json` |
| 8. 第二轮 AI 抽取，以及关系说明的英文翻译 | 大语言模型 | `data/extract/extra.out.json`、`data/translate/notes_en.json` |
| 9. 合并关系、核对每条引文、计算布局 | `python scripts/04_build.py data site` | `site/data/nodes.json`、`edges.json`、`meta.json` |

除了 `data/raw/`、`data/cache/`、`data/refs/refs.json` 和 `data/dossiers/extra.json`，其他文件都在仓库里。用仓库里现成的抽取结果重建网站，只需要跑第 3、6、9 步。维基对匿名请求限速，大约每分钟 20 次，所以第一次抓取要 10–20 分钟；结果缓存在 `data/cache/`，之后重跑很快。维基条目会不断修改：仓库里的数据是 2026 年 12 月抓的，如果引用的那几个词已经不在当前条目里，对应的关系就会被丢掉。

两轮 AI 抽取没有脚本。每批卷宗交给模型时，都要求它只依据卷宗里的句子，并按下面的格式返回 JSON：

- 第一轮，每个节点一个对象：`id`、`zh`、`zh_alt`、`type`、`lane`、`year`、`year_basis`、`proposers`、`def_zh`、`def_en`，以及 `relations`。每条关系含 `target`、`type`、`note_zh`、`quote_start`、`conf`。
- 第二轮：每条关系含 `from`、`to`、`type`、`note_zh`、`note_en`、`conf` 和 `evidence`。`evidence` 的 `kind` 是 `wiki`（附 `article`）或 `lit`（附 `doi`），另有 `quote_start`。

`data/overrides.json` 是覆盖 AI 结果的人工修正，`data/person_zh.json` 是人物中文名，`data/name_en.json` 用来把关系说明和定义里的中文人名换成英文。

## 目录

| 路径 | 内容 |
|---|---|
| `site/index.html` | 页面本身 |
| `site/data/` | 构建好的数据：节点、关系、方法说明 |
| `scripts/` | 数据管线；`wiki.py` 是带限速和缓存的 API 小工具 |
| `data/selected.json` | 选中的节点和理论家名单 |
| `data/dossiers/` | 第一轮 AI 读到的内容 |
| `data/extract/` | AI 抽取的结果 |
| `data/translate/` | 关系说明的中英文 |
| `data/refs/` | 核对过的引文（`refs_final.json`）、节点与文献的对应、只出现在文献里的提出者 |
| `data/method.json`、`data/method_en.json` | 页面上“数据怎么来的”那一节 |

## 已知局限

- AI 抽取的关系、年份和中文译名都没有经过专家审核，引用前请先核对出处。
- SAMR 的文献在 Crossref 和 OpenAlex 里都没有摘要，维基上也没有条目提到 SAMR，所以它只连着提出者。
- 缺 4 条提出者关系，因为这些人既没有维基条目，也没找到能作来源的论文：Grant Wiggins（追求理解的教学设计）、David H. Rose（通用学习设计）、Dave Cormier（慕课、根茎式学习）。
- TechTrends 和 Complicity 是同行评议期刊，但没有核实是否被 SSCI 收录。

## 许可

- 代码（`scripts/`、`site/index.html`）：[MIT](LICENSE)。
- 数据（`data/`、`site/data/`）：[CC BY-SA 4.0](LICENSE-DATA)，源自英文维基百科（CC BY-SA 4.0）和 Wikidata（CC0）。仓库不包含论文摘要，`05_refs.py` 会自行获取。
