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

BATCH4_SURAHS: list[int] = [90, 91, 92]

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
YAHSIBU_GROUP_6 = KISAI | YAQUB | {"ishaq", "idris"}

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

    # 2. Surah 090 (Al-Balad)
    if surah_id == 90:
        if riwaya_id in YAHSIBU_GROUP_6:
            loc_5 = find_loc_in_ayah(ayah_words, 5, "ايحسب")
            loc_7 = find_loc_in_ayah(ayah_words, 7, "ايحسب")
            for loc in (loc_5, loc_7):
                add_unique(
                    entries,
                    seen,
                    make_entry(
                        word_map,
                        loc,
                        "replace",
                        "farsh",
                        "أَيَحْسِبُ",
                        [],
                        poem,
                        f"كسر السين في (أَيَحْسِبُ) للكسائي ويعقوب وخلف العاشر. {SRC_NOTE}",
                    ),
                )

        if riwaya_id in ABU_JAFAR:
            loc_lubada = find_loc_in_ayah(ayah_words, 6, "لبدا")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_lubada,
                    "replace",
                    "farsh",
                    "لُّبَّدًا",
                    [],
                    poem,
                    f"تشديد الباء في (لُّبَّدًا) لأبي جعفر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ADRAKA_IMALAH_7:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "90:12:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الراء والألف في (أَدْرَىٰكَ). {SRC_NOTE}",
                ),
            )

        if riwaya_id in KISAI:
            loc_fak = find_loc_in_ayah(ayah_words, 13, "فك")
            loc_raqabah = find_loc_in_ayah(ayah_words, 13, "رقبه")
            loc_itam = find_loc_in_ayah(ayah_words, 14, ("اطعم", "اطعام"))
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_fak,
                    "replace",
                    "farsh",
                    "فَكَّ",
                    [],
                    poem,
                    f"قراءة (فَكَّ رَقَبَةً أَوْ أَطْعَمَ) للكسائي. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_raqabah,
                    "replace",
                    "farsh",
                    "رَقَبَةً",
                    [],
                    poem,
                    f"نصب (رَقَبَةً) مفعولاً للفعل (فَكَّ) للكسائي. {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_itam,
                    "replace",
                    "farsh",
                    "أَطْعَمَ",
                    [],
                    poem,
                    f"بلفظ الفعل الماضي (أَطْعَمَ) للكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (HAMZAH | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "90:20:1",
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
                    "90:20:3",
                    "replace",
                    "farsh",
                    variant_mousadah,
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة واواً ساكنة ({variant_mousadah}) لابن عامر والكسائي وأبي جعفر. {SRC_NOTE}",
                ),
            )

    # 3. Surah 091 (Ash-Shams)
    elif surah_id == 91:
        # Kisa'i-only wawi triliteral verbs (تَلَىٰهَا, طَحَىٰهَا)
        if riwaya_id in KISAI:
            for loc in ("91:2:3", "91:6:3"):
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
                        f"إمالة الفعل الثلاثي الواوي في رأس الآية للكسائي وحده. {SRC_NOTE}",
                    ),
                )

        # Remaining 13 ru'us al-ay (all ayahs except 2 & 6): imalah for Hamzah, Al-Kisa'i & Khalaf al-Ashir
        if riwaya_id in IMALAH_GROUP_6:
            for anum in (1, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15):
                last_w = ayah_words[anum][-1]
                assert strip_diacritics(last_w["uthmani"]).endswith("ها"), (
                    f"Unexpected end word at 91:{anum}: {last_w['uthmani']}"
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
                        f"إمالة رؤوس آي سورة الشمس لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )

        if riwaya_id == "duri_kisai":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "91:3:1",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف قبل الراء المكسورة (وَٱلنَّهَارِ) لدوري الكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in HAMZAH:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "91:10:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف في الفعل الثلاثي (خَابَ) لحمزة. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IBN_AMIR | HAMZAH | KISAI):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "91:11:1",
                    "feature_only",
                    "usul",
                    None,
                    ["idgham_mutaqaribayn"],
                    poem,
                    f"إدغام تاء التأنيث في الثاء (كَذَّبَتْ ثَمُودُ) لابن عامر وحمزة والكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (HAMZAH | YAQUB):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "91:14:4",
                    "replace",
                    "usul",
                    "عَلَيْهُمْ",
                    ["ha_damir_damm"],
                    poem,
                    f"ضم هاء الضمير بعد الياء الساكنة (عَلَيْهُمْ) لحمزة ويعقوب. {SRC_NOTE}",
                ),
            )

        if riwaya_id in (IBN_AMIR | ABU_JAFAR):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "91:15:1",
                    "replace",
                    "farsh",
                    "فَلَا",
                    [],
                    poem,
                    f"بالفاء بدل الواو (فَلَا يَخَافُ) لابن عامر وأبي جعفر. {SRC_NOTE}",
                ),
            )

    # 4. Surah 092 (Al-Layl)
    elif surah_id == 92:
        if riwaya_id == "duri_kisai":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "92:2:1",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف قبل الراء المكسورة (وَٱلنَّهَارِ) لدوري الكسائي. {SRC_NOTE}",
                ),
            )

        if riwaya_id in IMALAH_GROUP_6:
            # All 21 ayahs of Al-Layl end in an imalah word for Hamzah, Al-Kisa'i & Khalaf al-Ashir
            for anum in range(1, 22):
                last_w = ayah_words[anum][-1]
                assert strip_diacritics(last_w["uthmani"]).endswith("ي"), (
                    f"Unexpected end word at 92:{anum}: {last_w['uthmani']}"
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
                        f"إمالة رؤوس آي سورة الليل لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                    ),
                )

            # Mid-ayah imalah words: 92:5 (أَعْطَىٰ) & 92:15 (يَصْلَىٰهَآ)
            loc_ata = find_loc_in_ayah(ayah_words, 5, "اعطي")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_ata,
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف اليائية في (أَعْطَىٰ) لحمزة والكسائي وخلف العاشر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "92:15:2",
                    "feature_only",
                    "usul",
                    None,
                    ["imalah"],
                    poem,
                    f"إمالة الألف وترقيق اللام في (يَصْلَىٰهَآ) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
                ),
            )

        if riwaya_id in ABU_JAFAR:
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "92:7:2",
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
                    "92:10:2",
                    "replace",
                    "farsh",
                    "لِلْعُسُرَىٰ",
                    [],
                    poem,
                    f"ضم السين في (لِلْعُسُرَىٰ) لأبي جعفر. {SRC_NOTE}",
                ),
            )
            loc_yuti = find_loc_in_ayah(ayah_words, 18, "يوتي")
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc_yuti,
                    "replace",
                    "usul",
                    "يُوتِى",
                    ["ibdal"],
                    poem,
                    f"إبدال الهمزة الساكنة واواً (يُوتِى) لأبي جعفر (استدراكاً على qiraat.json.gz). {SRC_NOTE}",
                ),
            )

        if riwaya_id == "ruways":
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    "92:14:3",
                    "replace",
                    "farsh",
                    "تَّلَظَّىٰ",
                    [],
                    poem,
                    f"تشديد التاء وصلاً (نَارًۭا تَّلَظَّىٰ) لرويس. {SRC_NOTE}",
                ),
            )

    entries.sort(key=lambda e: tuple(int(p) for p in e["loc"].split(":")))
    return entries


def fix_surah_093_saja_imalah() -> int:
    """تصحيح 93:2 (سَجَىٰ): إمالة الفعل الثلاثي الواوي للكسائي وحده دون حمزة وخلف العاشر."""
    fixed = 0
    for rid in ("khalaf_hamzah", "khallad", "ishaq", "idris"):
        path = DIFFS_DIR / rid / "093.json"
        if not path.exists():
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        before = len(doc["entries"])
        doc["entries"] = [e for e in doc["entries"] if not e["loc"].startswith("93:2:")]
        if len(doc["entries"]) != before:
            path.write_text(
                json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            fixed += 1
            print(f"Fixed 93:2 (سَجَىٰ) in diffs/{rid}/093.json ({before} -> {len(doc['entries'])} entries)")
    return fixed


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    surah_data = {sid: load_surah_data(sid) for sid in BATCH4_SURAHS}
    written = 0

    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        counts: list[str] = []

        for sid in BATCH4_SURAHS:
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

    fixed_93 = fix_surah_093_saja_imalah()
    print(f"\nDone: wrote {written} diff file(s) (Surahs 090-092) and fixed {fixed_93} Surah 093 file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
