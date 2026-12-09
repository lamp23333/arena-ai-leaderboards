#!/usr/bin/env python3
"""Fetch Artificial Analysis Intelligence Index data.

Two paths:

1. Official Data API (preferred, needs AA_API_KEY - free tier works)
     GET https://artificialanalysis.ai/api/v2/language/models
     header: x-api-key: <key>
   Docs: https://artificialanalysis.ai/data-api
   Note: the old /api/v2/data/* endpoints were retired on 2026-11-04 (410 Gone).

2. No key: scrape the RSC payload embedded in https://artificialanalysis.ai/models/comparisons
   Fewer models, but keeps the pipeline alive without a key.

Output:
  data-aa/latest.json      { date, source, fetched_at, doc, models: [...] }
  data-aa/<date>.json      same, daily archive
"""

import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

API_URL = "https://artificialanalysis.ai/api/v2/language/models"
# Free-tier keys are only accepted on the /free route (standard routes return 403).
API_URL_FREE = "https://artificialanalysis.ai/api/v2/language/models/free"
# The real leaderboard page: it ships the whole language-model catalogue
# inside the "initialModels" prop of the Next.js flight payload.
PAGE_URL = "https://artificialanalysis.ai/leaderboards/models"
FALLBACK_PAGE_URL = "https://artificialanalysis.ai/models/comparisons"
DOC_URL = "https://artificialanalysis.ai/data-api"
OUT_DIR = "data-aa"
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

VENDOR_RULES = [
    ("claude", "anthropic"),
    ("gpt", "openai"), ("o1", "openai"), ("o3", "openai"), ("o4", "openai"),
    ("o5", "openai"), ("codex", "openai"), ("chatgpt", "openai"), ("sora", "openai"),
    ("gemini", "google"), ("gemma", "google"), ("veo", "google"), ("imagen", "google"),
    ("grok", "xai"),
    ("deepseek", "deepseek"),
    ("qwen", "alibaba"), ("qwq", "alibaba"), ("wan", "alibaba"),
    ("ling", "inclusionai"),
    ("glm", "zai"),
    ("kimi", "moonshot"),
    ("mimo", "xiaomi"),
    ("minimax", "minimax"), ("hailuo", "minimax"),
    ("mistral", "mistral"), ("magistral", "mistral"), ("devstral", "mistral"),
    ("pixtral", "mistral"), ("voxtral", "mistral"), ("codestral", "mistral"),
    ("llama", "meta"),
    ("nemotron", "nvidia"),
    ("command", "cohere"),
    ("ernie", "baidu"),
    ("hunyuan", "tencent"), ("tencent", "tencent"),
    ("solar", "upstage"),
    ("lfm", "liquid"),
    ("exaone", "lg"),
    ("joyai", "jd"),
    ("north", "cohere"),
    ("beam", "reflection"),
    ("agnes", "agnesai"),
    ("step", "stepfun"),
    ("doubao", "bytedance"), ("seed", "bytedance"), ("kling", "kling"),
    ("phi", "microsoft"),
    ("olmo", "allenai"),
    ("granite", "ibm"),
    ("jamba", "ai21"),
    ("mercury", "inception"),
    ("inkling", "thinky"),
    ("longcat", "meituan"),
    ("mochi", "genmo"),
    ("kandinsky", "sber"),
    ("skyreels", "skyreel"),
    ("hidream", "hidream"),
    ("lucid", "leonardo-ai"),
    ("happyhorse", "aorizon"),
    ("vidu", "shengshu"),
    ("yuanshi", "shengshu"),
]

INDEX_KEYS = ("intelligenceIndex", "intelligence_index")


def fetch(url, extra=None, timeout=60):
    headers = dict(UA)
    if extra:
        headers.update(extra)
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def rsc_blob(html):
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html, re.S)
    parts = []
    for chunk in chunks:
        try:
            parts.append(json.loads('"' + chunk + '"'))
        except Exception:
            continue
    return "".join(parts)


def deep_get(obj, names):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in names and isinstance(value, (int, float)):
                return value
        for value in obj.values():
            found = deep_get(value, names)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = deep_get(value, names)
            if found is not None:
                return found
    return None


def collect_model_dicts(obj, out, depth=0):
    """Recursively collect every dict that carries an intelligence index."""
    if depth > 12:
        return
    if isinstance(obj, dict):
        if any(key in obj for key in INDEX_KEYS):
            out.append(obj)
            return
        for value in obj.values():
            collect_model_dicts(value, out, depth + 1)
    elif isinstance(obj, list):
        for value in obj:
            collect_model_dicts(value, out, depth + 1)


def pick(obj, *names):
    for name in names:
        value = obj.get(name)
        if value not in (None, ""):
            return value
    return None


def vendor_of(slug, name, obj):
    explicit = pick(obj, "vendor", "model_creator", "creator", "creator_name", "provider")
    if isinstance(explicit, dict):
        explicit = explicit.get("name") or explicit.get("slug")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip().lower()
    lowered = ((slug or "") + " " + (name or "")).lower()
    for prefix, vendor in VENDOR_RULES:
        if lowered.startswith(prefix) or (" " + prefix) in lowered:
            return vendor
    return ""


def normalize(obj):
    slug = pick(obj, "slug", "model_slug", "shortName", "name")
    if not slug or not isinstance(slug, str):
        return None
    name = pick(obj, "shortName", "name", "model_name", "short_name") or slug
    index = pick(obj, *INDEX_KEYS)
    if not isinstance(index, (int, float)):
        index = deep_get(obj, set(INDEX_KEYS))
    if not isinstance(index, (int, float)):
        return None
    price_in = pick(obj, "price1mInputTokens", "price_1m_input_tokens", "price_1m_input")
    price_out = pick(obj, "price1mOutputTokens", "price_1m_output_tokens", "price_1m_output")
    speed = pick(obj, "outputSpeed", "mean_output_tokens_per_second",
                "median_output_tokens_per_second", "output_tokens_per_second")
    effort = pick(obj, "effort")
    if isinstance(effort, dict):
        effort = effort.get("label") or effort.get("slug")
    return {
        "model": slug,
        "model_display": name,
        "vendor": vendor_of(slug, name, obj),
        "index": round(float(index), 2),
        "price_in": round(float(price_in), 3) if isinstance(price_in, (int, float)) else None,
        "price_out": round(float(price_out), 3) if isinstance(price_out, (int, float)) else None,
        "speed": round(float(speed), 1) if isinstance(speed, (int, float)) else None,
        "open_weights": obj.get("isOpenWeights") if "isOpenWeights" in obj else None,
        "release_date": pick(obj, "releaseDate", "release_date"),
        "context": pick(obj, "contextWindowTokens"),
        "effort": effort,
        "name_full": pick(obj, "name"),
    }



API_INDEX = "artificial_analysis_intelligence_index"

# 官方 API 给的是 creator 全名（如 "Z AI"），映射回数据里的 vendor slug
CREATOR_MAP = {
    "z ai": "zai", "z.ai": "zai", "zhipu": "zai", "zhipu ai": "zai",
    "openai": "openai", "anthropic": "anthropic", "google": "google",
    "google deepmind": "google", "meta": "meta", "meta ai": "meta",
    "xai": "xai", "x ai": "xai", "spacex ai": "xai",
    "mistral": "mistral", "mistral ai": "mistral", "deepseek": "deepseek",
    "alibaba": "alibaba", "qwen": "alibaba", "alibaba cloud": "alibaba",
    "moonshot": "moonshot", "moonshot ai": "moonshot", "minimax": "minimax",
    "bytedance": "bytedance", "tencent": "tencent", "baidu": "baidu",
    "xiaomi": "xiaomi", "nvidia": "nvidia", "amazon": "amazon",
    "microsoft": "microsoft", "cohere": "cohere", "allenai": "allenai",
    "allen institute for ai": "allenai", "ai2": "allenai",
    "thinking machines": "thinky", "thinking machines lab": "thinky",
    "inception": "inception-ai", "inception labs": "inception-ai",
    "nous research": "nousresearch", "liquid ai": "liquid", "liquid": "liquid",
    "upstage": "upstage", "ai21": "ai21", "ai21 labs": "ai21",
    "reka": "reka", "reka ai": "reka", "ibm": "ibm", "perplexity": "perplexity",
}


def normalize_api(obj):
    """官方 /api/v2/language/models/free 的结构：index 在 evaluations 里，
    price 在 pricing 里，speed 在 performance 里。"""
    creator = obj.get("model_creator") or {}
    cname = str(creator.get("name") or "").strip()
    slug = obj.get("slug") or obj.get("name")
    if not isinstance(slug, str) or not slug:
        return None
    ev = obj.get("evaluations") or {}
    index = ev.get(API_INDEX)
    if not isinstance(index, (int, float)):
        index = deep_get(obj, {API_INDEX})
    if not isinstance(index, (int, float)):
        return None
    pr = obj.get("pricing") or {}
    # 2026-12-10 起 performance 字段停止返回数据，改用 performance_v3
    perf_v3 = obj.get("performance_v3") or {}
    perf = obj.get("performance") or {}
    vendor = CREATOR_MAP.get(cname.lower())
    if not vendor:
        vendor = re.sub(r"[^a-z0-9]+", "-", cname.lower()).strip("-")
    if not vendor:
        vendor = vendor_of(slug, obj.get("name") or "", obj)
    pin = pr.get("price_1m_input_tokens")
    pout = pr.get("price_1m_output_tokens")
    spd = perf_v3.get("mean_output_tokens_per_second")
    if spd is None:
        spd = perf.get("median_output_tokens_per_second")
    return {
        "model": slug,
        "model_display": obj.get("name") or slug,
        "vendor": vendor,
        "index": round(float(index), 2),
        "price_in": round(float(pin), 3) if isinstance(pin, (int, float)) else None,
        "price_out": round(float(pout), 3) if isinstance(pout, (int, float)) else None,
        "speed": round(float(spd), 1) if isinstance(spd, (int, float)) else None,
        "open_weights": None,
        "release_date": obj.get("release_date"),
        "context": None,
        "effort": None,
        "name_full": obj.get("name"),
    }


def harvest(blob, decoder, seen):
    """Pull models out of the RSC payload.

    Model objects live inside JSON arrays. The page ships two kinds:
      - initialModels     : few objects, but complete (price, speed, context)
      - comparableReleases: many objects, only slug/name/index
    So collect rich and thin entries separately and let rich win.
    """
    rich = {}
    thin = {}
    for m in re.finditer(r'"[A-Za-z_]{2,24}"\s*:\s*\[', blob):
        start = blob.find("[", m.start())
        if start < 0:
            continue
        try:
            arr, _end = decoder.raw_decode(blob, start)
        except Exception:
            continue
        if not isinstance(arr, list) or len(arr) < 2:
            continue
        bucket = []
        collect_model_dicts(arr, bucket)
        for one in bucket:
            item = normalize(one)
            if not item:
                continue
            if item.get("price_out") is not None or item.get("price_in") is not None:
                rich[item["model"]] = item
            else:
                thin.setdefault(item["model"], item)

    merged = dict(thin)
    merged.update(rich)
    seen.update(merged)
    return


def harvest_legacy(blob, decoder, seen):
    for m in re.finditer(r'"[A-Za-z_]{2,24}"\s*:\s*\[', blob):
        start = blob.find("[", m.start())
        if start < 0:
            continue
        try:
            arr, _end = decoder.raw_decode(blob, start)
        except Exception:
            continue
        if not isinstance(arr, list) or len(arr) < 2:
            continue
        bucket = []
        collect_model_dicts(arr, bucket)
        for one in bucket:
            item = normalize(one)
            if item:
                seen[item["model"]] = item

    if seen:
        return

    for m in re.finditer(r'"intelligence[_A-Za-z]*"\s*:', blob):
        pos = m.start()
        start = blob.rfind("{", max(0, pos - 6000), pos)
        tries = 0
        while start >= 0 and tries < 8:
            tries += 1
            try:
                obj, _end = decoder.raw_decode(blob, start)
            except Exception:
                start = blob.rfind("{", max(0, pos - 6000), start)
                continue
            bucket = []
            collect_model_dicts(obj, bucket)
            for one in bucket:
                item = normalize(one)
                if item:
                    seen[item["model"]] = item
            break


MERGE_FIELDS = ("price_in", "price_out", "speed", "context", "effort",
                "open_weights", "release_date", "name_full")


def merge_variants(items):
    """One row per model.

    The page ships several objects per model (one per effort variant like
    high/xhigh and one condensed entry). Keep the highest scoring variant
    as the row and borrow any missing fields from the others.
    """
    merged = {}
    for item in items:
        key = item["model"]
        cur = merged.get(key)
        if cur is None:
            item["variants"] = 1
            merged[key] = item
            continue
        cur["variants"] = cur.get("variants", 1) + 1
        if item["index"] > cur["index"]:
            for field in MERGE_FIELDS:
                if item.get(field) is None and cur.get(field) is not None:
                    item[field] = cur[field]
            item["variants"] = cur["variants"]
            merged[key] = item
        else:
            for field in MERGE_FIELDS:
                if cur.get(field) is None and item.get(field) is not None:
                    cur[field] = item[field]
    return list(merged.values())


def prop_array(blob, prop):
    """Decode the JSON array stored under "prop" in the flight payload."""
    needle = '"' + prop + '":'
    pos = blob.find(needle)
    decoder = json.JSONDecoder()
    while pos >= 0:
        start = blob.find("[", pos)
        if start >= 0:
            try:
                arr, _end = decoder.raw_decode(blob, start)
            except Exception:
                arr = None
            if isinstance(arr, list) and any(
                isinstance(x, dict) and any(k in x for k in INDEX_KEYS) for x in arr
            ):
                return arr
        pos = blob.find(needle, pos + len(needle))
    return None


def page_models(url):
    status, body = fetch(url)
    if status != 200:
        return [], 0, "http " + str(status)
    blob = rsc_blob(body.decode("utf-8", "replace"))
    if not blob:
        return [], 0, "empty rsc payload"

    items = []
    arr = prop_array(blob, "initialModels")
    if arr:
        bucket = []
        collect_model_dicts(arr, bucket)
        for one in bucket:
            item = normalize(one)
            if item:
                items.append(item)

    if len(items) < 10:
        seen = {}
        harvest(blob, json.JSONDecoder(), seen)
        items = list(seen.values())

    return items, len(blob), ""


def collect_from_page():
    items, size, err = page_models(PAGE_URL)
    if len(items) >= 10:
        return items, size
    print("primary page gave", len(items), "models", err)
    items2, size2, err2 = page_models(FALLBACK_PAGE_URL)
    if items2:
        return items2, size2
    raise RuntimeError("no models from either page: " + err + " / " + err2)


def collect_from_api(key):
    """Try the /free route first (works for free-tier keys), then the standard one."""
    last = ""
    for url in (API_URL_FREE, API_URL):
        try:
            return _collect_from_url(url, key)
        except Exception as exc:
            last = url + " -> " + type(exc).__name__ + ": " + str(exc)[:160]
            print("api endpoint failed:", last)
    raise RuntimeError(last or "api failed")


def _collect_from_url(url, key):
    """官方 API：分页拉全量；字段结构与页面 RSC 不同，用 normalize_api 解析。"""
    out = {}
    page = 1
    total_pages = 1
    total_bytes = 0
    while True:
        sep = "&" if "?" in url else "?"
        status, body = fetch(url + sep + "page=%d" % page, {"x-api-key": key})
        text = body.decode("utf-8", "replace")
        total_bytes += len(body)
        if status != 200:
            raise RuntimeError("api http " + str(status) + " " + text[:160])
        payload = json.loads(text)
        rows = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise RuntimeError("unexpected api payload keys: " + str(list(payload)[:8]))
        if rows and page == 1:
            print("api sample keys:", list(rows[0])[:20])
        for obj in rows:
            if not isinstance(obj, dict):
                continue
            item = normalize_api(obj) or normalize(obj)
            if item:
                out[item["model"]] = item
        pg = payload.get("pagination") if isinstance(payload, dict) else None
        total_pages = int((pg or {}).get("total_pages") or 1)
        if not pg or not pg.get("has_more") or page >= total_pages or page >= 20:
            break
        page += 1
    if not out:
        raise RuntimeError("no models parsed from " + url)
    print("api pages:", total_pages, "| api models:", len(out))
    return list(out.values()), total_bytes



def main():
    key = (os.environ.get("AA_API_KEY") or "").strip()
    source = "page"
    models = []
    detail = ""

    if key:
        try:
            models, detail = collect_from_api(key)
            source = "api"
        except Exception as exc:
            print("api failed:", type(exc).__name__, str(exc)[:200])
            models = []

    if not models:
        models, detail = collect_from_page()
        source = "page"

    if not models:
        print("no models parsed")
        return 1

    models = merge_variants(models)
    models.sort(key=lambda item: item["index"], reverse=True)
    for rank, item in enumerate(models, 1):
        item["rank"] = rank

    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    payload = {
        "date": today,
        "source": source,
        "fetched_at": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "doc": DOC_URL,
        "model_count": len(models),
        "models": models,
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
    with open(os.path.join(OUT_DIR, "latest.json"), "w", encoding="utf-8") as fh:
        fh.write(text)
    with open(os.path.join(OUT_DIR, today + ".json"), "w", encoding="utf-8") as fh:
        fh.write(text)

    print("source:", source, "| models:", len(models), "| payload:", detail)
    for item in models[:5]:
        print("  ", item["rank"], item["model_display"], item["vendor"], item["index"])
    print("wrote", OUT_DIR + "/latest.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
