"""Download the EasyEDA component JSON the LCSC converter tests run on (polite: slow + backoff).

    uv run python tests/fetch_fixtures.py            # the standard set, fixtures/lcsc-codes.txt
    uv run python tests/fetch_fixtures.py C123 ...   # more parts

The files stay on your machine (fixtures/lcsc/ is git-ignored): EasyEDA's library terms don't allow
redistributing its data, so they aren't in the repo."""
import json, sys, time
from pathlib import Path
import httpx

OUT = Path(__file__).parent / "fixtures" / "lcsc"
OUT.mkdir(parents=True, exist_ok=True)
CODES = sys.argv[1:] or (Path(__file__).parent / "fixtures" / "lcsc-codes.txt").read_text().split()
for code in CODES:
    if (OUT / f"{code}.json").exists():
        continue
    for attempt in range(4):
        r = httpx.get(f"https://easyeda.com/api/products/{code}/components", params={"version": "6.4.19.5"},
                      headers={"User-Agent": "kilo-tests/0.1"}, timeout=30)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"):
            break
        time.sleep(30 * (attempt + 1))
    else:
        print(code, "GAVE UP", r.status_code, flush=True); continue
    d = r.json()
    if not d.get("success") or not d.get("result"):
        print(code, "FAILED", str(d)[:100], flush=True); continue
    res = d["result"]
    (OUT / f"{code}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    print(code, res.get("title"), "|", (res.get("packageDetail") or {}).get("title"), "| subparts:", len(res.get("subparts") or []), flush=True)
    time.sleep(3)
