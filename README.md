# Arena AI Leaderboards

[![Based on](https://img.shields.io/badge/Based%20on-oolong--tea--2026-blue?style=flat-square&logo=github)](https://github.com/oolong-tea-2026/arena-ai-leaderboards)
[![license](https://img.shields.io/badge/License-MIT-A31F34?style=flat-square)](./LICENSE)

English | [简体中文](./README.zh-hans.md)

> [!NOTE]
> Note before reading: the placeholders in this document are not real values. Their meanings are as follows:
>
> - `YYYY-MM-DD` — a date, varying with the fetch date
> - `YYYY-MM-DDTHH:MM:SS.ssssss+00:00` — a microsecond-precision timestamp
> - `YYYY-MM-DDTHH:MM:SSZ` — a second-precision UTC timestamp
> - `[date]` — the name of a date directory under `data/`, i.e. `YYYY-MM-DD`
> - `[slug]` — a leaderboard id, such as `text`, `language`
> - `[category]` — a category slice name, such as `chinese`, `coding`
> - `[config]` — a config name in the Hugging Face dataset
> - `[model-slug]` — a model id
> - `[Model Display Name]` — a model display name
> - `[vendor]` — a vendor name
> - `[int]` — an integer, varying with the day's data
> - `[number]` — a decimal or arbitrary numeric value, varying with the day's data
> - `…` — omitted items of the same kind


## About this repository

- This repository is a derivative adaptation of **[oolong-tea-2026/arena-ai-leaderboards](https://github.com/oolong-tea-2026/arena-ai-leaderboards)**: the fetching approach and repository skeleton come from the original repository, while the data source, data structures, and publishing method are redesigned for **[the AI leaderboards on my personal website](https://www.valency.cn/ai-leaderboards/)**.
- Arena AI has no public API. The original repository **uses Jina Reader to convert the leaderboard pages into text, and then has an LLM parse that text into JSON**.
- But Arena AI is now protected by Cloudflare WAF: direct requests from mainland China or from GitHub Actions are blocked with a HTTP 403, so the original repository's fetching method has been broken since 2026-10-08. Therefore this repository uses **the structured dataset that LMArena officially publishes on Hugging Face** (the parquet shards of `lmarena-ai/leaderboard-dataset`). Plain file downloads — no browser, no key, and unaffected by WAF.
- **This repository is only responsible for fetching and storing each day's data; the leaderboard pages and the API are handled by the personal website repository**, which takes this repository's daily data every hour, generates `/api/v1`, and deploys it.
- The data is written to the `data` branch of this repository. Every fetch overwrites it with a single parentless commit (no history is appended), and only the latest day is kept, so the repository size does not grow with the number of days. Otherwise, accumulating day by day would quickly exceed jsDelivr's 50 MB limit and the CDN would refuse to serve it.
- This repository also fetches leaderboard data from Artificial Analysis, but **only as a fallback for when the website's leaderboard API data source is unavailable**. The data is less complete than the Artificial Analysis Data API.

## Repository structure

```
main  ← code (history preserved)
├── scripts/
│   ├── fetch_hf.py            Arena AI side: HF parquet → data/
│   ├── fetch_aa.py            AA side: official API / page RSC → data-aa/
│   └── fetch_leaderboards.py  legacy fetcher from the original repo (jina.ai + LLM parsing), not run by default
├── schemas/
│   ├── leaderboard.json       overall leaderboard schema
│   ├── agent_leaderboard.json agent-type leaderboard schema
│   └── index.json             daily index schema
├── .github/workflows/
│   ├── fetch.yml              daily 01:37 UTC — fetch Arena AI
│   ├── fetch-aa.yml           daily 02:17 UTC — fetch Artificial Analysis
│   └── watchdog.yml           every 3 hours — check whether the data is today's; re-run if not
└── LICENSE                    MIT

data  ← data (always a single commit)
├── data/
│   ├── latest.json            {"date": "YYYY-MM-DD", "path": "YYYY-MM-DD"}
│   └── YYYY-MM-DD/
│       ├── _index.json        index of that day + per-leaderboard stats
│       ├── text.json  …       Arena AI overall leaderboards
│       └── all/
│           └── text.json …    leaderboard category slices (each model carries a category)
├── data-aa/
│   ├── latest.json
│   ├── YYYY-MM-DD.json
│   └── YYYY-MM-DD/            AA leaderboards + _index.json
└── BOARDS.md                  human-readable Top 10 digest per leaderboard
```

## How the data is fetched

### Arena AI side — `scripts/fetch_hf.py`

- Data source: the parquet shards of `lmarena-ai/leaderboard-dataset` on Hugging Face
  ```
  https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset/resolve/refs%2Fconvert%2Fparquet/[config]/latest/0000.parquet
  ```
- Iterates over the configs in the dataset (`text` / `text-factuality` / `text-style-control` / `vision` / `document` / `search` / `search-factuality` / `search-style-control` / `image-edit` / `text-to-image` / `text-to-video` / `image-to-video` / `video-edit` / `webdev` / `agent*`, etc.), reads the tables with `pyarrow`, and splits them with `build_boards()` into:
  - `data/[date]/[slug].json` — the overall leaderboard
  - `data/[date]/all/[slug].json` — **all** category slices of that leaderboard (for example, `text` is further split by category into many slices such as `chinese` / `coding` / `creative_writing` / `expert` / `hard_prompts` …; each model carries a `category` field)
- Before writing, it validates against `schemas/*.json` with JSON Schema; errors are recorded in `_index.json` instead of being silently swallowed.
- Output: `data/[date]/...`, `data/latest.json`, `BOARDS.md`.

### Artificial Analysis side — `scripts/fetch_aa.py`

- If the repository secret `AA_API_KEY` is set, it uses the official API (`api/v2/language/models/free`, etc.);
- Without a key, it parses the Next.js RSC payload from the leaderboards page.
- Output: `data-aa/[date]/...` (AA leaderboards such as `language`, `text-to-image`, `image-editing`, `text-to-video`, `text-to-video-audio`, `image-to-video`, `image-to-video-audio`, `text-to-speech`, `speech-to-speech`, `speech-to-text`, `music-instrumental`, `music-with-vocals`), `data-aa/[date].json`, `data-aa/latest.json`.

### Commit strategy

1. Both fetch workflows first run `git checkout origin/data -- data data-aa BOARDS.md` to bring the live data into the working tree (the script needs it to compare against / preserve the other half of the data)
2. Run the fetching scripts
3. **`Prune old days`**: keep only the day that `latest.json` points to, deleting older dates
4. Using a separate index (`GIT_INDEX_FILE`), build a **data-only tree** from `data` / `data-aa` / `BOARDS.md`, create a **parentless commit** with `git commit-tree`, and then `git push --force origin $NEW:refs/heads/data`
5. Both workflows share `concurrency: group: arena-data`, so they run serially and never overwrite each other

### Schedule

| Time | Action |
|---|---|
| Daily 01:37 UTC | `fetch.yml` fetches Arena AI |
| Daily 02:17 UTC | `fetch-aa.yml` fetches Artificial Analysis |
| Every 3 hours | `watchdog.yml`: if `data/latest.json` or `data-aa/latest.json` is not today's, catch up via `gh workflow run` |
| Hourly at :23 (website repository) | The website pulls the latest day from this repository's `data` branch, generates `/api/v1`, and deploys it |

## How to use the data

### 1. The website's static read-only API (recommended, CORS enabled)

```
https://www.valency.cn/api/v1/index.json                     Index: dates and leaderboard lists for both sources
https://www.valency.cn/api/v1/arena/[slug].json              Arena AI overall leaderboards
https://www.valency.cn/api/v1/arena/[slug]/[category].json   Arena AI leaderboard category slices
https://www.valency.cn/api/v1/aa/[slug].json                 AA leaderboards
```

```bash
# start with the index (which leaderboards, dates, category names)
curl https://www.valency.cn/api/v1/index.json

# Arena AI text overall leaderboard
curl https://www.valency.cn/api/v1/arena/text.json

# the Chinese category only
curl https://www.valency.cn/api/v1/arena/text/chinese.json

# Artificial Analysis language models leaderboard
curl https://www.valency.cn/api/v1/aa/language.json
```

The response headers include `access-control-allow-origin: *` and `cache-control: max-age=600`, so any frontend project can `fetch` it directly.

`index.json` looks like this:

```json
{
  "updated": "YYYY-MM-DDTHH:MM:SS.ssssss+00:00",
  "arena": {
    "date": "YYYY-MM-DD",
    "boards": [
      {
        "slug": "text",
        "publish_date": "YYYY-MM-DD",
        "count": [int],
        "categories": ["overall", "chinese", "coding", "…"],
        "url": "https://www.valency.cn/api/v1/arena/text.json",
        "category_count": [int],
        "category_url": "https://www.valency.cn/api/v1/arena/text/[category].json"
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
        "count": [int],
        "columns": ["rank", "model", "vendor", "score", "price_in", "price_out", "speed"],
        "url": "https://www.valency.cn/api/v1/aa/language.json"
      }
    ]
  }
}
```

### 2. Reading this repository directly (raw files from the `data` branch)

```bash
# latest date pointer
curl https://raw.githubusercontent.com/lamp23333/arena-ai-leaderboards/data/data/latest.json
# a leaderboard for the day
curl https://raw.githubusercontent.com/lamp23333/arena-ai-leaderboards/data/data/YYYY-MM-DD/text.json
# human-readable daily digest
curl https://raw.githubusercontent.com/lamp23333/arena-ai-leaderboards/data/BOARDS.md
```

> Note that the path is `data/data/...`: the first `data` is the branch name, the second is the directory.

### 3. Python

```python
import requests

idx = requests.get("https://www.valency.cn/api/v1/index.json").json()
print("arena:", idx["arena"]["date"], "aa:", idx["aa"]["date"])

text = requests.get("https://www.valency.cn/api/v1/arena/text.json").json()
for m in text["models"][:10]:
    name = m.get("model_display") or m["model"]
    print(f'#{m["rank"]:>2} {name} ({m.get("vendor")}) — {m["score"]:.1f} ±{m["ci"]}')

# category slice
zh = requests.get("https://www.valency.cn/api/v1/arena/text/chinese.json").json()
for m in zh["models"][:5]:
    print(m["rank"], m["model"], m["score"])
```

You can also run it yourself (requires Python 3, `pip install pyarrow jsonschema`):

```bash
python scripts/fetch_hf.py     # writes data/ and BOARDS.md
python scripts/fetch_aa.py     # writes data-aa/ (AA_API_KEY optional)
```

## Data format

### Arena AI leaderboards

```json
{
  "meta": {
    "leaderboard": "text",
    "category": "chinese",
    "source_url": "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset",
    "fetched_at": "YYYY-MM-DDTHH:MM:SS.ssssss+00:00",
    "last_updated": "YYYY-MM-DD",
    "model_count": [int]
  },
  "models": [
    {
      "rank": 1,
      "model": "[model-slug]",
      "model_display": "[Model Display Name]",
      "vendor": "[vendor]",
      "license": "proprietary",
      "score": [number],
      "ci": [number],
      "votes": [int]
    }
  ]
}
```

| Field | Type | Description |
|---|---|---|
| `rank` | int | Ranking position |
| `model` | string | Model id (slug form) |
| `model_display` | string \| null | Display name (with mode suffix, e.g. `(Max)`, `(High)`) |
| `vendor` | string \| null | Vendor |
| `license` | `"proprietary"` \| `"open"` \| null | License category |
| `score` | number \| null | Arena AI score |
| `ci` | number \| null | 95% confidence interval (±) |
| `votes` | int \| null | Vote count |

`meta.last_updated` is **the update date reported by the leaderboard itself**, and may be much earlier than `fetched_at` (that is normal when the official leaderboard does not change); `meta.category` is present only in category slices.

### Artificial Analysis leaderboards

The top level is the AA leaderboard object itself, with no `meta` wrapper:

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
  "count": [int],
  "models": [
    {
      "model": "[model-slug]",
      "model_display": "[Model Display Name]",
      "vendor": "[vendor]",
      "index": [number],
      "price_in": [number],
      "price_out": [number],
      "speed": [number],
      "open_weights": null,
      "release_date": "YYYY-MM-DD"
    }
  ]
}
```

Different leaderboards have different `columns` (speech and video leaderboards have additional fields); refer to the `columns` of the corresponding leaderboard in `index.json`.

## Differences from the original repository

| | Original repository `@oolong-tea-2026` | This repository |
|---|---|---|
| Data source | Arena AI page parsing | LMArena official HF parquet |
| Leaderboards covered | Arena AI only | Arena AI + Artificial Analysis (two sources) |
| Category slices | None | `all/[slug].json` + `/api/v1/.../[category].json` |
| History | One directory per day, history kept | Only the latest day kept |
| Publishing | Dynamic API gateway `api.wulong.dev` | Static site API `/api/v1` + GitHub raw |
| Repository size | ~10 MB added per day | Constant (`data` branch overwritten by a single commit) |

## Credits and notices

- This repository originates from **[oolong-tea-2026/arena-ai-leaderboards](https://github.com/oolong-tea-2026/arena-ai-leaderboards)**.
- This repository is likewise released under the **MIT License**; see [LICENSE](./LICENSE).
- The data comes from **LMArena** (`lmarena-ai/leaderboard-dataset`) and **Artificial Analysis**; the copyrights belong to Arena Intelligence Inc. and Artificial Analysis, Inc. respectively. This repository only mirrors and structures the data and does not represent the views of the organizations mentioned above.
- This project is not used for any commercial or profit-making activity.
- This project used DeepSeek for development assistance.

## License

[MIT](./LICENSE)
