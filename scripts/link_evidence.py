from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DIFFS_DIR = ROOT / "diffs"
POEMS_DIR = ROOT / "meta" / "poems"
MAP_FILE = ROOT / "meta" / "usul_evidence_map.json"

TARGET_SURAHS = {1, *range(78, 115)}

DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
NON_AR_RE = re.compile(r"[^\u0621-\u064a\s]")


def normalize_ar(text: str) -> str:
    t = DIACRITICS_RE.sub("", text or "")
    t = re.sub(r"[أإآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = NON_AR_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def load_poems() -> dict[str, dict[str, Any]]:
    poems: dict[str, dict[str, Any]] = {}
    for poem_id in ("shatibiyyah", "durrah"):
        p = POEMS_DIR / f"{poem_id}.json"
        if not p.exists():
            raise FileNotFoundError(f"Missing poem file: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        indexed = []
        by_num = {}
        for b in data.get("bayts", []):
            full_raw = f"{b.get('sadr', '')} ... {b.get('ajuz', '')}"
            norm = normalize_ar(f"{b.get('sadr', '')} {b.get('ajuz', '')}")
            item = {
                "number": int(b["number"]),
                "bab": b.get("bab", ""),
                "sadr": b.get("sadr", ""),
                "ajuz": b.get("ajuz", ""),
                "full_raw": full_raw,
                "norm": norm,
            }
            indexed.append(item)
            by_num[item["number"]] = item
        poems[poem_id] = {"list": indexed, "by_num": by_num}
    return poems


def resolve_rule(rule: dict[str, Any], poems: dict[str, dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    poem_id = rule["poem"]
    poem = poems.get(poem_id)
    if not poem:
        return None, f"UNKNOWN_POEM({poem_id})"

    tokens = [normalize_ar(tok) for tok in rule.get("match_all", []) if normalize_ar(tok)]
    matches = [b for b in poem["list"] if all(tok in b["norm"] for tok in tokens)] if tokens else []

    expected = rule.get("expected_bayt")
    if len(matches) == 1:
        found = matches[0]
        if expected is not None and found["number"] != int(expected):
            return found, f"RESOLVED_OFFSET(expected={expected}, actual={found['number']})"
        return found, "OK"

    if len(matches) > 1:
        if expected is not None:
            exact = [m for m in matches if m["number"] == int(expected)]
            if len(exact) == 1:
                return exact[0], "OK_BY_EXPECTED"
        nums = [m["number"] for m in matches[:5]]
        return None, f"AMBIGUOUS({nums})"

    # لم يطابق النص؛ نتحقق من expected_bayt فقط إذا كان موجوداً
    if expected is not None and int(expected) in poem["by_num"]:
        return poem["by_num"][int(expected)], "FALLBACK_EXPECTED_CHECK_TEXT"

    return None, "NOT_FOUND"


def extract_entry_tags(entry: dict[str, Any], note_patterns: list[tuple[re.Pattern[str], str]]) -> list[str]:
    tags: list[str] = []
    for v in entry.get("variants", []) or []:
        for t in v.get("usul_tags", []) or []:
            if t not in tags:
                tags.append(t)

    if not tags and entry.get("category") == "usul":
        note = entry.get("reviewer_notes", "") or ""
        for pat, tag in note_patterns:
            if pat.search(note) and tag not in tags:
                tags.append(tag)
    return tags


def match_farsh_rule(
    poem_id: str,
    surah_id: int,
    base_norm: str,
    farsh_rules: list[tuple[dict[str, Any], dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for rule, bayt in farsh_rules:
        if rule["poem"] != poem_id:
            continue
        if int(rule["surah"]) != surah_id:
            continue
        needles = [normalize_ar(x) for x in rule.get("base_contains", []) if normalize_ar(x)]
        if needles and any(n in base_norm for n in needles):
            return rule, bayt
    return None


def match_usul_rule(
    poem_id: str,
    riwaya_id: str,
    surah_id: int,
    base_norm: str,
    entry_tags: list[str],
    usul_rules: list[tuple[dict[str, Any], dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if not entry_tags:
        return None
    tag_set = set(entry_tags)
    for rule, bayt in usul_rules:
        if rule["poem"] != poem_id:
            continue
        if not (tag_set & set(rule.get("tags", []))):
            continue
        if rule.get("riwayat") and riwaya_id not in rule["riwayat"]:
            continue
        if rule.get("surahs") and surah_id not in rule["surahs"]:
            continue
        if rule.get("base_contains"):
            needles = [normalize_ar(x) for x in rule["base_contains"] if normalize_ar(x)]
            if not any(n in base_norm for n in needles):
                continue
        return rule, bayt
    return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Auto-link Shatibiyyah & Durrah bayt numbers in diffs/.")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing files.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing non-null bayt_number values.")
    parser.add_argument("--fill-text", action="store_true", help="Also copy bayt text into evidence.bayt_text.")
    parser.add_argument("--summary-md", type=Path, default=None, help="Optional Markdown report output path.")
    args = parser.parse_args()

    poems = load_poems()
    cfg = json.loads(MAP_FILE.read_text(encoding="utf-8"))
    riwaya_poem: dict[str, str] = cfg["riwaya_poem"]
    note_patterns = [(re.compile(item["pattern"]), item["tag"]) for item in cfg.get("note_tag_inference", [])]

    resolved_usul: list[tuple[dict[str, Any], dict[str, Any]]] = []
    resolved_farsh: list[tuple[dict[str, Any], dict[str, Any]]] = []
    rule_audit_rows: list[tuple[str, str, str, str, str]] = []
    unresolved_rules: list[tuple[str, str]] = []

    for section_name, target_list in (("usul_rules", resolved_usul), ("farsh_rules", resolved_farsh)):
        for rule in cfg.get(section_name, []):
            bayt, status = resolve_rule(rule, poems)
            if bayt is not None:
                target_list.append((rule, bayt))
                rule_audit_rows.append((
                    rule["id"],
                    rule["poem"],
                    str(bayt["number"]),
                    status,
                    bayt["sadr"],
                ))
            else:
                unresolved_rules.append((rule["id"], status))

    stats = defaultdict(lambda: Counter())
    totals = Counter()
    unlinked_usul_tags = Counter()
    modified_files = 0

    for riwaya_dir in sorted(DIFFS_DIR.iterdir()):
        if not riwaya_dir.is_dir():
            continue
        riwaya_id = riwaya_dir.name
        poem_id = riwaya_poem.get(riwaya_id)
        if not poem_id:
            continue

        for diff_file in sorted(riwaya_dir.glob("*.json")):
            if not diff_file.stem.isdigit():
                continue
            surah_id = int(diff_file.stem)
            if surah_id not in TARGET_SURAHS:
                continue

            doc = json.loads(diff_file.read_text(encoding="utf-8"))
            entries = doc.get("entries", [])
            file_changed = False

            for entry in entries:
                totals["total"] += 1
                stats[riwaya_id]["total"] += 1

                ev = entry.get("evidence")
                if not isinstance(ev, dict):
                    ev = {"poem": poem_id, "bayt_number": None, "bayt_text": ""}
                    entry["evidence"] = ev

                existing_bayt = ev.get("bayt_number")
                if existing_bayt is not None and not args.overwrite:
                    totals["already_linked"] += 1
                    stats[riwaya_id]["already_linked"] += 1
                    continue

                base_norm = normalize_ar(entry.get("base_text", ""))
                category = entry.get("category", "")
                matched = None

                if category == "farsh":
                    matched = match_farsh_rule(poem_id, surah_id, base_norm, resolved_farsh)
                else:
                    entry_tags = extract_entry_tags(entry, note_patterns)
                    matched = match_usul_rule(poem_id, riwaya_id, surah_id, base_norm, entry_tags, resolved_usul)
                    if matched is None:
                        for t in entry_tags or ["<no_tag>"]:
                            unlinked_usul_tags[f"{poem_id}:{t}"] += 1

                if matched is not None:
                    _, bayt = matched
                    new_num = bayt["number"]
                    new_text = bayt["full_raw"] if args.fill_text else (ev.get("bayt_text") or "")
                    if ev.get("poem") != poem_id or ev.get("bayt_number") != new_num or ev.get("bayt_text") != new_text:
                        ev["poem"] = poem_id
                        ev["bayt_number"] = new_num
                        ev["bayt_text"] = new_text
                        file_changed = True
                    totals["newly_linked"] += 1
                    stats[riwaya_id]["newly_linked"] += 1
                else:
                    key = "unlinked_farsh" if category == "farsh" else "unlinked_usul"
                    totals[key] += 1
                    stats[riwaya_id][key] += 1

            if file_changed:
                modified_files += 1
                if not args.dry_run:
                    diff_file.write_text(
                        json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )

    # بناء التقرير
    lines: list[str] = []
    mode_label = "DRY RUN (no files modified)" if args.dry_run else "APPLIED"
    lines.append(f"## Evidence Linking Report ({mode_label})")
    lines.append("")
    lines.append(f"- **Total entries scanned:** {totals['total']}")
    lines.append(f"- **Already linked:** {totals['already_linked']}")
    lines.append(f"- **Newly linked:** {totals['newly_linked']}")
    lines.append(f"- **Remaining unlinked (usul):** {totals['unlinked_usul']}")
    lines.append(f"- **Remaining unlinked (farsh):** {totals['unlinked_farsh']}")
    lines.append(f"- **Files updated:** {modified_files}")
    lines.append("")

    if unresolved_rules:
        lines.append("### Unresolved Rules (Skipped Safely)")
        for rid, st in unresolved_rules:
            lines.append(f"- `{rid}` -> `{st}`")
        lines.append("")

    lines.append("### Coverage by Riwaya")
    lines.append("| Riwaya | Total | Already Linked | Newly Linked | Unlinked Usul | Unlinked Farsh |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for rid in sorted(stats):
        c = stats[rid]
        lines.append(
            f"| `{rid}` | {c['total']} | {c['already_linked']} | {c['newly_linked']} | {c['unlinked_usul']} | {c['unlinked_farsh']} |"
        )
    lines.append("")

    if unlinked_usul_tags:
        lines.append("### Top Unlinked Usul Tags")
        for tag, cnt in unlinked_usul_tags.most_common(15):
            lines.append(f"- `{tag}`: {cnt}")
        lines.append("")

    lines.append("### Resolved Rules Audit (Verify Bayt Numbers)")
    lines.append("| Rule ID | Poem | Bayt # | Status | Sadr Preview |")
    lines.append("| :--- | :--- | :---: | :--- | :--- |")
    for rid, pid, num, st, sadr in rule_audit_rows:
        lines.append(f"| `{rid}` | `{pid}` | **{num}** | `{st}` | {sadr} |")

    report_md = "\n".join(lines) + "\n"
    print(report_md)

    if args.summary_md:
        args.summary_md.write_text(report_md, encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
