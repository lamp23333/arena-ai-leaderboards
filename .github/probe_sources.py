import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"}


def get(u, t=40, extra=None):
    h = dict(UA)
    if extra:
        h.update(extra)
    req = urllib.request.Request(u, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=t) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return "ERR", str(e).encode()


print("### HF dataset search ###")
for q in ("lmarena", "arena leaderboard", "chatbot arena", "arena-elo"):
    u = "https://huggingface.co/api/datasets?search=" + urllib.parse.quote(q) + "&limit=20&sort=lastModified&direction=-1"
    st, body = get(u)
    print(f"\n-- query {q!r} -> {st}")
    if st != 200:
        continue
    try:
        rows = json.loads(body)
    except Exception:
        print("   parse fail")
        continue
    for d in rows[:8]:
        print(f"   {d.get('id'):56s} lastMod={str(d.get('lastModified'))[:19]} dl={d.get('downloads')}")


print("\n### arena.ai endpoints (JSON) ###")
paths = [
    "/api/config",
    "/nextjs-api/leaderboard",
    "/nextjs-api/leaderboard/chat/text",
    "/api/leaderboard?name=text",
    "/leaderboard/chat/text.json",
    "/api/v1/leaderboard",
]
for p in paths:
    st, body = get("https://arena.ai" + p)
    print(f"  {st}  {len(body):6d}B  {p}")

sys.stdout.flush()
os._exit(0)
