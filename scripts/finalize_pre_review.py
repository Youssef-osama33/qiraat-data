from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.import_quranpedia_qiraat import (
    QIRAAT_URL,
    TARGET_SURAHS,
    USER_AGENT,
    clean_note_text,
    locate_phrase_words,
    map_rawi_to_id,
    split_qiraa_text,
)

BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
POEMS_DIR = ROOT / "meta" / "poems"
MAP_FILE = ROOT / "meta" / "usul_evidence_map.json"
DOCS_DIR = ROOT / "docs"

DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
NON_AR_RE = re.compile(r"[^\u0621-\u064a\s]")


def normalize_ar(text: str) -> str:
    t = DIACRITICS_RE.sub("", text or "")
    t = re.sub(r"[أإآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = NON_AR_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def extract_distinctive_tokens(bayt: dict[str, Any], all_bayts: list[dict[str, Any]]) -> list[str]:
    words = [w for w in normalize_ar(f"{bayt['sadr']} {bayt['ajuz']}").split() if len(w) >= 3]
    for size in (2, 3, 4):
        for i in range(len(words)):
            cand = words[i : i + size]
            if len(cand) < size:
                continue
            hits = [
                b for b in all_bayts
                if all(tok in normalize_ar(f"{b['sadr']} {b['ajuz']}") for tok in cand)
            ]
            if len(hits) == 1 and hits[0]["number"] == bayt["number"]:
                return cand
    return words[:4]


def resolve_remaining_durrah_rules() -> list[str]:
    notes: list[str] = ["## 1. Remaining Durrah Evidence Rules Resolution", ""]
    durrah_doc = json.loads((POEMS_DIR / "durrah.json").read_text(encoding="utf-8"))
    bayts: list[dict[str, Any]] = durrah_doc.get("bayts", [])

    cfg = json.loads(MAP_FILE.read_text(encoding="utf-8"))
    usul_rules: list[dict[str, Any]] = cfg.get("usul_rules", [])
    existing_ids = {r.get("id") for r in usul_rules}
    changed = False

    def try_add_rule(
        rule_id: str,
        tags: list[str],
        riwayat: list[str] | None,
        candidates: list[dict[str, Any]],
        label: str,
    ) -> None:
        nonlocal changed
        if rule_id in existing_ids:
            notes.append(f"- `{rule_id}` already exists.")
            return
        if len(candidates) == 1:
            b = candidates[0]
            rule: dict[str, Any] = {
                "id": rule_id,
                "poem": "durrah",
                "tags": tags,
                "match_all": extract_distinctive_tokens(b, bayts),
                "expected_bayt": int(b["number"]),
            }
            if riwayat:
                rule["riwayat"] = riwayat
            usul_rules.append(rule)
            existing_ids.add(rule_id)
            changed = True
            notes.append(
                f"- Added `{rule_id}` ({label}) -> Durrah bayt **{b['number']}**: `{b['sadr']} ... {b['ajuz']}`"
            )
        else:
            notes.append(f"- Candidate `{rule_id}` ({label}) matched {len(candidates)} bayts (needs manual pick):")
            for b in candidates[:8]:
                notes.append(f"  - Bayt **{b['number']}** ({b.get('bab', '')}): `{b['sadr']} ... {b['ajuz']}`")

    # 1. نقل أبي جعفر في (الآن) في قسم الأصول (الأبيات 25–55)
    naql_cands = [
        b for b in bayts
        if 25 <= int(b["number"]) <= 55
        and "الان" in normalize_ar(f"{b['sadr']} {b['ajuz']}")
    ]
    try_add_rule(
        "durrah_naql_alaan",
        ["naql"],
        ["ibn_wardan", "ibn_jammaz"],
        naql_cands,
        "Abu Ja'far naql in الآن",
    )

    # 2. سكت إدريس على (ال) و(شيء) في باب النقل والسكت (الأبيات 25–48)
    sakt_cands = [
        b for b in bayts
        if 25 <= int(b["number"]) <= 48
        and re.search(r"سكت", normalize_ar(f"{b['sadr']} {b['ajuz']}"))
    ]
    try_add_rule(
        "durrah_sakt_idris",
        ["sakt_al", "sakt_shay"],
        ["idris"],
        sakt_cands,
        "Idris sakt on ال / شيء",
    )

    # 3. إشمام الكسرة ضماً لرويس (قيل وغيض وأخواتها)
    ishmam_cands = [
        b for b in bayts
        if (
            "قيل" in normalize_ar(f"{b['sadr']} {b['ajuz']}")
            and any(k in normalize_ar(f"{b['sadr']} {b['ajuz']}") for k in ("غيض", "شم", "اشم"))
        )
    ]
    if not ishmam_cands:
        ishmam_cands = [
            b for b in bayts
            if re.search(r"(?:اشم|يشم|اشمام)", normalize_ar(f"{b['sadr']} {b['ajuz']}"))
        ]
    try_add_rule(
        "durrah_ishmam_kasrah_damm",
        ["ishmam_kasrah_damm"],
        ["ruways"],
        ishmam_cands,
        "Ruways ishmam in قيل/غيض",
    )

    if changed:
        cfg["usul_rules"] = usul_rules
        MAP_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return notes


def scan_rare_glyphs() -> dict[str, list[dict[str, str]]]:
    """جرد كل موضع ما زال يحتوي على U+06D1 أو U+066E أو U+06ED في diffs/ للفحص الدقيق."""
    targets = {"\u06d1": "U+06D1", "\u066e": "U+066E", "\u06ed": "U+06ED"}
    found: dict[str, list[dict[str, str]]] = defaultdict(list)

    for r_dir in sorted(p for p in DIFFS_DIR.iterdir() if p.is_dir()):
        rid = r_dir.name
        for f in sorted(r_dir.glob("[0-9][0-9][0-9].json")):
            doc = json.loads(f.read_text(encoding="utf-8"))
            for e in doc.get("entries", []):
                v_text = (e.get("variants") or [{}])[0].get("text", "")
                for ch, code in targets.items():
                    if ch in v_text:
                        found[f"{code}:{rid}"].append(
                            {
                                "loc": e["loc"],
                                "base": e["base_text"],
                                "variant": v_text,
                                "category": e["category"],
                            }
                        )
    return found


def collect_unmatched_qiraat_phrases() -> list[str]:
    """قراءة فقط لـ qiraat.json.gz لجمع العبارات الـ ~91 التي لم تطابق hafs_base."""
    flat_by_surah: dict[int, list[tuple[int, dict[str, Any]]]] = {}
    for sid in sorted(TARGET_SURAHS):
        surah_doc = json.loads((BASE_DIR / f"{sid:03d}.json").read_text(encoding="utf-8"))
        flat_by_surah[sid] = [
            (int(a["ayah_kufi"]), w) for a in surah_doc["ayahs"] for w in a["words"]
        ]

    req = urllib.request.Request(QIRAAT_URL, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        dump = json.loads(gzip.decompress(resp.read()).decode("utf-8"))

    unmatched: list[str] = []
    for item in dump.get("data", []):
        sid = int(item.get("surah", 0))
        if sid not in TARGET_SURAHS:
            continue
        ayah = int(item.get("ayah", 0))
        flat_words = flat_by_surah[sid]
        for group in item.get("qiraat", []) or []:
            ayah_word = clean_note_text(group.get("ayah_word", ""))
            sub_qiraat = group.get("qiraat", []) or []
            if not ayah_word or len(sub_qiraat) < 2:
                continue
            has_hafs = any(
                map_rawi_to_id(rw.get("rawi") or {}) == "hafs_asim"
                for sq in sub_qiraat
                for rw in (sq.get("rewayat") or [])
            )
            if not has_hafs:
                continue
            if not locate_phrase_words(flat_words, ayah, ayah_word):
                samples = [split_qiraa_text(sq.get("qiraa_text", ""))[0] for sq in sub_qiraat[:3]]
                unmatched.append(
                    f"- **{sid}:{ayah}** — `{ayah_word}` | variants: {', '.join(s for s in samples if s)}"
                )
    return unmatched


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Finalize Durrah evidence rules and export docs/extraction_gaps.md."
    )
    parser.add_argument("--mushaf-gaps", type=Path, default=None)
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    durrah_notes = resolve_remaining_durrah_rules()
    rare_map = scan_rare_glyphs()
    qiraat_unmatched = collect_unmatched_qiraat_phrases()

    mushaf_warnings: dict[str, list[str]] = {}
    if args.mushaf_gaps and args.mushaf_gaps.exists():
        mushaf_warnings = json.loads(args.mushaf_gaps.read_text(encoding="utf-8"))

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    gaps_lines: list[str] = [
        "# Extraction Gaps & Rare Glyphs Reference",
        "",
        "مرجع للمواضع الساقطة أثناء الاستخراج الآلي والرموز النادرة المستوجبة للمراجعة اليدوية.",
        "",
        "## 1. Multi-Word Alignment Warnings (6 Digital Mushafs)",
        "",
    ]
    total_mushaf_warns = 0
    for rid, warns in sorted(mushaf_warnings.items()):
        if not warns:
            continue
        total_mushaf_warns += len(warns)
        gaps_lines.append(f"### `{rid}` ({len(warns)})")
        gaps_lines.extend(f"- {w}" for w in warns)
        gaps_lines.append("")
    if total_mushaf_warns == 0:
        gaps_lines.append("- None recorded.\n")

    gaps_lines.append(f"## 2. Unmatched Phrases in Quranpedia `qiraat.json.gz` ({len(qiraat_unmatched)})")
    gaps_lines.append("")
    gaps_lines.extend(qiraat_unmatched or ["- None."])
    gaps_lines.append("")

    gaps_lines.append("## 3. Rare Unicode Glyphs Audit (`U+06D1`, `U+066E`, `U+06ED`)")
    gaps_lines.append("")
    if not rare_map:
        gaps_lines.append("- None remaining.\n")
    else:
        for key in sorted(rare_map):
            rows = rare_map[key]
            gaps_lines.append(f"### `{key}` ({len(rows)} occurrences)")
            for r in rows:
                gaps_lines.append(
                    f"- `{r['loc']}` [{r['category']}]: `{r['base']}` -> `{r['variant']}`"
                )
            gaps_lines.append("")

    gaps_path = DOCS_DIR / "extraction_gaps.md"
    gaps_path.write_text("\n".join(gaps_lines) + "\n", encoding="utf-8")

    summary_lines = list(durrah_notes)
    summary_lines.extend(
        [
            "",
            "## 2. Extraction Gaps & Rare Glyphs Exported to `docs/extraction_gaps.md`",
            "",
            f"- **Digital mushaf multi-word warnings:** {total_mushaf_warns}",
            f"- **Unmatched `qiraat.json.gz` phrases:** {len(qiraat_unmatched)}",
            f"- **Rare glyph buckets (`U+06D1`/`U+066E`/`U+06ED`):** {len(rare_map)}",
        ]
    )
    for key in sorted(rare_map):
        rows = rare_map[key]
        preview = ", ".join(f"`{r['loc']}` ({r['base']} -> {r['variant']})" for r in rows[:5])
        summary_lines.append(f"  - `{key}` (**{len(rows)}**): {preview}")

    report = "\n".join(summary_lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
