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

BATCH7_SURAHS: list[int] = [82, 83, 84, 85]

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
SHAA_IMALAH_5 = {"ibn_dhakwan", "khalaf_hamzah", "khallad", "ishaq", "idris"}

HARAKAT_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u08d3-\u08ff\u0640\s]")
SRC_NOTE = "Cross-checked against Quranpedia qiraat.json.gz (2026-12-01) and Shatibiyyah/Durrah rules; pending exact bayt citation."


def load_surah_data(surah_id: int) -> tuple[dict[str, str], dict[int, list[dict[str, Any]]]]:
    doc = json.loads((BASE_DIR / f"{surah_id:03d}.json").read_text(encoding="utf-8"))
    word_map: dict[str, str] = {}
    ayah_words: dict[int, list[dict[str, Any]]] = {}
    for a in doc["ayahs"]:
        words = a.get("words") or []
        if not words:
            continue
        anum = int(
            a.get("ayah_number")
            or a.get("ayah")
            or a.get("number")
            or words[0]["loc"].split(":")[1]
        )
        ayah_words[anum] = words
        for w in words:
            word_map[w["loc"]] = w["uthmani"]
    return word_map, ayah_words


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
    return (
        s.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ٱ", "ا")
        .replace("ى", "ي")
        .replace("ئ", "ي")
        .replace("ؤ", "و")
        .replace("ة", "ه")
    )


def find_loc_in_ayah(
    ayah_words: dict[int, list[dict[str, Any]]],
    ayah_num: int,
    expected_skeletons: str | tuple[str, ...],
) -> str:
    targets = (expected_skeletons,) if isinstance(expected_skeletons, str) else expected_skeletons
    matches = [
        w["loc"]
        for w in ayah_words[ayah_num]
        if strip_diacritics(w["uthmani"]) in targets
    ]
    assert len(matches) == 1, (
        f"Expected 1 match for {targets} in ayah {ayah_num}, found {matches} "
        f"(words={[w['uthmani'] for w in ayah_words[ayah_num]]})"
    )
    return matches[0]


def apply_waw_ibdal(base_word: str) -> str:
    nfc = unicodedata.normalize("NFC", base_word)
    assert "ؤْ" in nfc, f"Expected sakin waw-hamzah (ؤْ) in {base_word}"
    return nfc.replace("ؤْ", "و", 1)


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
    ayah_words: dict[int, list[dict[str, Any]]],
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
        for loc, base_raw in word_map.items():
            base_nfc = unicodedata.normalize("NFC", base_raw)
            if base_nfc.endswith("\u0653"):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "replace",
                        "usul",
                        base_nfc[:-1],
                        ["madd_munfasil_qasr"],
                        poem,
                        f"قصر المد المنفصل (حركتان) لأبي جعفر ويعقوب. {SRC_NOTE}",
                    ),
                )

    # 2. Surah 082 (Al-Infitar)
    if surah_id == 82:
        if riwaya_id in IMALAH_GROUP_6:
            loc_sawwaka = find_loc_in_ayah(ayah_words, 7, ("فسويك", "فسواك"))
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_sawwaka,
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف اليائية في (فَسَوَّىٰكَ) لحمزة والكسائي وخلف العاشر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IBN_AMIR | ABU_JAFAR | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "82:7:4",
                    "replace",
                    "farsh",
                    "فَعَدَّلَكَ",
                    [],
                    poem,
                    f"تشديد الدال (فَعَدَّلَكَ) لابن عامر وأبي جعفر ويعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in SHAA_IMALAH_5:
            madd_note = "ومدها 6 حركات" if riwaya_id in HAMZAH else "ومدها 4 حركات"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "82:8:5",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (شَآءَ) {madd_note}. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (KISAI | HAMZAH | {"hisham"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "82:9:2",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_mutaqaribayn"],
                    poem,
                    f"إدغام لام (بَلْ) في التاء (بَل تُّكَذِّبُونَ) لهشام وحمزة والكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "82:9:3",
                    "replace",
                    "farsh",
                    "يُكَذِّبُونَ",
                    [],
                    poem,
                    f"بياء الغيبة (يُكَذِّبُونَ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ADRAKA_IMALAH_7:
            for loc in ("82:17:2", "82:18:3"):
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

        if riwaya_id in YAQUB:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "82:19:1",
                    "replace",
                    "farsh",
                    "يَوْمُ",
                    [],
                    poem,
                    f"رفع الميم (يَوْمُ لَا تَمْلِكُ) ليعقوب. {SRC_NOTE}",
                ),
            )

    # 3. Surah 083 (Al-Mutaffifin)
    elif surah_id == 83:
        if riwaya_id == "duri_kisai":
            for loc, label in (("83:7:4", "ٱلْفُجَّارِ"), ("83:34:5", "ٱلْكُفَّارِ")):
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
                        f"إمالة الألف قبل الراء المكسورة ({label}) لدوري الكسائي. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in ADRAKA_IMALAH_7:
            for loc in ("83:8:2", "83:19:2"):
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

        if riwaya_id in IMALAH_GROUP_6:
            loc_tutla = find_loc_in_ayah(ayah_words, 13, "تتلي")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_tutla,
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (تُتْلَىٰ) لحمزة والكسائي وخلف العاشر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        # 83:14:2+83:14:3 (بَلْ ۜ رَانَ -> بَل رَّانَ) — all 12 missing riwayat drop sakt and assimilate
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "83:14:2",
                "replace",
                "farsh",
                "بَل",
                ["idgham_mutaqaribayn"],
                poem,
                f"إدغام اللام في الراء بدون سكت (بَل رَّانَ). {SRC_NOTE}",
            ),
        )
        rana_tags = ["imalah"] if riwaya_id in IMALAH_GROUP_6 else []
        rana_note = (
            f"إدغام اللام في الراء مع إمالة الألف في (رَّانَ). {SRC_NOTE}"
            if riwaya_id in IMALAH_GROUP_6
            else f"إدغام اللام في الراء بدون سكت مع فتح الألف في (رَّانَ). {SRC_NOTE}"
        )
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "83:14:3",
                "replace",
                "farsh",
                "رَّانَ",
                rana_tags,
                poem,
                rana_note,
            ),
        )

        # 83:18:4 (ٱلْأَبْرَارِ) — imalah for Kisa'i & Khalaf al-Ashir, taqlil for Hamzah
        if riwaya_id in (KISAI | {"ishaq", "idris"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:18:4",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف قبل الراء المكسورة في (ٱلْأَبْرَارِ) للكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )
        elif riwaya_id in HAMZAH:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:18:4",
                    "feature_only",
                    "usul",
                    None,
                    ["taqlil"],
                    poem,
                    f"تقليل الألف في (ٱلْأَبْرَارِ) لحمزة. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (ABU_JAFAR | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:24:1",
                    "replace",
                    "farsh",
                    "تُعْرَفُ",
                    [],
                    poem,
                    f"بضم التاء وفتح الراء مبنياً للمجهول (تُعْرَفُ) لأبي جعفر ويعقوب. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:24:4",
                    "replace",
                    "farsh",
                    "نَضْرَةُ",
                    [],
                    poem,
                    f"رفع التاء نائب فاعل (نَضْرَةُ) لأبي جعفر ويعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ABU_JAFAR:
            loc_makhtum = ayah_words[25][-1]["loc"]
            assert strip_diacritics(word_map[loc_makhtum]) == "مختوم", (
                f"Unexpected end word at 83:25: {word_map[loc_makhtum]}"
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_makhtum,
                    "feature_only",
                    "usul",
                    None,
                    ["ikhfa_ghayn_kha"],
                    poem,
                    f"إخفاء التنوين عند الخاء (مَّخْتُومٍ خِتَـٰمُهُۥ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in KISAI:
            loc_khitamuhu = find_loc_in_ayah(ayah_words, 26, ("ختمه", "ختامه"))
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_khitamuhu,
                    "replace",
                    "farsh",
                    "خَـٰتَمُهُۥ",
                    [],
                    poem,
                    f"بفتح الخاء وألف بعدها وفتح التاء (خَـٰتَمُهُۥ) للكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in IMALAH_GROUP_6:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:31:4",
                    "replace",
                    "usul",
                    "أَهْلِهُمُ",
                    ["ha_meem_damm_before_sakin"],
                    poem,
                    f"ضم الهاء والميم وصلاً قبل الساكن (أَهْلِهُمُ ٱنقَلَبُوا۟) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )
        elif riwaya_id in YAQUB:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:31:4",
                    "replace",
                    "usul",
                    "أَهْلِهِمِ",
                    ["meem_kasr_before_sakin"],
                    poem,
                    f"كسر الهاء والميم وصلاً قبل الساكن (أَهْلِهِمِ ٱنقَلَبُوا۟) ليعقوب. {SRC_NOTE}",
                ),
            )

        # 83:31:6 (فَـٰكِهِينَ) — all 12 missing riwayat EXCEPT Abu Ja'far (who reads فَكِهِينَ like Hafs)
        if riwaya_id not in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:31:6",
                    "replace",
                    "farsh",
                    "فَـٰكِهِينَ",
                    [],
                    poem,
                    f"بألف بعد الفاء (فَـٰكِهِينَ). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (HAMZAH | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:33:3",
                    "replace",
                    "usul",
                    "عَلَيْهُمْ",
                    ["ha_damir_damm"],
                    poem,
                    f"ضم هاء الضمير بعد الياء الساكنة (عَلَيْهُمْ) لحمزة ويعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (KISAI | HAMZAH | {"hisham"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "83:36:1",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_mutaqaribayn"],
                    poem,
                    f"إدغام لام (هَلْ) في الثاء (هَل ثُّوِّبَ) لهشام وحمزة والكسائي. {SRC_NOTE}",
                ),
            )

    # 4. Surah 084 (Al-Inshiqaq)
    elif surah_id == 84:
        loc_yasla = find_loc_in_ayah(ayah_words, 12, "ويصلي")
        if riwaya_id == "khalaf_hamzah":
            loc_thubura = ayah_words[11][-1]["loc"]
            assert strip_diacritics(word_map[loc_thubura]) == "ثبورا", (
                f"Unexpected end word at 84:11: {word_map[loc_thubura]}"
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_thubura,
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_bila_ghunnah"],
                    poem,
                    f"إدغام التنوين في الواو بلا غنة (ثُبُورًۭا وَيَصْلَىٰ) لخلف عن حمزة. {SRC_NOTE}",
                ),
            )

        if riwaya_id in IBN_AMIR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_yasla,
                    "replace",
                    "farsh",
                    "وَيُصَلَّىٰ",
                    [],
                    poem,
                    f"بضم الياء وفتح الصاد وتشديد اللام (وَيُصَلَّىٰ) لابن عامر. {SRC_NOTE}",
                ),
            )
        elif riwaya_id in KISAI:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_yasla,
                    "replace",
                    "farsh",
                    "وَيُصَلَّىٰ",
                    ["imalah"],
                    poem,
                    f"بضم الياء وتشديد اللام مع إمالة الألف (وَيُصَلَّىٰ) للكسائي. {SRC_NOTE}",
                ),
            )
        elif riwaya_id in (HAMZAH | {"ishaq", "idris"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_yasla,
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف وترقيق اللام في (وَيَصْلَىٰ) لحمزة وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in IMALAH_GROUP_6:
            loc_bala = find_loc_in_ayah(ayah_words, 15, "بلي")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_bala,
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (بَلَىٰٓ) لحمزة والكسائي وخلف العاشر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "84:19:1",
                    "replace",
                    "farsh",
                    "لَتَرْكَبَنَّ",
                    [],
                    poem,
                    f"فتح الباء (لَتَرْكَبَنَّ) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ABU_JAFAR:
            loc_yuminun = find_loc_in_ayah(ayah_words, 20, "يومنون")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_yuminun,
                    "replace",
                    "usul",
                    apply_waw_ibdal(word_map[loc_yuminun]),
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة الساكنة واواً (يُومِنُونَ) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "84:21:2",
                    "replace",
                    "usul",
                    "قُرِيَ",
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة المفتوحة بعد كسر ياءً مفتوحة (قُرِيَ) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            loc_ajr = find_loc_in_ayah(ayah_words, 25, "اجر")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_ajr,
                    "feature_only",
                    "usul",
                    None,
                    ["ikhfa_ghayn_kha"],
                    poem,
                    f"إخفاء التنوين عند الغين (أَجْرٌ غَيْرُ) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IMALAH_GROUP_6 | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "84:21:3",
                    "replace",
                    "usul",
                    "عَلَيْهُمُ",
                    ["ha_meem_damm_before_sakin"],
                    poem,
                    f"ضم الهاء والميم وصلاً قبل الساكن (عَلَيْهُمُ ٱلْقُرْءَانُ) لحمزة والكسائي ويعقوب وخلف العاشر. {SRC_NOTE}",
                ),
            )

    # 5. Surah 085 (Al-Buruj)
    elif surah_id == 85:
        if riwaya_id == "duri_kisai":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "85:5:1",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف قبل الراء المكسورة (ٱلنَّارِ) لدوري الكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ABU_JAFAR:
            loc_bilmuminin = find_loc_in_ayah(ayah_words, 7, "بالمومنين")
            loc_yuminu = find_loc_in_ayah(ayah_words, 8, "يومنوا")
            loc_almuminin = find_loc_in_ayah(ayah_words, 10, "المومنين")
            for loc in (loc_bilmuminin, loc_yuminu, loc_almuminin, "85:10:5"):
                vtext = apply_waw_ibdal(word_map[loc])
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "replace",
                        "usul",
                        vtext,
                        ["ibdal"],
                        poem,
                        f"إبدال الهمزة الساكنة واواً ({vtext}) لأبي جعفر. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in IMALAH_GROUP_6:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "85:15:3",
                    "replace",
                    "farsh",
                    "ٱلْمَجِيدِ",
                    [],
                    poem,
                    f"كسر الدال نعتاً للعرش (ٱلْمَجِيدِ) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )
            loc_ataka = find_loc_in_ayah(ayah_words, 17, ("اتيك", "اتاك"))
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_ataka,
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف اليائية في (أَتَىٰكَ) لحمزة والكسائي وخلف العاشر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

    entries.sort(key=lambda e: tuple(int(p) for p in e["loc"].split(":")))
    return entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    surah_data = {sid: load_surah_data(sid) for sid in BATCH7_SURAHS}
    written = 0

    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        counts: list[str] = []

        for sid in BATCH7_SURAHS:
            wmap, awords = surah_data[sid]
            entries = build_surah_entries(sid, riwaya_id, wmap, awords, poem)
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

    print(f"\nDone: wrote {written} diff file(s) across 12 riwayat (Surahs 082-085).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
