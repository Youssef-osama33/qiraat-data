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

BATCH5_SURAHS: list[int] = [86, 87, 88]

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
IMALAH_GROUP_6 = {"khalaf_hamzah", "khallad", "abu_harith", "duri_kisai", "ishaq", "idris"}
ADRAKA_IMALAH_7 = IMALAH_GROUP_6 | {"ibn_dhakwan"}
SHAA_IMALAH_5 = {"ibn_dhakwan", "khalaf_hamzah", "khallad", "ishaq", "idris"}
LAMA_TAKHFIF_6 = KISAI | YAQUB | {"ishaq", "idris"}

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
            # Skip 88:25:3 here because Abu Ja'far combines tashdid + silah in one farsh entry (إِيَّابَهُمُۥ)
            if surah_id == 88 and loc == "88:25:3":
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

    # 2. Surah 086 (At-Tariq)
    if surah_id == 86:
        if riwaya_id in ADRAKA_IMALAH_7:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "86:2:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الراء والألف في (أَدْرَىٰكَ). {SRC_NOTE}",
                ),
            )

        if riwaya_id in LAMA_TAKHFIF_6:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "86:4:4",
                    "replace",
                    "farsh",
                    "لَمَا",
                    [],
                    poem,
                    f"تخفيف الميم في (لَمَا) للكسائي ويعقوب وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in {"duri_kisai", "ruways"}:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "86:17:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (ٱلْكَـٰفِرِينَ) لدوري الكسائي ورويس. {SRC_NOTE}",
                ),
            )

    # 3. Surah 087 (Al-A'la)
    elif surah_id == 87:
        if riwaya_id in KISAI:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "87:3:2",
                    "replace",
                    "farsh",
                    "قَدَرَ",
                    [],
                    poem,
                    f"تخفيف الدال في (قَدَرَ) للكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in SHAA_IMALAH_5:
            madd_note = "ومدها 6 حركات" if riwaya_id in HAMZAH else "ومدها 4 حركات"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "87:7:3",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (شَآءَ) {madd_note}. {SRC_NOTE}",
                ),
            )

        # All 19 ru'us al-ay of Surah Al-A'la have imalah kubra for Hamzah, Al-Kisa'i & Khalaf al-Ashir
        expected_ala: dict[int, tuple[str, ...]] = {
            1: ("الاعلي",),
            2: ("فسوي",),
            3: ("فهدي",),
            4: ("المرعي",),
            5: ("احوي",),
            6: ("تنسي",),
            7: ("يخفي",),
            8: ("لليسري",),
            9: ("الذكري",),
            10: ("يخشي",),
            11: ("الاشقي",),
            12: ("الكبري",),
            13: ("يحيي", "يحي"),
            14: ("تزكي",),
            15: ("فصلي",),
            16: ("الدنيا",),
            17: ("وابقي",),
            18: ("الاولي",),
            19: ("وموسي",),
        }
        if riwaya_id in IMALAH_GROUP_6:
            for anum, skels in expected_ala.items():
                last_w = ayah_words[anum][-1]
                assert strip_diacritics(last_w["uthmani"]) in skels, (
                    f"Unexpected end word at 87:{anum}: {last_w['uthmani']}"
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
                        f"إمالة رؤوس آي سورة الأعلى لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "87:8:2",
                    "replace",
                    "farsh",
                    "لِلْيُسُرَىٰ",
                    [],
                    poem,
                    f"ضم السين في (لِلْيُسُرَىٰ) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "87:16:2",
                    "replace",
                    "usul",
                    "تُوثِرُونَ",
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة الساكنة واواً (تُوثِرُونَ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (KISAI | HAMZAH | {"hisham"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "87:16:1",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_mutaqaribayn"],
                    poem,
                    f"إدغام لام (بَلْ) في التاء (بَل تُّؤْثِرُونَ) لهشام وحمزة والكسائي. {SRC_NOTE}",
                ),
            )

    # 4. Surah 088 (Al-Ghashiyah)
    elif surah_id == 88:
        if riwaya_id in IMALAH_GROUP_6:
            loc_ataka = find_loc_in_ayah(ayah_words, 1, ("اتيك", "اتاك"))
            loc_tusqa = find_loc_in_ayah(ayah_words, 5, "تسقي")
            loc_tawalla = find_loc_in_ayah(ayah_words, 23, "تولي")
            for loc, label in (
                (loc_ataka, "أَتَىٰكَ"),
                ("88:4:1", "تَصْلَىٰ"),
                (loc_tusqa, "تُسْقَىٰ"),
                (loc_tawalla, "تَوَلَّىٰ"),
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
                        f"إمالة الألف اليائية في ({label}) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in ABU_JAFAR:
            loc_yawmaidhin = find_loc_in_ayah(ayah_words, 2, "يوميذ")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_yawmaidhin,
                    "feature_only",
                    "usul",
                    None,
                    ["ikhfa_ghayn_kha"],
                    poem,
                    f"إخفاء التنوين عند الخاء (يَوْمَئِذٍ خَـٰشِعَةٌ) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "88:25:3",
                    "replace",
                    "farsh",
                    "إِيَّابَهُمُۥ",
                    ["meem_jam_silah"],
                    poem,
                    f"تشديد الياء مع صلة ميم الجمع (إِيَّابَهُمُۥ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in YAQUB:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "88:4:1",
                    "replace",
                    "farsh",
                    "تُصْلَىٰ",
                    [],
                    poem,
                    f"ضم التاء في (تُصْلَىٰ) ليعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id == "hisham":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "88:5:4",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (ءَانِيَةٍۢ) لهشام. {SRC_NOTE}",
                ),
            )
            loc_musaytir = find_loc_in_ayah(ayah_words, 22, ("بمصيطر", "بمسيطر"))
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_musaytir,
                    "replace",
                    "farsh",
                    "بِمُسَيْطِرٍ",
                    [],
                    poem,
                    f"بالسين الخالصة (بِمُسَيْطِرٍ) لهشام. {SRC_NOTE}",
                ),
            )

        if riwaya_id == "ruways":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "88:11:2",
                    "replace",
                    "farsh",
                    "يُسْمَعُ",
                    [],
                    poem,
                    f"بالياء المضمومة مبنياً للمجهول (يُسْمَعُ) لرويس. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "88:11:4",
                    "replace",
                    "farsh",
                    "لَـٰغِيَةٌ",
                    [],
                    poem,
                    f"رفع التاء نائب فاعل (لَـٰغِيَةٌ) لرويس. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (HAMZAH | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "88:22:2",
                    "replace",
                    "usul",
                    "عَلَيْهُمْ",
                    ["ha_damir_damm"],
                    poem,
                    f"ضم هاء الضمير بعد الياء الساكنة (عَلَيْهُمْ) لحمزة ويعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in HAMZAH:
            loc_musaytir = find_loc_in_ayah(ayah_words, 22, ("بمصيطر", "بمسيطر"))
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_musaytir,
                    "feature_only",
                    "farsh",
                    None,
                    ["ishmam_sad_zay"],
                    poem,
                    f"إشمام الصاد صوت الزاي في (بِمُصَيْطِرٍ) لحمزة. {SRC_NOTE}",
                ),
            )

    entries.sort(key=lambda e: tuple(int(p) for p in e["loc"].split(":")))
    return entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    surah_data = {sid: load_surah_data(sid) for sid in BATCH5_SURAHS}
    written = 0

    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        counts: list[str] = []

        for sid in BATCH5_SURAHS:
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

    print(f"\nDone: wrote {written} diff file(s) across 12 riwayat (Surahs 086-088).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
