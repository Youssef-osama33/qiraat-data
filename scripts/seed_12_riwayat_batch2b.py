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

BATCH2B_SURAHS: list[int] = [100, 101, 102, 103, 104, 105, 106]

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
HAMZAH = {"khalaf_hamzah", "khallad"}
KISAI = {"abu_harith", "duri_kisai"}
IBN_AMIR = {"hisham", "ibn_dhakwan"}
IMALAH_GROUP_6 = {"khalaf_hamzah", "khallad", "abu_harith", "duri_kisai", "ishaq", "idris"}
ADRAKA_IMALAH_7 = IMALAH_GROUP_6 | {"ibn_dhakwan"}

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

    # 2. Surah-specific divergences (100-106)
    if surah_id == 100:
        if riwaya_id == "khallad":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "100:3:1",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_mutaqaribayn"],
                    poem,
                    f"إدغام التاء في الصاد وصلاً (فَٱلْمُغِيرَٰتِ صُبْحًۭا) لخلاد بخلف عنه. {SRC_NOTE}",
                ),
            )

    elif surah_id == 101:
        if riwaya_id in ADRAKA_IMALAH_7:
            for loc in ("101:3:2", "101:10:2"):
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
                        f"إمالة الراء والألف في (أَدْرَىٰكَ). {SRC_NOTE}",
                    ),
                )

        # Catch #1: 101:7:1 (فَهُوَ -> فَهْوَ) omitted by qiraat.json.gz for Al-Kisa'i & Abu Ja'far
        if riwaya_id in (KISAI | ABU_JAFAR):
            assert strip_diacritics(word_map["101:7:1"]) == "فهو", f"Unexpected word at 101:7:1: {word_map['101:7:1']}"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "101:7:1",
                    "replace",
                    "usul",
                    "فَهْوَ",
                    ["ha_damir_iskan"],
                    poem,
                    f"إسكان الهاء بعد الفاء (فَهْوَ) للكسائي وأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (HAMZAH | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "101:10:4",
                    "replace",
                    "farsh",
                    "هِيَ",
                    ["ha_sakt_hadhf_wasl"],
                    poem,
                    f"حذف هاء السكت وصلاً (مَا هِيَ نَارٌ) وإثباتها وقفاً لحمزة ويعقوب. {SRC_NOTE}",
                ),
            )

    elif surah_id == 102:
        # Catch #2: 102:1:1 (أَلْهَىٰكُمُ) imalah omitted by qiraat.json.gz for Hamzah, Al-Kisa'i & Khalaf al-Ashir
        if riwaya_id in IMALAH_GROUP_6:
            assert strip_diacritics(word_map["102:1:1"]) == "الهيكم", f"Unexpected word at 102:1:1: {word_map['102:1:1']}"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "102:1:1",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف اليائية في (أَلْهَىٰكُمُ) لحمزة والكسائي وخلف العاشر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IBN_AMIR | KISAI):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "102:6:1",
                    "replace",
                    "farsh",
                    "لَتُرَوُنَّ",
                    [],
                    poem,
                    f"ضم التاء في (لَتُرَوُنَّ) لابن عامر والكسائي. {SRC_NOTE}",
                ),
            )

    elif surah_id == 104:
        # 104:2:2 (جَمَّعَ) — all 12 missing riwayat EXCEPT Ruways (who reads جَمَعَ like Hafs)
        if riwaya_id != "ruways":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "104:2:2",
                    "replace",
                    "farsh",
                    "جَمَّعَ",
                    [],
                    poem,
                    f"تشديد الميم في (جَمَّعَ)؛ ويقرؤها رويس بالتخفيف كحفص. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (KISAI | YAQUB | {"ishaq", "idris"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "104:3:1",
                    "replace",
                    "farsh",
                    "يَحْسِبُ",
                    [],
                    poem,
                    f"كسر السين في (يَحْسِبُ) للكسائي ويعقوب وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ADRAKA_IMALAH_7:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "104:5:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الراء والألف في (أَدْرَىٰكَ). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (HAMZAH | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "104:8:2",
                    "replace",
                    "usul",
                    "عَلَيْهُمْ",
                    ["ha_damir_damm"],
                    poem,
                    f"ضم هاء الضمير بعد الياء الساكنة (عَلَيْهُمْ) لحمزة ويعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IBN_AMIR | KISAI | ABU_JAFAR):
            variant_mousadah = "مُوصَدَةٌ" if riwaya_id in ABU_JAFAR else "مُّوصَدَةٌ"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "104:8:3",
                    "replace",
                    "farsh",
                    variant_mousadah,
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة واواً ساكنة ({variant_mousadah}) لابن عامر والكسائي وأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in IMALAH_GROUP_6:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "104:9:2",
                    "replace",
                    "farsh",
                    "عُمُدٍ",
                    [],
                    poem,
                    f"ضم العين والميم في (عُمُدٍ) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )

    elif surah_id == 105:
        if riwaya_id in (HAMZAH | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "105:3:2",
                    "replace",
                    "usul",
                    "عَلَيْهُمْ",
                    ["ha_damir_damm"],
                    poem,
                    f"ضم هاء الضمير بعد الياء الساكنة (عَلَيْهُمْ) لحمزة ويعقوب. {SRC_NOTE}",
                ),
            )

        # Catch #3: 105:4:1 (تَرْمِيهِم -> تَرْمِيهُمْ) omitted by qiraat.json.gz for Ya'qub
        if riwaya_id in YAQUB:
            assert strip_diacritics(word_map["105:4:1"]) == "ترميهم", f"Unexpected word at 105:4:1: {word_map['105:4:1']}"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "105:4:1",
                    "replace",
                    "usul",
                    "تَرْمِيهُمْ",
                    ["ha_damir_damm"],
                    poem,
                    f"ضم هاء ضمير الجمع بعد الياء المدّية الساكنة (تَرْمِيهُمْ) ليعقوب (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        # Catch #4: 105:5:3 (مَّأْكُولٍۭ -> مَّاكُولٍ) sakin hamzah ibdal for Abu Ja'far
        if riwaya_id in ABU_JAFAR:
            assert strip_diacritics(word_map["105:5:3"]) == "ماكول", f"Unexpected word at 105:5:3: {word_map['105:5:3']}"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "105:5:3",
                    "replace",
                    "usul",
                    "مَّاكُولٍ",
                    ["ibdal"],
                    poem,
                    f"إبدال الهمز الساكن ألفاً (مَّاكُولٍ) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

    elif surah_id == 106:
        if riwaya_id in IBN_AMIR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "106:1:1",
                    "replace",
                    "farsh",
                    "لِإِلَـٰفِ",
                    [],
                    poem,
                    f"حذف الياء بعد الهمزة المكسورة (لِإِلَـٰفِ) لابن عامر. {SRC_NOTE}",
                ),
            )
        elif riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "106:1:1",
                    "replace",
                    "farsh",
                    "لِيلَـٰفِ",
                    [],
                    poem,
                    f"حذف الهمزة وإثبات الياء الساكنة (لِيلَـٰفِ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        # Catch #5: 106:4:1 (ٱلَّذِىٓ -> ٱلَّذِى) madd munfasil qasr for Abu Ja'far & Ya'qub
        if riwaya_id in (ABU_JAFAR | YAQUB):
            base_106_4_1 = unicodedata.normalize("NFC", word_map["106:4:1"])
            if base_106_4_1.endswith("\u0653"):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        "106:4:1",
                        "replace",
                        "usul",
                        base_106_4_1[:-1],
                        ["madd_munfasil_qasr"],
                        poem,
                        f"قصر المد المنفصل في (ٱلَّذِى أَطْعَمَهُم) لأبي جعفر ويعقوب. {SRC_NOTE}",
                    ),
                )

    entries.sort(key=lambda e: tuple(int(p) for p in e["loc"].split(":")))
    return entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    word_maps = {sid: load_base_word_map(sid) for sid in BATCH2B_SURAHS}
    written = 0

    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        counts: list[str] = []

        for sid in BATCH2B_SURAHS:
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

    print(f"\nDone: wrote {written} diff file(s) across 12 riwayat (Surahs 100-106).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
