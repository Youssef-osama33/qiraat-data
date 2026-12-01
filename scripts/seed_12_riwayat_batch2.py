from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"

BATCH2A_SURAHS: list[int] = [107, 108, 109, 110, 111, 113, 114]

MISSING_12: list[str] = [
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
]

DURRAH_RIWAYAT = {"ibn_wardan", "ibn_jammaz", "ruways", "rawh", "ishaq", "idris"}
ABU_JAFAR = {"ibn_wardan", "ibn_jammaz"}
YAQUB = {"ruways", "rawh"}
IMALAH_GROUP_6 = {"khalaf_hamzah", "khallad", "abu_harith", "duri_kisai", "ishaq", "idris"}

HARAKAT_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u08d3-\u08ff\u0640]")
SRC_NOTE = "Cross-checked against Quranpedia qiraat.json.gz (2026-12-01) and Shatibiyyah/Durrah rules; pending exact bayt citation."


def load_base_word_map(surah_id: int) -> dict[str, str]:
    doc = json.loads((BASE_DIR / f"{surah_id:03d}.json").read_text(encoding="utf-8"))
    return {w["loc"]: w["uthmani"] for a in doc["ayahs"] for w in a["words"]}


def load_bazzi_usul(surah_id: int, tag: str) -> list[tuple[str, str]]:
    doc = json.loads((DIFFS_DIR / "bazzi" / f"{surah_id:03d}.json").read_text(encoding="utf-8"))
    out: list[tuple[str, str]] = []
    for e in doc["entries"]:
        tags = e["variants"][0].get("usul_tags", [])
        if tag in tags:
            out.append((e["loc"], e["variants"][0]["text"]))
    return out


def strip_diacritics(text: str) -> str:
    s = HARAKAT_RE.sub("", unicodedata.normalize("NFC", text))
    return s.replace("أ", "ا").replace("إ", "ا").replace("ٱ", "ا").replace("ى", "ي")


def make_entry(
    word_map: dict[str, str],
    loc: str,
    op: str,
    category: str,
    text: str | None,
    usul_tags: list[str],
    poem: str,
    note: str,
) -> dict[str, Any]:
    base_text = word_map[loc]
    variant_text = base_text if text is None else unicodedata.normalize("NFC", text)
    return {
        "loc": loc,
        "op": op,
        "category": category,
        "base_text": base_text,
        "variants": [
            {
                "text": variant_text,
                "condition": "always",
                "usul_tags": usul_tags,
            }
        ],
        "evidence": {
            "poem": poem,
            "bayt_number": None,
            "bayt_text": "",
        },
        "status": "draft",
        "reviewer_notes": note,
    }


def add_unique(
    entries: list[dict[str, Any]],
    seen: set[tuple[str, str]],
    entry: dict[str, Any],
) -> None:
    key = (entry["loc"], entry["category"])
    if key not in seen:
        seen.add(key)
        entries.append(entry)


def build_surah_entries(
    surah_id: int,
    riwaya_id: str,
    word_map: dict[str, str],
    poem: str,
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    # 1. Inherit canonical usul coordinates from bazzi for Abu Ja'far & Ya'qub
    if riwaya_id in ABU_JAFAR:
        for loc, vtext in load_bazzi_usul(surah_id, "meem_jam_silah"):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc,
                    "replace",
                    "usul",
                    vtext,
                    ["meem_jam_silah"],
                    poem,
                    f"صلة ميم الجمع وجوباً لأبي جعفر (متطابقة مع البزي). {SRC_NOTE}",
                ),
            )

    if riwaya_id in (ABU_JAFAR | YAQUB):
        for loc, vtext in load_bazzi_usul(surah_id, "madd_munfasil_qasr"):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc,
                    "replace",
                    "usul",
                    vtext,
                    ["madd_munfasil_qasr"],
                    poem,
                    f"قصر المد المنفصل (حركتان). {SRC_NOTE}",
                ),
            )

    # 2. Surah-specific divergences
    if surah_id == 107:
        if riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "107:1:1",
                    "feature_only",
                    "usul",
                    None,
                    ["tashil"],
                    poem,
                    f"تسهيل الهمزة الثانية بين بين في (أَرَءَيْتَ) لأبي جعفر. {SRC_NOTE}",
                ),
            )
        elif riwaya_id in {"abu_harith", "duri_kisai"}:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "107:1:1",
                    "replace",
                    "farsh",
                    "أَرَيْتَ",
                    [],
                    poem,
                    f"حذف الهمزة الثانية (أَرَيْتَ) للكسائي. {SRC_NOTE}",
                ),
            )

    elif surah_id == 108:
        if riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "108:3:2",
                    "replace",
                    "usul",
                    "شَانِيَكَ",
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة المفتوحة بعد كسر ياءً مفتوحة (شَانِيَكَ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

    elif surah_id == 109:
        if riwaya_id == "hisham":
            for loc in ("109:3:3", "109:4:3", "109:5:3"):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "feature_only",
                        "usul",
                        None,
                        ["imalah"],
                        poem,
                        f"إمالة الألف في (عابدون / عابد) لهشام. {SRC_NOTE}",
                    ),
                )
        else:
            # All 11 other missing riwayat read وَلِىْ with sukun (Hisham reads وَلِىَ like Hafs)
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "109:6:3",
                    "replace",
                    "farsh",
                    "وَلِىْ",
                    ["ya_idafah_iskan"],
                    poem,
                    f"إسكان ياء الإضافة في (وَلِىْ). {SRC_NOTE}",
                ),
            )

        if riwaya_id in YAQUB:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "109:6:4",
                    "replace",
                    "farsh",
                    "دِينِى",
                    ["ya_zawaid_ithbat"],
                    poem,
                    f"إثبات الياء الزائدة الساكنة وصلاً ووقفاً (دِينِى) ليعقوب. {SRC_NOTE}",
                ),
            )

    elif surah_id == 110:
        if riwaya_id in {"ibn_dhakwan", "khalaf_hamzah", "khallad", "ishaq", "idris"}:
            madd_note = "ومدها 6 حركات" if riwaya_id in {"khalaf_hamzah", "khallad"} else "ومدها 4 حركات"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "110:1:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (جَآءَ) {madd_note}. {SRC_NOTE}",
                ),
            )

    elif surah_id == 111:
        if riwaya_id == "khalaf_hamzah":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "111:1:4",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_bila_ghunnah"],
                    poem,
                    f"إدغام التنوين في الواو بلا غنة في (لَهَبٍۢ وَتَبَّ) لخلف عن حمزة. {SRC_NOTE}",
                ),
            )

        if riwaya_id in IMALAH_GROUP_6:
            # 111:2:2 (أَغْنَىٰ) — omitted by qiraat.json.gz, verified against hafs_base
            if "111:2:2" in word_map and strip_diacritics(word_map["111:2:2"]) == "اغني":
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        "111:2:2",
                        "feature_only",
                        "usul",
                        None,
                        ["imalah"],
                        poem,
                        f"إمالة الألف اليائية في (أَغْنَىٰ) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "111:3:1",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف وترقيق اللام في (سَيَصْلَىٰ). {SRC_NOTE}",
                ),
            )

        # All 12 missing riwayat read حَمَّالَةُ with raf'
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "111:4:2",
                "replace",
                "farsh",
                "حَمَّالَةُ",
                [],
                poem,
                f"رفع التاء (حَمَّالَةُ) للجمهور غير عاصم. {SRC_NOTE}",
            ),
        )

    # Surahs 113 & 114: no farsh divergences from Hafs across the 12 riwayat
    # (Khalaf's sakt on al-sakin al-mafsul will be applied uniformly in a dedicated usul pass)
    entries.sort(key=lambda e: tuple(int(p) for p in e["loc"].split(":")))
    return entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    word_maps = {sid: load_base_word_map(sid) for sid in BATCH2A_SURAHS}
    written = 0

    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        counts: list[str] = []

        for sid in BATCH2A_SURAHS:
            entries = build_surah_entries(sid, riwaya_id, word_maps[sid], poem)
            payload = {
                "schema_version": "1.0.0",
                "riwaya_id": riwaya_id,
                "surah_id": sid,
                "source_poem": poem,
                "entries": entries,
            }
            out_file = out_dir / f"{sid:03d}.json"
            out_file.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            written += 1
            counts.append(f"{sid}:{len(entries)}")

        print(f"{riwaya_id:<14} ({poem:<11}) -> {', '.join(counts)}")

    print(f"\nDone: wrote {written} diff file(s) across 12 riwayat (Surahs 107-111, 113-114).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
