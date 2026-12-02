from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "text" / "hafs_base"

API_BASE = "https://api.quran.com/api/v4"
SURAH_IDS = list(range(1, 115))  # المصحف كاملاً (114 سورة)
SOURCE_LABEL = "KFGQPC Uthmanic Hafs (via Quran.com API v4)"

TASHKEEL_RE = re.compile(r"[\u0640\u064b-\u065f\u0670\u06d6-\u06ed]")
INVISIBLE_MARKS_RE = re.compile(r"[\u200b\u200e\u200f\ufeff\u00a0]")
STAGGERED_TANWEEN_RE = re.compile(r"([\u064b\u064c\u064d])\u06ed")


def fetch_json(url: str, retries: int = 3) -> dict[str, Any]:
    headers = {
        "User-Agent": "qiraat-data-builder/1.1 (+https://github.com/Youssef-osama33/qiraat-data)",
        "Accept": "application/json",
    }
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


def clean_uthmani(text: str) -> str:
    cleaned = text.replace("\u06de", "")
    cleaned = INVISIBLE_MARKS_RE.sub("", cleaned)
    cleaned = STAGGERED_TANWEEN_RE.sub(r"\1", cleaned)
    cleaned = re.sub(r" {2,}", " ", cleaned)
    return cleaned.strip()


def clean_imlaei(text: str) -> str:
    cleaned = clean_uthmani(text)
    cleaned = TASHKEEL_RE.sub("", cleaned)
    cleaned = cleaned.replace("\u0671", "ا")
    return cleaned.strip()


def fetch_surah(surah_id: int) -> dict[str, Any]:
    chapter_data = fetch_json(f"{API_BASE}/chapters/{surah_id}?language=ar")
    name_ar = chapter_data["chapter"]["name_arabic"].strip()

    ayahs: list[dict[str, Any]] = []
    page = 1

    while True:
        url = (
            f"{API_BASE}/verses/by_chapter/{surah_id}"
            f"?language=ar&words=true&word_fields=text_uthmani,text_imlaei"
            f"&per_page=50&page={page}"
        )
        data = fetch_json(url)

        for verse in data.get("verses", []):
            ayah_kufi = int(verse["verse_number"])
            raw_words = [
                w for w in verse.get("words", []) if w.get("char_type_name") == "word"
            ]

            words: list[dict[str, Any]] = []
            for idx, w in enumerate(raw_words, start=1):
                uthmani = clean_uthmani(w.get("text_uthmani", ""))
                imlaei = clean_imlaei(w.get("text_imlaei") or uthmani)
                if not uthmani or not imlaei:
                    raise ValueError(
                        f"Empty word encountered at {surah_id}:{ayah_kufi}:{idx}"
                    )
                words.append(
                    {
                        "w": idx,
                        "loc": f"{surah_id}:{ayah_kufi}:{idx}",
                        "uthmani": uthmani,
                        "imlaei": imlaei,
                    }
                )

            ayahs.append({"ayah_kufi": ayah_kufi, "words": words})

        next_page = data.get("pagination", {}).get("next_page")
        if not next_page:
            break
        page = int(next_page)

    return {
        "schema_version": "1.1.0",
        "source": SOURCE_LABEL,
        "surah_id": surah_id,
        "name_ar": name_ar,
        "ayahs": ayahs,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    index_entries: list[dict[str, Any]] = []
    total_ayahs = 0
    total_words = 0

    for surah_id in SURAH_IDS:
        surah = fetch_surah(surah_id)
        filename = f"{surah_id:03d}.json"
        target = OUTPUT_DIR / filename

        serialized = json.dumps(surah, ensure_ascii=False, indent=2) + "\n"
        target.write_text(serialized, encoding="utf-8")

        s_ayahs = len(surah["ayahs"])
        s_words = sum(len(a["words"]) for a in surah["ayahs"])
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()

        total_ayahs += s_ayahs
        total_words += s_words
        index_entries.append(
            {
                "surah_id": surah_id,
                "name_ar": surah["name_ar"],
                "file": filename,
                "ayah_count": s_ayahs,
                "word_count": s_words,
                "sha256": digest,
            }
        )
        print(f"Saved text/hafs_base/{filename} ({surah['name_ar']}): {s_ayahs} ayahs, {s_words} words")
        time.sleep(0.15)

    index_payload = {
        "schema_version": "1.1.0",
        "source": SOURCE_LABEL,
        "scope": ["1-114"],
        "surah_count": len(index_entries),
        "total_ayahs": total_ayahs,
        "total_words": total_words,
        "surahs": index_entries,
    }
    (OUTPUT_DIR / "index.json").write_text(
        json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"\nDone: {len(index_entries)} surah files | {total_ayahs} ayahs | {total_words} words")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
