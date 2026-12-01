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

BATCH8_SURAHS: list[int] = [78, 79, 80, 81]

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
RAAHU_IMALAH_7 = IMALAH_GROUP_6 | {"ibn_dhakwan"}
SHAA_JAA_IMALAH_5 = {"ibn_dhakwan", "khalaf_hamzah", "khallad", "ishaq", "idris"}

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


def apply_alef_ibdal(base_word: str) -> str:
    nfc = unicodedata.normalize("NFC", base_word)
    for pat in ("أْ", "أۡ"):
        if pat in nfc:
            return nfc.replace(pat, "ا", 1)
    raise AssertionError(f"Expected sakin alef-hamzah (أْ/أۡ) in {base_word}")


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
            # Skip 79:27:1 because Abu Ja'far combines idkhal + tashil + silah in one entry (ءَاأَنتُمُۥ)
            if surah_id == 79 and loc == "79:27:1":
                continue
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

    # 2. Surah 078 (An-Naba)
    if surah_id == 78:
        if riwaya_id in ABU_JAFAR:
            loc_fatatun = find_loc_in_ayah(ayah_words, 18, "فتاتون")
            loc_wakasan = find_loc_in_ayah(ayah_words, 34, "وكاسا")
            for loc in (loc_fatatun, loc_wakasan):
                vtext = apply_alef_ibdal(word_map[loc])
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
                        f"إبدال الهمزة الساكنة ألفاً ({vtext}) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                    ),
                )

        if riwaya_id == "khalaf_hamzah":
            loc_afwaja = ayah_words[18][-1]["loc"]
            assert strip_diacritics(word_map[loc_afwaja]) == "افواجا", (
                f"Unexpected end word at 78:18: {word_map[loc_afwaja]}"
            )
            for loc, desc in (
                (loc_afwaja, "إدغام التنوين في الواو بلا غنة (أَفْوَاجًۭا وَفُتِحَتِ)"),
                ("78:25:2", "إدغام التنوين في الواو بلا غنة (حَمِيمًۭا وَغَسَّاقًۭا)"),
            ):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "feature_only",
                        "usul",
                        None,
                        ["idgham_bila_ghunnah"],
                        poem,
                        f"{desc} لخلف عن حمزة. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in (IBN_AMIR | ABU_JAFAR | YAQUB):
            loc_wafutihat = find_loc_in_ayah(ayah_words, 19, "وفتحت")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_wafutihat,
                    "replace",
                    "farsh",
                    "وَفُتِّحَتِ",
                    [],
                    poem,
                    f"تشديد التاء الأولى (وَفُتِّحَتِ) لابن عامر وأبي جعفر ويعقوب. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "78:25:3",
                    "replace",
                    "farsh",
                    "وَغَسَاقًۭا",
                    [],
                    poem,
                    f"تخفيف السين (وَغَسَاقًۭا) لابن عامر وأبي جعفر ويعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in IMALAH_GROUP_6:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "78:20:3",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_mutaqaribayn"],
                    poem,
                    f"إدغام تاء التأنيث في السين (فَكَانَتْ سَرَابًۭا) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (HAMZAH | {"rawh"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "78:23:1",
                    "replace",
                    "farsh",
                    "لَّبِثِينَ",
                    [],
                    poem,
                    f"حذف الألف بعد اللام (لَّبِثِينَ) لحمزة وروح. {SRC_NOTE}",
                ),
            )

        if riwaya_id in KISAI:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "78:35:6",
                    "replace",
                    "farsh",
                    "كِذَٰبًۭا",
                    [],
                    poem,
                    f"تخفيف الذال (وَلَا كِذَٰبًۭا) للكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "78:37:1",
                    "replace",
                    "farsh",
                    "رَّبُّ",
                    [],
                    poem,
                    f"رفع الباء (رَّبُّ ٱلسَّمَـٰوَٰتِ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IMALAH_GROUP_6 | ABU_JAFAR):
            base_rahman = unicodedata.normalize("NFC", word_map["78:37:6"])
            assert "نِ" in base_rahman, f"Unexpected word at 78:37:6: {base_rahman}"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "78:37:6",
                    "replace",
                    "farsh",
                    base_rahman.replace("نِ", "نُ", 1),
                    [],
                    poem,
                    f"رفع النون (ٱلرَّحْمَـٰنُ) لحمزة والكسائي وأبي جعفر وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in SHAA_JAA_IMALAH_5:
            madd_note = "ومدها 6 حركات" if riwaya_id in HAMZAH else "ومدها 4 حركات"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "78:39:5",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (شَآءَ) {madd_note}. {SRC_NOTE}",
                ),
            )

    # 3. Surah 079 (An-Nazi'at)
    elif surah_id == 79:
        if riwaya_id == "ruways":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:10:2",
                    "feature_only",
                    "usul",
                    None,
                    ["tashil"],
                    poem,
                    f"تسهيل الهمزة الثانية من غير إدخال في (أَءِنَّا) لرويس. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:27:1",
                    "feature_only",
                    "usul",
                    None,
                    ["tashil"],
                    poem,
                    f"تسهيل الهمزة الثانية من غير إدخال في (ءَأَنتُمْ) لرويس. {SRC_NOTE}",
                ),
            )
        elif riwaya_id == "hisham":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:10:2",
                    "replace",
                    "usul",
                    "أَاءِنَّا",
                    ["idkhal"],
                    poem,
                    f"إدخال ألف بين الهمزتين مع تحقيقهما (أَاءِنَّا) لهشام. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:27:1",
                    "replace",
                    "usul",
                    "ءَاأَنتُمْ",
                    ["idkhal", "tashil"],
                    poem,
                    f"إدخال ألف بين الهمزتين مع وجهي التحقيق والتسهيل (ءَاأَنتُمْ) لهشام. {SRC_NOTE}",
                ),
            )
        elif riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:10:2",
                    "replace",
                    "farsh",
                    "إِنَّا",
                    [],
                    poem,
                    f"بالإخبار بهمزة واحدة مكسورة (إِنَّا) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:11:1",
                    "replace",
                    "usul",
                    "أَاءِذَا",
                    ["idkhal", "tashil"],
                    poem,
                    f"إدخال ألف وتسهيل الهمزة الثانية (أَاءِذَا) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:27:1",
                    "replace",
                    "usul",
                    "ءَاأَنتُمُۥ",
                    ["idkhal", "tashil", "meem_jam_silah"],
                    poem,
                    f"إدخال ألف وتسهيل الهمزة الثانية مع صلة ميم الجمع (ءَاأَنتُمُۥ) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:40:2",
                    "feature_only",
                    "usul",
                    None,
                    ["ikhfa_ghayn_kha"],
                    poem,
                    f"إخفاء النون الساكنة عند الخاء (مَنْ خَافَ) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:45:3",
                    "replace",
                    "farsh",
                    "مُنذِرٌ",
                    [],
                    poem,
                    f"تنوين الراء بالضم (مُنذِرٌ مَن يَخْشَىٰهَا) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            for anum in (39, 41):
                loc_mawa = ayah_words[anum][-1]["loc"]
                assert strip_diacritics(word_map[loc_mawa]) == "الماوي", (
                    f"Unexpected end word at 79:{anum}: {word_map[loc_mawa]}"
                )
                vtext = apply_alef_ibdal(word_map[loc_mawa])
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc_mawa,
                        "replace",
                        "usul",
                        vtext,
                        ["ibdal"],
                        poem,
                        f"إبدال الهمزة الساكنة ألفاً ({vtext}) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                    ),
                )

        if riwaya_id in (KISAI | IBN_AMIR | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:11:1",
                    "replace",
                    "farsh",
                    "إِذَا",
                    [],
                    poem,
                    f"بالإخبار بهمزة واحدة مكسورة (إِذَا) لابن عامر والكسائي ويعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IMALAH_GROUP_6 | {"ruways"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:11:4",
                    "replace",
                    "farsh",
                    "نَّـٰخِرَةًۭ",
                    [],
                    poem,
                    f"بألف بعد النون (نَّـٰخِرَةًۭ) لحمزة والكسائي ورويس وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (ABU_JAFAR | YAQUB):
            loc_tuwa = ayah_words[16][-1]["loc"]
            assert strip_diacritics(word_map[loc_tuwa]) == "طوي", (
                f"Unexpected end word at 79:16: {word_map[loc_tuwa]}"
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_tuwa,
                    "replace",
                    "farsh",
                    "طُوَى",
                    [],
                    poem,
                    f"بفتح الواو دون تنوين (طُوَى) لأبي جعفر ويعقوب. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:18:6",
                    "replace",
                    "farsh",
                    "تَزَّكَّىٰ",
                    [],
                    poem,
                    f"تشديد الزاي (تَزَّكَّىٰ) لأبي جعفر ويعقوب. {SRC_NOTE}",
                ),
            )

        # Kisa'i-only wawi triliteral verb at 79:30 (دَحَىٰهَآ)
        if riwaya_id in KISAI:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:30:4",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الفعل الثلاثي الواوي في رأس الآية (دَحَىٰهَآ) للكسائي وحده. {SRC_NOTE}",
                ),
            )

        # Remaining 29 ru'us al-ay + mid-ayah أَتَىٰكَ (79:15) & فَأَرَىٰهُ (79:20) for Hamzah, Al-Kisa'i & Khalaf al-Ashir
        if riwaya_id in IMALAH_GROUP_6:
            loc_ataka = find_loc_in_ayah(ayah_words, 15, ("اتيك", "اتاك"))
            loc_faarahu = find_loc_in_ayah(ayah_words, 20, ("فاريه", "فاراه"))
            for loc, label in ((loc_ataka, "أَتَىٰكَ"), (loc_faarahu, "فَأَرَىٰهُ")):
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
                        f"إمالة الألف في ({label}) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )

            naziat_imalah_ayahs = (
                15, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26,
                27, 28, 29, 31, 32, 34, 35, 36, 37, 38, 39,
                40, 41, 42, 43, 44, 45, 46,
            )
            for anum in naziat_imalah_ayahs:
                last_w = ayah_words[anum][-1]
                skel = strip_diacritics(last_w["uthmani"])
                assert skel.endswith(("ي", "ها", "يا")), (
                    f"Unexpected end word at 79:{anum}: {last_w['uthmani']} (skel={skel})"
                )
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        last_w["loc"],
                        "feature_only",
                        "usul",
                        None,
                        ["imalah"],
                        poem,
                        f"إمالة رؤوس آي سورة النازعات لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in SHAA_JAA_IMALAH_5:
            madd_note = "ومدها 6 حركات" if riwaya_id in HAMZAH else "ومدها 4 حركات"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:34:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (جَآءَتِ) {madd_note}. {SRC_NOTE}",
                ),
            )

        if riwaya_id in HAMZAH:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "79:40:3",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في الفعل الثلاثي (خَافَ) لحمزة. {SRC_NOTE}",
                ),
            )

    # 4. Surah 080 (Abasa)
    elif surah_id == 80:
        if riwaya_id in IMALAH_GROUP_6:
            # All 10 opening ru'us al-ay (80:1..10) have imalah kubra for Hamzah, Al-Kisa'i & Khalaf al-Ashir
            for anum in range(1, 11):
                last_w = ayah_words[anum][-1]
                skel = strip_diacritics(last_w["uthmani"])
                assert skel.endswith("ي"), (
                    f"Unexpected end word at 80:{anum}: {last_w['uthmani']} (skel={skel})"
                )
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        last_w["loc"],
                        "feature_only",
                        "usul",
                        None,
                        ["imalah"],
                        poem,
                        f"إمالة رؤوس آي سورة عبس (1-10) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in SHAA_JAA_IMALAH_5:
            madd_note = "ومدها 6 حركات" if riwaya_id in HAMZAH else "ومدها 4 حركات"
            for loc, label in (
                ("80:2:2", "جَآءَهُ"),
                ("80:8:3", "جَآءَكَ"),
                ("80:12:2", "شَآءَ"),
                ("80:22:3", "شَآءَ"),
                ("80:33:2", "جَآءَتِ"),
            ):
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
                        f"إمالة الألف في ({label}) {madd_note}. {SRC_NOTE}",
                    ),
                )

        # 80:4:3 (فَتَنفَعُهُ) — all 12 missing riwayat raise the 'ayn (only Asim reads nasb)
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "80:4:3",
                "replace",
                "farsh",
                "فَتَنفَعُهُ",
                [],
                poem,
                f"رفع العين (فَتَنفَعُهُ ٱلذِّكْرَىٰ) بخلاف عاصم. {SRC_NOTE}",
            ),
        )

        if riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "80:6:3",
                    "replace",
                    "farsh",
                    "تَصَّدَّىٰ",
                    [],
                    poem,
                    f"تشديد الصاد (تَصَّدَّىٰ) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            loc_nutfatin = find_loc_in_ayah(ayah_words, 19, "نطفه")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_nutfatin,
                    "feature_only",
                    "usul",
                    None,
                    ["ikhfa_ghayn_kha"],
                    poem,
                    f"إخفاء التنوين عند الخاء (نُّطْفَةٍ خَلَقَهُۥ) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )
            loc_shan = find_loc_in_ayah(ayah_words, 37, "شان")
            vtext_shan = apply_alef_ibdal(word_map[loc_shan])
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_shan,
                    "replace",
                    "usul",
                    vtext_shan,
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة الساكنة ألفاً ({vtext_shan}) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (ABU_JAFAR | {"ruways"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "80:22:4",
                    "feature_only",
                    "usul",
                    None,
                    ["tashil"],
                    poem,
                    f"تسهيل الهمزة الثانية من المتفقتين بالفتح (شَآءَ أَنشَرَهُۥ) لأبي جعفر ورويس. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IBN_AMIR | ABU_JAFAR | {"rawh"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "80:25:1",
                    "replace",
                    "farsh",
                    "إِنَّا",
                    [],
                    poem,
                    f"كسر الهمزة (إِنَّا صَبَبْنَا) لابن عامر وأبي جعفر وروح. {SRC_NOTE}",
                ),
            )

    # 5. Surah 081 (At-Takwir)
    elif surah_id == 81:
        if riwaya_id in YAQUB:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:6:3",
                    "replace",
                    "farsh",
                    "سُجِرَتْ",
                    [],
                    poem,
                    f"تخفيف الجيم (سُجِرَتْ) ليعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:9:3",
                    "replace",
                    "farsh",
                    "قُتِّلَتْ",
                    [],
                    poem,
                    f"تشديد التاء (قُتِّلَتْ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in IMALAH_GROUP_6:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:10:3",
                    "replace",
                    "farsh",
                    "نُشِّرَتْ",
                    [],
                    poem,
                    f"تشديد الشين (نُشِّرَتْ) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IMALAH_GROUP_6 | {"hisham", "rawh"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:12:3",
                    "replace",
                    "farsh",
                    "سُعِرَتْ",
                    [],
                    poem,
                    f"تخفيف العين (سُعِرَتْ) لهشام وحمزة والكسائي وروح وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id == "duri_kisai":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:16:1",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف قبل الراء المكسورة (ٱلْجَوَارِ) لدوري الكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in RAAHU_IMALAH_7:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:23:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الراء والهمزة في (رَءَاهُ). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (KISAI | {"ruways"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:24:5",
                    "replace",
                    "farsh",
                    "بِظَنِينٍۢ",
                    [],
                    poem,
                    f"بالظاء بدل الضاد (بِظَنِينٍۢ) للكسائي ورويس. {SRC_NOTE}",
                ),
            )
        elif riwaya_id == "khalaf_hamzah":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:24:5",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_bila_ghunnah"],
                    poem,
                    f"إدغام التنوين في الواو بلا غنة (بِضَنِينٍۢ وَمَا) لخلف عن حمزة. {SRC_NOTE}",
                ),
            )

        if riwaya_id in SHAA_JAA_IMALAH_5:
            madd_note = "ومدها 6 حركات" if riwaya_id in HAMZAH else "ومدها 4 حركات"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "81:28:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (شَآءَ) {madd_note}. {SRC_NOTE}",
                ),
            )

    entries.sort(key=lambda e: tuple(int(p) for p in e["loc"].split(":")))
    return entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    surah_data = {sid: load_surah_data(sid) for sid in BATCH8_SURAHS}
    written = 0

    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        counts: list[str] = []

        for sid in BATCH8_SURAHS:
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

    print(f"\nDone: wrote {written} diff file(s) across 12 riwayat (Surahs 078-081).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
