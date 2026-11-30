import datetime
import json
import os
import sys
import urllib.request

HF = "https://huggingface.co"
UA = {"User-Agent": "operit-client"}

def head(url):
    req = urllib.request.Request(url, headers=UA, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status, dict(r.headers)
    except Exception as e:
        return "ERR", {"err": str(e)[:60]}

def get(url, t=90):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=t) as r:
        return r.read()

print("=== dataset meta ===")
meta = json.loads(get(HF + "/api/datasets/lmarena-ai/leaderboard-dataset"))
print("lastModified:", meta.get("lastModified"))
print("sha:", meta.get("sha"))

print("\n=== parquet last-modified per config (latest split) ===")
CONFIGS = ["text", "webdev", "text-to-image", "search", "agent", "vision", "text-to-video", "image-edit"]
for cfg in CONFIGS:
    url = (HF + "/datasets/lmarena-ai/leaderboard-dataset/resolve/refs%2Fconvert%2Fparquet/"
           + cfg + "/latest/0000.parquet")
    st, hdr = head(url)
    print(f"  {cfg:16s} {st}  last-modified={hdr.get('last-modified') or hdr.get('x-linked-etag')}  len={hdr.get('content-length') or hdr.get('x-linked-size')}")

print("\n=== text/latest publish_date distribution ===")
import io
import pyarrow.parquet as pq
url = HF + "/datasets/lmarena-ai/leaderboard-dataset/resolve/refs%2Fconvert%2Fparquet/text/latest/0000.parquet"
raw = get(url)
print("downloaded bytes:", len(raw))
t = pq.read_table(io.BytesIO(raw))
print("rows:", t.num_rows, "cols:", t.column_names[:8])
col = t.column("leaderboard_publish_date").to_pylist()
dates = sorted(set(str(x) for x in col if x))
print("distinct dates:", len(dates))
print("last 8:", dates[-8:])

sys.stdout.flush()
os._exit(0)
