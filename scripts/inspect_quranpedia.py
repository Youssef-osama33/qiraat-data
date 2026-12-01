from __future__ import annotations

import gzip
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = "qiraat-data-inspector/0.2 (+https://github.com/Youssef-osama33/qiraat-data)"
PROBE_URLS = [
    "https://quranpedia.net/dumps",
    "https://api.quranpedia.net/",
    "https://api.quranpedia.net/v1/dumps",
    "https://api.quranpedia.net/v1/mushafs",
    "https://api.quranpedia.net/v1/narrations",
]


def fetch_raw(url: str, timeout: int = 25) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, ctype, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), b""
    except Exception as exc:
        return 0, str(exc), b""


def extract_dump_links(base_url: str, text: str) -> list[str]:
    patterns = [
        r'https?://[^\s"\'<>]+?\.json\.gz',
        r'["\'](/[^"\'<>]+?\.json\.gz)["\']',
        r'https?://[^\s"\'<>]+?manifest\.json',
        r'["\'](/[^"\'<>]+?manifest\.json)["\']',
    ]
    found: set[str] = set()
    for pat in patterns:
        for match in re.findall(pat, text):
            full = urllib.parse.urljoin(base_url, match)
            found.add(full)
    return sorted(found)


def summarize_json_shape(data: Any, max_items: int = 3) -> str:
    if isinstance(data, dict):
        lines = [f"dict keys ({len(data)}): {list(data.keys())[:15]}"]
        for k in list(data.keys())[:5]:
            v = data[k]
            if isinstance(v, list):
                sample_keys = (
                    list(v[0].keys()) if v and isinstance(v[0], dict) else type(v[0]).__name__ if v else "empty"
                )
                lines.append(f"  - {k}: list[{len(v)}], item={sample_keys}")
                for item in v[:max_items]:
                    lines.append("    " + json.dumps(item, ensure_ascii=False)[:220])
            elif isinstance(v, dict):
                lines.append(f"  - {k}: dict keys={list(v.keys())[:10]}")
            else:
                lines.append(f"  - {k}: {repr(v)[:140]}")
        return "\n".join(lines)
    if isinstance(data, list):
        lines = [f"list[{len(data)}]"]
        for item in data[:max_items]:
            lines.append("  " + json.dumps(item, ensure_ascii=False)[:220])
        return "\n".join(lines)
    return repr(data)[:220]


def inspect_gz_sample(url: str) -> None:
    print(f"\n=== Inspecting sample dump: {url} ===")
    status, ctype, raw = fetch_raw(url, timeout=45)
    print(f"HTTP {status} | {ctype} | compressed={len(raw):,} bytes")
    if status != 200 or not raw:
        return
    try:
        payload = gzip.decompress(raw) if url.endswith(".gz") else raw
        data = json.loads(payload.decode("utf-8"))
    except Exception as exc:
        print(f"Parse error: {exc}")
        return
    print(summarize_json_shape(data, max_items=2))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    all_links: set[str] = set()

    print("=== 1. Probing Quranpedia endpoints ===")
    for url in PROBE_URLS:
        status, ctype, raw = fetch_raw(url)
        print(f"[{status}] {url} ({ctype}, {len(raw):,} bytes)")
        if status != 200 or not raw:
            continue
        text = raw.decode("utf-8", errors="replace")
        if "json" in ctype.lower() or text.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(text)
                print(summarize_json_shape(parsed, max_items=3))
            except json.JSONDecodeError:
                pass
        for link in extract_dump_links(url, text):
            all_links.add(link)

    print(f"\n=== 2. Discovered dump/manifest links ({len(all_links)}) ===")
    for link in sorted(all_links):
        print(f"  - {link}")

    # Inspect manifest + first mushaf/qiraat sample (read-only, single pass)
    manifests = [u for u in sorted(all_links) if "manifest" in u.lower()]
    for m_url in manifests[:1]:
        inspect_gz_sample(m_url)

    mushaf_samples = [
        u for u in sorted(all_links)
        if u.endswith(".json.gz") and any(k in u.lower() for k in ("warsh", "qaloon", "mushaf", "qiraat"))
    ]
    for s_url in mushaf_samples[:2]:
        inspect_gz_sample(s_url)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
