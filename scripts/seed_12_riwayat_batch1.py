from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"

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

DURRAH_RIWAYAT = {
    "ibn_wardan",
    "ibn_jammaz",
    "ruways",
    "rawh",
    "ishaq",
    "idris",
}


def load_base_word_map(surah_id: int) -> dict[str, str]:
    doc = json.loads((BASE_DIR / f"{surah_id:03d}.json").read_text(encoding="utf-8"))
    words: dict[str, str] = {}
    for ayah in doc["ayahs"]:
        for w in ayah["words"]:
            words[w["loc"]] = w["uthmani"]
    return words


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
    variant_text = base_text if text is None else text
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


def build_surah_001_entries(riwaya_id: str, word_map: dict[str, str], poem: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    src = "Cross-checked against Quranpedia qiraat.json.gz (2026-12-01) and Shatibiyyah/Durrah rules; pending exact bayt citation."

    # 1:4:1 (مَلِكِ) — ابن عامر، حمزة، أبو جعفر
    if riwaya_id in {"hisham", "ibn_dhakwan", "khalaf_hamzah", "khallad", "ibn_wardan", "ibn_jammaz"}:
        entries.append(
            make_entry(word_map, "1:4:1", "replace", "farsh", "مَلِكِ", [], poem, f"حذف الألف (مَلِكِ). {src}")
        )

    # 1:6:2 (ٱلصِّرَٰطَ) و 1:7:1 (صِرَٰطَ)
    if riwaya_id == "ruways":
        entries.append(
            make_entry(word_map, "1:6:2", "replace", "farsh", "ٱلسِّرَٰطَ", [], poem, f"بالسين الخالصة لرويس. {src}")
        )
        entries.append(
            make_entry(word_map, "1:7:1", "replace", "farsh", "سِرَٰطَ", [], poem, f"بالسين الخالصة لرويس. {src}")
        )
    elif riwaya_id == "khalaf_hamzah":
        entries.append(
            make_entry(word_map, "1:6:2", "feature_only", "farsh", None, ["ishmam_sad_zay"], poem, f"إشمام الصاد صوت الزاي في الموضعين لخلف. {src}")
        )
        entries.append(
            make_entry(word_map, "1:7:1", "feature_only", "farsh", None, ["ishmam_sad_zay"], poem, f"إشمام الصاد صوت الزاي في الموضعين لخلف. {src}")
        )
    elif riwaya_id == "khallad":
        entries.append(
            make_entry(word_map, "1:6:2", "feature_only", "farsh", None, ["ishmam_sad_zay"], poem, f"إشمام الصاد صوت الزاي في الموضع الأول (المعرّف) لخلاد فقط. {src}")
        )

    # 1:7:4 و 1:7:7 (عَلَيْهِمْ في الموضعين — تصحيح إسقاط qiraat.json.gz للموضع الثاني 1:7:7)
    if riwaya_id in {"khalaf_hamzah", "khallad", "ruways", "rawh"}:
        for loc in ("1:7:4", "1:7:7"):
            entries.append(
                make_entry(
                    word_map,
                    loc,
                    "replace",
                    "usul",
                    "عَلَيْهُمْ",
                    ["ha_damir_damm"],
                    poem,
                    f"ضم هاء الضمير بعد الياء الساكنة (عَلَيْهُمْ). {src}",
                )
            )
    elif riwaya_id in {"ibn_wardan", "ibn_jammaz"}:
        for loc in ("1:7:4", "1:7:7"):
            entries.append(
                make_entry(
                    word_map,
                    loc,
                    "replace",
                    "usul",
                    "عَلَيْهِمُۥ",
                    ["meem_jam_silah"],
                    poem,
                    f"صلة ميم الجمع وجوباً لأبي جعفر (عَلَيْهِمُۥ). {src}",
                )
            )

    return entries


def build_surah_112_entries(riwaya_id: str, word_map: dict[str, str], poem: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    src = "Cross-checked against Quranpedia qiraat.json.gz (2026-12-01) and Shatibiyyah/Durrah rules; pending exact bayt citation."

    # 112:4:4 (كُفُوًا)
    if riwaya_id in {"khalaf_hamzah", "khallad", "ruways", "rawh", "ishaq", "idris"}:
        extra = " (مع وجه السكت لخلف في الوصل على الساكن المفصول قبل أحد)." if riwaya_id == "khalaf_hamzah" else "."
        entries.append(
            make_entry(
                word_map,
                "112:4:4",
                "replace",
                "farsh",
                "كُفْؤًا",
                [],
                poem,
                f"إسكان الفاء مع الهمز (كُفْؤًا){extra} {src}",
            )
        )
    else:
        entries.append(
            make_entry(
                word_map,
                "112:4:4",
                "replace",
                "farsh",
                "كُفُؤًا",
                [],
                poem,
                f"ضم الفاء مع الهمز (كُفُؤًا). {src}",
            )
        )

    return entries


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    w001 = load_base_word_map(1)
    w112 = load_base_word_map(112)

    written = 0
    for riwaya_id in MISSING_12:
        poem = "durrah" if riwaya_id in DURRAH_RIWAYAT else "shatibiyyah"
        out_dir = DIFFS_DIR / riwaya_id
        out_dir.mkdir(parents=True, exist_ok=True)

        for sid, entries in (
            (1, build_surah_001_entries(riwaya_id, w001, poem)),
            (112, build_surah_112_entries(riwaya_id, w112, poem)),
        ):
            out_file = out_dir / f"{sid:03d}.json"
            payload = {
                "schema_version": "1.0.0",
                "riwaya_id": riwaya_id,
                "surah_id": sid,
                "source_poem": poem,
                "entries": entries,
            }
            out_file.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            written += 1
            print(f"Wrote diffs/{riwaya_id}/{sid:03d}.json (poem={poem}, entries={len(entries)})")

    print(f"\nDone: wrote {written} diff file(s) across 12 riwayat (Surahs 001 & 112).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
