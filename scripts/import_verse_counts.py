from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
META_DIR = ROOT / "meta"

PRIMITIVES_URL = (
    "https://raw.githubusercontent.com/quran-ws/qiraat-ayah-map/main/data/book-boundary-primitives.json"
)
USER_AGENT = "qiraat-data-vc-importer/0.1 (+https://github.com/Youssef-osama33/qiraat-data)"

SCHOOL_MAP: dict[str, str] = {
    "kufi": "kufi",
    "madani-first": "madani_1",
    "madani-last": "madani_2",
    "makki": "makki",
    "basri": "basri",
    "dimashqi": "shami",
}
ALL_SCHOOLS = ["kufi", "madani_1", "madani_2", "makki", "basri", "shami"]
TARGET_SURAHS = set(range(2, 78))

HARAKAT_RE = re.compile(
    r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u08d3-\u08ff\u0640]"
)
NON_AR_RE = re.compile(r"[^\u0621-\u064a\u0671\s]")


def fetch_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def skeleton(text: str, strip_medial_alif: bool = False) -> str:
    s = unicodedata.normalize("NFC", text or "")
    s = HARAKAT_RE.sub("", s)
    s = NON_AR_RE.sub("", s)
    s = (
        s.replace("ٱ", "ا")
        .replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ئ", "ي")
        .replace("ؤ", "و")
        .replace("ة", "ه")
    )
    if strip_medial_alif and len(s) > 2:
        s = s[0] + s[1:-1].replace("ا", "") + s[-1]
    return s.strip()


def token_matches(query: str, word_entry: dict[str, Any]) -> bool:
    sq = skeleton(query)
    if not sq:
        return False
    for field in ("imlaei", "uthmani"):
        sw = skeleton(word_entry[field])
        if sq == sw:
            return True
        if skeleton(query, True) == skeleton(word_entry[field], True):
            return True
        if sq.replace("و", "ا") == sw.replace("و", "ا"):
            return True
    return False


def find_internal_word(
    words: list[dict[str, Any]],
    item: dict[str, Any],
    used_indices: set[int],
) -> tuple[dict[str, Any] | None, int | None, list[str]]:
    """مطابقة موضع الفاصلة الداخلية داخل الآية الكوفية مع استبعاد الكلمة الأخيرة."""
    candidates_pool = words[:-1]
    if not candidates_pool:
        return None, None, []

    raw_word = (item.get("word") or "").strip()
    phrase_tokens = [t for t in raw_word.split() if skeleton(t)]
    if not phrase_tokens:
        return None, None, []

    matched_indices: list[int] = []
    n = len(phrase_tokens)
    for i in range(0, len(candidates_pool) - n + 1):
        if all(token_matches(phrase_tokens[k], candidates_pool[i + k]) for k in range(n)):
            end_idx = i + n - 1
            matched_indices.append(end_idx)

    # محاولة ثانية على آخر كلمة في العبارة إن كانت العبارة متعددة الكلمات ولم تطابق بالكامل
    if not matched_indices and n > 1:
        last_tok = phrase_tokens[-1]
        for i, w in enumerate(candidates_pool):
            if token_matches(last_tok, w):
                matched_indices.append(i)

    # محاولة ثالثة: مطابقة جزئية (مثل حذف واو العطف أو فاء العطف في المصدر)
    if not matched_indices:
        sq = skeleton(phrase_tokens[-1])
        for i, w in enumerate(candidates_pool):
            sw = skeleton(w["imlaei"])
            if sq and sw and (sw.endswith(sq) or sq.endswith(sw)):
                if abs(len(sw) - len(sq)) <= 2:
                    matched_indices.append(i)

    if not matched_indices:
        return None, None, []

    # لو وُجد فهرس صريح أو رقم تكرار في المصدر
    for key in ("word_index", "index", "position"):
        if key in item and isinstance(item[key], int):
            val = item[key]
            if (val - 1) in matched_indices:
                return candidates_pool[val - 1], val - 1, []
            if val in matched_indices:
                return candidates_pool[val], val, []

    occ = item.get("occurrence") or item.get("nth")
    if isinstance(occ, int) and 1 <= occ <= len(matched_indices):
        idx = matched_indices[occ - 1]
        return candidates_pool[idx], idx, []

    unused = [i for i in matched_indices if i not in used_indices]
    chosen_idx = unused[0] if unused else matched_indices[0]
    ambiguous_locs = [candidates_pool[i]["loc"] for i in matched_indices] if len(matched_indices) > 1 else []
    return candidates_pool[chosen_idx], chosen_idx, ambiguous_locs


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Import 6-school verse counts for surahs 002-077 from quran-ws/qiraat-ayah-map."
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    vc_path = META_DIR / "verse_counts.json"
    vc_doc = json.loads(vc_path.read_text(encoding="utf-8"))
    existing_by_id = {int(s["surah_id"]): s for s in vc_doc["surahs"]}

    primitives = fetch_json(PRIMITIVES_URL)
    prim_surahs: dict[str, Any] = primitives.get("surahs", {})
    prim_version = primitives.get("_version", "0.1.0")
    source_citation = (
        f"البيان في عدّ آي القرآن للداني (عبر quran-ws/qiraat-ayah-map v{prim_version} — الشامي = الدمشقي)"
    )

    unmatched: list[str] = []
    ambiguous: list[str] = []
    end_word_notes: list[str] = []
    imported_diffs_count = 0
    surahs_with_diffs = 0

    new_surahs: list[dict[str, Any]] = []

    for sid in range(1, 115):
        if sid not in TARGET_SURAHS:
            new_surahs.append(existing_by_id[sid])
            continue

        base_surah = json.loads((BASE_DIR / f"{sid:03d}.json").read_text(encoding="utf-8"))
        kufi_total = len(base_surah["ayahs"])
        ayah_words = {int(a["ayah_kufi"]): a["words"] for a in base_surah["ayahs"]}
        last_surah_loc = base_surah["ayahs"][-1]["words"][-1]["loc"]

        surah_prim = prim_surahs.get(str(sid), {})
        diffs: list[dict[str, Any]] = []
        seen_locs: set[str] = set()

        for ayah_str in sorted(surah_prim.keys(), key=lambda x: int(x)):
            ayah_num = int(ayah_str)
            spec = surah_prim[ayah_str]
            words = ayah_words.get(ayah_num, [])
            if not words:
                unmatched.append(f"Surah {sid} ayah {ayah_num}: missing in hafs_base")
                continue

            # 1. الفواصل الداخلية (غير معدودة عند الكوفي)
            used_internal_idx: set[int] = set()
            for item in spec.get("internal", []) or []:
                counted = [SCHOOL_MAP[s] for s in item.get("counted_by", []) if s in SCHOOL_MAP]
                counted = [s for s in ALL_SCHOOLS if s in counted and s != "kufi"]
                if not counted:
                    continue
                omitted = [s for s in ALL_SCHOOLS if s not in counted]

                matched_w, idx, amb_locs = find_internal_word(words, item, used_internal_idx)
                if matched_w is None:
                    unmatched.append(
                        f"Internal {sid}:{ayah_num} word='{item.get('word')}' counted_by={counted}"
                    )
                    continue

                if idx is not None:
                    used_internal_idx.add(idx)
                if amb_locs:
                    ambiguous.append(
                        f"Internal {sid}:{ayah_num} word='{item.get('word')}' -> picked `{matched_w['loc']}` from {amb_locs} (item_keys={sorted(item.keys())})"
                    )

                loc = matched_w["loc"]
                if loc in seen_locs:
                    continue
                seen_locs.add(loc)
                diffs.append(
                    {
                        "loc": loc,
                        "phrase": matched_w["uthmani"],
                        "counted_by": counted,
                        "omitted_by": omitted,
                    }
                )

            # 2. رؤوس الآي الكوفية المختلف في عدّها
            if "end" in spec and spec["end"]:
                item = spec["end"]
                counted = [SCHOOL_MAP[s] for s in item.get("counted_by", []) if s in SCHOOL_MAP]
                counted = [s for s in ALL_SCHOOLS if s in counted]
                if "kufi" not in counted:
                    unmatched.append(
                        f"End {sid}:{ayah_num} word='{item.get('word')}' missing kufi in counted_by={counted}"
                    )
                    continue
                omitted = [s for s in ALL_SCHOOLS if s not in counted]
                if not omitted:
                    continue

                last_w = words[-1]
                loc = last_w["loc"]
                if loc == last_surah_loc:
                    unmatched.append(f"End {sid}:{ayah_num} tried to omit final surah word {loc}")
                    continue

                if item.get("word") and not token_matches(item["word"], last_w):
                    end_word_notes.append(
                        f"End {loc}: source='{item['word']}' vs base='{last_w['uthmani']}'"
                    )

                if loc in seen_locs:
                    continue
                seen_locs.add(loc)
                diffs.append(
                    {
                        "loc": loc,
                        "phrase": last_w["uthmani"],
                        "counted_by": counted,
                        "omitted_by": omitted,
                    }
                )

        diffs.sort(key=lambda d: tuple(int(p) for p in d["loc"].split(":")))
        if diffs:
            surahs_with_diffs += 1
            imported_diffs_count += len(diffs)

        totals: dict[str, int] = {}
        for school in ALL_SCHOOLS:
            added = sum(
                1 for d in diffs if school in d["counted_by"] and "kufi" in d["omitted_by"]
            )
            removed = sum(
                1 for d in diffs if "kufi" in d["counted_by"] and school in d["omitted_by"]
            )
            totals[school] = kufi_total + added - removed

        new_surahs.append(
            {
                "surah_id": sid,
                "status": "reviewed",
                "source": source_citation,
                "totals": totals,
                "differences": diffs,
            }
        )

    vc_doc["surahs"] = sorted(new_surahs, key=lambda x: int(x["surah_id"]))

    if not args.dry_run:
        vc_path.write_text(
            json.dumps(vc_doc, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    # إجمالي آيات المصحف الكامل (114 سورة) لكل مذهب كفحص مرجعي
    grand_totals = {
        school: sum(s["totals"][school] for s in vc_doc["surahs"])
        for school in ALL_SCHOOLS
    }

    lines = [
        f"## Full Quran Verse Counts Import (002–077) ({'DRY RUN' if args.dry_run else 'APPLIED'})",
        "",
        f"- **Surahs updated:** 76 (002–077); preserved curated surahs 001 & 078–114",
        f"- **Surahs with boundary differences in 002–077:** {surahs_with_diffs}",
        f"- **Total boundary difference points imported:** {imported_diffs_count}",
        f"- **Unmatched items:** {len(unmatched)}",
        f"- **Ambiguous internal words (review recommended):** {len(ambiguous)}",
        "",
        "### Full 114-Surah Ayah Totals by School",
        "| School | Total Ayahs (114 Surahs) |",
        "| :--- | :---: |",
    ]
    for school in ALL_SCHOOLS:
        lines.append(f"| `{school}` | **{grand_totals[school]}** |")

    if unmatched:
        lines.append("\n### Unmatched Boundary Points")
        lines.extend(f"- {u}" for u in unmatched)

    if ambiguous:
        lines.append("\n### Ambiguous Internal Word Matches (Verify Loc)")
        lines.extend(f"- {a}" for a in ambiguous)

    if end_word_notes:
        lines.append("\n### End-Word Spelling Notes")
        lines.extend(f"- {n}" for n in end_word_notes[:20])

    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")

    return 1 if unmatched else 0


if __name__ == "__main__":
    raise SystemExit(main())
