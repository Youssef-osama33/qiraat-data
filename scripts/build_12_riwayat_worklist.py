from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import unicodedata
import urllib.request
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
USER_AGENT = "qiraat-data-worklist/0.3.1 (+https://github.com/Youssef-osama33/qiraat-data)"

MISSING_12_MAP: dict[int, str] = {
    7: "hisham",
    8: "ibn_dhakwan",
    11: "khalaf_hamzah",
    12: "khallad",
    13: "abu_harith",
    14: "duri_kisai",
    15: "ibn_wardan",
    16: "ibn_jammaz",
    17: "ruways",
    18: "rawh",
    19: "ishaq",
    20: "idris",
}

HARAKAT_RE = re.compile(
    r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u08d3-\u08ff\u0640\u200b\ufeff]"
)
PUNCT_RE = re.compile(r"[^\u0621-\u064a\u0671\s]")


def parse_surah_spec(spec: str) -> list[int]:
    result: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start, end = int(start_s.strip()), int(end_s.strip())
            if start > end:
                start, end = end, start
            result.update(range(start, end + 1))
        else:
            result.add(int(part))
    return sorted(result)


def fetch_gz_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(gzip.decompress(resp.read()).decode("utf-8"))


def uthmani_fuzzy_key(word: str) -> str:
    s = unicodedata.normalize("NFC", word)
    s = HARAKAT_RE.sub("", s)
    s = PUNCT_RE.sub("", s).strip()
    if not s:
        return ""
    s = (
        s.replace("ٱ", "ا")
        .replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ئ", "ي")
        .replace("ؤ", "و")
        .replace("ة", "ه")
        .replace("ء", "")
    )
    if len(s) <= 1:
        return s
    return s[0] + s[1:].replace("ا", "")


def strip_alef_ya(key: str) -> str:
    if len(key) <= 1:
        return key
    return key[0] + key[1:].replace("ي", "").replace("و", "")


def match_phrase_in_ayah(
    phrase: str,
    surah_ayahs: dict[int, list[dict[str, Any]]],
    ayah_num: int,
) -> tuple[list[dict[str, Any]] | None, str]:
    raw_tokens = [t for t in phrase.strip().split() if uthmani_fuzzy_key(t)]
    if not raw_tokens or ayah_num not in surah_ayahs:
        return None, "empty_or_missing_ayah"

    # نافذة البحث: الآية الحالية + أول 5 كلمات من الآية التالية (للعبارات العابرة كـ فك رقبة أو إطعام)
    window = list(surah_ayahs[ayah_num])
    if (ayah_num + 1) in surah_ayahs:
        window.extend(surah_ayahs[ayah_num + 1][:5])

    p_keys = [uthmani_fuzzy_key(t) for t in raw_tokens]
    w_keys = [uthmani_fuzzy_key(w["uthmani"]) for w in window]
    n = len(p_keys)

    for i in range(len(window) - n + 1):
        if w_keys[i : i + n] == p_keys:
            return window[i : i + n], "exact"

    p_cons = [strip_alef_ya(k) for k in p_keys]
    w_cons = [strip_alef_ya(k) for k in w_keys]
    for i in range(len(window) - n + 1):
        if w_cons[i : i + n] == p_cons and all(len(c) >= 2 for c in p_cons):
            return window[i : i + n], "consonant"

    p_joined = " ".join(p_keys)
    best_ratio = 0.0
    best_slice: list[dict[str, Any]] | None = None
    for i in range(len(window) - n + 1):
        w_joined = " ".join(w_keys[i : i + n])
        ratio = SequenceMatcher(None, p_joined, w_joined).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_slice = window[i : i + n]

    if best_ratio >= 0.80 and best_slice is not None:
        return best_slice, f"fuzzy({best_ratio:.2f})"

    return None, f"contaminated(best={best_ratio:.2f})"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Print sanitized 12-riwayat worklist for a target surah range."
    )
    parser.add_argument(
        "--surahs",
        default="090-092",
        help="Surah range/list, e.g. '090-092' or '086-089'.",
    )
    args = parser.parse_args()

    index = json.loads((BASE_DIR / "index.json").read_text(encoding="utf-8"))
    available = {s["surah_id"] for s in index["surahs"]}
    target_surahs = [sid for sid in parse_surah_spec(args.surahs) if sid in available]
    if not target_surahs:
        print(f"No valid in-scope surahs matched '{args.surahs}'.")
        return 1

    base_ayahs: dict[int, dict[int, list[dict[str, Any]]]] = {}
    for sid in target_surahs:
        s_doc = json.loads((BASE_DIR / f"{sid:03d}.json").read_text(encoding="utf-8"))
        base_ayahs[sid] = {
            int(
                a.get("ayah_number")
                or a.get("ayah")
                or a.get("number")
                or a["words"][0]["loc"].split(":")[1]
            ): a["words"]
            for a in s_doc["ayahs"]
            if a.get("words")
        }

    q_doc = fetch_gz_json("https://quranpedia.net/dumps/qiraat.json.gz")
    verified_queue: dict[int, list[dict[str, Any]]] = defaultdict(list)
    rejected_details: list[dict[str, Any]] = []
    skipped_101_6 = 0

    for item in q_doc["data"]:
        sid = item.get("surah")
        if sid not in base_ayahs:
            continue
        ayah = item.get("ayah")

        for block in item.get("qiraat", []):
            ayah_word = (block.get("ayah_word") or "").strip()
            hafs_texts: set[str] = set()
            variants_for_12: list[tuple[str, list[str]]] = []

            for q in block.get("qiraat", []):
                q_text = (q.get("qiraa_text") or "").strip()
                rawi_ids = [(rw.get("rawi") or {}).get("id") for rw in q.get("rewayat", [])]
                if 10 in rawi_ids:
                    hafs_texts.add(q_text)

            for q in block.get("qiraat", []):
                q_text = (q.get("qiraa_text") or "").strip()
                if not q_text or q_text in hafs_texts:
                    continue
                hit_12 = [
                    MISSING_12_MAP[rid]
                    for rw in q.get("rewayat", [])
                    if (rid := (rw.get("rawi") or {}).get("id")) in MISSING_12_MAP
                ]
                if hit_12:
                    variants_for_12.append((q_text, sorted(set(hit_12))))

            if not variants_for_12:
                continue

            matched_words, match_mode = match_phrase_in_ayah(
                ayah_word, base_ayahs[sid], ayah
            )
            if matched_words is None:
                if sid == 101 and ayah == 6:
                    skipped_101_6 += 1
                else:
                    rejected_details.append(
                        {
                            "ref": f"{sid}:{ayah}",
                            "ayah_word": ayah_word,
                            "reason": match_mode,
                            "variants": variants_for_12,
                        }
                    )
                continue

            verified_queue[sid].append(
                {
                    "locs": [w["loc"] for w in matched_words],
                    "base_uthmani": " ".join(w["uthmani"] for w in matched_words),
                    "match_mode": match_mode,
                    "variants": variants_for_12,
                }
            )

    print(
        f"=== Worklist ({args.surahs}) | surahs={len(target_surahs)} "
        f"| rejected={len(rejected_details)} (skipped_101_6={skipped_101_6}) ==="
    )
    bazzi_dir = DIFFS_DIR / "bazzi"

    for sid in target_surahs:
        rows = verified_queue.get(sid, [])
        bazzi_doc = json.loads((bazzi_dir / f"{sid:03d}.json").read_text(encoding="utf-8"))
        meem_count = sum(
            1 for e in bazzi_doc["entries"] if "meem_jam_silah" in e["variants"][0].get("usul_tags", [])
        )
        qasr_count = sum(
            1 for e in bazzi_doc["entries"] if "madd_munfasil_qasr" in e["variants"][0].get("usul_tags", [])
        )
        print(f"\n--- Surah {sid:03d} | blocks={len(rows)} | bazzi_usul(meem={meem_count}, qasr={qasr_count}) ---")
        for row in rows:
            loc_str = "+".join(row["locs"])
            print(f"  [{loc_str}] base='{row['base_uthmani']}' ({row['match_mode']})")
            for q_text, r_list in row["variants"]:
                print(f"    -> {', '.join(r_list)} :: {q_text}")

    if rejected_details:
        print(f"\n=== Rejected Blocks Audit ({len(rejected_details)}) ===")
        for item in rejected_details[:15]:
            print(f"  [REJECTED {item['ref']}] phrase='{item['ayah_word']}' ({item['reason']})")
            for q_text, r_list in item["variants"]:
                print(f"    -> {', '.join(r_list)} :: {q_text}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
