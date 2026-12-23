# Arena AI Leaderboards

[![Based on](https://lamp23333.github.io/badge/based-on.svg)](https://github.com/oolong-tea-2026/arena-ai-leaderboards)
[![license](https://lamp23333.github.io/badge/license.svg)](./LICENSE)

# Arena AI Leaderboards

[![basedon](https://img.shields.io/badge/Based%20on-oolong--tea--2026-blue?style=flat-square&logo=github)](https://github.com/oolong-tea-2026/arena-ai-leaderboards)
[![license](https://img.shields.io/badge/License-MIT-A31F34?style=flat-square)](./LICENSE)

## 关于本仓库

- 本仓库是 **[oolong-tea-2026/arena-ai-leaderboards](https://github.com/oolong-tea-2026/arena-ai-leaderboards)** 的衍生改造版，抓取思路与仓库骨架来自原仓库，数据源、数据结构与发布方式按**[个人网站的 AI 排行榜](https://www.valency.cn/ai-leaderboards/)**重新设计。
- arena.ai 没有公开 API，原仓库的做法是**用 Jina Reader 把榜单页面转成文本，再让 LLM 解析成 JSON**。
- 但现在 arena.ai 启用了 Cloudflare bot management，在中国访问或从 GitHub Actions 请求会被 403 拦下，原仓库的抓取方案从 2026-10-08 起就失效了。因此本仓库改用 **LMArena 官方发布在 Hugging Face 的结构化数据集**（`lmarena-ai/leaderboard-dataset` 的 parquet 分片）。纯文件下载，不用浏览器、不用 key、也不受 WAF 影响。
- 本仓库**只负责抓取、保存每天的数据**，榜单页面与 API 由个人网站仓库（`lamp23333.github.io`，绑定 `valency.cn`）负责，它每小时取走本仓库的当天数据，生成 `/api/v1` 并部署上线。
- 数据写进仓库的 `data` 分支，每次抓取都用一整个无父提交覆盖它（不追加历史），且只保留最新一天的数据，这样仓库体积就不随天数增长了。否则按天累积，很快就会超过 jsDelivr 的 50 MB 上限，CDN 会直接拒绝服务。
- 本仓库也抓取了 Artificial Analysis 的榜单数据，但**仅用于网站榜单的 API 数据来源失效时作兜底**。数据不如 Artificial Analysis 的 Data API 全面。

阅前须知：
本文出现的占位符不是实际值，含义如下：

| 占位符 | 含义 |
|---|---|
| `YYYY-MM-DD` | 日期，随抓取日期变化 |
| `YYYY-MM-DDTHH:MM:SS.ssssss+00:00` | 微秒级时间戳 |
| `YYYY-MM-DDTHH:MM:SSZ` | 秒级 UTC 时间戳 |
| `<date>` | `data/` 下的日期目录名，即 `YYYY-MM-DD` |
| `<slug>` | 榜单 id，如 `text`、`language` |
| `<category>` | 分类切片名，如 `chinese`、`coding` |
| `<config>` | Hugging Face 数据集中的配置名 |
| `<model-slug>` | 模型 id |
| `<Model Display Name>` | 模型展示名 |
| `<vendor>` | 厂商名 |
| `<int>` | 整数，随当天数据变化 |
| `<number>` | 小数或任意数值，随当天数据变化 |
| `…` | 省略的同类项 |

## 仓库结构

```
main  ← 代码（历史保留）
├── scripts/
│   ├── fetch_hf.py            Arena 侧：HF parquet → data/
│   ├── fetch_aa.py            AA 侧：官方 API / 页面 RSC → data-aa/
│   └── fetch_leaderboards.py  原仓库遗留的备选抓法（jina.ai + LLM 解析），默认不跑
├── schemas/
│   ├── leaderboard.json       overall 榜单 schema
│   ├── agent_leaderboard.json agent 类榜 schema
│   └── index.json             日索引 schema
├── .github/workflows/
│   ├── fetch.yml              每日 01:37 UTC 抓 Arena
│   ├── fetch-aa.yml           每日 02:17 UTC 抓 Artificial Analysis
│   └── watchdog.yml           每 3 小时检查数据是不是今天的，不是就补跑
└── LICENSE                     MIT

data  ← 数据（永远只有 1 个提交）
├── data/
│   ├── latest.json            {"date": "YYYY-MM-DD", "path": "YYYY-MM-DD"}
│   └── YYYY-MM-DD/
│       ├── _index.json        当天目录 + 每榜统计
│       ├── text.json  …       Arena overall 榜单
│       └── all/
│           └── text.json …    榜单分类切片（每条 model 带 category）
├── data-aa/
│   ├── latest.json
│   ├── YYYY-MM-DD.json
│   └── YYYY-MM-DD/            AA 榜 + _index.json
└── BOARDS.md                  可供人阅读的每榜单 Top 10 日报
```

## 数据抓取原理

### Arena 侧 —— `scripts/fetch_hf.py`

- 数据源：Hugging Face 上 `lmarena-ai/leaderboard-dataset` 的 parquet 分片
  ```
  https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset/resolve/refs%2Fconvert%2Fparquet/<config>/latest/0000.parquet
  ```
- 遍历 dataset 中的各个 config（`text` / `text-factuality` / `text-style-control` / `vision` / `document` / `search` / `search-factuality` / `search-style-control` / `image-edit` / `text-to-image` / `text-to-video` / `image-to-video` / `video-edit` / `webdev` / `agent*` 等），用 `pyarrow` 读表，`build_boards()` 拆成：
  - `data/<date>/<slug>.json` —— overall 榜单
  - `data/<date>/all/<slug>.json` —— 该榜的**全部分类**切片（比如 `text` 按 category 再分出 `chinese` / `coding` / `creative_writing` / `expert` / `hard_prompts` … 等多个切片，每条 model 带 `category` 字段）
- 写盘前用 `schemas/*.json` 做 JSON Schema 校验；有错会记在 `_index.json` 而不是静默吞掉。
- 落地：`data/<date>/...`、`data/latest.json`、`BOARDS.md`。

### Artificial Analysis 侧 —— `scripts/fetch_aa.py`

- 仓库 Secret 里有 `AA_API_KEY` 就走官方 API（`api/v2/language/models/free` 等）；
- 没有 key 就解析 leaderboards 页面里的 Next.js RSC payload。
- 落地 `data-aa/<date>/...`（`language`、`text-to-image`、`image-editing`、`text-to-video`、`text-to-video-audio`、`image-to-video`、`image-to-video-audio`、`text-to-speech`、`speech-to-speech`、`speech-to-text`、`music-instrumental`、`music-with-vocals` 等 AA 榜）、`data-aa/<date>.json`、`data-aa/latest.json`。

### 提交策略

1. 两个 fetch workflow 先 `git checkout origin/data -- data data-aa BOARDS.md`，把现网数据取进工作区（脚本要能对比/保留另一半数据）
2. 跑抓取脚本
3. **`Prune old days`**：只保留 `latest.json` 指向的那一天，旧日期删掉
4. 用独立索引（`GIT_INDEX_FILE`）只把 `data` / `data-aa` / `BOARDS.md` 打成一棵**只含数据的树**，`git commit-tree` 生成**无父提交**，再 `git push --force origin $NEW:refs/heads/data`
5. 两个 workflow 共享 `concurrency: group: arena-data`，串行执行，不会互相覆盖

### 时间表

| 时间 | 动作 |
|---|---|
| 每日 01:37 UTC | `fetch.yml` 抓 Arena |
| 每日 02:17 UTC | `fetch-aa.yml` 抓 Artificial Analysis |
| 每 3 小时 | `watchdog.yml`：`data/latest.json` 或 `data-aa/latest.json` 不是今天就 `gh workflow run` 补跑 |
| 每小时 :23（站点仓库） | 站点把本仓库 `data` 分支的最新一天搬过去，生成 `/api/v1` 并部署 |

## 数据使用方法

### 1. 站点的静态只读 API（推荐，带 CORS）

```
https://www.valency.cn/api/v1/index.json                     目录：两家榜单的日期与榜单列表
https://www.valency.cn/api/v1/arena/<slug>.json              Arena overall 榜单
https://www.valency.cn/api/v1/arena/<slug>/<category>.json   Arena 榜单分类切片
https://www.valency.cn/api/v1/aa/<slug>.json                 AA 榜
```

```bash
# 先看目录（有哪些榜、日期、分类名）
curl https://www.valency.cn/api/v1/index.json

# Arena 文本 overall 榜单
curl https://www.valency.cn/api/v1/arena/text.json

# 只要中文分类
curl https://www.valency.cn/api/v1/arena/text/chinese.json

# Artificial Analysis 语言模型榜
curl https://www.valency.cn/api/v1/aa/language.json
```

响应头带 `access-control-allow-origin: *`、`cache-control: max-age=600`，任何前端项目可以直接 `fetch`。

`index.json` 长这样：

```json
{
  "updated": "YYYY-MM-DDTHH:MM:SS.ssssss+00:00",
  "arena": {
    "date": "YYYY-MM-DD",
    "boards": [
      {
        "slug": "text",
        "publish_date": "YYYY-MM-DD",
        "count": <int>,
        "categories": ["overall", "chinese", "coding", "…"],
        "url": "https://www.valency.cn/api/v1/arena/text.json",
        "category_count": <int>,
        "category_url": "https://www.valency.cn/api/v1/arena/text/<category>.json"
      }
    ]
  },
  "aa": {
    "date": "YYYY-MM-DD",
    "boards": [
      {
        "slug": "language",
        "label": "Language Models",
        "score_label": "Index",
        "count": <int>,
        "columns": ["rank", "model", "vendor", "score", "price_in", "price_out", "speed"],
        "url": "https://www.valency.cn/api/v1/aa/language.json"
      }
    ]
  }
}
```

### 2. 直接读本仓库（`data` 分支的 raw 文件）

```bash
# 最新日期指针
curl https://raw.githubusercontent.com/lamp23333/arena-ai-leaderboards/data/data/latest.json
# 当天某个榜
curl https://raw.githubusercontent.com/lamp23333/arena-ai-leaderboards/data/data/YYYY-MM-DD/text.json
# 人类可读的日报
curl https://raw.githubusercontent.com/lamp23333/arena-ai-leaderboards/data/BOARDS.md
```

> 注意路径是 `data/data/...`：前一个 `data` 是分支名，后一个 `data` 是目录。

### 3. Python

```python
import requests

idx = requests.get("https://www.valency.cn/api/v1/index.json").json()
print("arena:", idx["arena"]["date"], "aa:", idx["aa"]["date"])

text = requests.get("https://www.valency.cn/api/v1/arena/text.json").json()
for m in text["models"][:10]:
    name = m.get("model_display") or m["model"]
    print(f'#{m["rank"]:>2} {name} ({m.get("vendor")}) — {m["score"]:.1f} ±{m["ci"]}')

# 分类切片
zh = requests.get("https://www.valency.cn/api/v1/arena/text/chinese.json").json()
for m in zh["models"][:5]:
    print(m["rank"], m["model"], m["score"])
```

自己跑一遍也行（需要 Python 3，`pip install pyarrow jsonschema`）：

```bash
python scripts/fetch_hf.py     # 写 data/ 与 BOARDS.md
python scripts/fetch_aa.py     # 写 data-aa/（可设 AA_API_KEY）
```

## 数据格式

### Arena 榜单

```json
{
  "meta": {
    "leaderboard": "text",
    "category": "chinese",
    "source_url": "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset",
    "fetched_at": "YYYY-MM-DDTHH:MM:SS.ssssss+00:00",
    "last_updated": "YYYY-MM-DD",
    "model_count": <int>
  },
  "models": [
    {
      "rank": 1,
      "model": "<model-slug>",
      "model_display": "<Model Display Name>",
      "vendor": "<vendor>",
      "license": "proprietary",
      "score": <number>,
      "ci": <number>,
      "votes": <int>
    }
  ]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `rank` | int | 名次 |
| `model` | string | 模型 id（slug 形式） |
| `model_display` | string 或 null | 展示名（带模式后缀，如 `(Max)`、`(High)`） |
| `vendor` | string 或 null | 厂商 |
| `license` | `"proprietary"` 或 `"open"` 或 null | 许可类别 |
| `score` | number 或 null | Arena 分数 |
| `ci` | number 或 null | 95% 置信区间（±） |
| `votes` | int 或 null | 票数 |

`meta.last_updated` 是**榜单官方自报的更新日**，可能比 `fetched_at` 早很多（官方不动榜就是这样）；`meta.category` 只在分类切片里有。

### Artificial Analysis 榜单

顶层直接就是 AA 的榜单对象，没有 `meta` 包一层：

```json
{
  "source": "api",
  "fetched_at": "YYYY-MM-DDTHH:MM:SSZ",
  "doc": "https://artificialanalysis.ai/data-api",
  "label": "Language Models",
  "score_label": "Index",
  "lower_is_better": false,
  "columns": ["rank", "model", "vendor", "score", "price_in", "price_out", "speed"],
  "date": "YYYY-MM-DD",
  "board": "language",
  "count": <int>,
  "models": [
    {
      "model": "<model-slug>",
      "model_display": "<Model Display Name>",
      "vendor": "<vendor>",
      "index": <number>,
      "price_in": <number>,
      "price_out": <number>,
      "speed": <number>,
      "open_weights": null,
      "release_date": "YYYY-MM-DD"
    }
  ]
}
```

不同榜的 `columns` 不同（语音、视频榜另有字段），以 `index.json` 里对应榜的 `columns` 为准。

## 和原仓库的区别

| 对比项 | 原仓库 `@oolong-tea-2026` | 本仓库 |
|---|---|---|
| 数据来源 | arena.ai 页面解析 | LMArena 官方 HF parquet |
| 覆盖榜单 | 仅 Arena | Arena + Artificial Analysis 两类 |
| 分类切片 | 无 | `all/<slug>.json` + `/api/v1/.../<category>.json` |
| 历史 | 每天一个目录，保留历史 | 只保留最新一天 |
| 发布 | 动态 API 网关 `api.wulong.dev` | 站点静态 API `/api/v1` + raw GitHub |
| 仓库体积 | 每天增加约 10 MB | 恒定（`data` 分支单提交覆盖） |

## 致谢与声明

- 本仓库来自 **[oolong-tea-2026/arena-ai-leaderboards](https://github.com/oolong-tea-2026/arena-ai-leaderboards)** 。
- 本仓库同样以 **MIT License** 发布，见 [LICENSE](./LICENSE)。
- 数据分别来自 **LMArena**（`lmarena-ai/leaderboard-dataset`）与 **Artificial Analysis**，版权分别归 Arena Intelligence Inc. 和 Artificial Analysis, Inc. 所有；本仓库只做搬运与结构化整理，不代表上述机构的观点。
- 本项目不用于任何商业盈利活动。
- 本项目使用了 DeepSeek 进行开发辅助。