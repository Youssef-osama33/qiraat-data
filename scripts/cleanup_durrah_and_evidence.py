from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DIFFS_DIR = ROOT / "diffs"
POEMS_DIR = ROOT / "meta" / "poems"
MAP_FILE = ROOT / "meta" / "usul_evidence_map.json"

DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
NON_AR_RE = re.compile(r"[^\u0621-\u064a\s]")


def normalize_ar(text: str) -> str:
    t = DIACRITICS_RE.sub("", text or "")
    t = re.sub(r"[أإآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = NON_AR_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def find_poem_bayts(poem_id: str, tokens: list[str]) -> list[dict[str, Any]]:
    doc = json.loads((POEMS_DIR / f"{poem_id}.json").read_text(encoding="utf-8"))
    norm_tokens = [normalize_ar(t) for t in tokens if normalize_ar(t)]
    hits: list[dict[str, Any]] = []
    for b in doc.get("bayts", []):
        norm = normalize_ar(f"{b.get('sadr', '')} {b.get('ajuz', '')}")
        if all(tok in norm for tok in norm_tokens):
            hits.append(b)
    return hits


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Remove erroneous 99:6:2 durrah ishmam_sad_zay entries and patch usul_evidence_map.json."
    )
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    notes: list[str] = ["## Durrah & Evidence Map Cleanup", ""]

    # 1. حذف الـ 3 مدخلات الخاطئة في 99:6:2 (يَصْدُرُ) لرويس وإسحاق وإدريس
    removed_99 = 0
    for rid in ("ruways", "ishaq", "idris"):
        p = DIFFS_DIR / rid / "099.json"
        if not p.exists():
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        before = len(doc.get("entries", []))
        kept = []
        for e in doc.get("entries", []):
            tags = [t for v in (e.get("variants") or []) for t in (v.get("usul_tags") or [])]
            if e.get("loc") == "99:6:2" and "ishmam_sad_zay" in tags:
                removed_99 += 1
                continue
            kept.append(e)
        if len(kept) != before:
            doc["entries"] = kept
            p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    notes.append(f"- Removed erroneous `99:6:2` (`ishmam_sad_zay`) entries from Durrah riwayat: **{removed_99}**")

    # 2. إزالة ربط بيت 62 الخاطئ عن أي مدخل ishmam_kasrah_damm في رواة الدرة
    cleared_62 = 0
    for rid in ("ibn_wardan", "ibn_jammaz", "ruways", "rawh", "ishaq", "idris"):
        r_dir = DIFFS_DIR / rid
        if not r_dir.exists():
            continue
        for f in sorted(r_dir.glob("[0-9][0-9][0-9].json")):
            doc = json.loads(f.read_text(encoding="utf-8"))
            changed = False
            for e in doc.get("entries", []):
                tags = [t for v in (e.get("variants") or []) for t in (v.get("usul_tags") or [])]
                ev = e.get("evidence") or {}
                if (
                    "ishmam_kasrah_damm" in tags
                    and ev.get("poem") == "durrah"
                    and ev.get("bayt_number") == 62
                ):
                    ev["bayt_number"] = None
                    ev["bayt_text"] = ""
                    changed = True
                    cleared_62 += 1
            if changed:
                f.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    notes.append(f"- Cleared misplaced Durrah bayt 62 from `ishmam_kasrah_damm` entries: **{cleared_62}**")

    # 3. تحديث meta/usul_evidence_map.json بأمان بعد فحص الأبيات فعلياً
    cfg = json.loads(MAP_FILE.read_text(encoding="utf-8"))
    usul_rules: list[dict[str, Any]] = cfg.get("usul_rules", [])

    # إزالة القاعدة الخاطئة التي كانت تربط ishmam_kasrah_damm ببيت 62 في الدرة
    orig_len = len(usul_rules)
    usul_rules = [
        r for r in usul_rules
        if not (r.get("id") == "durrah_ishmam_kasrah_damm" and r.get("expected_bayt") == 62)
    ]
    if len(usul_rules) != orig_len:
        notes.append("- Removed misplaced rule `durrah_ishmam_kasrah_damm` (was pointing to bayt 62).")

    existing_ids = {r.get("id") for r in usul_rules}

    candidate_new_rules = [
        {
            "id": "durrah_sakt_fawatih",
            "poem": "durrah",
            "tags": ["sakt"],
            "riwayat": ["ibn_wardan", "ibn_jammaz"],
            "match_all": ["التهجي", "بسكت"],
            "expected_bayt": 62,
        },
        {
            "id": "shat_ha_damir_iskan",
            "poem": "shatibiyyah",
            "tags": ["ha_damir_iskan"],
            "match_all": ["وسكن", "يؤده", "نوله"],
        },
        {
            "id": "durrah_ha_damir_iskan",
            "poem": "durrah",
            "tags": ["ha_damir_iskan"],
            "match_all": ["وسكن", "يؤده"],
        },
        {
            "id": "durrah_naql_alaan",
            "poem": "durrah",
            "tags": ["naql"],
            "riwayat": ["ibn_wardan", "ibn_jammaz"],
            "match_all": ["الآن"],
        },
    ]

    for rule in candidate_new_rules:
        if rule["id"] in existing_ids:
            continue
        hits = find_poem_bayts(rule["poem"], rule["match_all"])
        if len(hits) == 1:
            rule["expected_bayt"] = int(hits[0]["number"])
            usul_rules.append(rule)
            existing_ids.add(rule["id"])
            notes.append(
                f"- Added verified rule `{rule['id']}` -> `{rule['poem']}` bayt **{hits[0]['number']}** (`{hits[0]['sadr']}`)"
            )
        else:
            nums = [h["number"] for h in hits[:5]]
            notes.append(
                f"- Skipped candidate `{rule['id']}` (matched {len(hits)} bayts: {nums}) — left safe for manual inspection"
            )

    cfg["usul_rules"] = usul_rules
    MAP_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report = "\n".join(notes) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
