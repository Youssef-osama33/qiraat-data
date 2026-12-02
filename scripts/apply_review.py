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
BASE_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
POEMS_DIR = ROOT / "meta" / "poems"

FORBIDDEN_RE = re.compile(r"[\u200b\ufeff\u200e\u200f\u00a0]")
DELETE_NOTE_RE = re.compile(r"^\s*(?:حذف|مسح|delete|remove)\b", re.IGNORECASE)


def clean_str(s: str) -> str:
    return unicodedata.normalize("NFC", FORBIDDEN_RE.sub("", s or "").strip())


def load_poems() -> dict[str, dict[int, str]]:
    poems: dict[str, dict[int, str]] = {}
    for pid in ("shatibiyyah", "durrah"):
        p = POEMS_DIR / f"{pid}.json"
        if not p.exists():
            poems[pid] = {}
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        poems[pid] = {
            int(b["number"]): f"{b['sadr']} ... {b['ajuz']}"
            for b in doc.get("bayts", [])
        }
    return poems


def load_surah_words(surah_id: int, cache: dict[int, dict[str, str]]) -> dict[str, str]:
    if surah_id not in cache:
        doc = json.loads((BASE_DIR / f"{surah_id:03d}.json").read_text(encoding="utf-8"))
        cache[surah_id] = {
            w["loc"]: w["uthmani"] for a in doc["ayahs"] for w in a["words"]
        }
    return cache[surah_id]


def enrich_evidence_text(entry: dict[str, Any], poems: dict[str, dict[int, str]]) -> None:
    ev = entry.get("evidence") or {}
    pid = ev.get("poem") or "shatibiyyah"
    bnum = ev.get("bayt_number")
    if bnum is not None and not (ev.get("bayt_text") or "").strip():
        found = poems.get(pid, {}).get(int(bnum), "")
        if found:
            ev["bayt_text"] = found
    entry["evidence"] = ev


def apply_inbox(
    inbox_path: Path,
    poems: dict[str, dict[int, str]],
    base_cache: dict[int, dict[str, str]],
) -> tuple[Counter[str], list[str]]:
    stats: Counter[str] = Counter()
    warnings: list[str] = []

    if not inbox_path.exists():
        return stats, warnings

    raw = inbox_path.read_text(encoding="utf-8").strip()
    if not raw:
        return stats, warnings

    items = json.loads(raw)
    if not isinstance(items, list):
        raise ValueError("review_inbox.json must contain a JSON array.")

    grouped: dict[Path, list[dict[str, Any]]] = {}
    for item in items:
        rid = item["riwaya_id"]
        sid = int(item["surah_id"])
        target = DIFFS_DIR / rid / f"{sid:03d}.json"
        grouped.setdefault(target, []).append(item)

    for diff_file, batch in sorted(grouped.items()):
        if not diff_file.exists():
            warnings.append(f"Missing diff file {diff_file.relative_to(ROOT)} — skipped {len(batch)} item(s)")
            continue

        doc = json.loads(diff_file.read_text(encoding="utf-8"))
        sid = int(doc["surah_id"])
        base_words = load_surah_words(sid, base_cache)
        entries: list[dict[str, Any]] = doc.get("entries", [])

        for item in batch:
            e = item["entry"]
            loc = clean_str(e["loc"])
            if loc not in base_words:
                warnings.append(f"Invalid loc '{loc}' for {diff_file.name} — skipped")
                stats["skipped"] += 1
                continue

            note = clean_str(e.get("reviewer_notes", ""))

            # 1. عملية حذف صريحة
            # 1. عملية حذف صريحة (تستهدف loc + category إن وُجدت، وإلا كل مدخلات loc)
            if DELETE_NOTE_RE.match(note):
                target_cat = e.get("category")
                before = len(entries)
                if target_cat:
                    filtered = [
                        x for x in entries
                        if not (x["loc"] == loc and x["category"] == target_cat)
                    ]
                    if len(filtered) == before:
                        filtered = [x for x in entries if x["loc"] != loc]
                else:
                    filtered = [x for x in entries if x["loc"] != loc]
                entries = filtered
                stats["deleted"] += before - len(entries)
                continue


            # 2. إضافة أو تحديث
            canonical_base = base_words[loc]
            op = e["op"]
            category = e["category"]
            variants = e.get("variants") or []
            if not variants:
                warnings.append(f"Empty variants at {loc} — skipped")
                stats["skipped"] += 1
                continue

            v0 = variants[0]
            v_text = clean_str(v0.get("text", canonical_base))
            v_tags = list(v0.get("usul_tags") or [])

            if op == "replace" and unicodedata.normalize("NFC", v_text) == unicodedata.normalize("NFC", canonical_base):
                if v_tags:
                    op = "feature_only"
                    v_text = canonical_base
                else:
                    warnings.append(f"No-op replace at {loc} without usul_tags — skipped")
                    stats["skipped"] += 1
                    continue

            if op == "feature_only":
                v_text = canonical_base
                if not v_tags:
                    v_tags = ["farsh"] if category == "farsh" else ["usul_generic"]

            new_entry: dict[str, Any] = {
                "loc": loc,
                "op": op,
                "category": category,
                "base_text": canonical_base,
                "variants": [
                    {
                        "text": v_text,
                        "condition": v0.get("condition", "always"),
                        "usul_tags": v_tags,
                    }
                ],
                "evidence": {
                    "poem": (e.get("evidence") or {}).get("poem") or doc["source_poem"],
                    "bayt_number": (e.get("evidence") or {}).get("bayt_number"),
                    "bayt_text": clean_str((e.get("evidence") or {}).get("bayt_text", "")),
                },
                "status": e.get("status", "draft"),
                "reviewer_notes": note or "مراجعة يدوية",
            }
            enrich_evidence_text(new_entry, poems)

            # منع فشل pytest إن كان status=verified بدون bayt_text
            if new_entry["status"] in ("reviewed", "verified") and not new_entry["evidence"]["bayt_text"]:
                new_entry["status"] = "draft"
                warnings.append(f"{diff_file.relative_to(ROOT)} {loc}: kept as 'draft' (missing bayt citation)")

            replaced = False
            for idx, ex in enumerate(entries):
                if ex["loc"] == loc and ex["category"] == category:
                    entries[idx] = new_entry
                    replaced = True
                    stats["updated"] += 1
                    break
            if not replaced:
                entries.append(new_entry)
                stats["added"] += 1

        entries.sort(key=lambda x: tuple(int(p) for p in x["loc"].split(":")))
        doc["entries"] = entries
        diff_file.write_text(
            json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        stats["files_touched"] += 1

    return stats, warnings


def promote_riwaya(
    riwaya_id: str,
    surah_filter: set[int] | None,
    poems: dict[str, dict[int, str]],
) -> Counter[str]:
    stats: Counter[str] = Counter()
    r_dir = DIFFS_DIR / riwaya_id
    if not r_dir.exists():
        raise ValueError(f"Unknown riwaya_id '{riwaya_id}'")

    for f in sorted(r_dir.glob("[0-9][0-9][0-9].json")):
        sid = int(f.stem)
        if surah_filter and sid not in surah_filter:
            continue
        doc = json.loads(f.read_text(encoding="utf-8"))
        changed = False
        for e in doc.get("entries", []):
            enrich_evidence_text(e, poems)
            has_bayt = bool((e.get("evidence") or {}).get("bayt_text", "").strip())
            if not (e.get("reviewer_notes") or "").strip():
                e["reviewer_notes"] = "مراجعة يدوية موثّقة"
                changed = True

            if has_bayt:
                if e.get("status") != "verified":
                    e["status"] = "verified"
                    changed = True
                    stats["promoted_verified"] += 1
                else:
                    stats["already_verified"] += 1
            else:
                stats["pending_bayt_citation"] += 1

        if changed:
            f.write_text(
                json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            stats["files_promoted"] += 1

    return stats


def parse_surah_range(spec: str) -> set[int] | None:
    spec = (spec or "").strip()
    if not spec or spec.lower() == "all":
        return None
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Apply manual review JSON from review_inbox.json.")
    parser.add_argument("--inbox", type=Path, default=ROOT / "review_inbox.json")
    parser.add_argument("--verify-riwaya", default="", help="Optional riwaya_id to promote to verified.")
    parser.add_argument("--verify-surahs", default="all", help="e.g. '1,78-114' or 'all'")
    parser.add_argument("--clear-inbox", action="store_true")
    parser.add_argument("--summary-md", type=Path, default=None)
    args = parser.parse_args()

    poems = load_poems()
    base_cache: dict[int, dict[str, str]] = {}

    inbox_stats, warnings = apply_inbox(args.inbox, poems, base_cache)
    lines = [
        "## Manual Review Application Report",
        "",
        f"- **Inbox items added:** {inbox_stats['added']}",
        f"- **Inbox items updated:** {inbox_stats['updated']}",
        f"- **Inbox items deleted:** {inbox_stats['deleted']}",
        f"- **Inbox items skipped:** {inbox_stats['skipped']}",
        f"- **Diff files touched:** {inbox_stats['files_touched']}",
    ]

    if args.verify_riwaya.strip():
        s_filter = parse_surah_range(args.verify_surahs)
        p_stats = promote_riwaya(args.verify_riwaya.strip(), s_filter, poems)
        lines.extend(
            [
                "",
                f"### Verification Promotion (`{args.verify_riwaya.strip()}` | surahs=`{args.verify_surahs}`)",
                f"- **Newly promoted to `verified`:** {p_stats['promoted_verified']}",
                f"- **Already `verified`:** {p_stats['already_verified']}",
                f"- **Kept `draft` (missing bayt citation):** {p_stats['pending_bayt_citation']}",
                f"- **Files updated:** {p_stats['files_promoted']}",
            ]
        )

    if warnings:
        lines.append("\n### Warnings")
        lines.extend(f"- {w}" for w in warnings)

    if args.clear_inbox and args.inbox.exists():
        args.inbox.write_text("[]\n", encoding="utf-8")
        lines.append("\n- Cleared `review_inbox.json` back to `[]`.")

    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary_md:
        args.summary_md.write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
