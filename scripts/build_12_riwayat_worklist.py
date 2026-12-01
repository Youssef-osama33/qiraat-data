from __future__ import annotations

import gzip
import json
import re
import sys
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
USER_AGENT = "qiraat-data-worklist/0.3 (+https://github.com/Youssef-osama33/qiraat-data)"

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


def fetch_gz_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(gzip.decompress(resp.read()).decode("utf-8"))


def uthmani_fuzzy_key(word: str) -> str:
    """مفتاح مطابقة بين الإملائي (qiraat.json.gz) والعثماني (hafs_base) بحذف الألفات الوسطية والتشكيل."""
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
    # حذف الألف الوسطية لتوحيد (مالك/ملك، الصراط/الصرط، أدراك/أدريك، السماوات/السموت)
    head = s[0]
    tail = s[1:].replace("ا", "")
    return head + tail


def strip_alef_ya(key: str) -> str:
    if len(key) <= 1:
        return key
    return key[0] + key[1:].replace("ي", "").replace("و", "")


def match_phrase_in_ayah(
    phrase: str,
    surah_ayahs: dict[int, list[dict[str, Any]]],
    ayah_num: int,
) -> tuple[list[dict[str, Any]] | None, str]:
    """يطابق العبارة ضد كلمات الآية (مع أول كلمتين من الآية التالية لحالات الإدغام العابر كالرحيم مالك)."""
    raw_tokens = [t for t in phrase.strip().split() if uthmani_fuzzy_key(t)]
    if not raw_tokens or ayah_num not in surah_ayahs:
        return None, "empty_or_missing_ayah"

    # نافذة البحث: كلمات الآية الحالية + أول كلمتين من الآية التالية (للإدغام أو الوصل)
    window = list(surah_ayahs[ayah_num])
    if (ayah_num + 1) in surah_ayahs:
        window.extend(surah_ayahs[ayah_num + 1][:2])

    p_keys = [uthmani_fuzzy_key(t) for t in raw_tokens]
    w_keys = [uthmani_fuzzy_key(w["uthmani"]) for w in window]
    n = len(p_keys)

    # 1. مطابقة دقيقة بالمفتاح العثماني-الإملائي
    for i in range(len(window) - n + 1):
        if w_keys[i : i + n] == p_keys:
            return window[i : i + n], "exact"

    # 2. مطابقة مرنة بحذف حروف العلة الوسطية (مثل أَدْرَاكَ vs أَدْرَىٰكَ، صَلَاة vs صَلَوٰة)
    p_cons = [strip_alef_ya(k) for k in p_keys]
    w_cons = [strip_alef_ya(k) for k in w_keys]
    for i in range(len(window) - n + 1):
        if w_cons[i : i + n] == p_cons and all(len(c) >= 2 for c in p_cons):
            return window[i : i + n], "consonant"

    # 3. مطابقة تشابه عالية (>= 0.80) على مستوى النافذة لاكتشاف فروق رسم طفيفة مع منع التلوّث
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

    index = json.loads((BASE_DIR / "index.json").read_text(encoding="utf-8"))
    scope_surahs = [s["surah_id"] for s in index["surahs"]]
    base_ayahs: dict[int, dict[int, list[dict[str, Any]]]] = {}

    for sid in scope_surahs:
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

    valid_blocks = 0
    rejected_blocks: list[str] = []
    riwaya_clean_counts: Counter[str] = Counter()
    surah_valid_counts: Counter[int] = Counter()
    verified_queue: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for item in q_doc["data"]:
        sid = item.get("surah")
        if sid not in base_ayahs:
            continue
        ayah = item.get("ayah")

        for block in item.get("qiraat", []):
            ayah_word = (block.get("ayah_word") or "").strip()

            # استخراج قراءة حفص (rawi=10) واستبعاد الموافِق لحفص
            hafs_texts: set[str] = set()
            variants_for_12: list[tuple[str, list[str]]] = []

            for q in block.get("qiraat", []):
                q_text = (q.get("qiraa_text") or "").strip()
                rawi_ids = [
                    (rw.get("rawi") or {}).get("id")
                    for rw in q.get("rewayat", [])
                ]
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
                rejected_blocks.append(f"{sid}:{ayah} [{ayah_word}] ({match_mode})")
                continue

            valid_blocks += 1
            surah_valid_counts[sid] += 1
            locs = [w["loc"] for w in matched_words]
            base_uthmani = " ".join(w["uthmani"] for w in matched_words)

            for _, r_list in variants_for_12:
                for rid_name in r_list:
                    riwaya_clean_counts[rid_name] += 1

            verified_queue[sid].append(
                {
                    "locs": locs,
                    "base_uthmani": base_uthmani,
                    "ayah_word": ayah_word,
                    "match_mode": match_mode,
                    "variants": variants_for_12,
                }
            )

    print("=== 1. Sanitization Summary (12 Missing Riwayat, 38 Surahs) ===")
    print(f"Valid matched blocks : {valid_blocks}")
    print(f"Rejected/contaminated: {len(rejected_blocks)}")
    if rejected_blocks:
        print("Rejected samples (up to 10):")
        for r in rejected_blocks[:10]:
            print(f"  - {r}")

    print("\n=== 2. Clean Verified Divergence Count per Missing Riwaya ===")
    for _, rid_name in sorted(MISSING_12_MAP.items()):
        print(f"  {rid_name:<15} : {riwaya_clean_counts[rid_name]} entries")

    print("\n=== 3. Surahs with Verified Entries (38-surah map) ===")
    summary_pairs = [
        f"s{sid:03d}:{surah_valid_counts[sid]}"
        for sid in scope_surahs
        if surah_valid_counts[sid] > 0
    ]
    zero_surahs = [f"{sid:03d}" for sid in scope_surahs if surah_valid_counts[sid] == 0]
    print("  With entries:", ", ".join(summary_pairs))
    print(f"  Zero entries ({len(zero_surahs)}): {', '.join(zero_surahs) or 'NONE'}")

        print("\n=== 4. Batch 2 Worklist: Surahs 100-111, 113-114 ===")
    batch2_surahs = [s for s in range(100, 115) if s != 112]
    bazzi_dir = ROOT / "diffs" / "bazzi"

    for sid in batch2_surahs:
        rows = verified_queue.get(sid, [])
        bazzi_doc = json.loads((bazzi_dir / f"{sid:03d}.json").read_text(encoding="utf-8"))
        meem_locs = [
            f"{e['loc']}({e['base_text']}->{e['variants'][0]['text']})"
            for e in bazzi_doc["entries"]
            if "meem_jam_silah" in e["variants"][0].get("usul_tags", [])
        ]
        print(f"\n--- Surah {sid:03d} | qiraat_blocks={len(rows)} | abu_jafar_meem={len(meem_locs)} ---")
        if meem_locs:
            print(f"  [meem_jam_silah] {', '.join(meem_locs)}")
        for row in rows:
            loc_str = "+".join(row["locs"])
            print(f"  [{loc_str}] base='{row['base_uthmani']}' ({row['match_mode']})")
            for q_text, r_list in row["variants"]:
                print(f"    -> {', '.join(r_list)} :: {q_text}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
