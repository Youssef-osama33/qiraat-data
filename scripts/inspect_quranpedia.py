from __future__ import annotations

import gzip
import json
import sys
import urllib.request
from typing import Any

USER_AGENT = "qiraat-data-inspector/0.2 (+https://github.com/Youssef-osama33/qiraat-data)"


def fetch_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_json(url: str, timeout: int = 30) -> Any:
    raw = fetch_bytes(url, timeout=timeout)
    if url.endswith(".gz"):
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def preview_structure(label: str, data: Any) -> None:
    print(f"\n=== {label} ===")
    if isinstance(data, dict):
        print("root: dict | keys:", list(data.keys())[:15])
        for k in list(data.keys())[:4]:
            v = data[k]
            if isinstance(v, list):
                print(f"  {k}: list[{len(v)}]")
                for item in v[:2]:
                    print("   ", json.dumps(item, ensure_ascii=False)[:260])
            else:
                print(f"  {k}:", json.dumps(v, ensure_ascii=False)[:200])
    elif isinstance(data, list):
        print(f"root: list[{len(data)}]")
        for item in data[:3]:
            print(" ", json.dumps(item, ensure_ascii=False)[:260])


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    # 1. List all 12 mushafs (ID + Name)
    mushafs = fetch_json("https://api.quranpedia.net/v1/mushafs")
    print("=== 1. Mushafs (ID -> Name) ===")
    for m in mushafs:
        print(f"  [{m.get('id')}] {m.get('name')} | short={m.get('short_name')}")

    # 2. Check manifest.json for mushafs & qiraat dumps only
    manifest = fetch_json("https://quranpedia.net/dumps/manifest.json")
    print("\n=== 2. Manifest (mushafs & qiraat) ===")
    if isinstance(manifest, dict):
        print("manifest keys:", list(manifest.keys())[:10])
        if "version" in manifest or "generated_at" in manifest:
            print("version/date:", manifest.get("version"), manifest.get("generated_at"))
        files = manifest.get("files") or manifest.get("dumps") or []
        if isinstance(files, list):
            for f in files:
                s = json.dumps(f, ensure_ascii=False)
                if "mushaf" in s.lower() or "qiraat" in s.lower():
                    print(" ", s[:180])
        elif isinstance(files, dict):
            for k, v in files.items():
                if "mushaf" in k.lower() or "qiraat" in k.lower():
                    print(f"  {k}: {json.dumps(v, ensure_ascii=False)[:140]}")

    # 3. Inspect exact JSON schema of mushafs-1.json.gz and qiraat.json.gz
    m1 = fetch_json("https://quranpedia.net/dumps/mushafs-1.json.gz", timeout=45)
    preview_structure("3. mushafs-1.json.gz", m1)

    qiraat = fetch_json("https://quranpedia.net/dumps/qiraat.json.gz", timeout=45)
    preview_structure("4. qiraat.json.gz", qiraat)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
