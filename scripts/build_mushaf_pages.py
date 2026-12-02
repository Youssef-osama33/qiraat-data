from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
META_DIR = ROOT / "meta"
OUTPUT_FILE = META_DIR / "mushaf_pages.json"

API_BASE = "https://api.quran.com/api/v4"
USER_AGENT = "qiraat-data-pages-builder/1.0 (+https://github.com/Youssef-osama33/qiraat-data)"


def fetch_json(url: str, retries: int = 3) -> dict[str, Any]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == retries:
                raise RuntimeError(f"Failed to fetch {url}: {exc}") from exc
            time.sleep(1.5 * attempt)
    raise RuntimeError(f"Unreachable retry loop for {url}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    hafs_index = json.loads((BASE_DIR / "index.json").read_text(encoding="utf-8"))
    expected_total_ayahs = int(hafs_index["total_ayahs"])

    # جمع بيانات الصفحات والأجزاء والأحزاب للـ 6,236 آية عبر الأجزاء الـ 30
    verses_by_key: dict[tuple[int, int], dict[str, int]] = {}

    for juz in range(1, 31):
        page = 1
        while True:
            url = f"{API_BASE}/verses/by_juz/{juz}?per_page=50&page={page}"
            data = fetch_json(url)
            for v in data.get("verses", []):
                s_str, a_str = str(v["verse_key"]).split(":", 1)
                sid, ayah_kufi = int(s_str), int(a_str)
                verses_by_key[(sid, ayah_kufi)] = {
                    "surah_id": sid,
                    "ayah_kufi": ayah_kufi,
                    "page": int(v["page_number"]),
                    "juz": int(v["juz_number"]),
                    "hizb": int(v.get("hizb_number", 0)),
                }

            next_page = (data.get("pagination") or {}).get("next_page")
            if not next_page:
                break
            page = int(next_page)
        print(f"Fetched Juz {juz:02d}/30 (cumulative verses: {len(verses_by_key)})")
        time.sleep(0.08)

    if len(verses_by_key) != expected_total_ayahs:
        raise RuntimeError(
            f"Verse count mismatch: fetched {len(verses_by_key)}, expected {expected_total_ayahs}"
        )

    by_page: dict[int, list[dict[str, int]]] = defaultdict(list)
    surah_start_page: dict[str, int] = {}
    juz_start_page: dict[str, int] = {}

    for key in sorted(verses_by_key.keys()):
        item = verses_by_key[key]
        p = item["page"]
        by_page[p].append(item)

        s_key = str(item["surah_id"])
        if s_key not in surah_start_page or p < surah_start_page[s_key]:
            surah_start_page[s_key] = p

        j_key = str(item["juz"])
        if j_key not in juz_start_page or p < juz_start_page[j_key]:
            juz_start_page[j_key] = p

    missing_pages = [p for p in range(1, 605) if p not in by_page]
    if missing_pages:
        raise RuntimeError(f"Missing Mushaf pages: {missing_pages[:15]}")

    pages_out: list[dict[str, Any]] = []
    for p in range(1, 605):
        items = sorted(by_page[p], key=lambda x: (x["surah_id"], x["ayah_kufi"]))
        segments: list[dict[str, int]] = []
        for it in items:
            sid, ay = it["surah_id"], it["ayah_kufi"]
            if segments and segments[-1]["surah_id"] == sid and segments[-1]["end_ayah"] + 1 == ay:
                segments[-1]["end_ayah"] = ay
            else:
                segments.append({"surah_id": sid, "start_ayah": ay, "end_ayah": ay})

        surahs_on_page: list[int] = []
        for seg in segments:
            if seg["surah_id"] not in surahs_on_page:
                surahs_on_page.append(seg["surah_id"])

        pages_out.append(
            {
                "page": p,
                "juz": items[0]["juz"],
                "hizb": items[0]["hizb"],
                "surahs": surahs_on_page,
                "segments": segments,
            }
        )

    payload = {
        "schema_version": "1.0.0",
        "source": "KFGQPC Madinah Mushaf 604-page map (via Quran.com API v4)",
        "total_pages": len(pages_out),
        "total_ayahs": len(verses_by_key),
        "surah_start_page": {str(i): surah_start_page[str(i)] for i in range(1, 115)},
        "juz_start_page": {str(i): juz_start_page[str(i)] for i in range(1, 31)},
        "pages": pages_out,
    }

    META_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"\nSaved {OUTPUT_FILE.relative_to(ROOT)}: {len(pages_out)} pages covering {len(verses_by_key)} ayahs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
