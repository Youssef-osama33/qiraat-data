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

BATCH6_SURAHS: list[int] = [89]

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
JAA_IMALAH_5 = {"ibn_dhakwan", "khalaf_hamzah", "khallad", "ishaq", "idris"}
JIA_ISHMAM_4 = {"hisham", "abu_harith", "duri_kisai", "ruways"}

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


def find_loc_before_word(
    ayah_words: dict[int, list[dict[str, Any]]],
    ayah_num: int,
    target_skel: str,
    next_skel: str,
) -> str:
    words = ayah_words[ayah_num]
    matches = [
        words[i]["loc"]
        for i in range(len(words) - 1)
        if strip_diacritics(words[i]["uthmani"]) == target_skel
        and strip_diacritics(words[i + 1]["uthmani"]) == next_skel
    ]
    assert len(matches) == 1, f"Expected 1 match for '{target_skel} {next_skel}' in ayah {ayah_num}, found {matches}"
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


def build_surah_089_entries(
    riwaya_id: str,
    word_map: dict[str, str],
    ayah_words: dict[int, list[dict[str, Any]]],
    poem: str,
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    rabbi_locs = {"89:15:10", "89:16:9"}

    # 1. Inherit canonical usul coordinates from bazzi for Abu Ja'far & Ya'qub
    if riwaya_id in ABU_JAFAR:
        for loc, vtext in load_bazzi_usul(89, "meem_jam_silah"):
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
        for loc, vtext in load_bazzi_usul(89, "madd_munfasil_qasr"):
            # Abu Ja'far opens the ya' (رَبِّىَ) at 89:15:10 and 89:16:9 so no madd munfasil applies
            if riwaya_id in ABU_JAFAR and loc in rabbi_locs:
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
                    ["madd_munfasil_qasr"],
                    poem,
                    f"قصر المد المنفصل (حركتان). {SRC_NOTE}",
                ),
            )
        for loc, base_raw in word_map.items():
            if riwaya_id in ABU_JAFAR and loc in rabbi_locs:
                continue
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

    # 2. Surah 089 (Al-Fajr) divergences
    # 89:3:2 (وَٱلْوِتْرِ)
    if riwaya_id in IMALAH_GROUP_6:
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:3:2",
                "replace",
                "farsh",
                "وَٱلْوِتْرِ",
                [],
                poem,
                f"كسر الواو الثانية (وَٱلْوِتْرِ) لحمزة والكسائي وخلف العاشر. {SRC_NOTE}",
            ),
        )

    # 89:4:3 (يَسْرِى), 89:15:11 (أَكْرَمَنِى), 89:16:10 (أَهَـٰنَنِى)
    if riwaya_id in (ABU_JAFAR | YAQUB):
        scope_note = "وصلاً ووقفاً ليعقوب" if riwaya_id in YAQUB else "وصلاً لأبي جعفر"
        for loc, vtext in (
            ("89:4:3", "يَسْرِى"),
            ("89:15:11", "أَكْرَمَنِى"),
            ("89:16:10", "أَهَـٰنَنِى"),
        ):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc,
                    "replace",
                    "farsh",
                    vtext,
                    ["ya_zawaid_ithbat"],
                    poem,
                    f"إثبات الياء الزائدة ({vtext}) {scope_note}. {SRC_NOTE}",
                ),
            )

    # 89:9:5 (بِٱلْوَادِى)
    if riwaya_id in YAQUB:
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:9:5",
                "replace",
                "farsh",
                "بِٱلْوَادِى",
                ["ya_zawaid_ithbat"],
                poem,
                f"إثبات الياء الزائدة وصلاً ووقفاً (بِٱلْوَادِى) ليعقوب. {SRC_NOTE}",
            ),
        )

    # 89:13:2 (عَلَيْهُمْ)
    if riwaya_id in (HAMZAH | YAQUB):
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:13:2",
                "replace",
                "usul",
                "عَلَيْهُمْ",
                ["ha_damir_damm"],
                poem,
                f"ضم هاء الضمير بعد الياء الساكنة (عَلَيْهُمْ) لحمزة ويعقوب. {SRC_NOTE}",
            ),
        )

    # 89:15 & 89:16 (ٱبْتَلَىٰهُ) + 89:23 (وَأَنَّىٰ, ٱلذِّكْرَىٰ) — imalah kubra
    if riwaya_id in IMALAH_GROUP_6:
        loc_ibtala_15 = find_loc_in_ayah(ayah_words, 15, ("ابتليه", "ابتلاه"))
        loc_ibtala_16 = find_loc_in_ayah(ayah_words, 16, ("ابتليه", "ابتلاه"))
        loc_dhikra_23 = ayah_words[23][-1]["loc"]
        assert strip_diacritics(word_map[loc_dhikra_23]) == "الذكري", (
            f"Unexpected end word at 89:23: {word_map[loc_dhikra_23]}"
        )
        for loc, label in (
            (loc_ibtala_15, "ٱبْتَلَىٰهُ"),
            (loc_ibtala_16, "ٱبْتَلَىٰهُ"),
            ("89:23:7", "وَأَنَّىٰ"),
            (loc_dhikra_23, "ٱلذِّكْرَىٰ"),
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

    # 89:15:10 & 89:16:9 (رَبِّىَ) — fath ya' al-idafah for Abu Ja'far
    if riwaya_id in ABU_JAFAR:
        for loc in ("89:15:10", "89:16:9"):
            assert strip_diacritics(word_map[loc]) == "ربي", f"Unexpected word at {loc}: {word_map[loc]}"
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc,
                    "replace",
                    "usul",
                    "رَبِّىَ",
                    ["ya_idafah_fath"],
                    poem,
                    f"فتح ياء الإضافة قبل الهمز المفتوح (رَبِّىَ) لأبي جعفر. {SRC_NOTE}",
                ),
            )

    # 89:16:5 (فَقَدَّرَ)
    if riwaya_id in (IBN_AMIR | ABU_JAFAR):
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:16:5",
                "replace",
                "farsh",
                "فَقَدَّرَ",
                [],
                poem,
                f"تشديد الدال (فَقَدَّرَ) لابن عامر وأبي جعفر. {SRC_NOTE}",
            ),
        )

    # 89:17:4 (يُكْرِمُونَ), 89:18:2 (تَحُضُّونَ / يَحُضُّونَ), 89:19:1 (وَتَاكُلُونَ / وَيَأْكُلُونَ), 89:20:1 (وَيُحِبُّونَ)
    if riwaya_id in IBN_AMIR:
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:18:2",
                "replace",
                "farsh",
                "تَحُضُّونَ",
                [],
                poem,
                f"بالتاء وضم الحاء وحذف الألف (تَحُضُّونَ) لابن عامر. {SRC_NOTE}",
            ),
        )

    if riwaya_id in ABU_JAFAR:
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:19:1",
                "replace",
                "usul",
                "وَتَاكُلُونَ",
                ["ibdal"],
                poem,
                f"إبدال الهمزة الساكنة ألفاً (وَتَاكُلُونَ) لأبي جعفر. {SRC_NOTE}",
            ),
        )

    if riwaya_id in YAQUB:
        loc_tuhibbun = find_loc_in_ayah(ayah_words, 20, "وتحبون")
        for loc, vtext, desc in (
            ("89:17:4", "يُكْرِمُونَ", "بياء الغيبة (يُكْرِمُونَ)"),
            ("89:18:2", "يَحُضُّونَ", "بياء الغيبة وضم الحاء وحذف الألف (يَحُضُّونَ)"),
            ("89:19:1", "وَيَأْكُلُونَ", "بياء الغيبة وتحقيق الهمزة (وَيَأْكُلُونَ)"),
            (loc_tuhibbun, "وَيُحِبُّونَ", "بياء الغيبة (وَيُحِبُّونَ)"),
        ):
            add_unique(
                entries,
                seen,
                make_entry(
                    word_map,
                    loc,
                    "replace",
                    "farsh",
                    vtext,
                    [],
                    poem,
                    f"{desc} ليعقوب. {SRC_NOTE}",
                ),
            )

    # 89:19 (لَّمًّۭا وَتُحِبُّونَ) & 89:23 (يَوْمَئِذٍۢ يَتَذَكَّرُ) — idgham bila ghunnah for Khalaf 'an Hamzah
    if riwaya_id == "khalaf_hamzah":
        loc_lamma = ayah_words[19][-1]["loc"]
        assert strip_diacritics(word_map[loc_lamma]) == "لما", f"Unexpected end word at 89:19: {word_map[loc_lamma]}"
        loc_yawm_23 = find_loc_before_word(ayah_words, 23, "يوميذ", "يتذكر")
        for loc, desc in (
            (loc_lamma, "إدغام التنوين في الواو بلا غنة (لَّمًّۭا وَتُحِبُّونَ)"),
            (loc_yawm_23, "إدغام التنوين في الياء بلا غنة (يَوْمَئِذٍۢ يَتَذَكَّرُ)"),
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

    # 89:22:1 (وَجَآءَ)
    if riwaya_id in JAA_IMALAH_5:
        madd_note = "ومدها 6 حركات" if riwaya_id in HAMZAH else "ومدها 4 حركات"
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:22:1",
                "feature_only",
                "usul",
                None,
                ["imalah"],
                poem,
                f"إمالة الألف في (وَجَآءَ) {madd_note}. {SRC_NOTE}",
            ),
        )

    # 89:23:1 (وَجِا۟ىٓءَ)
    if riwaya_id in JIA_ISHMAM_4:
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:23:1",
                "feature_only",
                "usul",
                None,
                ["ishmam_kasrah_damm"],
                poem,
                f"إشمام كسرة الجيم ضماً في (وَجِا۟ىٓءَ) لهشام والكسائي ورويس. {SRC_NOTE}",
            ),
        )

    # 89:25:3 (يُعَذَّبُ) & 89:26:2 (يُوثَقُ)
    if riwaya_id in (KISAI | YAQUB):
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:25:3",
                "replace",
                "farsh",
                "يُعَذَّبُ",
                [],
                poem,
                f"فتح الذال مبنياً للمجهول (يُعَذَّبُ) للكسائي ويعقوب. {SRC_NOTE}",
            ),
        )
        add_unique(
            entries,
            seen,
            make_entry(
                word_map,
                "89:26:2",
                "replace",
                "farsh",
                "يُوثَقُ",
                [],
                poem,
                f"فتح الثاء مبنياً للمجهول (يُوثَقُ) للكسائي ويعقوب. {SRC_NOTE}",
            ),
        )

    entries.sort(key=lambda e: tuple(int(p) for p in e["loc"].split(":")))
    return entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    wmap, awords = load_surah_data(89)
    written = 0

    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)
        entries = build_surah_089_entries(riwaya_id, wmap, awords, poem)
        payload = {
            "schema_version": "1.0.0",
            "riwaya_id": riwaya_id,
            "surah_id": 89,
            "source_poem": poem,
            "entries": entries,
        }
        out_file = out_dir / "089.json"
        out_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        written += 1
        print(f"{riwaya_id:<14} ({poem:<11}) -> 89:{len(entries)}")

    print(f"\nDone: wrote {written} diff file(s) across 12 riwayat (Surah 089).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
