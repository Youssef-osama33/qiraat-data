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
DIFFS_DIR = ROOT / "diffs"
MAP_FILE = ROOT / "meta" / "usul_evidence_map.json"

IDRIS_ADDED_NOTE_PREFIX = "وجه السكت على"


def revert_idris_tayyibah_sakt() -> Counter[str]:
    """حذف مواضع سكت إدريس المضافة خطأً لأن الدرة نصّت في بيت 37 على إهمال السكت (والسكت من الطيبة)."""
    stats: Counter[str] = Counter()
    idris_dir = DIFFS_DIR / "idris"
    if not idris_dir.exists():
        return stats

    for sid in range(2, 78):
        f = idris_dir / f"{sid:03d}.json"
        if not f.exists():
            continue
        doc = json.loads(f.read_text(encoding="utf-8"))
        entries = doc.get("entries", [])
        kept: list[dict[str, Any]] = []
        changed = False

        for e in entries:
            note = e.get("reviewer_notes") or ""
            v0 = (e.get("variants") or [{}])[0]
            tags = list(v0.get("usul_tags") or [])

            # 1. مدخل مضاف بالكامل لسكت إدريس فقط
            if note.startswith(IDRIS_ADDED_NOTE_PREFIX) and set(tags).issubset({"sakt_al", "sakt_shay"}):
                stats["removed_entries"] += 1
                changed = True
                continue

            # 2. مدخل سابق دُمج فيه سكت إدريس
            if f"| {IDRIS_ADDED_NOTE_PREFIX}" in note:
                new_tags = [t for t in tags if t not in ("sakt_al", "sakt_shay")]
                v0["usul_tags"] = new_tags or ["usul_generic"]
                clean_note = note.split(f"| {IDRIS_ADDED_NOTE_PREFIX}")[0].strip()
                e["reviewer_notes"] = clean_note
                if "\u06dc" in (v0.get("text") or "") and "\u06dc" not in (e.get("base_text") or ""):
                    v0["text"] = v0["text"].replace("\u06dc", "")
                    if unicodedata.normalize("NFC", v0["text"]) == unicodedata.normalize("NFC", e["base_text"]):
                        e["op"] = "feature_only"
                stats["unmerged_entries"] += 1
                changed = True

            kept.append(e)

        if changed:
            doc["entries"] = kept
            f.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            stats["files_updated"] += 1

    return stats


def fix_local_glyphs() -> Counter[str]:
    """تصليح رموز التقليل في الدوري (U+06ED -> U+065C) وياء الخط المغربي في قالون وورش (U+06D1 -> ي)."""
    stats: Counter[str] = Counter()

    # 1. الدوري عن أبي عمرو: U+06ED قبل ى -> U+065C (مع الإبقاء التام على أي إقلاب حقيقي)
    duri_dir = DIFFS_DIR / "duri_abu_amr"
    if duri_dir.exists():
        for f in sorted(duri_dir.glob("[0-9][0-9][0-9].json")):
            doc = json.loads(f.read_text(encoding="utf-8"))
            changed = False
            for e in doc.get("entries", []):
                for v in e.get("variants", []) or []:
                    txt = v.get("text", "")
                    if "\u06ed" in txt:
                        fixed = unicodedata.normalize("NFC", re.sub(r"\u06ed(?=ى)", "\u065c", txt))
                        if fixed != txt:
                            v["text"] = fixed
                            changed = True
                            stats["duri_taqlil_fixed"] += 1
            if changed:
                f.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                stats["duri_files"] += 1

    # 2. قالون وورش: U+06D1 (ۑ) -> ي
    for rid in ("qaloon", "warsh_azraq"):
        r_dir = DIFFS_DIR / rid
        if not r_dir.exists():
            continue
        for f in sorted(r_dir.glob("[0-9][0-9][0-9].json")):
            doc = json.loads(f.read_text(encoding="utf-8"))
            changed = False
            for e in doc.get("entries", []):
                for v in e.get("variants", []) or []:
                    txt = v.get("text", "")
                    if "\u06d1" in txt:
                        fixed = unicodedata.normalize("NFC", txt.replace("\u06d1", "ي"))
                        if fixed != txt:
                            v["text"] = fixed
                            changed = True
                            stats[f"{rid}_06d1_fixed"] += 1
            if changed:
                f.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                stats[f"{rid}_files"] += 1

    return stats


def fix_durrah_evidence_map() -> list[str]:
    """حذف قاعدة durrah_sakt_idris الخاطئة وإضافة قاعدة durrah_ishmam_kasrah_damm (بيت 62: واشمما طلا)."""
    notes: list[str] = []
    cfg = json.loads(MAP_FILE.read_text(encoding="utf-8"))
    usul_rules: list[dict[str, Any]] = cfg.get("usul_rules", [])

    before = len(usul_rules)
    usul_rules = [r for r in usul_rules if r.get("id") != "durrah_sakt_idris"]
    if len(usul_rules) != before:
        notes.append("- Removed `durrah_sakt_idris` (Durrah bayt 37 states `والسكت أهملا`).")

    if not any(r.get("id") == "durrah_ishmam_kasrah_damm" for r in usul_rules):
        usul_rules.append(
            {
                "id": "durrah_ishmam_kasrah_damm",
                "poem": "durrah",
                "tags": ["ishmam_kasrah_damm"],
                "riwayat": ["ruways"],
                "match_all": ["التهجي", "واشمما", "طلا"],
                "expected_bayt": 62,
            }
        )
        notes.append(
            "- Added `durrah_ishmam_kasrah_damm` for `ruways` -> Durrah bayt **62** (`وَاشْمِمًا طِلَا`)."
        )

    cfg["usul_rules"] = usul_rules
    MAP_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return notes


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Apply final surgical fixes before manual review.")
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    idris_stats = revert_idris_tayyibah_sakt()
    glyph_stats = fix_local_glyphs()
    ev_notes = fix_durrah_evidence_map()

    lines = [
        "## Final Surgical Pre-Review Fixes",
        "",
        "### 1. Reverted Idris Tayyibah Sakt (Restored Durrah Fidelity)",
        f"- **Removed entries:** {idris_stats['removed_entries']}",
        f"- **Unmerged entries:** {idris_stats['unmerged_entries']}",
        f"- **Files updated:** {idris_stats['files_updated']}",
        "",
        "### 2. Local Uthmani Glyph Normalization",
        f"- **Duri (`U+06ED` before `ى` -> `U+065C`):** {glyph_stats['duri_taqlil_fixed']} across {glyph_stats['duri_files']} files",
        f"- **Qaloon (`U+06D1` -> `ي`):** {glyph_stats['qaloon_06d1_fixed']} across {glyph_stats['qaloon_files']} files",
        f"- **Warsh (`U+06D1` -> `ي`):** {glyph_stats['warsh_azraq_06d1_fixed']} across {glyph_stats['warsh_azraq_files']} files",
        "",
        "### 3. Durrah Evidence Map Corrections",
    ]
    lines.extend(ev_notes or ["- No changes."])

    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
