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

BATCH3_SURAHS: list[int] = [93, 94, 95, 96, 97, 98, 99]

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
KISAI = {"abu_harith", "duri_kisai"}
IMALAH_GROUP_6 = {"khalaf_hamzah", "khallad", "abu_harith", "duri_kisai", "ishaq", "idris"}
ADRAKA_IMALAH_7 = IMALAH_GROUP_6 | {"ibn_dhakwan"}
JAA_IMALAH_5 = {"ibn_dhakwan", "khalaf_hamzah", "khallad", "ishaq", "idris"}
YASDURU_ISHMAM_7 = IMALAH_GROUP_6 | {"ruways"}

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
    expected_skeleton: str,
) -> str:
    matches = [
        w["loc"]
        for w in ayah_words[ayah_num]
        if strip_diacritics(w["uthmani"]) == expected_skeleton
    ]
    assert len(matches) == 1, (
        f"Expected 1 match for '{expected_skeleton}' in ayah {ayah_num}, found {matches} "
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
        # Fallback for final-ya madd munfasil (e.g. 94:3:1 ٱلَّذِىٓ, 95:4:4 فِىٓ) omitted from bazzi usul tags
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

    # 2. Surah-specific divergences (093-099)
    if surah_id == 93:
        # All 8 ru'us al-ay (93:1..8) have imalah kubra for Hamzah, Al-Kisa'i & Khalaf al-Ashir
        expected_duha = {
            1: "والضحي",
            2: "سجي",
            3: "قلي",
            4: "الاولي",
            5: "فترضي",
            6: "فاوي",
            7: "فهدي",
            8: "فاغني",
        }
        if riwaya_id in IMALAH_GROUP_6:
            for anum, skel in expected_duha.items():
                last_w = ayah_words[anum][-1]
                assert strip_diacritics(last_w["uthmani"]) == skel, (
                    f"Unexpected end word at 93:{anum}: {last_w['uthmani']}"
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
                        f"إمالة الألف في رؤوس آي سورة الضحى لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )

    elif surah_id == 94:
        # 94:3:1 (ٱلَّذِىٓ) qasr is already handled by the madd_munfasil_qasr fallback above; no farsh diffs.
        pass

    elif surah_id == 95:
        # 95:6:6 (أَجْرٌ before غَيْرُ) — ikhfa of tanwin before ghayn for Abu Ja'far
        if riwaya_id in ABU_JAFAR:
            loc_ajr = find_loc_in_ayah(ayah_words, 6, "اجر")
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

    elif surah_id == 96:
        if riwaya_id in ABU_JAFAR:
            for loc in ("96:1:1", "96:3:1"):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "replace",
                        "usul",
                        "ٱقْرَا",
                        ["ibdal"],
                        poem,
                        f"إبدال الهمزة الساكنة ألفاً (ٱقْرَا) لأبي جعفر. {SRC_NOTE}",
                    ),
                )
            for loc in ("96:9:1", "96:11:1", "96:13:1"):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "feature_only",
                        "usul",
                        None,
                        ["tashil"],
                        poem,
                        f"تسهيل الهمزة الثانية بين بين في (أَرَءَيْتَ) لأبي جعفر. {SRC_NOTE}",
                    ),
                )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "96:16:2",
                    "feature_only",
                    "usul",
                    None,
                    ["ikhfa_ghayn_kha"],
                    poem,
                    f"إخفاء التنوين عند الخاء في (كَـٰذِبَةٍ خَاطِئَةٍ) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "96:16:3",
                    "replace",
                    "usul",
                    "خَاطِيَةٍ",
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة المفتوحة بعد كسر ياءً مفتوحة (خَاطِيَةٍ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in KISAI:
            for loc in ("96:9:1", "96:11:1", "96:13:1"):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "replace",
                        "farsh",
                        "أَرَيْتَ",
                        [],
                        poem,
                        f"حذف الهمزة الثانية (أَرَيْتَ) للكسائي. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in ADRAKA_IMALAH_7:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "96:7:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الراء والهمزة في (رَّءَاهُ). {SRC_NOTE}",
                ),
            )

        # Ru'us al-ay imalah in Surah 96 (96:6..14) omitted by qiraat.json.gz
        expected_alaq = {
            6: "ليطغي",
            7: "استغني",
            8: "الرجعي",
            9: "ينهي",
            10: "صلي",
            11: "الهدي",
            12: "بالتقوي",
            13: "وتولي",
            14: "يري",
        }
        if riwaya_id in IMALAH_GROUP_6:
            for anum, skel in expected_alaq.items():
                last_w = ayah_words[anum][-1]
                assert strip_diacritics(last_w["uthmani"]) == skel, (
                    f"Unexpected end word at 96:{anum}: {last_w['uthmani']}"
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
                        f"إمالة الألف في رؤوس آي سورة العلق لحمزة والكسائي وخلف العاشر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                    ),
                )

    elif surah_id == 97:
        if riwaya_id in ADRAKA_IMALAH_7:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "97:2:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الراء والألف في (أَدْرَىٰكَ). {SRC_NOTE}",
                ),
            )

        if riwaya_id in (KISAI | {"ishaq", "idris"}):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "97:5:4",
                    "replace",
                    "farsh",
                    "مَطْلِعِ",
                    [],
                    poem,
                    f"كسر اللام في (مَطْلِعِ) للكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )

    elif surah_id == 98:
        if riwaya_id in JAA_IMALAH_5:
            madd_note = "ومدها 6 حركات" if riwaya_id in {"khalaf_hamzah", "khallad"} else "ومدها 4 حركات"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "98:4:10",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (جَآءَتْهُمُ) {madd_note}. {SRC_NOTE}",
                ),
            )

        if riwaya_id == "duri_kisai":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "98:6:9",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف قبل الراء المكسورة (نَارِ) لدوري الكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id == "ibn_dhakwan":
            # Both occurrences of ٱلْبَرِيَّةِ (ayah 6 and ayah 7)
            loc_bariyyah_7 = find_loc_in_ayah(ayah_words, 7, "البريه")
            for loc in ("98:6:16", loc_bariyyah_7):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "replace",
                        "farsh",
                        "ٱلْبَرِيٓئَةِ",
                        [],
                        poem,
                        f"همز الياء مع المد المتصل (ٱلْبَرِيٓئَةِ) لابن ذكوان في موضعي البينة. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in ABU_JAFAR:
            loc_tatiyahum = find_loc_in_ayah(ayah_words, 1, "تاتيهم")
            loc_yutu = find_loc_in_ayah(ayah_words, 5, "ويوتوا")
            loc_liman = find_loc_in_ayah(ayah_words, 8, "لمن")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_tatiyahum,
                    "replace",
                    "usul",
                    "تَاتِيَهُمُ",
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة الساكنة ألفاً (تَاتِيَهُمُ) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_yutu,
                    "replace",
                    "usul",
                    "وَيُوتُوا",
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة الساكنة واواً (وَيُوتُوا) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_liman,
                    "feature_only",
                    "usul",
                    None,
                    ["ikhfa_ghayn_kha"],
                    poem,
                    f"إخفاء النون الساكنة عند الخاء (لِمَنْ خَشِىَ) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

    elif surah_id == 99:
        if riwaya_id in IMALAH_GROUP_6:
            loc_awha = find_loc_in_ayah(ayah_words, 5, "اوحي")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_awha,
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في (أَوْحَىٰ) لحمزة والكسائي وخلف العاشر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        if riwaya_id == "khalaf_hamzah":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "99:6:1",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_bila_ghunnah"],
                    poem,
                    f"إدغام التنوين في الياء بلا غنة (يَوْمَئِذٍۢ يَصْدُرُ) لخلف عن حمزة. {SRC_NOTE}",
                ),
            )

        if riwaya_id in YASDURU_ISHMAM_7:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "99:6:2",
                    "feature_only",
                    "usul",
                    None,
                    ["ishmam_sad_zay"],
                    poem,
                    f"إشمام الصاد الساكنة صوت الزاي قبل الدال في (يَصْدُرُ). {SRC_NOTE}",
                ),
            )

        if riwaya_id in ABU_JAFAR:
            loc_dharratin = find_loc_in_ayah(ayah_words, 7, "ذره")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_dharratin,
                    "feature_only",
                    "usul",
                    None,
                    ["ikhfa_ghayn_kha"],
                    poem,
                    f"إخفاء التنوين عند الخاء (ذَرَّةٍ خَيْرًۭا) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        if riwaya_id == "hisham":
            for loc in ("99:7:6", "99:8:6"):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "replace",
                        "farsh",
                        "يَرَهْ",
                        [],
                        poem,
                        f"إسكان الهاء وصلاً ووقفاً (يَرَهْ) لهشام في موضعي الزلزلة. {SRC_NOTE}",
                    ),
                )

    entries.sort(key=lambda e: tuple(int(p) for p in e["loc"].split(":")))
    return entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    surah_data = {sid: load_surah_data(sid) for sid in BATCH3_SURAHS}
    written = 0

    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        counts: list[str] = []

        for sid in BATCH3_SURAHS:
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

    print(f"\nDone: wrote {written} diff file(s) across 12 riwayat (Surahs 093-099).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
