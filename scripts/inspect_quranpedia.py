from __future__ import annotations

import gzip
import json
import sys
import urllib.request

USER_AGENT = "qiraat-data-inspector/0.2 (+https://github.com/Youssef-osama33/qiraat-data)"


def fetch_gz_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(gzip.decompress(resp.read()).decode("utf-8"))


def inspect_mushaf(mid: int, label: str) -> None:
    doc = fetch_gz_json(f"https://quranpedia.net/dumps/mushafs-{mid}.json.gz")
    data = doc["data"]
    print(f"=== {label} (mushafs-{mid}) ===")
    print("data keys:", list(data.keys()))
    for k, v in data.items():
        if isinstance(v, list) and v:
            print(f"  {k}: list[{len(v)}], item0 keys={list(v[0].keys()) if isinstance(v[0], dict) else type(v[0]).__name__}")
            for item in v[:4]:
                print("   ", json.dumps(item, ensure_ascii=False)[:240])


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    inspect_mushaf(1, "Hafs")
    inspect_mushaf(4, "Warsh")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
