from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
POEMS_DIR = ROOT / "meta" / "poems"
MAP_FILE = ROOT / "meta" / "usul_evidence_map.json"

TWELVE_RIWAYAT = (
    "hisham",
    "ibn_dhakwan",
    "khalaf_hamzah",
    "khallad",
    "abu_harith",
    "duri_kisai",
    "ibn_wardan",
    "ibn_jammaz",
    "ruways",
    "rawh",
    "ishaq",
    "idris",
)
TARGET_SURAHS = range(2, 78)

TRAILING_WAQF_RE = re.compile(r"(\s*[\u06d6-\u06db\u06de\u06e9]+)$")
DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
NON_AR_RE = re.compile(r"[^\u0621-\u064a\s]")

# الكلمات السبع المجمع على إشمامها في باب الإشمام (قيل وغيض وجيء وسيء وسيق وحيل وسيئت)
ISHMAM_VERBS_RE = re.compile(
    r"^((?:[وفل]\u064e)?[قغجسح]\u0650)([ي])"
)
ISHMAM_IMLAEI = {
    "قيل", "وقيل", "فقيل", "غيض", "وغيض", "جيء", "وجيء",
    "سيء", "وسيء", "سيق", "وسيق", "حيل", "وحيل", "سيئت", "وسيئت",
}

# سكت ال (ال + همزة) وشيء لإدريس
AL_HAMZAH_RE = re.compile(r"^((?:[وبفكل][\u064e\u0650]?)?(?:ٱلْ|لِلْ))([أإآء\u0640\u0654\u0655])")
SHAY_RE = re.compile(r"^((?:[وبفكل][\u064e\u0650]?)?ش\u064e[ىي]\u0652)(ء[\u064b-\u0650]*ا?)$")


def normalize_ar(text: str) -> str:
    t = DIACRITICS_RE.sub("", text or "")
    t = re.sub(r"[أإآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = NON_AR_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def split_waqf(text: str) -> tuple[str, str]:
    m = TRAILING_WAQF_RE.search(text)
    if m:
        return text[: m.start()], m.group(1)
    return text, ""


def apply_uthmani_mark(
    base_text: str, imlaei: str, tags: list[str]
) -> tuple[str, str | None]:
    """زرع علامة رسم المصحف العثمانية الحتمية فقط دون تخمين."""
    core, waqf = split_waqf(base_text)
    tag_set = set(tags)

    # 1. صلة ميم الجمع -> مُۥ
    if "meem_jam_silah" in tag_set and "\u06e5" not in core:
        if re.search(r"م[\u0652\u06e1\u064f]?$", core):
            updated = re.sub(r"م[\u0652\u06e1\u064f]?$", "م\u064f\u06e5", core) + waqf
            return unicodedata.normalize("NFC", updated), "meem_jam_silah"

    # 2. الإمالة الكبرى على ذوات الياء -> معين سفلي U+06EA قبل ى
    if "imalah" in tag_set and "\u06ea" not in core and "\u065c" not in core:
        if re.search(r"ى\u0670?$", core):
            updated = re.sub(r"(ى\u0670?)$", "\u06ea\\1", core) + waqf
            return unicodedata.normalize("NFC", updated), "imalah"

    # 3. التقليل على ذوات الياء -> نقطة سفلية U+065C قبل ى
    if "taqlil" in tag_set and "\u065c" not in core and "\u06ea" not in core:
        if re.search(r"ى\u0670?$", core):
            updated = re.sub(r"(ى\u0670?)$", "\u065c\\1", core) + waqf
            return unicodedata.normalize("NFC", updated), "taqlil"

    # 4. السكت على (ال) -> سين صغيرة عثمانية U+06DC بعد لام التعريف
    if "sakt_al" in tag_set and "\u06dc" not in core:
        if AL_HAMZAH_RE.search(core):
            updated = AL_HAMZAH_RE.sub(r"\1\u06dc\2", core, count=1) + waqf
            return unicodedata.normalize("NFC", updated), "sakt_al"

    # 5. السكت على (شيء) -> سين صغيرة عثمانية U+06DC بعد الياء الساكنة
    if "sakt_shay" in tag_set and "\u06dc" not in core:
        if SHAY_RE.search(core):
            updated = SHAY_RE.sub(r"\1\u06dc\2", core, count=1) + waqf
            return unicodedata.normalize("NFC", updated), "sakt_shay"

    # 6. إشمام الكسرة ضماً في الأفعال السبع المعلومة -> معين علوي U+06EB
    if "ishmam_kasrah_damm" in tag_set and "\u06eb" not in core:
        if normalize_ar(imlaei) in ISHMAM_IMLAEI and ISHMAM_VERBS_RE.search(core):
            updated = ISHMAM_VERBS_RE.sub(r"\1\u06eb\2", core, count=1) + waqf
            return unicodedata.normalize("NFC", updated), "ishmam_kasrah_damm"

    return base_text, None


def embed_marks_in_twelve_riwayat(
    base_cache: dict[int, dict[str, dict[str, str]]]
) -> Counter[str]:
    stats: Counter[str] = Counter()

    for rid in TWELVE_RIWAYAT:
        r_dir = DIFFS_DIR / rid
        if not r_dir.exists():
            continue
        for sid in TARGET_SURAHS:
            f = r_dir / f"{sid:03d}.json"
            if not f.exists():
                continue
            doc = json.loads(f.read_text(encoding="utf-8"))
            words_meta = base_cache[sid]
            changed = False

            for e in doc.get("entries", []):
                if e.get("op") != "feature_only":
                    continue
                v0 = (e.get("variants") or [{}])[0]
                tags = v0.get("usul_tags") or []
                if not tags:
                    continue
                loc = e["loc"]
                wm = words_meta.get(loc)
                if not wm:
                    continue

                new_text, kind = apply_uthmani_mark(wm["uthmani"], wm["imlaei"], tags)
                if kind and unicodedata.normalize("NFC", new_text) != unicodedata.normalize("NFC", e["base_text"]):
                    e["op"] = "replace"
                    v0["text"] = new_text
                    changed = True
                    stats[kind] += 1
                    stats["total_embedded"] += 1

            if changed:
                f.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                stats["files_updated"] += 1

    return stats


def populate_idris_sakt(
    base_cache: dict[int, dict[str, dict[str, str]]]
) -> Counter[str]:
    """فصل رواية إدريس عن إسحاق بإضافة وجه السكت على (ال) و(شيء) بعلامة السكت العثمانية ۜ."""
    stats: Counter[str] = Counter()
    idris_dir = DIFFS_DIR / "idris"
    if not idris_dir.exists():
        return stats

    for sid in TARGET_SURAHS:
        f = idris_dir / f"{sid:03d}.json"
        if not f.exists():
            continue
        doc = json.loads(f.read_text(encoding="utf-8"))
        entries: list[dict[str, Any]] = doc.get("entries", [])
        usul_by_loc = {
            e["loc"]: e for e in entries if e.get("category") == "usul"
        }
        changed = False

        for loc, wm in base_cache[sid].items():
            uth = wm["uthmani"]
            core, waqf = split_waqf(uth)
            tag: str | None = None
            marked: str | None = None
            note = ""

            if AL_HAMZAH_RE.search(core):
                tag = "sakt_al"
                marked = unicodedata.normalize("NFC", AL_HAMZAH_RE.sub(r"\1\u06dc\2", core, count=1) + waqf)
                note = "وجه السكت على لام التعريف قبل الهمز لإدريس عن خلف العاشر"
            elif SHAY_RE.search(core):
                tag = "sakt_shay"
                marked = unicodedata.normalize("NFC", SHAY_RE.sub(r"\1\u06dc\2", core, count=1) + waqf)
                note = "وجه السكت على (شيء) لإدريس عن خلف العاشر"

            if not tag or not marked or unicodedata.normalize("NFC", marked) == unicodedata.normalize("NFC", uth):
                continue

            if loc in usul_by_loc:
                ex = usul_by_loc[loc]
                v0 = ex["variants"][0]
                if tag not in v0["usul_tags"]:
                    v0["usul_tags"].append(tag)
                    if ex["op"] == "feature_only":
                        ex["op"] = "replace"
                        v0["text"] = marked
                    if note not in ex.get("reviewer_notes", ""):
                        ex["reviewer_notes"] = f"{ex.get('reviewer_notes', '')} | {note}".strip(" |")
                    changed = True
                    stats["merged_existing"] += 1
            else:
                new_e = {
                    "loc": loc,
                    "op": "replace",
                    "category": "usul",
                    "base_text": uth,
                    "variants": [
                        {
                            "text": marked,
                            "condition": "always",
                            "usul_tags": [tag],
                        }
                    ],
                    "evidence": {
                        "poem": "durrah",
                        "bayt_number": None,
                        "bayt_text": "",
                    },
                    "status": "draft",
                    "reviewer_notes": note,
                }
                entries.append(new_e)
                usul_by_loc[loc] = new_e
                changed = True
                stats[f"added_{tag}"] += 1

        if changed:
            entries.sort(key=lambda x: tuple(int(p) for p in x["loc"].split(":")))
            doc["entries"] = entries
            f.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            stats["files_updated"] += 1

    return stats


def patch_evidence_map() -> list[str]:
    notes: list[str] = []
    cfg = json.loads(MAP_FILE.read_text(encoding="utf-8"))
    usul_rules: list[dict[str, Any]] = cfg.get("usul_rules", [])
    existing_ids = {r.get("id") for r in usul_rules}

    poems_cache: dict[str, list[dict[str, Any]]] = {}
    for pid in ("shatibiyyah", "durrah"):
        doc = json.loads((POEMS_DIR / f"{pid}.json").read_text(encoding="utf-8"))
        poems_cache[pid] = doc.get("bayts", [])

    candidates = [
        {
            "id": "shat_ha_kinayah_silah",
            "poem": "shatibiyyah",
            "tags": ["ha_kinayah_silah"],
            "riwayat": ["bazzi", "qunbul"],
            "match_all": ["التسكين", "كثيرهم"],
        },
        {
            "id": "shat_madd_badal",
            "poem": "shatibiyyah",
            "tags": ["madd_badal"],
            "riwayat": ["warsh_azraq"],
            "match_all": ["ثابت", "مغير", "قصر"],
        },
        {
            "id": "durrah_sakt_idris",
            "poem": "durrah",
            "tags": ["sakt_al", "sakt_shay"],
            "riwayat": ["idris"],
            "match_all": ["ادريس", "سكت"],
        },
    ]

    added = 0
    for rule in candidates:
        if rule["id"] in existing_ids:
            continue
        needles = [normalize_ar(x) for x in rule["match_all"]]
        hits = [
            b for b in poems_cache[rule["poem"]]
            if all(n in normalize_ar(f"{b['sadr']} {b['ajuz']}") for n in needles)
        ]
        if len(hits) == 1:
            rule["expected_bayt"] = int(hits[0]["number"])
            usul_rules.append(rule)
            existing_ids.add(rule["id"])
            added += 1
            notes.append(
                f"- Added rule `{rule['id']}` -> `{rule['poem']}` bayt **{hits[0]['number']}** (`{hits[0]['sadr']}`)"
            )
        else:
            notes.append(
                f"- Skipped candidate `{rule['id']}` (matched {len(hits)} bayts)"
            )

    if added > 0:
        cfg["usul_rules"] = usul_rules
        MAP_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return notes


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Embed deterministic Uthmani marks in 12 riwayat, separate Idris sakt, and update evidence map."
    )
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    base_cache: dict[int, dict[str, dict[str, str]]] = {}
    for sid in TARGET_SURAHS:
        doc = json.loads((BASE_DIR / f"{sid:03d}.json").read_text(encoding="utf-8"))
        base_cache[sid] = {
            w["loc"]: {"uthmani": w["uthmani"], "imlaei": w["imlaei"]}
            for a in doc["ayahs"]
            for w in a["words"]
        }

    mark_stats = embed_marks_in_twelve_riwayat(base_cache)
    idris_stats = populate_idris_sakt(base_cache)
    ev_notes = patch_evidence_map()

    lines = [
        "## Final Mushaf Marks & Corpus Polish Report",
        "",
        "### 1. Deterministic Uthmani Marks Embedded in 12 Riwayat (002–077)",
        f"- **Total entries upgraded to Uthmani text (`replace`):** {mark_stats['total_embedded']} across {mark_stats['files_updated']} files",
        f"  - `meem_jam_silah` (`مُۥ`): {mark_stats['meem_jam_silah']}",
        f"  - `imalah` (`۪`): {mark_stats['imalah']}",
        f"  - `taqlil` (`ٜ`): {mark_stats['taqlil']}",
        f"  - `sakt_al` (`لْۜ`): {mark_stats['sakt_al']}",
        f"  - `sakt_shay` (`شَىْۜء`): {mark_stats['sakt_shay']}",
        f"  - `ishmam_kasrah_damm` (`۫`): {mark_stats['ishmam_kasrah_damm']}",
        "",
        "### 2. Idris vs Ishaq Separation (Sakt on `ال` & `شيء`)",
        f"- **Added `sakt_al` (`ٱلْۜ...`):** {idris_stats['added_sakt_al']}",
        f"- **Added `sakt_shay` (`شَىْۜء`):** {idris_stats['added_sakt_shay']}",
        f"- **Merged into existing entries:** {idris_stats['merged_existing']}",
        f"- **Idris files updated:** {idris_stats['files_updated']}",
        "",
        "### 3. Evidence Map Additions",
    ]
    lines.extend(ev_notes or ["- No new rules added."])

    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
