from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
HAFS_DIR = ROOT / "text" / "hafs_base"
DIFFS_DIR = ROOT / "diffs"
VERSE_COUNTS_FILE = ROOT / "meta" / "verse_counts.json"

# إزالة U+06ED (ۭ) فقط عندما يلي تنويناً (ً ٌ ٍ) — حيلة التنوين المتتابع في KFGQPC
# مع الإبقاء التام على ميم الإقلاب الحقيقية (ِۭ بعد الكسرة، و ۢ بعد الفتحة/الضمة/النون)
STAGGERED_TANWEEN_RE = re.compile(r"([\u064b\u064c\u064d])\u06ed")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_str(text: str) -> tuple[str, int]:
    return STAGGERED_TANWEEN_RE.subn(r"\1", text)


def clean_recursive(obj: Any) -> tuple[Any, int]:
    if isinstance(obj, str):
        return clean_str(obj)
    if isinstance(obj, list):
        total = 0
        out = []
        for item in obj:
            c_item, n = clean_recursive(item)
            out.append(c_item)
            total += n
        return out, total
    if isinstance(obj, dict):
        total = 0
        out = {}
        for k, v in obj.items():
            c_v, n = clean_recursive(v)
            out[k] = c_v
            total += n
        return out, total
    return obj, 0


def update_hafs_index(
    modified_files: list[tuple[str, bytes, Any, bytes, Any]]
) -> int:
    index_path = HAFS_DIR / "index.json"
    if not index_path.exists() or not modified_files:
        return 0

    index_text = index_path.read_text(encoding="utf-8")
    updated = 0

    for fname, old_bytes, old_doc, new_bytes, new_doc in modified_files:
        candidates = [
            (sha256_hex(old_bytes), sha256_hex(new_bytes)),
            (
                sha256_hex(old_bytes.replace(b"\r\n", b"\n")),
                sha256_hex(new_bytes.replace(b"\r\n", b"\n")),
            ),
            (
                sha256_hex(json.dumps(old_doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")),
                sha256_hex(json.dumps(new_doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")),
            ),
            (
                sha256_hex(json.dumps(old_doc, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")),
                sha256_hex(json.dumps(new_doc, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")),
            ),
        ]

        matched = False
        for old_hex, new_hex in candidates:
            if old_hex in index_text:
                index_text = index_text.replace(old_hex, new_hex)
                updated += 1
                matched = True
                break
            if old_hex.upper() in index_text:
                index_text = index_text.replace(old_hex.upper(), new_hex.upper())
                updated += 1
                matched = True
                break

        if not matched:
            print(f"WARNING: could not find existing hash for {fname} in index.json", file=sys.stderr)

    if updated > 0:
        with index_path.open("w", encoding="utf-8", newline="\n") as f:
            f.write(index_text)

    return updated


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    hafs_files_changed = 0
    hafs_replacements = 0
    modified_hafs: list[tuple[str, bytes, Any, bytes, Any]] = []

    for p in sorted(HAFS_DIR.glob("*.json")):
        if p.name == "index.json" or not p.stem.isdigit():
            continue
        old_bytes = p.read_bytes()
        doc = json.loads(old_bytes.decode("utf-8"))
        cleaned, count = clean_recursive(doc)
        if count > 0:
            new_text = json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n"
            with p.open("w", encoding="utf-8", newline="\n") as f:
                f.write(new_text)
            new_bytes = p.read_bytes()
            modified_hafs.append((p.name, old_bytes, doc, new_bytes, cleaned))
            hafs_files_changed += 1
            hafs_replacements += count

    hashes_updated = update_hafs_index(modified_hafs)

    vc_replacements = 0
    if VERSE_COUNTS_FILE.exists():
        vc_doc = json.loads(VERSE_COUNTS_FILE.read_text(encoding="utf-8"))
        vc_cleaned, vc_replacements = clean_recursive(vc_doc)
        if vc_replacements > 0:
            with VERSE_COUNTS_FILE.open("w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(vc_cleaned, ensure_ascii=False, indent=2) + "\n")

    diff_files_changed = 0
    diff_replacements = 0
    noop_removed = 0

    for riwaya_dir in sorted(DIFFS_DIR.iterdir()):
        if not riwaya_dir.is_dir():
            continue
        for p in sorted(riwaya_dir.glob("*.json")):
            if not p.stem.isdigit():
                continue
            doc = json.loads(p.read_text(encoding="utf-8"))
            entries = doc.get("entries", [])
            new_entries = []
            file_changed = False

            for e in entries:
                orig_base = e.get("base_text", "")
                orig_v0 = (e.get("variants") or [{}])[0].get("text", "")

                c_entry, count = clean_recursive(e)
                if count > 0:
                    diff_replacements += count
                    file_changed = True

                new_base = c_entry.get("base_text", "")
                variants = c_entry.get("variants") or []
                has_tags = any(v.get("usul_tags") for v in variants)

                if (
                    count > 0
                    and c_entry.get("op") == "replace"
                    and not has_tags
                    and len(variants) == 1
                    and orig_base != orig_v0
                    and new_base == variants[0].get("text", "")
                ):
                    noop_removed += 1
                    file_changed = True
                    continue

                new_entries.append(c_entry)

            if file_changed:
                doc["entries"] = new_entries
                with p.open("w", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
                diff_files_changed += 1

    print(f"hafs_base:    cleaned {hafs_replacements} marks across {hafs_files_changed} files")
    print(f"index.json:   updated {hashes_updated}/{hafs_files_changed} SHA-256 checksums")
    print(f"verse_counts: cleaned {vc_replacements} marks in meta/verse_counts.json")
    print(f"diffs:        cleaned {diff_replacements} marks across {diff_files_changed} files (removed {noop_removed} false farsh no-ops)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
